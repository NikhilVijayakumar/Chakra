"""AI to human to AI: a task that needs a person waits in Riddhi and becomes a self-contained task in the Dharma project of the same name.

The two stores (Riddhi's studio database, Dharma's company database) are linked only by `link_ref`, an opaque id each side keeps for the other:
`<project>:<task>`. A Dharma user sees the packet below and nothing of the AI project. This runs in the backend, which may open both stores;
the apps never do. See planning change human-ai-handover-and-review.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import date

from . import db as dbm
from . import policy, projects, reviewpoints, studio, studioprojects, vfs, writes
from .errors import ChakraError

PACKET = ("objective", "acceptance", "output_schema")  # what the person needs to know; inputs and the AI's own notes stay in Riddhi


def _ctxs(ctx):
    """(studio context, company context) from either one."""
    s = studio.studio_ctx(ctx)
    return dataclasses.replace(s, space=studioprojects.STUDIO), dataclasses.replace(s, db=s.cdb, cdb=None, space=projects.COMPANY)


def pair_of(sctx, ai_id: str) -> str:
    """The Dharma project paired with a Riddhi project: stored by id, so renaming either one keeps them together."""
    return str((vfs.read_json(sctx, f"projects/{ai_id}/pair.json") or {}).get("dharma") or "")


def pair_set(sctx, ai_id: str, dharma_id: str) -> None:
    vfs.write_json(sctx, f"projects/{ai_id}/pair.json", {"dharma": dharma_id})


def _project(cctx, name: str, sctx=None, ai_id: str = "") -> dict:
    """The Dharma project of a Riddhi project: its stored pair, else the one of the same name (and that is stored, so a later rename is safe)."""
    rows = [r for r in dbm.effective_rows(cctx.db, cctx.registry.get("projects")) if projects._is_active(r)]
    wanted = pair_of(sctx, ai_id) if sctx and ai_id else ""
    row = next((r for r in rows if r["id"] == wanted), None) if wanted else next((r for r in rows if r["name"].strip().lower() == name.strip().lower()), None)
    if not row:
        raise ChakraError("project_missing", f"no Dharma project {'paired with this one' if wanted else 'named ' + repr(name)}: a human must approve creating it first")
    if sctx and ai_id and not wanted:
        pair_set(sctx, ai_id, row["id"])
    return row


def link(ctx, req: dict) -> dict:
    """`{projectId, dharmaProjectId}`: pair a Riddhi project with a Dharma project whatever their names are."""
    sctx, cctx = _ctxs(ctx)
    ai = studioprojects._p(sctx, req, manager=True)
    if not any(r["id"] == req.get("dharmaProjectId") for r in dbm.effective_rows(cctx.db, cctx.registry.get("projects"))):
        raise ChakraError("not_found", "no such Dharma project")
    pair_set(sctx, ai.id, req["dharmaProjectId"])
    return {"projectId": ai.id, "dharmaProjectId": req["dharmaProjectId"]}


def _ref(ref: str) -> tuple[str, str]:
    pid, _, tid = str(ref or "").partition(":")
    if not pid or not tid:
        raise ChakraError("validation_failed", "not a handover reference")
    return pid, tid


def _find(cctx, ref: str) -> tuple[str, dict]:
    pid, tid = _ref(ref)
    task = next((t for t in projects._rows(cctx, pid, "Backlog") if t["id"] == tid), None)
    if not task:
        raise ChakraError("not_found", f"no human task '{ref}'")
    return pid, task


def _look(cctx, ref: str) -> tuple[str, dict]:
    """The person's task wherever it is: a finished one has moved to the archive, and is still the answer to 'who did this'."""
    pid, tid = _ref(ref)
    for tab in ("Backlog", "Archive"):
        task = next((t for t in projects._rows(cctx, pid, tab) if t["id"] == tid), None)
        if task:
            return pid, task
    raise ChakraError("not_found", f"no human task '{ref}'")


def create(ctx, req: dict) -> dict:
    """`{projectId, taskId}`: hand a Riddhi task to a person. Repeating it finds the human task already made."""
    sctx, cctx = _ctxs(ctx)
    p = studioprojects._p(sctx, req)
    task = p.need("Backlog", req.get("taskId"), "task in the backlog")
    if task["status"] == "waiting_on_human" and task.get("link_ref"):
        return {"taskId": task["id"], "humanTaskRef": task["link_ref"], "created": False}
    proj = _project(cctx, p.row["name"], sctx, p.id)
    packet = "\n\n".join(x for x in (task["title"], *(task.get(c, "") for c in PACKET)) if x)[:4000]
    tid = projects._next(cctx, proj["id"], "T", "Backlog", "Archive")
    row = {c: "" for c in projects.BACKLOG} | {"id": tid, "title": task["title"][:200], "description": packet, "status": "todo", "created_by": "dhi",
                                                 "created_at": date.fromtimestamp(ctx.now()).isoformat(), "link_ref": f"{p.id}:{task['id']}", "review_sheet": task.get("review_sheet", "")}
    projects._put(cctx, proj["id"], "Backlog", row)
    ref = f"{proj['id']}:{tid}"
    studioprojects.task_update(sctx, {"projectId": p.id, "taskId": task["id"], "record": {"status": "waiting_on_human", "link_ref": ref}})
    return {"taskId": task["id"], "humanTaskRef": ref, "created": True}


def _may_act(cctx, pid: str, actor: str, action: str) -> None:
    """The role's permissions are data (policy.py). The project's creator may do anything; a caller with no actor is the backend itself."""
    if not actor:
        return
    proj = next((r for r in dbm.effective_rows(cctx.db, cctx.registry.get("projects")) if r["id"] == pid), None)
    member = next((m for m in projects._pm(cctx, pid) if m["employee_id"] == actor and projects._active(m)), None)
    if not (proj and (proj["creator_id"] == actor or member)):
        raise ChakraError("forbidden", "you are not a member of this project")
    if proj["creator_id"] == actor:
        return
    role = next((r["name"] for r in projects._rows(cctx, pid, "Roles") if r["id"] == member.get("role_id")), "")
    if not policy.can(cctx.db, pid, role, action):
        raise ChakraError("forbidden", f"your role may not {action.replace('_', ' ')} here")


def complete(ctx, req: dict) -> dict:
    """`{humanTaskRef, result, actorId?}`: the person finished. The result goes back to Riddhi as a feedback row and the AI task can run again."""
    sctx, cctx = _ctxs(ctx)
    actor = str(req.get("actorId") or "")
    pid, task = _find(cctx, req.get("humanTaskRef"))
    _may_act(cctx, pid, actor, "review")
    result = str(req.get("result") or "").strip()[:4000]
    done = {**task, "status": "done", "review_done": "yes", "completed_at": date.fromtimestamp(ctx.now()).isoformat()}
    projects._put(cctx, pid, "Archive", done, commit=False)
    projects._put(cctx, pid, "Backlog", task, deleted=True, commit=False)
    cctx.db.commit()
    spid, stid = _ref(task["link_ref"])
    p = studioprojects._p(sctx, {"projectId": spid}, write=False)
    ai = p.need("Backlog", stid, "task in the backlog")
    if result and p.row.get("division_id"):  # an operational project has no app: its verdict stays on the task
        fid = writes.next_id(sctx.db, sctx.registry.get("feedback"))
        app = studio._get(sctx, "divisions", p.row["division_id"], "division")["app"]
        studio._save(sctx, "feedback", {"id": fid, "app": app, "project_id": spid, "task_id": stid, "source": "human", "author": actor or "owner",
                                        "text": result, "status": "submitted", "created_at": date.fromtimestamp(ctx.now()).isoformat()})
    if policy.needs_person(sctx.db, ai):  # a task only a person can do: the person's work is the task
        if req.get("verdict") == "rejected" and ai.get("kind") == reviewpoints.KIND:
            return {"taskId": stid, "status": "todo", "sentBack": reviewpoints.reject(sctx, p, ai, result, actor)}
        studioprojects.task_update(sctx, {"projectId": spid, "taskId": ai["id"], "record": {"status": "done", "review_done": "yes"}})
        return {"taskId": stid, "status": "done"}
    studioprojects.task_update(sctx, {"projectId": spid, "taskId": ai["id"], "record": {"status": "todo", "review_done": "yes"}})
    return {"taskId": stid, "status": "todo"}


def decline(ctx, req: dict) -> dict:
    """`{humanTaskRef, reason, actorId?}`: the person cannot do it. The human task is blocked (the trigger tells Dhi's users); the AI task keeps waiting."""
    _, cctx = _ctxs(ctx)
    pid, task = _find(cctx, req.get("humanTaskRef"))
    _may_act(cctx, pid, str(req.get("actorId") or ""), "review")
    projects._put(cctx, pid, "Backlog", {**task, "status": "blocked", "blocker_kind": "human", "blocker_reason": str(req.get("reason") or "declined")[:500]})
    return {"recorded": True}


def chain(ctx, req: dict) -> dict:
    """`{projectId, taskId}`: the AI task with its human task (Dhi only)."""
    sctx, cctx = _ctxs(ctx)
    task = studioprojects._p(sctx, req, write=False).need("Backlog", req.get("taskId"), "task in the backlog")
    human = None
    if task.get("link_ref"):
        try:
            human = _look(cctx, task["link_ref"])[1]
        except ChakraError:
            human = {"dangling": True, "ref": task["link_ref"]}
    return {"task": task, "humanTask": human}


def _counts(ctx, pid: str) -> dict:
    """Open tasks of one project by status, and how many are blocked (counts only: the detail stays in the project's own app)."""
    rows = [json.loads(r[0]) for r in ctx.db.execute("SELECT data FROM project_rows WHERE project_id=? AND tab='Backlog' AND is_deleted=0", (pid,))]
    rows = [t for t in rows if t["status"] != "done"]
    return {"open": len(rows), "waiting": sum(t["status"] == "waiting_on_human" for t in rows), "blocked": sum(t["status"] == "blocked" for t in rows)}


def _ai_project(sctx, name) -> dict:
    proj = next((r for r in studio._rows(sctx, "studio_projects") if r["name"].strip().lower() == str(name or "").strip().lower()), None)
    if not proj:
        raise ChakraError("not_found", "no such project")
    return proj


def chains(ctx, req: dict) -> dict:
    """`{name}`: the AI tasks of the named project that have a person's task, with that task's state (Dhi only)."""
    sctx, cctx = _ctxs(ctx)
    out = []
    for t in projects._rows(sctx, _ai_project(sctx, req.get("name"))["id"], "Backlog"):
        if t.get("link_ref"):
            try:
                h = _look(cctx, t["link_ref"])[1]
                human = {"title": h["title"], "status": h["status"], "assignee": h["assignee_id"], "blocker": h["blocker_reason"]}
            except ChakraError:
                human = {"dangling": True}
            out.append({"taskId": t["id"], "title": t["title"], "status": t["status"], "human": human})
    return {"chains": out}


def graph(ctx, req: dict) -> dict:
    """`{name}`: each AI task handed to a person, the person's task, and the AI tasks that wait on the first one, as nodes and edges (Dhi only)."""
    sctx, cctx = _ctxs(ctx)
    tasks = projects._rows(sctx, _ai_project(sctx, req.get("name"))["id"], "Backlog")
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    add = lambda i, kind, label, state: nodes.setdefault(i, {"id": i, "kind": kind, "label": label[:80], "state": state})  # noqa: E731
    for t in (t for t in tasks if t.get("link_ref")):
        a, h = f"ai:{t['id']}", f"human:{t['link_ref']}"
        add(a, "ai_task", t["title"], t["status"])
        try:
            person = _look(cctx, t["link_ref"])[1]
            add(h, "human_task", f"{person['title']} ({person['assignee_id'] or 'unassigned'})", person["status"])
        except ChakraError:
            add(h, "human_task", "the person's task is missing", "dangling")
        edges.append({"from": h, "to": a, "rel": "handed_from"})  # an edge runs from what needs to what is needed: the graph draws the needed one first
        for d in (d for d in tasks if t["id"] in str(d.get("depends_on") or "").split(";")):  # what is held back until the AI task is done
            add(f"ai:{d['id']}", "ai_task", d["title"], d["status"])
            edges.append({"from": f"ai:{d['id']}", "to": h, "rel": "waits_for"})
    return {"layout": "layers", "nodes": list(nodes.values()), "edges": edges}


def projects_list(ctx, req: dict) -> dict:
    """Every project of both suites, matched by the stored pair, else by name (Dhi only). A side that does not exist yet is null."""
    sctx, cctx = _ctxs(ctx)
    humans = {r["id"]: r for r in dbm.effective_rows(cctx.db, cctx.registry.get("projects"))}
    by_name = {r["name"].strip().lower(): r["id"] for r in humans.values()}
    rows, used = [], set()
    for a in sorted(studio._rows(sctx, "studio_projects"), key=lambda r: r["name"].lower()):
        hid = pair_of(sctx, a["id"]) or by_name.get(a["name"].strip().lower(), "")
        h = humans.get(hid)
        used.add(hid)
        rows.append({"name": a["name"], "riddhi": {"id": a["id"], "status": a["status"], **_counts(sctx, a["id"])},
                     "dharma": {"id": h["id"], "status": h["status"], "name": h["name"], **_counts(cctx, h["id"])} if h else None})
    rows += [{"name": h["name"], "riddhi": None, "dharma": {"id": h["id"], "status": h["status"], "name": h["name"], **_counts(cctx, h["id"])}} for i, h in sorted(humans.items(), key=lambda x: x[1]["name"].lower()) if i not in used]
    return {"projects": rows}


COMMANDS = {("handover", "chains"): chains, ("handover", "graph"): graph, ("handover", "projects"): projects_list, ("handover", "create"): create, ("handover", "link"): link, ("handover", "complete"): complete, ("handover", "decline"): decline, ("handover", "chain"): chain}
