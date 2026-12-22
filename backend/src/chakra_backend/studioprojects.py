"""Studio projects: Chakra's project rules (projects.py) run with virtual employees as the members, entirely locally.

A studio project is created from a division. Its tasks carry what a later unattended run needs (inputs, output schema,
acceptance, validation, runtimes, retry limit, reviewer). Completion (`status`) is separate from approval (`review_status`).
The work log and the reviews are append only. Artifacts are files in a Git repository inside the project folder.
"""
from __future__ import annotations

import json

import dataclasses
import hashlib
import time

from . import projects, studio, writes
from .errors import ChakraError

MAX_FIELD = 20000  # characters in one text field of a task
STUDIO_TASK = ["task_template_id", "objective", "depends_on", "inputs", "output_schema", "acceptance", "validation_rules", "runtimes",
               "retry_max", "attempts", "runtime", "model", "reviewer_id", "review_status", "output_ref", "needs_decomposition", "stage", "kind", "item_id", "plan_for",
               "brainstorm_workflow_id", "workflow_step_key", "output_template"]  # output_template: the policy template this output follows (evolve.py)
WORKLOG = ["id", "task_id", "employee_id", "runtime", "model", "input_versions", "output_ref", "validation", "retries", "duration_s", "tokens", "blockers", "at", "note",
           "outcome", "summary", "harness_ref", "attempt", "started_at", "ended_at", "tokens_in", "tokens_out", "quality", "artifact_inputs"]
REVIEWS = ["id", "task_id", "artifact_path", "version", "reviewer_id", "verdict", "notes", "at"]
# planning above tasks, for AI employees only: a milestone groups work items (what agile calls a story; "story" is narrative here)
MILESTONES = ["id", "name", "goal", "due", "status"]
EPICS = ["id", "milestone_id", "title", "goal", "status"]
ITEMS = ["id", "milestone_id", "title", "description", "acceptance", "status", "epic_id", "lead_id"]  # an item is a story
MILESTONE_STATUS = ("open", "done")
ITEM_STATUS = ("draft", "ready", "approved", "done")  # ready: expanded and given to a team lead
# what a virtual employee may change on its own task (the rest is the owner's)
SELF_EDIT = ("status", "attempts", "output_ref", "runtime", "model", "blocker_kind", "blocker_reason")
LONG = ("objective", "inputs", "output_schema", "acceptance", "validation_rules")
VERDICTS = ("approved", "rejected")
OUTCOMES = ("success", "failed", "needs_fix", "blocked", "abandoned")


def _task_fields(p, rec: dict, cur: dict | None) -> dict:
    out = {}
    for col in STUDIO_TASK:
        if col not in rec or col == "review_status":  # review status changes only through a review
            continue
        v = rec[col]
        if col == "depends_on":
            v = studio._join(studio._ids(rec, col))
        else:
            v = "" if v is None else str(v).strip()
        if col in ("retry_max", "attempts") and v:
            if not v.isdigit():
                raise ChakraError("validation_failed", f"{col} must be a whole number")
        if col == "runtimes":
            for r in (x for x in v.split(";") if x):
                studio._one_of(r, studio.RUNTIMES, "runtime")
        if len(v) > MAX_FIELD:
            raise ChakraError("validation_failed", f"{col} is too long")
        out[col] = v
    if out.get("item_id") and not p.find("Items", out["item_id"]):
        raise ChakraError("validation_failed", f"no work item '{out['item_id']}' in this project")
    if "assignee_id" in rec and rec["assignee_id"]:
        studio.active_employee(p.ctx, rec["assignee_id"])
    if "depends_on" in out:
        _check_depends(p, (cur or {}).get("id", ""), [d for d in out["depends_on"].split(";") if d])
    return out


def _check_depends(p, task_id: str, deps: list[str]) -> None:
    graph = {t["id"]: [d for d in t.get("depends_on", "").split(";") if d] for t in [*p.rows("Backlog"), *p.rows("Archive")]}
    for d in deps:
        if d not in graph:
            raise ChakraError("validation_failed", f"depends_on '{d}' is not a task of this project")
    if not task_id:
        return
    graph[task_id] = deps
    seen, stack = set(), list(deps)
    while stack:
        t = stack.pop()
        if t == task_id:
            raise ChakraError("validation_failed", "those dependencies would make a cycle")
        if t not in seen:
            seen.add(t)
            stack += graph.get(t, [])


STUDIO = projects.Space(projects="studio_projects", members="studio_project_members", people="virtual_employees", feature=None, uses_drive=False,
                        po_manages=False, backlog=(*projects.BACKLOG, *STUDIO_TASK), extra_tabs=(("WorkLog", tuple(WORKLOG)), ("Reviews", tuple(REVIEWS)), ("Milestones", tuple(MILESTONES)), ("Items", tuple(ITEMS)), ("Epics", tuple(EPICS))),
                        task_edit=(*projects.TASK_EDIT, *(c for c in STUDIO_TASK if c != "review_status")), task_fields=_task_fields)


def _sctx(ctx):
    return dataclasses.replace(ctx, space=STUDIO)


def _p(ctx, req: dict, *, manager: bool = False, write: bool = True) -> projects.P:
    return projects.P(_sctx(ctx), req, manager=manager, write=write)


def _actor(ctx, req: dict) -> tuple[str, str]:
    return studio._gate(ctx, req)


def _own_task(p: projects.P, task_id) -> dict:
    t = p.find("Backlog", task_id) or p.find("Archive", task_id)
    if not t:
        raise ChakraError("not_found", f"no task '{task_id}'")
    return t


def _need_owner_or_assignee(p: projects.P, kind: str, task: dict) -> None:
    if kind != "owner" and task["assignee_id"] != p.actor:
        raise ChakraError("forbidden", "an employee may only work on its own tasks")


# ---- projects
def discard(ctx, pid: str) -> None:
    """Remove every trace of a project that could not be set up (studio rows only, nothing remote)."""
    ctx.db.rollback()
    for table, col in (("project_rows", "project_id"), ("docs", "project_id"), ("artifact_versions", "project_id"),
                       ("c_studio_project_members", "project_id"), ("c_studio_projects", "id")):
        ctx.db.execute(f"DELETE FROM {table} WHERE {col}=?", (pid,))
    ctx.db.commit()
    try:
        ctx.db.execute("DELETE FROM command_request WHERE project_id=?", (pid,))  # the table exists once a plot asked for a command
        ctx.db.commit()
    except Exception:
        ctx.db.rollback()
    try:  # a run still going for a project that is deleted is ended with it
        from . import runjob

        for r in ctx.db.execute("SELECT worker_pid FROM run_job WHERE project_id=? AND status IN ('queued','running')", (pid,)).fetchall():
            runjob._end(r["worker_pid"])
        ctx.db.execute("DELETE FROM run_job WHERE project_id=?", (pid,))
        ctx.db.commit()
    except Exception:  # the table exists once a run was started in the background
        ctx.db.rollback()
    import shutil  # the stores of a plot are kept in a folder of the project's id, which a later project gets again

    shutil.rmtree(studio.studio_root(ctx) / "plotstores" / pid.lower(), ignore_errors=True)


def project_delete(ctx, req: dict) -> dict:
    """`{projectId}`: the owner deletes a project of this app, with its tasks, runs, versions and stores. It cannot be undone, so the caller must send `confirm: true`."""
    studio._owner(ctx, req)
    row = next((r for r in studio._rows(ctx, "studio_projects") if r["id"] == str(req.get("projectId") or "")), None)
    if not row:
        raise ChakraError("not_found", "no such project in this app")
    if req.get("confirm") is not True:
        raise ChakraError("validation_failed", f"deleting {row['name']} ({row['id']}) cannot be undone: send confirm true")
    discard(ctx, row["id"])
    return {"deleted": row["id"], "name": row["name"]}


def project_create(ctx, req: dict) -> dict:
    actor = studio._owner(ctx, req)
    name = studio._t(req, "name", required=True, limit=80)
    sctx = _sctx(ctx)
    if any(r["name"].strip().lower() == name.lower() for r in studio._rows(ctx, "studio_projects")):
        raise ChakraError("validation_failed", f"a project named '{name}' already exists")
    div = studio._get(ctx, "divisions", req.get("divisionId"), "division")
    team = studio.team_of(ctx, div)
    chosen = str(req.get("productOwnerId") or "")
    # Product owners of a division's apps (section "Product") work on their own app only: the chosen one joins and leads; the others stay out
    team = [e for e in team if e["section"] != "Product" or e["id"] == chosen]
    if chosen and not any(e["id"] == chosen for e in team):
        raise ChakraError("validation_failed", "the product owner is not an active employee of this division")
    if not team:
        raise ChakraError("validation_failed", "the division has no active employees")
    alloc = str(projects._alloc(req.get("allocation", projects.ALLOCATION[1])))
    pid = writes.next_id(ctx.db, ctx.registry.get("studio_projects"))
    sid = ""  # no workbook: every tab is in the studio database
    writes.store(ctx, ctx.registry.get("studio_projects"),
                 {"id": pid, "name": name, "spreadsheet_id": sid, "division_id": div["id"], "creator_id": actor, "status": "active", "reason": "", "comment": ""})
    templates = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    role_ids: dict[str, str] = {}
    for e in team:
        rt = templates[e["role_template_id"]]
        if rt["id"] not in role_ids:
            role_ids[rt["id"]] = f"R{len(role_ids) + 1:03d}"
            projects._put(sctx, pid, "Roles", {"id": role_ids[rt["id"]], "name": rt["name"]})
        projects._store_member(sctx, {"project_id": pid, "employee_id": e["id"], "is_product_owner": "TRUE" if (e["id"] == chosen if chosen else e["level"] == "owner") else "FALSE",
                                      "allocation": alloc, "status": "active"})
        projects._put(sctx, pid, "Members", {"employee_id": e["id"], "role_id": role_ids[rt["id"]]})
    return {"projectId": pid, "members": len(team), "prepared": True}


def project_prepare(ctx, req: dict) -> dict:
    p = _p(ctx, req, manager=True)
    return {"projectId": p.id, "created": []}  # the tabs are rows of the studio database: nothing to prepare


def project_show(ctx, req: dict) -> dict:
    p = _p(ctx, req, write=False)
    people = projects._employees(p.ctx)
    return {"project": p.row, "members": [{"employeeId": m["employee_id"], "name": people.get(m["employee_id"], {}).get("name", ""), "isProductOwner": projects._truthy(m["is_product_owner"]),
                                           "status": m["status"]} for m in p.pm], "roles": p.rows("Roles"), "sprints": p.rows("Sprints")}


def project_list(ctx, req: dict) -> dict:
    out = projects.list_(_sctx(ctx), req)
    division = {r["id"]: r["division_id"] for r in studio._rows(ctx, "studio_projects")}  # only the calling app's projects
    return {"projects": [{**p, "divisionId": division[p["id"]]} for p in out["projects"] if p["id"] in division]}


def project_sync(ctx, req: dict) -> dict:
    p = _p(ctx, req, write=False)
    return {"projectId": p.id, "pushed": 0, "errors": [], "pendingLeft": 0, "skipped": True, "note": "local only; no remote is configured"}


def _via(fn):
    return lambda ctx, req: fn(_sctx(ctx), req)


# ---- milestones and work items
def _planning(ctx, req: dict, **kw) -> projects.P:
    """The project, for a planning command. These exist as ("project", ...) so Riddhi's calls arrive here already in the studio space."""
    if projects._sp(ctx) is not STUDIO:
        raise ChakraError("not_applicable", "Milestones and work items are for AI employee projects.")
    return _p(ctx, req, **kw)


def plan_list(ctx, req: dict) -> dict:
    p = _planning(ctx, req, write=False)
    tasks = [t.get("item_id") for t in [*p.rows("Backlog"), *p.rows("Archive")]]
    return {"milestones": p.rows("Milestones"), "epics": p.rows("Epics"), "items": [{**i, "tasks": tasks.count(i["id"])} for i in p.rows("Items")]}


def _save_row(p: projects.P, req: dict, tab: str, key: str, prefix: str, required: str, texts: tuple, statuses: tuple, what: str) -> dict:
    """Add a row, or change the fields the request carries of an existing one."""
    cur = p.need(tab, req[key], what) if req.get(key) else {"id": projects._next(p.ctx, p.id, prefix, tab), "status": statuses[0]}
    rec = {c: "" for c in p.ctx.space.tabs[tab]} | cur
    for col in texts:
        if col in req:
            rec[col] = studio._t(req, col)
    if not str(rec.get(required, "")).strip():
        raise ChakraError("validation_failed", f"{required} is required")
    if "status" in req:
        rec["status"] = studio._one_of(studio._t(req, "status"), statuses, "status")
    return rec


def _all_done(p: projects.P, tab: str, column: str, parent: str, what: str) -> None:
    if open_ := [r["id"] for r in p.rows(tab) if r.get(column) == parent and r["status"] != "done"]:
        raise ChakraError("validation_failed", f"{parent} has {what} not done: {', '.join(open_)}")


def _verified(ctx, p: projects.P, req: dict, item_id: str) -> None:
    """A planned story closes only when the latest check of its work against the approved plan found everything met."""
    checks = [t for t in [*p.rows("Backlog"), *p.rows("Archive")] if t.get("item_id") == item_id and t.get("kind") == "plan_check"]
    if not checks:  # never planned (or planned before checks existed): there is no plan to compare with
        return
    last = max(checks, key=lambda t: int(t["id"].lstrip("T") or 0))
    if last["status"] != "done" or not last.get("output_ref"):
        raise ChakraError("validation_failed", f"{item_id} has not been checked against its plan: run {last['id']}")
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id, "path": last["output_ref"]}
    try:
        said = json.loads(artifact_read(ctx, base)["content"])
        short = [f"{c['status']}: {c['planned']}" for c in said["checks"] if c["status"] != "met"]
        matches = said["verdict"] == "matches" and bool(said["checks"]) and not short
    except (ValueError, KeyError, TypeError):
        matches, short = False, ["the answer of the check could not be read"]
    if not matches:
        raise ChakraError("validation_failed", f"{item_id} does not match its plan ({'; '.join(short) or 'verdict: deviates'}). "
                                              f"Fix it, set {last['id']} back to todo and run it again")


def milestone_save(ctx, req: dict) -> dict:
    p = _planning(ctx, req, manager=True)
    rec = _save_row(p, req, "Milestones", "milestoneId", "M", "name", ("name", "goal", "due"), MILESTONE_STATUS, "milestone")
    if rec["status"] == "done" and req.get("milestoneId"):
        _all_done(p, "Epics", "milestone_id", rec["id"], "epics")
    p.put("Milestones", rec)
    return {"milestone": rec}


def epic_save(ctx, req: dict) -> dict:
    p = _planning(ctx, req, manager=True)
    rec = _save_row(p, req, "Epics", "epicId", "E", "title", ("title", "goal"), MILESTONE_STATUS, "epic")
    if "milestoneId" in req:
        rec["milestone_id"] = studio._t(req, "milestoneId")
    p.need("Milestones", rec["milestone_id"], "milestone")
    if rec["status"] == "done":
        _all_done(p, "Items", "epic_id", rec["id"], "stories")
    p.put("Epics", rec)
    return {"epic": rec}


def item_save(ctx, req: dict) -> dict:
    p = _planning(ctx, req, manager=True)
    rec = _save_row(p, req, "Items", "itemId", "W", "title", ("title", "description", "acceptance"), ITEM_STATUS, "work item")
    if "milestoneId" in req:
        rec["milestone_id"] = studio._t(req, "milestoneId")
        if rec["milestone_id"]:
            p.need("Milestones", rec["milestone_id"], "milestone")
    if "epicId" in req:
        rec["epic_id"] = studio._t(req, "epicId")
        if rec["epic_id"]:
            rec["milestone_id"] = p.need("Epics", rec["epic_id"], "epic")["milestone_id"]
    if "leadId" in req:
        lead = studio._t(req, "leadId")
        if lead and not any(row["employee_id"] == lead and row["status"] == "active" for row in p.pm):
            raise ChakraError("validation_failed", "the story lead must be an active project member")
        rec["lead_id"] = lead
    if rec["status"] == "done" and req.get("status") and req.get("itemId"):
        _verified(ctx, p, req, rec["id"])
    p.put("Items", rec)
    return {"item": rec}


# ---- tasks
def task_add(ctx, req: dict, *, commit: bool = True) -> dict:
    p = _p(ctx, req, manager=True)  # only the owner adds tasks
    rec = dict(req.get("record") or {})
    tid = req.get("fromTemplateId")
    if tid:
        t = studio._get(ctx, "task_templates", tid, "task template")
        emp = studio.active_employee(ctx, rec.get("assignee_id")) if rec.get("assignee_id") else None
        reviewer = ""
        if t["reviewer_role_id"] and emp:
            div = next((d for d in studio._rows(ctx, "divisions") if d["id"] == p.row["division_id"]), None)
            reviewer = next((e["id"] for e in (studio.team_of(ctx, div) if div else []) if e["role_template_id"] == t["reviewer_role_id"] and e["id"] != emp["id"]), "")
        rec = {"title": t["title"], "task_template_id": t["id"], "objective": t["objective"], "inputs": t["input_spec"], "output_schema": t["output_schema"],
               "acceptance": t["acceptance"], "validation_rules": t["validation_rules"], "runtimes": t["runtimes"], "retry_max": t["retry_max"],
               "needs_decomposition": t["needs_decomposition"], "reviewer_id": reviewer, "kind": t["kind"], "stage": studio._split(t["stage"])[0] if t["stage"] else ""} | rec
    rec.setdefault("review_status", "none")
    row = projects.task_add(p.ctx, {**req, "record": {k: v for k, v in rec.items() if k != "review_status"}}, commit=False)["task"]
    row = {**row, "review_status": "none", "attempts": row.get("attempts") or "0"}
    projects._put(p.ctx, p.id, "Backlog", row, commit=commit)
    return {"task": row}


def task_update(ctx, req: dict) -> dict:
    _, kind = _actor(ctx, req)
    p = _p(ctx, req)
    cur = p.need("Backlog", req.get("taskId"), "task in the backlog")
    rec = dict(req.get("record") or {})
    if kind != "owner":
        _need_owner_or_assignee(p, kind, cur)
        extra = sorted(set(rec) - set(SELF_EDIT))
        if extra:
            raise ChakraError("forbidden", f"an employee may only change {', '.join(SELF_EDIT)} (not {', '.join(extra)})")
    row = projects.task_update(p.ctx, {**req, "record": rec})["task"]
    if row["status"] == "done" and row.get("review_status") in ("", "none") and row.get("kind") != "proposal":  # a proposal is decided by the person, not reviewed as an artifact
        row = {**row, "review_status": "pending"}
        projects._put(p.ctx, p.id, "Backlog", row)
    return {"task": row}


def task_list(ctx, req: dict) -> dict:
    _actor(ctx, req)
    return projects.tasks(_sctx(ctx), req)


# ---- work log (append only)
def worklog_add(ctx, req: dict, *, artifact_inputs: list[dict] | None = None) -> dict:
    actor, kind = _actor(ctx, req)
    p = _p(ctx, req)
    task = _own_task(p, req.get("taskId"))
    _need_owner_or_assignee(p, kind, task)
    who = actor if kind == "virtual" else (task["assignee_id"] or actor)
    row = {c: studio._t(req, k, limit=4000) for c, k in (("runtime", "runtime"), ("model", "model"), ("input_versions", "inputVersions"), ("output_ref", "outputRef"),
                                                        ("validation", "validation"), ("retries", "retries"), ("duration_s", "durationS"), ("tokens", "tokens"),
                                                        ("blockers", "blockers"), ("note", "note"), ("outcome", "outcome"), ("summary", "summary"),
                                                        ("harness_ref", "harnessRef"), ("started_at", "startedAt"), ("ended_at", "endedAt"), ("tokens_in", "tokensIn"), ("tokens_out", "tokensOut"), ("quality", "quality"))}
    # who did it (employee), with what (harness and model), what they did, and how it ended: the record a workflow is improved from
    row["runtime"] = studio._one_of(row["runtime"] or studio._t(req, "runtime", required=True), studio.RUNTIMES, "runtime")
    row["outcome"] = studio._one_of(row["outcome"] or studio._t(req, "outcome", required=True), OUTCOMES, "outcome")
    attempt = 1 + sum(1 for r in p.rows("WorkLog") if r["task_id"] == task["id"])
    row |= {"id": projects._next(p.ctx, p.id, "WL", "WorkLog"), "task_id": task["id"], "employee_id": who, "at": str(int(ctx.now())), "attempt": str(attempt)}
    if artifact_inputs is not None:
        row["artifact_inputs"] = json.dumps(artifact_inputs, separators=(",", ":"))
    p.put("WorkLog", row)
    if row["runtime"] != "deterministic" and row["duration_s"].replace(".", "", 1).isdigit() and float(row["duration_s"]) > 0:  # an AI employee's working time is time like a person's
        time_add(ctx, p, task, who, float(row["duration_s"]), f"{row['runtime']} {row['model']}: {row['outcome']}".strip())
    live = p.find("Backlog", task["id"])  # the backlog row always shows who worked on it last, and how often
    if live:
        p.put("Backlog", {**live, "runtime": row["runtime"], "model": row["model"], "attempts": str(attempt)})
    return {"entry": row}


def worklog_report(ctx, req: dict) -> dict:
    """How each harness and model did on each kind of task: runs, outcomes, retries, time, tokens. Read this to improve a workflow."""
    _actor(ctx, req)
    p = _p(ctx, req, write=False)
    template = {t["id"]: t["task_template_id"] for t in [*p.rows("Backlog"), *p.rows("Archive")]}
    groups: dict[tuple, dict] = {}
    for r in p.rows("WorkLog"):
        g = groups.setdefault((template.get(r["task_id"], ""), r["runtime"], r["model"]), {"taskTemplateId": template.get(r["task_id"], ""), "runtime": r["runtime"], "model": r["model"],
                                                                                          "runs": 0, "outcomes": {}, "retries": 0, "durationS": 0.0, "tokens": 0})
        g["runs"] += 1
        g["outcomes"][r["outcome"]] = g["outcomes"].get(r["outcome"], 0) + 1
        g["retries"] += int(r["retries"]) if str(r["retries"]).isdigit() else 0
        g["durationS"] += float(r["duration_s"]) if r["duration_s"].replace(".", "", 1).isdigit() else 0
        g["tokens"] += int(r["tokens"]) if str(r["tokens"]).isdigit() else 0
    return {"groups": sorted(groups.values(), key=lambda g: (g["taskTemplateId"], g["runtime"], g["model"]))}


def worklog_list(ctx, req: dict) -> dict:
    _actor(ctx, req)
    p = _p(ctx, req, write=False)
    rows = [r for r in p.rows("WorkLog") if not req.get("taskId") or r["task_id"] == req["taskId"]]
    return {"entries": rows}


def worklog_immutable(_ctx, _req: dict) -> dict:
    raise ChakraError("validation_failed", "the work log is append only")


def time_add(ctx, p, task: dict, who: str, seconds: float, note: str) -> dict:
    """An AI employee's working time goes to the project's TimeLog like a person's hours (same tab, same columns), so the time views and reports of people serve virtual employees too.
    No 24-hour cap: runs can overlap. Hours keep four decimals, a short run is not rounded away."""
    hours = f"{max(seconds, 0) / 3600:.4f}".rstrip("0").rstrip(".") or "0"
    rec = {"id": projects._next(p.ctx, p.id, "TL", "TimeLog"), "task_id": task["id"], "employee_id": who, "date": time.strftime("%Y-%m-%d"), "hours": hours, "note": note[:500]}
    p.put("TimeLog", rec)
    return rec


# ---- reviews
def review_add(ctx, req: dict) -> dict:
    actor, kind = _actor(ctx, req)
    p = _p(ctx, req)
    verdict = studio._one_of(studio._t(req, "verdict", required=True), VERDICTS, "verdict")
    task = _own_task(p, req.get("taskId")) if req.get("taskId") else None
    emps = {e["id"]: e for e in studio._rows(ctx, "virtual_employees")}
    if task:
        if actor == task["assignee_id"]:
            raise ChakraError("forbidden", "an employee cannot review its own work")
        assignee = emps.get(task["assignee_id"], {})
        mine = emps.get(actor, {})
        eligible = kind == "owner" or actor == task["reviewer_id"] or mine.get("level") in studio.SHARED or (mine.get("level") == "lead" and mine.get("department") == assignee.get("department")
                                                                       and mine.get("division_id") == assignee.get("division_id"))
        if not eligible:
            raise ChakraError("forbidden", "only the owner, the task's reviewer or a lead of its department may review it")
    elif kind != "owner" and emps.get(actor, {}).get("level") not in ("lead", *studio.SHARED):
        raise ChakraError("forbidden", "only the owner or a lead may review an artifact")
    elif not studio._t(req, "artifactPath"):
        raise ChakraError("validation_failed", "taskId or artifactPath is required")
    if task and verdict == "approved" and any(f["project_id"] == p.id and f["task_id"] == task["id"] and f["priority"] == "critical" and f["status"] not in ("applied", "dismissed")
                                              for f in studio._rows(ctx, "feedback")):
        raise ChakraError("validation_failed", f"task {task['id']} has unresolved critical feedback")
    path = studio._t(req, "artifactPath") or (task.get("output_ref", "") if task else "")
    version = studio._t(req, "version")
    if path and not version and (task is None or task.get("output_ref") == path):
        latest = ctx.db.execute("SELECT MAX(version) FROM artifact_versions WHERE project_id=? AND path=?", (p.id, path)).fetchone()[0]
        version = str(latest) if latest is not None else ""
    row = {"id": projects._next(p.ctx, p.id, "RV", "Reviews"), "task_id": task["id"] if task else "", "artifact_path": path,
           "version": version, "reviewer_id": actor, "verdict": verdict, "notes": studio._t(req, "notes", limit=8000), "at": str(int(ctx.now()))}
    p.put("Reviews", row)
    if task:
        tab = "Backlog" if p.find("Backlog", task["id"]) else "Archive"
        projects._put(p.ctx, p.id, tab, {**task, "review_status": verdict})
    return {"review": row, "reviewStatus": verdict if task else None}


# ---- artifacts: every saved version of a text output, kept in the studio database (`artifact_versions`)
def _artifact(p: projects.P, path) -> str:
    if not isinstance(path, str) or not path.strip():
        raise ChakraError("validation_failed", "path is required")
    rel = path.replace("\\", "/").strip("/")
    if not rel or any(part in ("", ".", "..") for part in rel.split("/")):
        raise ChakraError("validation_failed", "path must stay inside the project's artifacts folder")
    return rel


def _versions(ctx, p: projects.P, rel: str) -> list[dict]:
    """Newest first. `commit` is a short hash of the text, for apps that showed the Git commit."""
    rows = ctx.db.execute("SELECT version, body, reason, at FROM artifact_versions WHERE project_id=? AND path=? ORDER BY version DESC", (p.id, rel)).fetchall()
    return [{"version": r["version"], "commit": hashlib.sha1(r["body"].encode("utf-8")).hexdigest()[:12], "reason": r["reason"], "at": r["at"]} for r in rows]


def artifact_save(ctx, req: dict, *, commit: bool = True) -> dict:
    _, kind = _actor(ctx, req)
    p = _p(ctx, req)
    if kind != "owner":
        _need_owner_or_assignee(p, kind, _own_task(p, req.get("taskId")))
    reason = studio._t(req, "reason", required=True, limit=500)
    content = req.get("content")
    if not isinstance(content, str):
        raise ChakraError("validation_failed", "content must be text")
    rel = _artifact(p, req.get("path"))
    last = ctx.db.execute("SELECT version, body FROM artifact_versions WHERE project_id=? AND path=? ORDER BY version DESC LIMIT 1", (p.id, rel)).fetchone()
    content = content.replace("\r\n", "\n")
    if not last or last["body"] != content:  # saving the same text again makes no new version
        ctx.db.execute("INSERT INTO artifact_versions (project_id, path, version, body, reason, at, sync, is_dirty) VALUES (?,?,?,?,?,?,NULL,1)",
                       (p.id, rel, (last["version"] if last else 0) + 1, content, reason, time.strftime("%Y-%m-%dT%H:%M:%S%z")))
        if commit:
            ctx.db.commit()
    versions = _versions(ctx, p, rel)
    return {"path": rel, "version": len(versions), "commit": versions[0]["commit"] if versions else ""}


def artifact_history(ctx, req: dict) -> dict:
    _actor(ctx, req)
    p = _p(ctx, req, write=False)
    rel = _artifact(p, req.get("path"))
    return {"path": rel, "versions": _versions(ctx, p, rel)}


def artifact_read(ctx, req: dict, *, include_version: bool = False) -> dict:
    _actor(ctx, req)
    p = _p(ctx, req, write=False)
    rel = _artifact(p, req.get("path"))
    version = req.get("version")
    if version is None:
        row = ctx.db.execute("SELECT version, body FROM artifact_versions WHERE project_id=? AND path=? ORDER BY version DESC LIMIT 1", (p.id, rel)).fetchone()
    else:
        row = ctx.db.execute("SELECT version, body FROM artifact_versions WHERE project_id=? AND path=? AND version=?", (p.id, rel, str(version))).fetchone()
    if not row:
        raise ChakraError("not_found", f"no artifact '{rel}'" if version is None else f"no version {version} of '{rel}'")
    return {"path": rel, "content": row["body"]} | ({} if version is None and not include_version else {"version": row["version"]})


def artifact_list(ctx, req: dict) -> dict:
    """Task outputs of the project; with approvedOnly, only those whose task was approved (done is not approved)."""
    _actor(ctx, req)
    p = _p(ctx, req, write=False)
    count = dict(ctx.db.execute("SELECT path, COUNT(*) FROM artifact_versions WHERE project_id=? GROUP BY path", (p.id,)).fetchall())
    items = [{"taskId": t["id"], "title": t["title"], "outputRef": t["output_ref"], "status": t["status"], "reviewStatus": t.get("review_status") or "none", "versions": count.get(t["output_ref"], 0)}
             for t in [*p.rows("Backlog"), *p.rows("Archive")] if t.get("output_ref")]
    return {"artifacts": [i for i in items if not req.get("approvedOnly") or i["reviewStatus"] == "approved"]}


COMMANDS = {
    ("studio", "project-create"): project_create, ("studio", "project-delete"): project_delete, ("studio", "project-prepare"): project_prepare, ("studio", "project-show"): project_show,
    ("studio", "project-list"): project_list, ("studio", "project-update"): _via(projects.update), ("studio", "project-sync"): project_sync,
    ("studio", "sprint-list"): _via(projects.sprints), ("studio", "sprint-create"): _via(projects.sprint_create), ("studio", "sprint-update"): _via(projects.sprint_update),
    ("studio", "sprint-start"): _via(projects.sprint_start), ("studio", "sprint-close"): _via(projects.sprint_close),
    ("studio", "task-add"): task_add, ("studio", "task-update"): task_update, ("studio", "task-list"): task_list,
    ("studio", "task-plan"): _via(projects.task_plan), ("studio", "task-unplan"): _via(projects.task_unplan),
    ("studio", "worklog-add"): worklog_add, ("studio", "worklog-report"): worklog_report, ("studio", "worklog-list"): worklog_list,
    ("studio", "worklog-update"): worklog_immutable, ("studio", "worklog-delete"): worklog_immutable,
    ("studio", "time-log"): _via(projects.time_log), ("studio", "time-list"): _via(projects.time_list), ("studio", "time-delete"): _via(projects.time_delete),
    ("studio", "report-timesheet"): _via(projects.report_timesheet),  # the same hours as for people: Kaala's reports and views read them
    ("studio", "review-add"): review_add,
    ("studio", "artifact-save"): artifact_save, ("studio", "artifact-history"): artifact_history, ("studio", "artifact-read"): artifact_read,
    ("studio", "artifact-list"): artifact_list,
}
