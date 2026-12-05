"""Workflows: an ordered list of task templates with dependencies, so a division can start a whole project from one.

A division has as many workflows as it has ways of working (for KathaSutra's plot: write it from an approved idea, or port an
existing story into the plot structure). `project-start` turns one workflow into a studio project: every step becomes a backlog
task assigned to the division's employee for that role, the dependencies are wired, and the first sprint is started.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from . import projects, studio, studioprojects, writes
from .errors import ChakraError


MAX_INPUT = 25000  # a task's text field holds 30,000 characters; the rest is the template's own text


def _steps(ctx, req: dict, app: str) -> list[dict]:
    raw = req.get("steps")
    steps = json.loads(raw) if isinstance(raw, str) and raw.strip() else raw
    if not isinstance(steps, list) or not steps:
        raise ChakraError("validation_failed", "steps must be a non-empty list")
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    seen, out = set(), []
    for s in steps:
        key, tid = str(s.get("key", "")).strip(), s.get("taskTemplateId")
        if not key or key in seen:
            raise ChakraError("validation_failed", f"step key '{key}' is missing or repeated")
        if tid not in templates:
            raise ChakraError("not_found", f"step '{key}': no task template '{tid}'")
        role = roles.get(templates[tid]["role_template_id"])
        if not role or role["app"] != app:
            raise ChakraError("validation_failed", f"step '{key}': its task template belongs to another app")
        deps = [str(d) for d in s.get("dependsOn", [])]
        if any(d not in seen for d in deps):
            raise ChakraError("validation_failed", f"step '{key}' depends on a step that does not come before it")
        seen.add(key)
        out.append({"key": key, "taskTemplateId": tid, "dependsOn": deps, **{k: str(s[k]) for k in ("title", "note") if s.get(k)}})
    return out


def _save(ctx, req: dict, rec: dict) -> dict:
    if "status" in req:
        rec["status"] = studio._one_of(studio._t(req, "status"), ("active", "inactive"), "status")
    for col, key in (("name", "name"), ("section", "section"), ("description", "description"), ("input_spec", "inputSpec")):
        if key in req:
            rec[col] = studio._t(req, key)
    if "app" in req:
        rec["app"] = studio._one_of(studio._t(req, "app", required=True), studio.APPS, "app")
    if "steps" in req or not rec["steps"]:
        rec["steps"] = json.dumps(_steps(ctx, req, rec["app"]))
    if not rec["name"]:
        raise ChakraError("validation_failed", "name is required")
    studio._store_no_commit(ctx, ctx.registry.get("workflows"), rec)
    ctx.db.commit()
    return rec


def workflow_add(ctx, req: dict) -> dict:
    content = ctx.registry.get("workflows")
    rec = {c: "" for c in content.columns} | {"id": writes.next_id(ctx.db, content), "status": "active"}
    return {"workflow": _save(ctx, req, rec)}


def workflow_update(ctx, req: dict) -> dict:
    return {"workflow": _save(ctx, req, dict(studio._get(ctx, "workflows", req.get("workflowId"), "workflow")))}


def workflow_list(ctx, req: dict) -> dict:
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}

    def step(s: dict) -> dict:  # the step as stored, plus what a screen shows: the task's title and the role that does it
        t = templates.get(s["taskTemplateId"], {})
        return s | {"title": t.get("title", ""), "roleTemplateId": t.get("role_template_id", ""), "role": roles.get(t.get("role_template_id"), {}).get("name", "")}
    return {"items": [w | {"steps": [step(s) for s in json.loads(w["steps"] or "[]")]} for w in studio._rows(ctx, "workflows") if not req.get("app") or w["app"] == req["app"]]}


def project_start(ctx, req: dict) -> dict:
    """Create a project for a division from a workflow, with every task assigned and ordered, and its first sprint running."""
    div = studio._get(ctx, "divisions", req.get("divisionId"), "division")
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    if wf["app"] != div["app"] or wf["status"] != "active":
        raise ChakraError("validation_failed", f"workflow '{wf['name']}' is not an active workflow of {div['app']}")
    if wf["section"] and wf["section"].lower() != studio.division_section(ctx, div).lower():
        raise ChakraError("validation_failed", f"workflow '{wf['name']}' is for the {wf['section']} section, not this division's")
    steps = json.loads(wf["steps"])
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    team = studio.team_of(ctx, div)  # the division's own people, then the app's directors and the section head
    who = {}
    for s in steps:  # every step needs a person before anything is created
        role = templates[s["taskTemplateId"]]["role_template_id"]
        e = next((e for e in team if e["role_template_id"] == role), None)
        if e is None:
            raise ChakraError("validation_failed", f"step '{s['key']}': the division has no active employee for role {role}")
        who[s["key"]] = e
    inputs = req.get("inputs")
    brief = inputs if isinstance(inputs, str) else json.dumps(inputs, ensure_ascii=False) if inputs else ""
    if len(brief) > MAX_INPUT:
        raise ChakraError("validation_failed", f"the input is {len(brief):,} characters; a task can carry at most {MAX_INPUT:,}. Split the story and start a project per part")
    genre = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")["name"]
    made = studioprojects.project_create(ctx, {**req, "name": studio._t(req, "name", required=True, limit=80), "divisionId": div["id"]})
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": made["projectId"]}
    start = date.today()
    sprint = studioprojects._via(projects.sprint_create)(ctx, base | {"name": "Sprint 1", "start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat(), "goal": wf["name"]})["sprint"]
    ids: dict[str, str] = {}
    for s in steps:
        t = templates[s["taskTemplateId"]]
        record = {"assignee_id": who[s["key"]]["id"], "depends_on": [ids[d] for d in s["dependsOn"]], "inputs": "\n\n".join(x for x in (t["input_spec"], s.get("note", ""), f"Genre: {genre}", f"Project input:\n{brief}" if brief and not s["dependsOn"] else "") if x),
                  **({"title": s["title"]} if s.get("title") else {})}
        ids[s["key"]] = studioprojects.task_add(ctx, base | {"fromTemplateId": t["id"], "record": record})["task"]["id"]
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": list(ids.values())})
    studioprojects._via(projects.sprint_start)(ctx, base | {"sprintId": sprint["id"]})
    return {"projectId": made["projectId"], "workbook": made["workbook"], "sprintId": sprint["id"], "tasks": ids}


COMMANDS = {
    ("studio", "workflow-add"): workflow_add, ("studio", "workflow-update"): workflow_update, ("studio", "workflow-list"): workflow_list,
    ("studio", "project-start"): project_start,
}
