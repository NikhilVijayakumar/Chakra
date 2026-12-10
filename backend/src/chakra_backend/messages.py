"""Messages between employees of a project, each signed with the name and role of who is responsible for it.

Plain code writes them at the moments work changes hands (a review, an agreement, a hand-over to another team, a question
upward, a decision, a correction); a person or an employee may also send one. What was sent to an employee about the work a
task builds on is part of that task's brief. No model is called to write a message.
"""
from __future__ import annotations

import time

from . import studio, studioprojects, vfs
from .errors import ChakraError

MAX_TEXT = 2000
INBOX_CHARS = 2000
OWNER_ROLE = "Owner"


def _file(p) -> str:
    return f"projects/{p.id}/messages.json"


def _all(ctx, p) -> list[dict]:
    return vfs.read_json(ctx, _file(p), [])


def _who(ctx, p, emp_id: str) -> dict:
    """Name and role of a member; anybody else is the person who owns the project."""
    e = next((e for e in studio._rows(ctx, "virtual_employees") if e["id"] == emp_id), None)
    if not e:
        person = next((r for r in studio._rows(ctx, "employees") if r["id"] == emp_id), {})
        return {"id": emp_id, "name": person.get("name") or emp_id or "owner", "role": OWNER_ROLE}
    role = next((r["name"] for r in studio._rows(ctx, "role_templates") if r["id"] == e["role_template_id"]), "")
    return {"id": e["id"], "name": e["name"], "role": role}


def send(ctx, p, from_id: str, to_id: str, kind: str, text: str, task_id: str = "") -> dict | None:
    """Keep one signed message. Nobody writes to themselves."""
    if from_id == to_id or not text.strip():
        return None
    sender = _who(ctx, p, from_id)
    rows = _all(ctx, p)
    row = {"id": f"M{len(rows) + 1:04d}", "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "kind": kind, "taskId": task_id,
           "from": sender, "to": _who(ctx, p, to_id), "text": f"{text.strip()[:MAX_TEXT]}\n\n— {sender['name']}, {sender['role']}"}
    vfs.write_json(ctx, _file(p), [*rows, row])
    return row


def inbox(ctx, p, task: dict) -> str:
    """The newest messages to this task's employee about the task or the work it waits for."""
    about = {task["id"], *(d for d in task.get("depends_on", "").split(";") if d)}
    out, used = [], 0
    for m in reversed(_all(ctx, p)):
        if m["to"]["id"] != task["assignee_id"] or m["taskId"] not in about:
            continue
        if used + len(m["text"]) > INBOX_CHARS:
            break
        out.append(m["text"])
        used += len(m["text"])
    return "\n\n".join(reversed(out))


def lead_of(ctx, p, emp_id: str) -> str:
    """Who answers for an employee's work in a hand-over: the lead of their department in the project, else themselves."""
    people = {e["id"]: e for e in studio._rows(ctx, "virtual_employees") if e["status"] == "active"}
    me = people.get(emp_id)
    if not me or me["level"] != "specialist":
        return emp_id
    members = {m["employee_id"] for m in p.rows("Members")}
    return next((e["id"] for e in people.values() if e["id"] in members and e["department"] == me["department"] and e["level"] in ("lead", "head")), emp_id)


def _gist(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 600 else text[:599] + "…"


def on_done(ctx, p, task: dict, answer: str) -> None:
    """A task was finished, wherever it ran: tell whoever needs to know."""
    kind, who = task.get("kind") or "", task.get("assignee_id") or ""
    if not who:
        return
    tasks = [*p.rows("Backlog"), *p.rows("Archive")]
    depends = {d for d in task.get("depends_on", "").split(";") if d}
    after = [t for t in tasks if task["id"] in t.get("depends_on", "").split(";") and t.get("assignee_id")]
    title = task["title"]
    if kind in ("consult", "plan_approval"):  # back to the author of what was reviewed
        author = next((t for t in tasks if t["id"] in depends and t.get("kind") in ("plan", "plan_final")), None)
        if author:
            send(ctx, p, who, author["assignee_id"], "review" if kind == "consult" else "agreement", f"On '{author['title']}': {_gist(answer)}", task["id"])
    elif kind == "plan_final":
        for t in after:
            if t.get("kind") == "plan_approval":
                send(ctx, p, who, t["assignee_id"], "plan", f"The final plan is ready: '{title}'. Tell me whether you can work from it.", task["id"])
    elif kind == "consult_up":
        for t in after:
            send(ctx, p, who, t["assignee_id"], "decision", f"Decision on '{t['title']}': {_gist(answer)}", task["id"])
    else:  # work: a hand-over to every other team that builds on it
        people = {e["id"]: e for e in studio._rows(ctx, "virtual_employees")}
        mine = people.get(who, {}).get("department")
        sender = lead_of(ctx, p, who)
        for to in dict.fromkeys(t["assignee_id"] for t in after if people.get(t["assignee_id"], {}).get("department") != mine):
            send(ctx, p, sender, to, "handover", f"'{title}' is done and handed over to you. In short: {_gist(answer)}", task["id"])


def message_list(ctx, req: dict) -> dict:
    """`{projectId, employeeId?, taskId?}`: oldest first; `employeeId` keeps what that employee sent or got."""
    studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    emp, task = req.get("employeeId"), req.get("taskId")
    return {"messages": [m for m in _all(ctx, p) if (not emp or emp in (m["from"]["id"], m["to"]["id"])) and (not task or m["taskId"] == task)]}


def message_send(ctx, req: dict) -> dict:
    """`{projectId, toId, text, taskId?}`: from the caller, signed with the caller's name and role."""
    actor, _ = studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req)
    to = studio._t(req, "toId", required=True)
    if to not in {m["employee_id"] for m in p.rows("Members")}:
        raise ChakraError("validation_failed", "the message goes to a member of this project")
    task_id = studioprojects._own_task(p, req["taskId"])["id"] if req.get("taskId") else ""
    row = send(ctx, p, actor, to, "note", studio._t(req, "text", required=True, limit=MAX_TEXT), task_id)
    if not row:
        raise ChakraError("validation_failed", "a message cannot go to its sender")
    return {"message": row}


COMMANDS = {("studio", "message-list"): message_list, ("studio", "message-send"): message_send}
