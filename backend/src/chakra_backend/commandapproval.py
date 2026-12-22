"""A model that wants to look something up asks in its answer; Chakra runs it, never the model.

A model answers with only lines `NEED: <command>` (a `chakra ask` question, without the words `chakra ask`). The commands on the allow-list are read-only and
run at once; their answers go back to the model. Every other command waits for the owner: a request is made, shown in the app and sent to the linked Telegram
chat with Approve and Reject, and the task is blocked until one of them answers. An approval runs that command once and gives its answer to the task when it
is run again. Approving never adds to the allow-list: the list stays as it is until the owner revokes or restores a command in the app.
"""
from __future__ import annotations

import time

from . import projects, studio, studioprojects
from .errors import ChakraError

PREFIX = "NEED:"
MAX_ROUNDS = 3        # command rounds in one run, then the model must answer
RESULT_CAP = 6000
# what runs without asking: reading this project's stores, the genre, product and team knowledge
DEFAULT_ALLOW = ("plot versions", "plot nodes", "plot node", "plot near", "plot checks", "plot compare", "plot ratings", "genre", "product", "team")
STORY, EPIC = "Commands the team asked for", "Command requests"  # the story in the project's Yojana that tracks them
KEY = "cmd:"          # outbox key of a Telegram message with Approve and Reject (dhitelegram)


def _db(ctx):
    db = studio.studio_db(ctx)
    db.executescript("""CREATE TABLE IF NOT EXISTS command_allow (verb TEXT PRIMARY KEY, revoked INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS command_request (id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL, task_id TEXT NOT NULL, command TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', result TEXT NOT NULL DEFAULT '', asked_at REAL NOT NULL, decided_at REAL, decided_by TEXT NOT NULL DEFAULT '', channel TEXT NOT NULL DEFAULT '');""")
    db.executemany("INSERT OR IGNORE INTO command_allow (verb) VALUES (?)", [(v,) for v in DEFAULT_ALLOW])
    db.commit()
    return db


def parse(answer: str) -> list[str]:
    """The commands of an answer that is only `NEED:` lines, else nothing: a real answer that mentions NEED is an answer."""
    lines = [ln.strip() for ln in answer.strip().splitlines() if ln.strip()]
    if not lines or not all(ln.upper().startswith(PREFIX) for ln in lines):
        return []
    return [" ".join(ln[len(PREFIX):].replace("`", " ").split()) for ln in lines][:6]


def _words(command: str) -> list[str]:
    w = command.split()
    return w[2:] if w[:2] == ["chakra", "ask"] else w


def _verb(command: str) -> str:
    w = _words(command)
    return " ".join(w[:2]) if w[:1] == ["plot"] else (w[0].lower() if w else "")


def allowed(ctx, command: str) -> bool:
    row = _db(ctx).execute("SELECT revoked FROM command_allow WHERE verb=?", (_verb(command),)).fetchone()
    return bool(row) and not row["revoked"]


def execute(ctx, project_id: str, task_id: str, command: str) -> str:
    """Run one `chakra ask` question for the project and the task, and return its answer or why it failed."""
    from . import ask

    w = _words(command)
    if not w:
        return "(empty command)"
    try:
        return ask.run(ctx, {"verb": w[0].lower(), "args": w[1:], "projectId": project_id, "taskId": task_id})["text"][:RESULT_CAP]
    except ChakraError as e:
        return f"(error: {e.message})"


def serve(ctx, p, task: dict, commands: list[str]) -> tuple[str, list[str]]:
    """Run the allowed commands now. For the others make a request (once per command and task) and tell the owner. Returns (answers of what ran, the commands that wait)."""
    db = _db(ctx)
    answers, waiting = [], []
    for command in commands:
        if allowed(ctx, command):
            got = execute(ctx, p.id, task["id"], command)
            db.execute("INSERT INTO command_request (project_id, task_id, command, status, result, asked_at, decided_at, decided_by, channel) VALUES (?,?,?,?,?,?,?,?,?)",
                       (p.id, task["id"], command, "auto", got[:2000], time.time(), time.time(), "allow-list", "auto"))  # noted too: what models ask shows what the list lacks
            db.commit()
            answers.append(f"$ {command}\n{got}")
            continue
        old = db.execute("SELECT id FROM command_request WHERE project_id=? AND task_id=? AND command=? AND status='pending'", (p.id, task["id"], command)).fetchone()
        if not old:
            rid = db.execute("INSERT INTO command_request (project_id, task_id, command, asked_at) VALUES (?,?,?,?)", (p.id, task["id"], command, time.time())).lastrowid
            db.commit()
            _tell(ctx, rid, p, task, command)
        waiting.append(command)
    track(ctx, p.id)
    return "\n\n".join(answers), waiting


def _line(r) -> str:
    state = {"auto": "run at once (allow-list)", "pending": "WAITING for the owner", "approved": "approved", "rejected": "rejected", "used": "approved, answer given to the task"}.get(r["status"], r["status"])
    by = f" by {r['decided_by']}" + (f" on {r['channel']}" if r["channel"] not in ("", "auto") else "") if r["status"] in ("approved", "rejected", "used") else ""
    return f"- #{r['id']} {r['task_id']}: `{' '.join(_words(r['command']))}`: {state}{by}"


def track(ctx, project_id: str) -> None:
    """Keep the project's story of command requests up to date: what the team asked for, and what the owner decided. Never stops the work it is called from."""
    try:
        p = studioprojects._p(ctx, {"projectId": project_id})
        rows = _db(ctx).execute("SELECT * FROM command_request WHERE project_id=? ORDER BY id", (project_id,)).fetchall()
        if not rows:
            return
        story = next((r for r in p.rows("Items") if r["title"] == STORY), None)
        if not story:
            ms = next(iter(p.rows("Milestones")), None)
            epic = next((r for r in p.rows("Epics") if r["title"] == EPIC), None)
            if not epic and not ms:
                return
            if not epic:
                epic = {c: "" for c in p.ctx.space.tabs["Epics"]} | {"id": projects._next(p.ctx, p.id, "E", "Epics"), "milestone_id": ms["id"], "title": EPIC, "status": "open",
                                                                    "goal": "What the team asks to run, what runs at once, and what the owner approves or rejects."}
                p.put("Epics", epic)
            story = {c: "" for c in p.ctx.space.tabs["Items"]} | {"id": projects._next(p.ctx, p.id, "W", "Items"), "milestone_id": epic["milestone_id"], "epic_id": epic["id"], "title": STORY,
                                                                  "status": "approved", "acceptance": "Every command the team asked for was either on the allow-list or decided by the owner."}
        waiting = sum(1 for r in rows if r["status"] == "pending")
        head = f"{len(rows)} asked, {waiting} waiting for the owner. Newest last (the last 40 shown)."
        p.put("Items", story | {"description": (head + "\n" + "\n".join(_line(r) for r in rows[-40:]))[:4000]})
    except Exception:
        pass


def _tell(ctx, rid: int, p, task: dict, command: str) -> None:
    text = f"{p.row['name']} ({p.id}): {task['title']} wants to run\nchakra ask {' '.join(_words(command))}\nIt is not on the allow-list. Approve it once, or reject it."
    try:
        from . import dhi  # here: dhi reaches lmstudio, which imports this module

        dhi.notify_all(ctx, f"{KEY}{rid}", text)
    except Exception:  # nobody linked or Dhi not set up: the request is still in the app
        pass


def earlier(ctx, p, task: dict) -> str:
    """What the owner decided about this task's requests, to give the task when it is run again; each is given once."""
    db = _db(ctx)
    rows = db.execute("SELECT id, command, status, result FROM command_request WHERE project_id=? AND task_id=? AND status IN ('approved','rejected')", (p.id, task["id"])).fetchall()
    out = [f"$ {r['command']}\n{r['result']}" if r["status"] == "approved" else f"$ {r['command']}\n(the owner refused this command: do not ask for it again)" for r in rows]
    if rows:
        db.executemany("UPDATE command_request SET status='used' WHERE id=?", [(r["id"],) for r in rows])
        db.commit()
    return ("\n\nANSWERS TO THE COMMANDS YOU ASKED FOR:\n" + "\n\n".join(out) + "\nUse them, and answer now.") if out else ""


def _release(ctx, project_id: str, task_id: str) -> None:
    """When nothing else of the task waits, the task may run again."""
    db = _db(ctx)
    if db.execute("SELECT 1 FROM command_request WHERE project_id=? AND task_id=? AND status='pending'", (project_id, task_id)).fetchone():
        return
    studioprojects.task_update(ctx, {"projectId": project_id, "actorId": studioprojects._p(ctx, {"projectId": project_id}).row["creator_id"], "taskId": task_id,
                                     "record": {"status": "todo", "blocker_kind": "", "blocker_reason": ""}})


def _decide(ctx, rid: int, decision: str, who: str, channel: str) -> dict:
    db = _db(ctx)
    row = db.execute("SELECT * FROM command_request WHERE id=?", (rid,)).fetchone()
    if not row:
        raise ChakraError("not_found", "no such request")
    if row["status"] != "pending":
        raise ChakraError("validation_failed", "nothing is waiting: it was already decided")
    result = execute(ctx, row["project_id"], row["task_id"], row["command"]) if decision == "approve" else ""
    db.execute("UPDATE command_request SET status=?, result=?, decided_at=?, decided_by=?, channel=? WHERE id=?",
               ("approved" if decision == "approve" else "rejected", result, time.time(), who, channel, rid))
    db.commit()
    _release(ctx, row["project_id"], row["task_id"])
    track(ctx, row["project_id"])
    return {"id": rid, "command": row["command"], "status": "approved" if decision == "approve" else "rejected", "project": row["project_id"]}


def decide(ctx, req: dict) -> dict:
    """`{requestId, decision: approve|reject}` from the app: the owner."""
    studio._owner(ctx, req)
    decision = str(req.get("decision") or "")
    if decision not in ("approve", "reject"):
        raise ChakraError("validation_failed", "decision is approve or reject")
    return _decide(ctx, int(req.get("requestId") or 0), decision, "owner", "app")


def decide_by(ctx, person: str, rid: str, decision: str) -> dict:
    """From Telegram: the person whose private chat is linked."""
    return _decide(ctx, int(rid), decision, person, "telegram")


def listing(ctx, req: dict) -> dict:
    """`{projectId?}`: the requests (newest first; those of one project when given) and the allow-list."""
    studio._owner(ctx, req)
    db = _db(ctx)
    pid = str(req.get("projectId") or "")
    rows = db.execute(f"SELECT * FROM command_request {'WHERE project_id=?' if pid else ''} ORDER BY id DESC LIMIT 100", (pid,) if pid else ()).fetchall()
    asked: dict[str, dict] = {}  # what models ask for, most asked first: the commands the allow-list may lack
    for r in db.execute("SELECT command, status FROM command_request" + (" WHERE project_id=?" if pid else ""), (pid,) if pid else ()):
        a = asked.setdefault(_verb(r["command"]), {"verb": _verb(r["command"]), "asked": 0, "approved": 0, "rejected": 0})
        a["asked"] += 1
        a["approved"] += r["status"] in ("approved", "used")
        a["rejected"] += r["status"] == "rejected"
    return {"requests": [dict(r) for r in rows], "asked": sorted(asked.values(), key=lambda a: -a["asked"]), "allow": [{"verb": r["verb"], "revoked": bool(r["revoked"])} for r in db.execute("SELECT verb, revoked FROM command_allow ORDER BY verb")]}


def revoke(ctx, req: dict) -> dict:
    """`{verb, revoked: true|false}`: take a command off the allow-list (it then asks every time), or put it back."""
    studio._owner(ctx, req)
    verb = str(req.get("verb") or "")
    db = _db(ctx)
    if not db.execute("SELECT 1 FROM command_allow WHERE verb=?", (verb,)).fetchone():
        raise ChakraError("not_found", "not on the allow-list")
    db.execute("UPDATE command_allow SET revoked=? WHERE verb=?", (1 if req.get("revoked", True) else 0, verb))
    db.commit()
    return {"verb": verb, "revoked": bool(req.get("revoked", True))}


COMMANDS = {("studio", "command-list"): listing, ("studio", "command-decide"): decide, ("studio", "command-revoke"): revoke}
