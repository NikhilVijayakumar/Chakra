"""A run in the background: one worker process does the work, one watcher process tracks it.

The screen used to hold one call open for the whole run, so a slow step (a model that thinks for 20 minutes) was reported as
"the CLI did not respond in time" although nothing was wrong. Now `run-job-start` returns at once. The worker (`worker`) runs the
sprint and writes its own outcome. The watcher (`watch`) waits for the worker to end and sends the notice; if the worker ended
without writing an outcome (killed, crashed) or made no progress for too long, the watcher records that and says so.
Both are separate processes (a sqlite connection belongs to one thread, and a run must outlive an app restart).
`run-job-status` reads the stored state and also notices a worker that is gone, so it is right even if the watcher died.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

from . import runbeat, studio, studioprojects
from .errors import ChakraError

STUCK_S = int(os.environ.get("CHAKRA_RUN_STUCK_S") or 30 * 60)   # no model answer and no finished task for this long: the worker is ended and the run is marked stuck
WATCH_S = 15        # how often the watcher looks
LIVE = ("queued", "running")
_span = lambda: f"{STUCK_S // 60} minutes" if STUCK_S >= 120 else f"{STUCK_S} seconds"  # noqa: E731
FINAL = ("done", "blocked", "failed", "stuck", "lost", "stopped")


def _db(ctx):
    db = studio.studio_db(ctx)
    db.executescript("""CREATE TABLE IF NOT EXISTS run_job (id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
        step TEXT NOT NULL DEFAULT '', request TEXT NOT NULL DEFAULT '{}', result TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', worker_pid INTEGER,
        watcher_pid INTEGER, started_at REAL NOT NULL, beat_at REAL NOT NULL, ended_at REAL, stop INTEGER NOT NULL DEFAULT 0, notified INTEGER NOT NULL DEFAULT 0);""")
    db.commit()
    return db


def alive(pid: int | None) -> bool:
    """Is that process still running? (`os.kill(pid, 0)` is not a check on Windows: signal 0 is Ctrl+C there.)"""
    if not pid:
        return False
    if os.name == "nt":
        import ctypes

        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def _end(pid: int | None) -> None:
    if not pid:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False)
    else:
        try:
            os.kill(int(pid), 15)
        except OSError:
            pass


def _spawn(job: int, role: str, log) -> int:
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)) if os.name == "nt" else 0
    here = str(Path(__file__).resolve().parent.parent)  # where `chakra_backend` is, wherever this process found it
    env = os.environ | {"PYTHONPATH": os.pathsep.join(filter(None, [here, os.environ.get("PYTHONPATH", "")]))}
    base = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "chakra_backend"]  # the built CLI is its own program (services.py starts it the same way)
    proc = subprocess.Popen([*base, "run-job-worker" if role == "worker" else "run-job-watch", str(job)], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                            close_fds=True, creationflags=flags, env=env, **({} if os.name == "nt" else {"start_new_session": True}))
    return proc.pid


def _row(ctx, job: int) -> dict:
    r = _db(ctx).execute("SELECT * FROM run_job WHERE id=?", (job,)).fetchone()
    if r is None:
        raise ChakraError("not_found", f"No run {job}.")
    return dict(r)


def _set(ctx, job: int, **cols) -> None:
    db = _db(ctx)
    db.execute(f"UPDATE run_job SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), job))
    db.commit()


def _tell(ctx, row: dict) -> None:
    """One message to everyone who linked Telegram or mail, once per run."""
    if row["notified"]:
        return
    _set(ctx, row["id"], notified=1)
    if os.environ.get("CHAKRA_RUN_QUIET") == "1":  # a script that tests runs sets this, so a test run sends nobody a message
        return
    p = studioprojects._p(ctx, {"projectId": row["project_id"]}, write=False)
    out = json.loads(row["result"] or "{}")
    why = {"done": f"finished ({out.get('ran', 0)} steps)", "blocked": "stopped and needs you: " + "; ".join((out.get("failed") or []) + (out.get("waiting") or []) + ([f"limit {out['stoppedBy']}"] if out.get("stoppedBy") else []))[:600],
           "failed": "failed: " + row["error"][:400], "stuck": f"made no progress for {_span()} and was ended; run it again",
           "lost": "ended without an answer (the process died); run it again", "stopped": "stopped as you asked"}.get(row["status"], row["status"])
    try:
        from . import dhi  # here: dhi reaches lmstudio

        dhi.notify_all(ctx, f"run:{row['id']}", f"{p.row['name']} ({p.id}): the run {why}")
    except Exception:  # nobody linked, or Dhi is not set up: the run's state is still in the app
        pass


def _reap(ctx) -> None:
    """A run recorded as live whose worker is gone (the machine restarted, the process was killed) is lost; say so once."""
    for r in _db(ctx).execute("SELECT * FROM run_job WHERE status IN ('queued','running')").fetchall():
        r = dict(r)
        if time.time() - r["started_at"] > 10 and not alive(r["worker_pid"]):
            _set(ctx, r["id"], status="lost", error="The worker ended without an answer.", ended_at=time.time())
            _tell(ctx, _row(ctx, r["id"]))


def start(ctx, req: dict) -> dict:
    """`{projectId, sprintId?, max?, taskIds?, harness?...}`: start the run in the background and return at once."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    _reap(ctx)
    live = _db(ctx).execute("SELECT id FROM run_job WHERE project_id=? AND status IN ('queued','running')", (p.id,)).fetchone()
    if live:
        raise ChakraError("busy", f"{p.row['name']} is already running (run {live['id']}). Stop it first or wait for it.")
    keep = {k: v for k, v in req.items() if not k.startswith("_") and k not in ("dataSource",)}
    db = _db(ctx)
    now = time.time()
    job = db.execute("INSERT INTO run_job (project_id, request, started_at, beat_at) VALUES (?,?,?,?)", (p.id, json.dumps(keep), now, now)).lastrowid
    db.commit()
    folder = studio.studio_root(ctx) / "jobs"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"run-{job}.log", "ab") as log:
        worker, watcher = _spawn(job, "worker", log), _spawn(job, "watch", log)
    _set(ctx, job, worker_pid=worker, watcher_pid=watcher)
    return {"jobId": job, "status": "queued"}


def view(ctx, row: dict) -> dict:
    out = json.loads(row["result"] or "{}")
    return {"jobId": row["id"], "projectId": row["project_id"], "status": row["status"], "step": row["step"], "startedAt": row["started_at"],
            "silentS": round(time.time() - row["beat_at"]), "endedAt": row["ended_at"], "error": row["error"], "result": out,
            "workerAlive": alive(row["worker_pid"]), "watcherAlive": alive(row["watcher_pid"])}


def status(ctx, req: dict) -> dict:
    """`{projectId}` or `{jobId}`: the run's stored state. A worker that is gone is recorded as lost here too."""
    p = studioprojects._p(ctx, req, write=False) if req.get("projectId") else None
    _reap(ctx)
    db = _db(ctx)
    r = (db.execute("SELECT * FROM run_job WHERE id=?", (int(req["jobId"]),)).fetchone() if req.get("jobId")
         else db.execute("SELECT * FROM run_job WHERE project_id=? ORDER BY id DESC LIMIT 1", (p.id if p else "",)).fetchone())
    return {"job": view(ctx, dict(r)) if r else None}


def stop(ctx, req: dict) -> dict:
    """`{projectId, now?}`: ask the run to stop after the task it is on (the model call in flight is allowed to finish). With `now` the worker is ended at once: the run is recorded as stopped
    (no notice), and the task it was on stays `doing`, so it runs again the next time."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    r = _db(ctx).execute("SELECT id, worker_pid FROM run_job WHERE project_id=? AND status IN ('queued','running') ORDER BY id DESC LIMIT 1", (p.id,)).fetchone()
    if r:
        _set(ctx, r["id"], stop=1)
        if req.get("now"):
            _set(ctx, r["id"], status="stopped", error="Stopped by the owner.", ended_at=time.time(), notified=1)  # written first: the watcher then calls it neither lost nor tells anyone
            if r["worker_pid"]:
                _end(r["worker_pid"])
    return {"stopping": bool(r), "now": bool(r) and bool(req.get("now"))}


COMMANDS = {("studio", "run-job-start"): start, ("studio", "run-job-status"): status, ("studio", "run-job-stop"): stop}


# ---- the two processes
def _context(company: bool = False):
    from .cli import default_context

    return default_context() if company else studio.studio_ctx(default_context())


def worker(job: int) -> None:
    from . import delivery

    raw = _context(company=True)
    ctx = studio.studio_ctx(raw)
    row = _row(ctx, job)
    last = [0.0]

    def beat(step: str = "") -> None:
        if time.time() - last[0] < 5 and not step:
            return
        last[0] = time.time()
        _set(ctx, job, beat_at=last[0], **({"step": step[:200]} if step else {}))

    _set(ctx, job, status="running", beat_at=time.time())
    runbeat.hook = beat
    req = json.loads(row["request"]) | {"_beat": beat, "_stop": lambda: bool(_row(ctx, job)["stop"])}
    try:
        out = studio.scoped(delivery.sprint_run)(raw, req)  # as the app's own call is: confined to the calling app's data
        stopped = bool(_row(ctx, job)["stop"])
        bad = bool(out["failed"] or out["waiting"] or out["stoppedBy"])
        _set(ctx, job, status="stopped" if stopped else "blocked" if bad else "done", ended_at=time.time(), step="",
             result=json.dumps({"ran": len(out["ran"]), "failed": out["failed"], "waiting": out["waiting"], "stoppedBy": out["stoppedBy"]}))
    except BaseException as e:  # noqa: BLE001 -- whatever ends the run is the run's outcome, not a lost one
        traceback.print_exc()
        _set(ctx, job, status="failed", ended_at=time.time(), error=(getattr(e, "message", "") or f"{type(e).__name__}: {e}")[:800])


def watch(job: int) -> None:
    ctx = _context()
    while True:
        row = _row(ctx, job)
        if not alive(row["worker_pid"]):
            break
        if row["status"] in LIVE and time.time() - row["beat_at"] > STUCK_S:
            _end(row["worker_pid"])
            _set(ctx, job, status="stuck", ended_at=time.time(), error=f"No progress for {_span()} at: {row['step']}")
            break
        time.sleep(WATCH_S)
    row = _row(ctx, job)
    if row["status"] in LIVE:  # it ended without writing an outcome
        _set(ctx, job, status="lost", error="The worker ended without an answer.", ended_at=time.time())
        row = _row(ctx, job)
    _tell(ctx, row)

