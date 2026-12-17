"""A director's order: what they ask in words, planned by the Dhi CEO, checked, and run across apps once they press Execute.

An order is a list of items, each one workflow of one division, with the items it waits for. Execute is the director's authorisation: the
background service then runs it in its own process, a few tasks at a time, until it is done, needs the director, or reaches its task limit.
It never publishes: publishing and advertising workflows are refused. A director may trust a workflow, so its review points are passed after
a second AI employee has checked the work; otherwise they are decided here.
"""
from __future__ import annotations

import json
import re
import time

from . import dhi, dhiapproval, dhiplan, delivery, reviewpoints, studio, studioprojects, workflows, writes
from .errors import ChakraError

KIND = "orders"
APPS = ("kathasutra", "chitrakathasutra", "vani", "naradasutra", "vyasa")
NEVER = re.compile(r"^W(6|7|10|11)\b|publish|advertis|campaign|promotion", re.I)
GUARDED = re.compile(r"publish|payment|spend|delete|merge|release", re.I)  # a review of these is the director's, trusted or not
CHUNK = 5
LIMIT = 40
LIVE = ("waiting", "running", "needs_you")


# ---- what there is to order
def _workflows(s) -> list[dict]:
    return [w for w in studio._rows(s, "workflows") if w["status"] == "active" and w["app"] in APPS and not NEVER.search(w["name"])]


def _tasks(s, project_id: str) -> list[dict]:
    return [json.loads(r[0]) for r in s.db.execute("SELECT data FROM project_rows WHERE project_id=? AND tab='Backlog' AND is_deleted=0", (project_id,))]


def _progress(s, project_id: str) -> dict:
    rows = _tasks(s, project_id)
    return {"done": sum(t["status"] == "done" for t in rows), "total": len(rows)}


def _projects(s) -> list[dict]:
    divisions = {d["id"]: d for d in studio._rows(s, "divisions")}
    out = []
    for p in studio._rows(s, "studio_projects"):
        d = divisions.get(p["division_id"])
        if d and d["app"] in APPS and p["status"] == "active":
            out.append({"id": p["id"], "name": p["name"], "app": d["app"], "division": d["name"], **_progress(s, p["id"])})
    return out


# ---- the plan
def check(s, items: list[dict]) -> list[dict]:
    """Each item with its `problems`: an empty list means it can run. No model."""
    flows = {w["name"]: w for w in _workflows(s)}
    divisions = {d["name"]: d for d in studio._rows(s, "divisions") if d.get("status", "active") == "active"}
    projects = {p["id"]: p for p in _projects(s)}
    out = []
    for i, x in enumerate(items):
        wf, div = flows.get(str(x.get("workflow"))), divisions.get(str(x.get("division")))
        after = [a for a in x.get("after") or [] if isinstance(a, int)]
        source = str(x.get("source") or "")
        problems = []
        if not wf:
            problems.append("no such workflow, or it publishes (which an order never does)")
        if not div:
            problems.append("no such division")
        elif wf and (wf["app"] != div["app"] or (wf["section"] and wf["section"].lower() != studio.division_section(s, div).lower())):
            problems.append("that workflow does not belong to that division")
        elif wf:
            try:
                workflows.assign_steps(json.loads(wf["steps"]), {t["id"]: t for t in studio._rows(s, "task_templates")}, studio.team_of(s, div))
            except ChakraError as e:
                problems.append(e.message)
        if any(not 0 <= a < i for a in after):
            problems.append("it waits for an item that does not come before it")
        if source and source not in projects:
            problems.append("the story it starts from does not exist")
        elif source and projects[source]["done"] < projects[source]["total"]:
            problems.append(f"the story it starts from is not finished ({projects[source]['done']}/{projects[source]['total']})")
        out.append({"title": str(x.get("title") or x.get("workflow") or "")[:70], "workflow": str(x.get("workflow") or ""), "division": str(x.get("division") or ""),
                    "brief": str(x.get("brief") or "")[:2000], "after": after, "source": source, "problems": problems,
                    "status": "waiting", "projectId": "", "note": "", "waiting": []})
    return out


def plan(ctx, req: dict) -> dict:
    """`{text}`: the Dhi CEO turns the words into items; the items are checked. Nothing runs."""
    actor = dhi.actor_of(ctx, req)
    text = dhi._text(req, "text", required=True)
    s = studio.studio_ctx(ctx)
    divisions = {d["id"]: d for d in studio._rows(s, "divisions") if d.get("status", "active") == "active" and d["app"] in APPS}
    catalog = "\n".join(f"- {w['app']}: {w['name']}" for w in _workflows(s))
    stories = "\n".join(f"- {p['id']}: {p['name']} ({p['app']}, {p['division']}), {p['done']}/{p['total']} tasks done" for p in _projects(s))
    ceo = dhiplan._ceo(s)
    answer = dhiplan._ask(ctx, s, req, ceo, (
        f"# Divisions (app: name)\n" + "\n".join(f"- {d['app']}: {d['name']}" for d in divisions.values()) + f"\n\n# Workflows (app: name)\n{catalog}\n\n"
        f"# Stories and projects so far\n{stories or 'none'}\n\n# The director's order\n{text}\n\n"
        "Plan it. Use only names from the lists, exactly. A later item that needs an earlier item's output lists its number (from 0) in `after`. "
        "Work that starts from a finished story or project gives its id in `source`. Never plan publishing. "
        'Reply with one JSON object only: {"items":[{"title":"short story name","workflow":"","division":"","brief":"what the director wants","after":[],"source":""}],'
        '"notes":"what you could not plan and why, or what you assumed"}'))
    try:
        got = json.loads(answer[answer.index("{"): answer.rindex("}") + 1])
        items = check(s, [x for x in got["items"] if isinstance(x, dict)][:20])
    except (ValueError, KeyError, TypeError) as e:
        raise ChakraError("validation_failed", "the plan could not be read; say the order again") from e
    row = {"text": text, "notes": str(got.get("notes") or ""), "items": items, "status": "planned", "by": "", "caller": {}, "used": 0, "limit": LIMIT,
           "harness": str(req.get("harness") or "claude"), "at": time.strftime("%Y-%m-%d %H:%M")}
    return {"order": dhi.save(ctx, KIND, dhi.next_id(ctx, KIND, "ORD"), row, actor, "order-plan")}


def summary(order: dict) -> str:
    lines = [f"{i + 1}. {x['title']}: {x['workflow']}" + (f" (after {', '.join(str(a + 1) for a in x['after'])})" if x["after"] else "")
             + (f" - cannot run: {'; '.join(x['problems'])}" if x["problems"] else "") for i, x in enumerate(order["items"])]
    return f"**{order['id']}** planned, nothing runs yet.\n\n" + "\n".join(lines) + f"\n\n{order['notes']}\n\nOpen Work > Orders and press Execute."


# ---- the director's buttons
def _director(ctx, req: dict) -> str:
    actor = dhi.actor_of(ctx, req, human=True)
    if not dhiapproval.is_director(ctx, actor):
        raise ChakraError("forbidden", "a director decides this")
    return actor


def execute(ctx, req: dict) -> dict:
    """`{id, limit?}`: the director authorises the order; the background service runs it."""
    actor = _director(ctx, req)
    order = dhi.get(ctx, KIND, dhi._text(req, "id", required=True))
    if order["status"] != "planned":
        raise ChakraError("validation_failed", "that order was already executed")
    items = check(studio.studio_ctx(ctx), order["items"])
    if not items or any(x["problems"] for x in items):
        raise ChakraError("validation_failed", "fix what cannot run before executing")
    limit = int(req["limit"]) if str(req.get("limit") or "").isdigit() else order["limit"]
    caller = {k: req[k] for k in ("appId", "actorId") if k in req} | {"dataSource": "virtual"}  # Dhi lives with the AI studio and reaches every app there
    return {"order": dhi.save(ctx, KIND, order["id"], order | {"items": items, "status": "running", "by": actor, "caller": caller, "limit": limit}, actor, "order-execute")}


def control(ctx, req: dict) -> dict:
    """`{id, act: pause|resume|cancel}`. Resume also retries what failed and, at the limit, allows as many tasks again."""
    actor = _director(ctx, req)
    order = dhi.get(ctx, KIND, dhi._text(req, "id", required=True))
    act = str(req.get("act") or "")
    if act == "pause" and order["status"] == "running":
        order |= {"status": "paused"}
    elif act == "resume" and order["status"] in ("paused", "stopped"):
        order |= {"status": "running", "limit": order["limit"] + (LIMIT if order["used"] >= order["limit"] else 0),
                  "items": [x | ({"status": "running" if x["projectId"] else "waiting", "note": ""} if x["status"] == "failed" else {}) for x in order["items"]]}
    elif act == "cancel" and order["status"] != "done":
        order |= {"status": "cancelled"}
    else:
        raise ChakraError("validation_failed", "that cannot be done to this order now")
    return {"order": dhi.save(ctx, KIND, order["id"], order, actor, f"order-{act}")}


def review(ctx, req: dict) -> dict:
    """The director's verdict from the order screen: `{id, item, verdict, comment?}` signs off a finished item;
    `{projectId, taskId, verdict, comment?}` answers a review step inside one."""
    actor = _director(ctx, req)
    s = studio.studio_ctx(ctx)
    verdict = "rejected" if req.get("verdict") == "rejected" else "approved"
    comment = dhi._text(req, "comment")
    if not req.get("taskId"):
        return _signoff(ctx, s, actor, dhi._text(req, "id", required=True), int(req.get("item") or 0), verdict, comment)
    p = studioprojects._p(s, {"projectId": dhi._text(req, "projectId", required=True)})
    task = p.need("Backlog", dhi._text(req, "taskId", required=True), "task")
    if not delivery.needs_person(s, task) or task["status"] == "done":
        raise ChakraError("validation_failed", "that task is not waiting for a review")
    out = reviewpoints.decide_task(s, p, task, verdict, comment, actor)
    dhi.log(ctx, actor, f"order-review:{verdict}", f"{p.id}/{task['id']}", "")
    dhi.db(ctx).commit()
    return out


def _signoff(ctx, s, actor: str, rid: str, index: int, verdict: str, comment: str) -> dict:
    """Approved: the item is done. Sent back: its last steps run again with the comment as feedback."""
    order = dhi.get(ctx, KIND, rid)
    x = order["items"][index]
    if x["status"] != "needs_you" or not any(w["taskId"] == "" for w in x["waiting"]):
        raise ChakraError("validation_failed", "that item is not waiting for your sign-off")
    if verdict == "approved":
        x |= {"status": "done", "waiting": [], "note": ""}
    else:
        if not comment:
            raise ChakraError("validation_failed", "say what to change")
        p = studioprojects._p(s, {"projectId": x["projectId"]})
        app = studio._get(s, "divisions", p.row["division_id"], "division")["app"]
        for tid in _ends(s, p.id):
            fid = writes.next_id(s.db, s.registry.get("feedback"))
            studio._save(s, "feedback", {"id": fid, "app": app, "project_id": p.id, "task_id": tid, "source": "human", "author": actor, "text": comment, "status": "submitted", "created_at": ""})
            studioprojects.task_update(s, {"projectId": p.id, "taskId": tid, "record": {"status": "todo"}})
        x |= {"status": "running", "waiting": [], "note": ""}
    status = "done" if all(i["status"] == "done" for i in order["items"]) else "running" if order["status"] == "stopped" else order["status"]
    dhi.save(ctx, KIND, rid, order | {"status": status}, actor, f"order-signoff:{verdict}")
    return {"taskId": "", "status": x["status"]}


def trust(ctx, req: dict) -> dict:
    """`{workflow, trusted}`: whether this workflow's review points may pass without the director."""
    actor = _director(ctx, req)
    name = dhi._text(req, "workflow", required=True)
    key = "TRU-" + re.sub(r"[^A-Za-z0-9]+", "-", name)
    return {"trust": dhi.save(ctx, "trust", key, {"workflow": name, "trusted": bool(req.get("trusted")), "by": actor}, actor, "order-trust")}


def _trusted(ctx) -> set[str]:
    return {r["workflow"] for r in dhi.rows(ctx, "trust") if r["trusted"]}


def _ends(s, project_id: str) -> list[str]:
    """The last steps: the tasks nothing else waits for."""
    rows = _tasks(s, project_id)
    used = {d for t in rows for d in str(t.get("depends_on") or "").split(";")}
    return [t["id"] for t in rows if t["id"] not in used]


def _deliverables(s, project_id: str, ids: list[str] | None = None) -> str:
    """The written outputs of a project's last steps (or of the given tasks)."""
    rows = {t["id"]: t for t in _tasks(s, project_id)}
    if ids is None:
        ids = _ends(s, project_id)
    out = []
    for i in ids:
        if path := str(rows.get(i, {}).get("output_ref") or ""):
            try:
                out.append(f"## {rows[i]['title']}\n\n{studioprojects.artifact_read(s, {'projectId': project_id, 'path': path})['content']}")
            except ChakraError:
                out.append(f"## {rows[i]['title']}\n\n(its output is not text kept here: {path})")
    return "\n\n".join(out)


def read(ctx, req: dict) -> dict:
    """`{projectId, taskId}`: what a review point is asked to judge."""
    dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    pid, tid = dhi._text(req, "projectId", required=True), str(req.get("taskId") or "")
    task = next((t for t in _tasks(s, pid) if t["id"] == tid), None)
    if tid and not task:
        raise ChakraError("not_found", "no such task")
    ids = [d for d in str(task.get("depends_on") or "").split(";") if d] if task else None
    return {"text": _deliverables(s, pid, ids)[:dhi.MAX_TEXT] or "Nothing written to show."}


def listing(ctx, req: dict) -> dict:
    """Every order with live progress, and every project of the apps an order can use."""
    dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    trusted = _trusted(ctx)
    orders = []
    for o in sorted(dhi.rows(ctx, KIND), key=lambda r: r["at"], reverse=True):
        items = [x | {"trusted": x["workflow"] in trusted, **(_progress(s, x["projectId"]) if x["projectId"] else {"done": 0, "total": 0})} for x in o["items"]]
        orders.append({k: v for k, v in o.items() if k != "caller"} | {"items": items})
    return {"orders": orders, "projects": _projects(s)}


# ---- running
def _ready(order: dict, x: dict) -> bool:
    return x["status"] == "waiting" and all(order["items"][a]["status"] == "done" for a in x["after"])


def _answered(s, x: dict) -> bool:
    """The director has dealt with everything the item was waiting on."""
    if x["status"] != "needs_you" or any(not w["taskId"] for w in x["waiting"]):  # a sign-off is answered on the screen
        return False
    rows = {t["id"]: t for t in _tasks(s, x["projectId"])}
    return all(rows.get(w["taskId"], {}).get("status") not in ("waiting_on_human", "blocked") for w in x["waiting"])


def next_step(ctx) -> str:
    """The order with something to do now, or ''. No model: the service asks before it starts a process."""
    live = [o for o in dhi.rows(ctx, KIND) if o["status"] == "running"]
    if not live:
        return ""
    s = studio.studio_ctx(ctx)
    return next((o["id"] for o in live if any(x["status"] == "running" or _ready(o, x) or _answered(s, x) for x in o["items"])), "")


def _start(ctx, s, order: dict, x: dict) -> str:
    """The project of one item, started under the director's authorisation."""
    wf = next(w for w in _workflows(s) if w["name"] == x["workflow"])
    div = next(d for d in studio._rows(s, "divisions") if d["name"] == x["division"])
    upstream = "\n\n".join(_deliverables(s, pid) for pid in [x["source"], *(order["items"][a]["projectId"] for a in x["after"])] if pid)
    brief = "\n\n".join(t for t in (x["brief"], upstream) if t)
    if len(brief) > workflows.MAX_INPUT:
        raise ChakraError("validation_failed", f"the work it starts from is {len(brief):,} characters; a task carries at most {workflows.MAX_INPUT:,}")
    req = order["caller"] | {"divisionId": div["id"], "workflowId": wf["id"], "name": f"{x['title']} - {order['id']}.{order['items'].index(x) + 1}"[:80], "inputs": brief}
    made = workflows.project_start(s, req)
    if "projectId" in made:
        return made["projectId"]
    approval = made.get("approval", {})
    if approval.get("status") == "pending":
        dhiapproval.decide(ctx, order["by"], approval["id"], "approve", "ask_every_time", f"order {order['id']}")
    dhiapproval.dispatch(ctx, only=approval["id"])
    return dhi.get(ctx, "product_dispatches", approval["id"])["project_id"]


def _check(ctx, s, order: dict, x: dict, title: str, task: dict, work: str) -> tuple[bool, str]:
    """A trusted review point: a second employee checks the work. (passed, what it said); untrusted or guarded is never passed."""
    if x["workflow"] not in _trusted(ctx) or not work or GUARDED.search(f"{title} {task.get('objective', '')}"):
        return False, ""
    said = dhiplan._ask(ctx, s, {"harness": order["harness"]}, dhiplan._ceo(s), f"# Review\n{title}: {task.get('objective', '')}\nDone when: {task.get('acceptance_criteria', '')}\n\n"
                        f"# What the director asked\n{x.get('brief', '')}\n\n# The work\n{work[:40_000]}\n\nJudge it strictly. First line exactly 'PASS' or 'FAIL', then why.")
    passed = said.strip().upper().startswith("PASS")
    if passed:
        dhi.log(ctx, "Virtual CEO", "order-trust-pass", f"{x['projectId']}/{task.get('id', '')}", said[:1000])
        dhi.db(ctx).commit()
    return passed, said


def _pass_trusted(ctx, s, order: dict, x: dict, p, task: dict) -> bool:
    work = _deliverables(s, p.id, [d for d in str(task.get("depends_on") or "").split(";") if d])
    passed, _said = _check(ctx, s, order, x, task["title"], task, work)
    if passed:
        reviewpoints.decide_task(s, p, task, "approved", "", order["by"])
    return passed


def _run(ctx, s, order: dict, x: dict) -> None:
    """Run a few tasks of a started item and set its status from what is left."""
    p = studioprojects._p(s, {"projectId": x["projectId"]}, manager=True)
    delivery.sprint_limits(s, {"projectId": p.id, "harness": order["harness"]})
    out = delivery.sprint_run(s, {"projectId": p.id, "max": min(CHUNK, order["limit"] - order["used"])})
    order["used"] += len(out["ran"])
    rows = _tasks(s, p.id)
    if all(t["status"] == "done" for t in rows):  # the director signs off the finished item, unless this workflow is trusted
        passed, said = _check(ctx, s, order, x, f"Finished: {x['title']}", {}, _deliverables(s, p.id))
        x |= {"status": "done", "note": "", "waiting": []} if passed else {"status": "needs_you", "note": "", "waiting": [
            {"taskId": "", "title": "Sign off the finished work", "review": True, "why": said[:300]}]}
        return
    held = [t for t in rows if t["status"] in ("waiting_on_human", "blocked")]
    passed = [t for t in held if t["status"] == "waiting_on_human" and _pass_trusted(ctx, s, order, x, p, t)]
    if out["ran"] or passed:
        x |= {"status": "running", "note": "", "waiting": []}
    elif out["failed"]:
        x |= {"status": "failed", "note": out["failed"][0][:300], "waiting": []}
    elif out["stoppedBy"]:
        x |= {"status": "failed", "note": f"the sprint's {out['stoppedBy']} limit is reached", "waiting": []}
    elif held:
        x |= {"status": "needs_you", "note": "", "waiting": [{"taskId": t["id"], "title": t["title"], "review": delivery.needs_person(s, t),
                                                             "why": str(t.get("blocker_reason") or "")[:300]} for t in held]}
    else:
        x |= {"status": "failed", "note": "no task is ready to run", "waiting": []}


def step(ctx) -> None:
    """One bit of one order. Run by the background service in its own process, under the director's Execute."""
    rid = next_step(ctx)
    if not rid:
        return
    s = studio.studio_ctx(ctx)
    order = dhi.get(ctx, KIND, rid)
    x = next(x for x in order["items"] if x["status"] == "running" or _ready(order, x) or _answered(s, x))
    before = x["status"]
    try:
        if not x["projectId"]:
            x |= {"projectId": _start(ctx, s, order, x), "status": "running"}
        else:
            _run(ctx, s, order, x)
    except ChakraError as e:
        x |= {"status": "failed", "note": e.message[:300]}
    now = dhi.get(ctx, KIND, rid)  # the director may have paused or cancelled while it ran
    status = now["status"]
    for i, live in enumerate(now["items"]):  # a sign-off given while this ran is not undone
        if i != order["items"].index(x):
            order["items"][i] = live
    if status == "running":
        if all(i["status"] == "done" for i in order["items"]):
            status = "done"
        elif order["used"] >= order["limit"]:
            status = "paused"
        elif not any(i["status"] == "running" or _ready(order, i) or i["status"] == "needs_you" for i in order["items"]):
            status = "stopped"
    dhi.save(ctx, KIND, rid, now | {"items": order["items"], "used": order["used"], "status": status}, "Virtual CEO", "order-step")
    if x["status"] != before and x["status"] in ("needs_you", "failed", "done") or status != "running":
        word = {"needs_you": "needs your review", "failed": f"stopped: {x['note']}", "done": "is done"}.get(x["status"], x["status"])
        dhi.notify_all(ctx, f"order:{rid}:{order['items'].index(x)}:{x['status']}:{status}:{order['used']}", f"Dhi CEO, {rid} ({status}): {x['title']} {word}. See Work > Orders.", [])


COMMANDS = {("orders", "list"): listing, ("orders", "plan"): plan, ("orders", "execute"): execute, ("orders", "control"): control,
            ("orders", "review"): review, ("orders", "trust"): trust, ("orders", "read"): read}
