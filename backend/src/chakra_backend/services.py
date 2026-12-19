"""The background service of the Chakra suite: started by whichever Chakra window opens, one per data folder.

It does only what needs no model: send and receive messages, queue due reminders, check what is out of date. What needs a model is listed as a
notification and runs when a person presses it. CHAKRA_NO_LLM, set here, makes the harness and the local server refuse, so nothing slips through.

Only Dhi and Vyasa may run in the background. Another app declaring a `service` asks Dhi first: the Virtual CEO raises it, a director approves.
An app declares one in its chakra-app.json: "service": {"command": ["<program in the app folder>", ...], "everySeconds": 3600}
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import dhi, dhiapproval, dhichat, dhiknow, dhiplan, dhirun, dhitelegram, gaps, harness, dhipublish, orders, studio
from .errors import ChakraError

ALLOWED = ("dhi", "vyasa")
MIN_EVERY = 300


def _declared() -> list[tuple[str, Path, dict]]:
    """(slug, app folder, service) of every installed app of every variant that declares one."""
    root = Path(os.environ.get("CHAKRA_APPS_DIR") or "")
    if not os.environ.get("CHAKRA_APPS_DIR") or not root.is_dir():
        return []
    out = {}
    for manifest in sorted(root.glob("*/*/chakra-app.json")):
        try:
            service = json.loads(manifest.read_text(encoding="utf-8")).get("service")
        except (OSError, ValueError):
            continue
        if isinstance(service, dict) and service.get("command"):
            out[manifest.parent.name.lower()] = (manifest.parent.name.lower(), manifest.parent, service)
    return list(out.values())


def may_run(ctx, slug: str) -> bool:
    """Dhi and Vyasa may. Anyone else once a director approved it; asked for once."""
    if slug in ALLOWED:
        return True
    asked = next((r for r in dhi.rows(ctx, "recommendations") if r.get("service") == slug), None)
    if asked:
        return asked["status"] in ("approved", "modified")
    title = f"Background service for {slug}"
    row = dhi.save(ctx, "recommendations", dhi.next_id(ctx, "recommendations", "REC"),
                   {"title": title, "summary": f"{slug} asks to run in the background while any Chakra app is open. It runs its own program on this computer, on a timer.",
                    "evidence": "Its installed manifest declares a service.", "assumptions": "", "alternatives": "Run it only while the app is open.",
                    "risks": "A program running unseen; it must not call a model.", "decision_maker": "", "advisor": "Virtual CEO", "status": "proposed", "review": "",
                    "decided_by": "", "decision_note": "", "outcome": "", "at": time.strftime("%Y-%m-%d"), "scope": [], "service": slug}, "Virtual CEO", "propose")
    dhi.notify_all(ctx, f"rec:{row['id']}", f"Virtual CEO asks {row['id']}: {title}. Approve or reject it in Dhi.", [])
    return False


def _app_services(ctx, last: dict) -> None:
    for slug, folder, service in _declared():
        every = max(MIN_EVERY, int(service.get("everySeconds") or 3600))
        if time.time() - last.get(slug, 0) < every or not may_run(ctx, slug):
            continue
        last[slug] = time.time()
        command = [str(x) for x in service["command"]]
        program = (folder / command[0]).resolve()
        if not program.is_file() or folder.resolve() not in program.parents:  # only a program the app shipped
            dhi.log(ctx, "service", "failed", slug, "its service command is not a file in its own folder")
            continue
        try:
            done = subprocess.run([str(program), *command[1:]], cwd=folder, capture_output=True, timeout=every, stdin=subprocess.DEVNULL)
            if done.returncode:
                dhi.log(ctx, "service", "failed", slug, f"exit {done.returncode}")
        except (OSError, subprocess.SubprocessError) as e:
            dhi.log(ctx, "service", "failed", slug, type(e).__name__)
        dhi.db(ctx).commit()


def _remind(ctx) -> None:
    """A booked discussion whose time has come. The message goes through Dhi's outbox, which sends one key once."""
    for r in gaps.due(ctx):
        dhi.notify_all(ctx, f"appt:{r['id']}:{r['at']}", f"Time to discuss: {r['title']}. Open the Knowledge map in any Chakra app.", [])


def _order_step(ctx, child):
    """A director's executed order runs in its own process, which may use a model; one at a time."""
    if (child and child.poll() is None) or not orders.next_step(ctx):
        return child
    command = [sys.executable, "order-step"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "chakra_backend.cli", "order-step"]
    env = {k: v for k, v in os.environ.items() if k != "CHAKRA_NO_LLM"}
    return subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _lock(ctx):
    """An open, locked file while we are the one service of this data folder; None when another one is."""
    path = studio.studio_root(ctx) / "service.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+")  # noqa: SIM115 -- held for the life of the process
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def background(make_context, watch_parent: bool = True) -> int:
    """`chakra background`. A second window's service waits and takes over when the first closes. Ends when its window does (stdin closes)."""
    os.environ["CHAKRA_NO_LLM"] = "1"
    if watch_parent:
        threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()
    held, last, child = None, {}, None
    while True:
        try:
            ctx = make_context()
            held = held or _lock(ctx)
            if not held:
                time.sleep(30)
                continue
            _app_services(ctx, last)
            _remind(ctx)
            child = _order_step(ctx, child)
            dhipublish.watch(ctx)
            dhitelegram.tick(ctx, {"waitSeconds": 50})
            if not ctx.settings.get("telegram_bot_token"):
                time.sleep(60)
        except ChakraError as e:
            print(f"chakra background: {e.message}", file=sys.stderr, flush=True)
            time.sleep(60)
        except Exception as e:  # noqa: BLE001 -- one bad round must not end the service; details could hold secrets
            print(f"chakra background: {type(e).__name__}", file=sys.stderr, flush=True)
            time.sleep(60)


# ---- what waits for a person to press
def _waiting_replies(ctx) -> list[str]:
    """Chat threads whose last word is a person's: nobody answered yet."""
    last: dict[str, dict] = {}
    for r in sorted(dhi.rows(ctx, dhichat.KIND), key=dhichat._order):
        last[r["to_id"]] = r
    return [to for to, r in last.items() if r.get("who") == "person" and not to.startswith("gap:")]


def _items(ctx) -> list[dict]:
    queued = [r for r in dhiapproval._db(ctx).execute("SELECT request FROM workflow_approvals WHERE status IN ('queued','retrying')")
              if json.loads(r["request"]).get("kind") not in ("reminder", "service_notice")]
    work = len(queued) + len(dhirun.ready(ctx))
    plans = [r for r in dhi.rows(ctx, "recommendations") if r.get("plan") and r["status"] in ("approved", "modified") and r.get("work") is None]
    replies = _waiting_replies(ctx)
    stale = sum(bool(r.get("stale")) for r in dhi.rows(ctx, dhiknow.KIND))
    booked = gaps.due(ctx)
    asks = [r for r in dhi.rows(ctx, "recommendations") if r.get("service") and r["status"] == "proposed"]
    return [x for x in (
        work and {"id": "work", "what": "work", "count": work},
        plans and {"id": "tasks", "what": "tasks", "count": len(plans)},
        replies and {"id": "replies", "what": "replies", "count": len(replies)},
        stale and {"id": "knowledge", "what": "knowledge", "count": stale},
        asks and {"id": "services", "what": "", "count": len(asks)},
        booked and {"id": "meetings", "what": "", "count": len(booked or [])}) if x]


def notifications(ctx, req: dict) -> dict:
    """What waits: approved work, a decided plan, unanswered messages, out-of-date knowledge, a service asking to be allowed."""
    try:
        return {"items": _items(ctx)}
    except ChakraError:  # no studio data here: nothing to tell
        return {"items": []}


def work(ctx, req: dict) -> dict:
    """`{what}`: a person pressed a notification; the model work runs now, in this call."""
    if req.get("appId") and req.get("actorId") is None:
        raise ChakraError("forbidden", "sign in to run this")
    what = str(req.get("what") or "")
    if harness.background():
        raise ChakraError("forbidden", "the background service runs no model")
    if what == "work":
        dhirun.carry_on(ctx)
        dhiapproval.dispatch(ctx)
    elif what == "tasks":
        dhiplan.make_tasks(ctx)
    elif what == "knowledge":
        dhiknow.routine(ctx)
    elif what == "replies":
        for thread in _waiting_replies(ctx):
            last = dhichat._thread(ctx, thread)[-1]
            if thread.startswith("rec:"):
                dhiplan.discuss(ctx, "cli", thread[4:], last["text"], [], {}, said=True)
            else:
                dhichat._answer(ctx, studio.studio_ctx(ctx), thread, last.get("harness") or dhichat.DEFAULT_HARNESS, "", last["text"])
    else:
        raise ChakraError("validation_failed", "say what to run: work, tasks, knowledge or replies")
    return notifications(ctx, req)


COMMANDS = {("service", "notifications"): notifications, ("service", "work"): work}
