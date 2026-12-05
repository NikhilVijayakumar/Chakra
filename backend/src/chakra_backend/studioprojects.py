"""Studio projects: Chakra's project rules (projects.py) run with virtual employees as the members, entirely locally.

A studio project is created from a division. Its tasks carry what a later unattended run needs (inputs, output schema,
acceptance, validation, runtimes, retry limit, reviewer). Completion (`status`) is separate from approval (`review_status`).
The work log and the reviews are append only. Artifacts are files in a Git repository inside the project folder.
"""
from __future__ import annotations

import dataclasses
import shutil
import subprocess
from pathlib import Path

from . import projects, studio, writes
from .errors import ChakraError

STUDIO_TASK = ["task_template_id", "objective", "depends_on", "inputs", "output_schema", "acceptance", "validation_rules", "runtimes",
               "retry_max", "attempts", "runtime", "model", "reviewer_id", "review_status", "output_ref", "needs_decomposition"]
WORKLOG = ["id", "task_id", "employee_id", "runtime", "model", "input_versions", "output_ref", "validation", "retries", "duration_s", "tokens", "blockers", "at", "note",
           "outcome", "summary", "harness_ref", "attempt"]
REVIEWS = ["id", "task_id", "artifact_path", "version", "reviewer_id", "verdict", "notes", "at"]
# what a virtual employee may change on its own task (the rest is the owner's)
SELF_EDIT = ("status", "attempts", "output_ref", "runtime", "model")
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
        if len(v) > 20000:
            raise ChakraError("validation_failed", f"{col} is too long")
        out[col] = v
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
                        po_manages=False, backlog=(*projects.BACKLOG, *STUDIO_TASK), extra_tabs=(("WorkLog", tuple(WORKLOG)), ("Reviews", tuple(REVIEWS))),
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
def project_create(ctx, req: dict) -> dict:
    actor = studio._owner(ctx, req)
    name = studio._t(req, "name", required=True, limit=80)
    sctx = _sctx(ctx)
    if any(r["name"].strip().lower() == name.lower() for r in studio._rows(ctx, "studio_projects")):
        raise ChakraError("validation_failed", f"a project named '{name}' already exists")
    div = studio._get(ctx, "divisions", req.get("divisionId"), "division")
    team = studio.team_of(ctx, div)
    if not team:
        raise ChakraError("validation_failed", "the division has no active employees")
    alloc = str(projects._alloc(req.get("allocation", projects.ALLOCATION[1])))
    pid = writes.next_id(ctx.db, ctx.registry.get("studio_projects"))
    sid = f"local:projects/{pid}/project.xlsx"
    writes.store(ctx, ctx.registry.get("studio_projects"),
                 {"id": pid, "name": name, "spreadsheet_id": sid, "division_id": div["id"], "creator_id": actor, "status": "active", "reason": "", "comment": ""})
    templates = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    role_ids: dict[str, str] = {}
    for e in team:
        rt = templates[e["role_template_id"]]
        if rt["id"] not in role_ids:
            role_ids[rt["id"]] = f"R{len(role_ids) + 1:03d}"
            projects._put(sctx, pid, "Roles", {"id": role_ids[rt["id"]], "name": rt["name"]})
        projects._store_member(sctx, {"project_id": pid, "employee_id": e["id"], "is_product_owner": "TRUE" if e["level"] == "owner" else "FALSE",
                                      "allocation": alloc, "status": "active"})
        projects._put(sctx, pid, "Members", {"employee_id": e["id"], "role_id": role_ids[rt["id"]]})
    out = {"projectId": pid, "workbook": sid, "members": len(team), "prepared": True}
    try:
        projects._prepare_tabs(sctx, sid)
    except ChakraError as e:  # the project exists; `project-prepare` retries
        out.update(prepared=False, error=e.message)
    return out


def project_prepare(ctx, req: dict) -> dict:
    p = _p(ctx, req, manager=True)
    return {"projectId": p.id, "created": projects._prepare_tabs(p.ctx, p.sid)}


def project_show(ctx, req: dict) -> dict:
    p = _p(ctx, req, write=False)
    people = projects._employees(p.ctx)
    return {"project": p.row, "members": [{"employeeId": m["employee_id"], "name": people.get(m["employee_id"], {}).get("name", ""), "isProductOwner": projects._truthy(m["is_product_owner"]),
                                           "status": m["status"]} for m in p.pm], "roles": p.rows("Roles"), "sprints": p.rows("Sprints")}


def project_list(ctx, req: dict) -> dict:
    out = projects.list_(_sctx(ctx), req)
    division = {r["id"]: r["division_id"] for r in studio._rows(ctx, "studio_projects")}  # only the calling app's projects
    return {"projects": [{**p, "divisionId": division[p["id"]]} for p in out["projects"] if p["id"] in division]}


def _via(fn):
    return lambda ctx, req: fn(_sctx(ctx), req)


# ---- tasks
def task_add(ctx, req: dict) -> dict:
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
               "needs_decomposition": t["needs_decomposition"], "reviewer_id": reviewer} | rec
    rec.setdefault("review_status", "none")
    row = projects.task_add(p.ctx, {**req, "record": {k: v for k, v in rec.items() if k != "review_status"}})["task"]
    row = {**row, "review_status": "none", "attempts": row.get("attempts") or "0"}
    projects._put(p.ctx, p.id, "Backlog", row)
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
    if row["status"] == "done" and row.get("review_status") in ("", "none"):
        row = {**row, "review_status": "pending"}
        projects._put(p.ctx, p.id, "Backlog", row)
    return {"task": row}


def task_list(ctx, req: dict) -> dict:
    _actor(ctx, req)
    return projects.tasks(_sctx(ctx), req)


# ---- work log (append only)
def worklog_add(ctx, req: dict) -> dict:
    actor, kind = _actor(ctx, req)
    p = _p(ctx, req)
    task = _own_task(p, req.get("taskId"))
    _need_owner_or_assignee(p, kind, task)
    who = actor if kind == "virtual" else (task["assignee_id"] or actor)
    row = {c: studio._t(req, k, limit=4000) for c, k in (("runtime", "runtime"), ("model", "model"), ("input_versions", "inputVersions"), ("output_ref", "outputRef"),
                                                        ("validation", "validation"), ("retries", "retries"), ("duration_s", "durationS"), ("tokens", "tokens"),
                                                        ("blockers", "blockers"), ("note", "note"), ("outcome", "outcome"), ("summary", "summary"),
                                                        ("harness_ref", "harnessRef"))}
    # who did it (employee), with what (harness and model), what they did, and how it ended: the record a workflow is improved from
    row["runtime"] = studio._one_of(row["runtime"] or studio._t(req, "runtime", required=True), studio.RUNTIMES, "runtime")
    row["outcome"] = studio._one_of(row["outcome"] or studio._t(req, "outcome", required=True), OUTCOMES, "outcome")
    attempt = 1 + sum(1 for r in p.rows("WorkLog") if r["task_id"] == task["id"])
    row |= {"id": projects._next(p.ctx, p.id, "WL", "WorkLog"), "task_id": task["id"], "employee_id": who, "at": str(int(ctx.now())), "attempt": str(attempt)}
    p.put("WorkLog", row)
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
    row = {"id": projects._next(p.ctx, p.id, "RV", "Reviews"), "task_id": task["id"] if task else "", "artifact_path": studio._t(req, "artifactPath"),
           "version": studio._t(req, "version"), "reviewer_id": actor, "verdict": verdict, "notes": studio._t(req, "notes", limit=8000), "at": str(int(ctx.now()))}
    p.put("Reviews", row)
    if task:
        tab = "Backlog" if p.find("Backlog", task["id"]) else "Archive"
        projects._put(p.ctx, p.id, tab, {**task, "review_status": verdict})
    return {"review": row, "reviewStatus": verdict if task else None}


# ---- artifacts: files in a Git repository inside the project folder
def _git(root: Path, *args: str) -> str:
    if not shutil.which("git"):
        raise ChakraError("git_unavailable", "Git is required to save versioned artifacts and was not found on the PATH")
    r = subprocess.run(["git", "-c", "user.name=Chakra Studio", "-c", "user.email=studio@chakra.local", "-C", str(root), *args],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    if r.returncode:
        raise ChakraError("runtime_error", f"git {args[0]} failed")
    return r.stdout


def _artifact(ctx, p: projects.P, path) -> tuple[Path, Path, str]:
    if not isinstance(path, str) or not path.strip():
        raise ChakraError("validation_failed", "path is required")
    root = (studio.studio_root(ctx) / "projects" / p.id / "artifacts").resolve()
    full = (root / path).resolve()
    if root not in full.parents:
        raise ChakraError("validation_failed", "path must stay inside the project's artifacts folder")
    return root, full, full.relative_to(root).as_posix()


def artifact_save(ctx, req: dict) -> dict:
    _, kind = _actor(ctx, req)
    p = _p(ctx, req)
    if kind != "owner":
        _need_owner_or_assignee(p, kind, _own_task(p, req.get("taskId")))
    reason = studio._t(req, "reason", required=True, limit=500)
    content = req.get("content")
    if not isinstance(content, str):
        raise ChakraError("validation_failed", "content must be text")
    root, full, rel = _artifact(ctx, p, req.get("path"))
    if not shutil.which("git"):
        raise ChakraError("git_unavailable", "Git is required to save versioned artifacts and was not found on the PATH")
    root.mkdir(parents=True, exist_ok=True)
    if not (root / ".git").exists():
        _git(root, "init", "-q")
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8", newline="\n")
    _git(root, "add", "--", rel)
    if _git(root, "status", "--porcelain", "--", rel).strip():
        _git(root, "commit", "-q", "-m", f"{rel}: {reason}", "--", rel)
    versions = _history(root, rel)
    return {"path": rel, "version": len(versions), "commit": versions[0]["commit"] if versions else ""}


def _history(root: Path, rel: str) -> list[dict]:
    out = _git(root, "log", "--follow", "--format=%H%x1f%s%x1f%aI", "--", rel) if (root / ".git").exists() else ""
    rows = [x.split("\x1f") for x in out.splitlines() if x]
    n = len(rows)
    return [{"version": n - i, "commit": h, "reason": s.split(": ", 1)[-1], "at": at} for i, (h, s, at) in enumerate(rows)]


def artifact_history(ctx, req: dict) -> dict:
    _actor(ctx, req)
    root, _, rel = _artifact(ctx, _p(ctx, req, write=False), req.get("path"))
    return {"path": rel, "versions": _history(root, rel)}


def artifact_read(ctx, req: dict) -> dict:
    _actor(ctx, req)
    root, full, rel = _artifact(ctx, _p(ctx, req, write=False), req.get("path"))
    version = req.get("version")
    if version is None:
        if not full.is_file():
            raise ChakraError("not_found", f"no artifact '{rel}'")
        return {"path": rel, "content": full.read_text("utf-8")}
    match = next((v for v in _history(root, rel) if str(v["version"]) == str(version)), None)
    if not match:
        raise ChakraError("not_found", f"no version {version} of '{rel}'")
    return {"path": rel, "version": match["version"], "content": _git(root, "show", f"{match['commit']}:{rel}")}


def artifact_list(ctx, req: dict) -> dict:
    """Task outputs of the project; with approvedOnly, only those whose task was approved (done is not approved)."""
    _actor(ctx, req)
    p = _p(ctx, req, write=False)
    items = [{"taskId": t["id"], "title": t["title"], "outputRef": t["output_ref"], "status": t["status"], "reviewStatus": t.get("review_status") or "none"}
             for t in [*p.rows("Backlog"), *p.rows("Archive")] if t.get("output_ref")]
    return {"artifacts": [i for i in items if not req.get("approvedOnly") or i["reviewStatus"] == "approved"]}


COMMANDS = {
    ("studio", "project-create"): project_create, ("studio", "project-prepare"): project_prepare, ("studio", "project-show"): project_show,
    ("studio", "project-list"): project_list, ("studio", "project-update"): _via(projects.update), ("studio", "project-sync"): _via(projects.sync),
    ("studio", "sprint-list"): _via(projects.sprints), ("studio", "sprint-create"): _via(projects.sprint_create), ("studio", "sprint-update"): _via(projects.sprint_update),
    ("studio", "sprint-start"): _via(projects.sprint_start), ("studio", "sprint-close"): _via(projects.sprint_close),
    ("studio", "task-add"): task_add, ("studio", "task-update"): task_update, ("studio", "task-list"): task_list,
    ("studio", "task-plan"): _via(projects.task_plan), ("studio", "task-unplan"): _via(projects.task_unplan),
    ("studio", "worklog-add"): worklog_add, ("studio", "worklog-report"): worklog_report, ("studio", "worklog-list"): worklog_list,
    ("studio", "worklog-update"): worklog_immutable, ("studio", "worklog-delete"): worklog_immutable,
    ("studio", "review-add"): review_add,
    ("studio", "artifact-save"): artifact_save, ("studio", "artifact-history"): artifact_history, ("studio", "artifact-read"): artifact_read,
    ("studio", "artifact-list"): artifact_list,
}
