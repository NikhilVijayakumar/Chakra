"""The director's queue of work to be done without them: agreed with the Dhi CEO in chat, added with "Add to orders", run once the director starts it.

An order is a list of items, each one workflow of one division, with the items it waits for. While the queue runs, the background service takes
the next item that can go, in queue order, until there is nothing left or the director stops it. No sign-off is asked for: the director only
queues work that does not need their review. It never publishes: publishing and advertising workflows are refused, and a review of anything
that publishes, pays, deletes, merges or releases still waits for the director.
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
CHUNK = 5  # tasks per step, so Stop takes hold quickly
QUEUE = "queue"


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


def draft(ctx, s, harness: str, text: str) -> dict:
    """What was agreed, turned by the Dhi CEO into checked items. Nothing is queued."""
    divisions = [d for d in studio._rows(s, "divisions") if d.get("status", "active") == "active" and d["app"] in APPS]
    catalog = "\n".join(f"- {w['app']}: {w['name']}" for w in _workflows(s))
    stories = "\n".join(f"- {p['id']}: {p['name']} ({p['app']}, {p['division']}), {p['done']}/{p['total']} tasks done" for p in _projects(s))
    answer = dhiplan._ask(ctx, s, {"harness": harness}, dhiplan._ceo(s), (
        "# Divisions (app: name)\n" + "\n".join(f"- {d['app']}: {d['name']}" for d in divisions) + f"\n\n# Workflows (app: name)\n{catalog}\n\n"
        f"# Stories and projects so far\n{stories or 'none'}\n\n# What was agreed with the director\n{text}\n\n"
        "Plan it. Use only names from the lists, exactly. A later item that needs an earlier item's output lists its number (from 0) in `after`. "
        "Work that starts from a finished story or project gives its id in `source`. Never plan publishing. "
        'Reply with one JSON object only: {"items":[{"title":"short story name","workflow":"","division":"","brief":"what the director wants","after":[],"source":""}],'
        '"notes":"what you could not plan and why, or what you assumed"}'))
    try:
        got = json.loads(answer[answer.index("{"): answer.rindex("}") + 1])
        items = check(s, [x for x in got["items"] if isinstance(x, dict)][:20])
    except (ValueError, KeyError, TypeError) as e:
        raise ChakraError("validation_failed", "the order could not be planned; say it again") from e
    return {"items": items, "notes": str(got.get("notes") or "")}


def add(ctx, actor: str, title: str, items: list[dict], notes: str, harness: str) -> dict:
    """To the end of the queue."""
    items = check(studio.studio_ctx(ctx), items)
    if not items or any(x["problems"] for x in items):
        raise ChakraError("validation_failed", "it has items that cannot run; change it in the chat")
    seq = max((o.get("seq", 0) for o in dhi.rows(ctx, KIND)), default=0) + 1
    row = {"text": title, "notes": notes, "items": items, "seq": seq, "harness": harness, "at": time.strftime("%Y-%m-%d %H:%M")}
    return dhi.save(ctx, KIND, dhi.next_id(ctx, KIND, "ORD"), row, actor, "order-add")


def _queue(ctx) -> dict:
    return next(iter(dhi.rows(ctx, QUEUE)), {"running": False, "by": "", "caller": {}})


def _ordered(ctx) -> list[dict]:
    return sorted(dhi.rows(ctx, KIND), key=lambda o: o.get("seq", 0))


# ---- the director's buttons
def _director(ctx, req: dict) -> str:
    actor = dhi.actor_of(ctx, req, human=True)
    if not dhiapproval.is_director(ctx, actor):
        raise ChakraError("forbidden", "a director decides this")
    return actor


def control(ctx, req: dict) -> dict:
    """`{act}`: start|stop the queue, or on one order `{id}`: up|down|remove, and on one of its items `{item}`: edit `{title, brief}`|drop|retry."""
    actor = _director(ctx, req)
    act = str(req.get("act") or "")
    if act in ("start", "stop"):
        caller = {k: req[k] for k in ("appId", "actorId") if k in req} | {"dataSource": "virtual"}  # Dhi lives with the AI studio and reaches every app there
        dhi.save(ctx, QUEUE, "QUEUE", {"running": act == "start", "by": actor, "caller": caller}, actor, f"queue-{act}")
        return {"running": act == "start"}
    order = dhi.get(ctx, KIND, dhi._text(req, "id", required=True))
    if act in ("up", "down"):
        queue = _ordered(ctx)
        i = next(i for i, o in enumerate(queue) if o["id"] == order["id"])
        j = i - 1 if act == "up" else i + 1
        if 0 <= j < len(queue):
            other = queue[j]
            dhi.save(ctx, KIND, order["id"], order | {"seq": other["seq"]}, actor, "order-move")
            dhi.save(ctx, KIND, other["id"], other | {"seq": order["seq"]}, actor, "order-move")
        return {"moved": order["id"]}
    if act == "remove":
        dhi.db(ctx).execute("UPDATE records SET is_deleted=1 WHERE kind=? AND id=?", (KIND, order["id"]))
        dhi.log(ctx, actor, "order-remove", f"{KIND}/{order['id']}")
        dhi.db(ctx).commit()
        return {"removed": order["id"]}
    items = order["items"]
    index = int(req.get("item") or 0)
    if not 0 <= index < len(items):
        raise ChakraError("validation_failed", "no such item")
    x = items[index]
    if act == "retry" and x["status"] == "failed":
        x |= {"status": "running" if x["projectId"] else "waiting", "note": ""}
    elif act == "edit" and not x["projectId"]:
        x |= {"title": (dhi._text(req, "title") or x["title"])[:70], "brief": dhi._text(req, "brief")[:2000]}
    elif act == "drop" and not x["projectId"]:
        if any(index in y["after"] for y in items):
            raise ChakraError("validation_failed", "a later item waits for this one: remove that first")
        del items[index]
        for y in items:
            y["after"] = [a - 1 if a > index else a for a in y["after"]]
        if not items:
            return control(ctx, {**req, "act": "remove"})
    else:
        raise ChakraError("validation_failed", "work that has started cannot be changed; only a failed item can be retried")
    return {"order": dhi.save(ctx, KIND, order["id"], order, actor, f"order-{act}")}


def review(ctx, req: dict) -> dict:
    """`{projectId, taskId, verdict, comment?}`: the director answers a review that the queue may not pass (publishing, money, deleting)."""
    actor = _director(ctx, req)
    s = studio.studio_ctx(ctx)
    verdict = "rejected" if req.get("verdict") == "rejected" else "approved"
    p = studioprojects._p(s, {"projectId": dhi._text(req, "projectId", required=True)})
    task = p.need("Backlog", dhi._text(req, "taskId", required=True), "task")
    if not delivery.needs_person(s, task) or task["status"] == "done":
        raise ChakraError("validation_failed", "that task is not waiting for a review")
    out = reviewpoints.decide_task(s, p, task, verdict, dhi._text(req, "comment"), actor)
    dhi.log(ctx, actor, f"order-review:{verdict}", f"{p.id}/{task['id']}", "")
    dhi.db(ctx).commit()
    return out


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
    """The queue, in order, with live progress."""
    dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    orders = [o | {"items": [x | (_progress(s, x["projectId"]) if x["projectId"] else {"done": 0, "total": 0}) for x in o["items"]]} for o in _ordered(ctx)]
    return {"running": _queue(ctx)["running"], "orders": orders}


# ---- running
def _ready(order: dict, x: dict) -> bool:
    return x["status"] == "waiting" and all(order["items"][a]["status"] == "done" for a in x["after"])


def _answered(s, x: dict) -> bool:
    """The director has dealt with everything the item was waiting on."""
    if x["status"] != "needs_you":
        return False
    rows = {t["id"]: t for t in _tasks(s, x["projectId"])}
    return all(rows.get(w["taskId"], {}).get("status") not in ("waiting_on_human", "blocked") for w in x["waiting"])


def _pick(s, orders: list[dict]):
    """The first item, in queue order, with something to do now."""
    return next(((o, x) for o in orders for x in o["items"] if x["status"] == "running" or _ready(o, x) or _answered(s, x)), None)


def next_step(ctx) -> str:
    """The order with something to do now, or ''. No model: the service asks before it starts a process."""
    if not _queue(ctx)["running"]:
        return ""
    found = _pick(studio.studio_ctx(ctx), _ordered(ctx))
    return found[0]["id"] if found else ""


def _start(ctx, s, queue: dict, order: dict, x: dict) -> str:
    """The project of one item, started on the director's Start."""
    wf = next(w for w in _workflows(s) if w["name"] == x["workflow"])
    div = next(d for d in studio._rows(s, "divisions") if d["name"] == x["division"])
    upstream = "\n\n".join(_deliverables(s, pid) for pid in [x["source"], *(order["items"][a]["projectId"] for a in x["after"])] if pid)
    brief = "\n\n".join(t for t in (x["brief"], upstream) if t)
    if len(brief) > workflows.MAX_INPUT:
        raise ChakraError("validation_failed", f"the work it starts from is {len(brief):,} characters; a task carries at most {workflows.MAX_INPUT:,}")
    req = queue["caller"] | {"divisionId": div["id"], "workflowId": wf["id"], "name": f"{x['title']} - {order['id']}.{order['items'].index(x) + 1}"[:80], "inputs": brief}
    made = workflows.project_start(s, req)
    if "projectId" in made:
        return made["projectId"]
    approval = made.get("approval", {})
    if approval.get("status") == "pending":
        dhiapproval.decide(ctx, queue["by"], approval["id"], "approve", "ask_every_time", f"order {order['id']}")
    dhiapproval.dispatch(ctx, only=approval["id"])
    return dhi.get(ctx, "product_dispatches", approval["id"])["project_id"]


def _run(ctx, s, queue: dict, order: dict, x: dict) -> None:
    """Run a few tasks of a started item and set its status from what is left."""
    p = studioprojects._p(s, {"projectId": x["projectId"]}, manager=True)
    delivery.sprint_limits(s, {"projectId": p.id, "harness": order["harness"]})
    out = delivery.sprint_run(s, {"projectId": p.id, "max": CHUNK})
    rows = _tasks(s, p.id)
    if all(t["status"] == "done" for t in rows):
        x |= {"status": "done", "note": "", "waiting": []}
        return
    held = [t for t in rows if t["status"] in ("waiting_on_human", "blocked")]
    passed = [t for t in held if t["status"] == "waiting_on_human" and delivery.needs_person(s, t) and not GUARDED.search(f"{t['title']} {t.get('objective', '')}")]
    for t in passed:  # no sign-off for queued work
        reviewpoints.decide_task(s, p, t, "approved", "", queue["by"])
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
    """One bit of the queue. Run by the background service in its own process, under the director's Start."""
    queue = _queue(ctx)
    if not queue["running"]:
        return
    s = studio.studio_ctx(ctx)
    found = _pick(s, _ordered(ctx))
    if not found:
        return
    order, x = found
    index, before = order["items"].index(x), x["status"]
    try:
        if not x["projectId"]:
            x |= {"projectId": _start(ctx, s, queue, order, x), "status": "running"}
        else:
            _run(ctx, s, queue, order, x)
    except ChakraError as e:
        x |= {"status": "failed", "note": e.message[:300]}
    now = next((o for o in dhi.rows(ctx, KIND) if o["id"] == order["id"]), None)  # the director may have removed or moved it while it ran
    if not now:
        return
    if index < len(now["items"]) and now["items"][index]["workflow"] == x["workflow"]:
        now["items"][index] = x
    dhi.save(ctx, KIND, order["id"], now, "Virtual CEO", "order-step")
    if x["status"] != before and x["status"] in ("needs_you", "failed", "done"):
        word = {"needs_you": "needs you", "failed": f"stopped: {x['note']}", "done": "is done"}[x["status"]]
        dhi.notify_all(ctx, f"order:{order['id']}:{index}:{x['status']}:{time.strftime('%Y%m%d%H%M')}", f"Dhi CEO, {order['id']}: {x['title']} {word}. See Operations > Orders.", [])


COMMANDS = {("orders", "list"): listing, ("orders", "control"): control, ("orders", "review"): review, ("orders", "read"): read}
