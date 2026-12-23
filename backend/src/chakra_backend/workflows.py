"""Workflows: an ordered list of task templates with dependencies, so a division can start a whole project from one.

A division has as many workflows as it has ways of working (for KathaSutra's plot: write it from an approved idea, or port an
existing story into the plot structure). `project-start` turns one workflow into a studio project: every step becomes a backlog
task assigned to the division's employee for that role, the dependencies are wired, and the first sprint is started.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import date, timedelta

from . import evolve, kickoff, planning, projects, reviewpoints, story, studio, studioprojects, vfs, writes
from .errors import ChakraError


BRAINSTORM = "brainstorm"
KINDS = ("generate", "import", BRAINSTORM, "audit", "feedback", "other")
MAX_INPUT = 18000  # a task field holds studioprojects.MAX_FIELD (20,000); the rest is the template's own text


def _steps(ctx, req: dict, app: str) -> list[dict]:
    raw = req.get("steps")
    steps = json.loads(raw) if isinstance(raw, str) and raw.strip() else raw
    if not isinstance(steps, list) or not steps:
        raise ChakraError("validation_failed", "steps must be a non-empty list")
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    seen, out = set(), []
    for s in steps:
        if not isinstance(s, dict):
            raise ChakraError("validation_failed", "each step must be an object")
        key, tid = str(s.get("key", "")).strip(), s.get("taskTemplateId")
        if not key or key in seen:
            raise ChakraError("validation_failed", f"step key '{key}' is missing or repeated")
        if tid not in templates:
            raise ChakraError("not_found", f"step '{key}': no task template '{tid}'")
        role = roles.get(templates[tid]["role_template_id"])
        if not role or role["app"] != app:
            raise ChakraError("validation_failed", f"step '{key}': its task template belongs to another app")
        assignee = studio._t(s, "assigneeId", limit=80)
        if assignee:
            employee = studio.active_employee(ctx, assignee)
            if employee["app"] != app or employee["role_template_id"] != role["id"]:
                raise ChakraError("validation_failed", f"step '{key}': the assignee must have the task's AI role in {app}")
        deps = [str(d) for d in s.get("dependsOn", [])]
        if any(d not in seen for d in deps):
            raise ChakraError("validation_failed", f"step '{key}' depends on a step that does not come before it")
        seen.add(key)
        out.append({"key": key, "taskTemplateId": tid, "dependsOn": deps, **{k: str(s[k]) for k in ("title", "note", "stage", "objective", "output", "sheet", "template") if s.get(k)},
                    **({"assigneeId": assignee} if assignee else {}),
                    **({"covers": [str(c) for c in s["covers"]]} if s.get("covers") else {})})  # covers: tasks this step does as well
    return out


def _save(ctx, req: dict, rec: dict) -> dict:
    if "status" in req:
        rec["status"] = studio._one_of(studio._t(req, "status"), ("active", "inactive"), "status")
    for col, key in (("name", "name"), ("section", "section"), ("description", "description"), ("input_spec", "inputSpec")):
        if key in req:
            rec[col] = studio._t(req, key)
    if "kind" in req or not rec.get("kind"):
        rec["kind"] = studio._one_of(studio._t(req, "kind") or "generate", KINDS, "kind")
    old_app = rec["app"]
    if "app" in req:
        rec["app"] = studio._one_of(studio._t(req, "app", required=True), studio.known_apps(ctx), "app")
    if "steps" in req or not rec["steps"] or rec["app"] != old_app:
        rec["steps"] = json.dumps(_steps(ctx, {"steps": req.get("steps", rec["steps"])}, rec["app"]))
    if not rec["name"]:
        raise ChakraError("validation_failed", "name is required")
    studio._store_no_commit(ctx, ctx.registry.get("workflows"), rec)
    ctx.db.commit()
    return rec


def workflow_add(ctx, req: dict) -> dict:
    _edit_by_person(ctx, req)
    content = ctx.registry.get("workflows")
    rec = {c: "" for c in content.columns} | {"id": writes.next_id(ctx.db, content), "status": "active"}
    return {"workflow": _save(ctx, req, rec)}


def workflow_update(ctx, req: dict) -> dict:
    _edit_by_person(ctx, req)
    return {"workflow": _save(ctx, req, dict(studio._get(ctx, "workflows", req.get("workflowId"), "workflow")))}


def _edit_by_person(ctx, req: dict) -> None:
    if studio._gate(ctx, req)[1] != "owner":
        raise ChakraError("forbidden", "a signed-in person manages workflow assignments")


def step_assignee(step: dict, template: dict, team: list[dict]) -> dict | None:
    return next((e for e in team if e["role_template_id"] == template.get("role_template_id")
                 and (not step.get("assigneeId") or e["id"] == step["assigneeId"])), None)


def assign_steps(steps: list[dict], templates: dict, team: list[dict]) -> dict:
    assigned = {}
    for step in steps:
        template = templates.get(step["taskTemplateId"], {})
        employee = step_assignee(step, template, team)
        if employee is None:
            required = step.get("assigneeId") or template.get("role_template_id") or step["taskTemplateId"]
            raise ChakraError("validation_failed", f"step '{step['key']}': no eligible active AI employee for {required}")
        assigned[step["key"]] = employee
    return assigned


def workflow_list(ctx, req: dict) -> dict:
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}

    def step(s: dict) -> dict:  # the step as stored, plus what a screen shows: the task's title and the role that does it
        t = templates.get(s["taskTemplateId"], {})
        return s | {"title": t.get("title", ""), "roleTemplateId": t.get("role_template_id", ""), "role": roles.get(t.get("role_template_id"), {}).get("name", "")}
    return {"items": [w | {"steps": [step(s) for s in json.loads(w["steps"] or "[]")]} for w in studio._rows(ctx, "workflows") if not req.get("app") or w["app"] == req["app"]]}


def workflow_show(ctx, req: dict) -> dict:
    """A workflow step by step: stage, task, who does it (the person of `divisionId` when given), what goes in and out, and what it waits for."""
    studio._gate(ctx, req)
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    skills = {s["id"]: s["name"] for s in studio._rows(ctx, "skills")}
    stages = {s["id"]: s for s in studio._rows(ctx, "stages")}
    division = studio._get(ctx, "divisions", req["divisionId"], "division") if req.get("divisionId") else None
    if division and division["app"] != wf["app"]:
        raise ChakraError("validation_failed", "division and workflow must belong to the same app")
    team = studio.team_of(ctx, division) if division else studio._rows(ctx, "virtual_employees", app=wf["app"], status="active")
    steps = json.loads(wf["steps"] or "[]")
    out = []
    for n, s in enumerate(steps, 1):
        t = templates.get(s["taskTemplateId"], {})
        who = step_assignee(s, t, team) if division or s.get("assigneeId") else None
        role = roles.get(t.get("role_template_id"), {})
        st = s.get("stage") or next(iter(studio._split(t.get("stage", ""))), "")
        out.append({"order": n, "key": s["key"], "title": s.get("title") or t.get("title", ""), "taskTemplateId": s["taskTemplateId"], "dependsOn": s["dependsOn"], "note": s.get("note", ""),
                    "taskOverrides": {key: s[key] for key in ("title", "objective", "output", "covers") if key in s},
                    "stageId": st, "stage": stages.get(st, {}).get("name", ""), "sheet": s.get("sheet", ""), "template": s.get("template", ""), "role": role.get("name", ""), "level": role.get("level", ""), "team": role.get("department", ""),
                    "assigneeId": s.get("assigneeId", ""), "who": {"id": who["id"], "name": who["name"]} if who else None, "objective": s.get("objective") or t.get("objective", ""), "input": t.get("input_spec", ""), "output": s.get("output") or t.get("output_schema", ""),
                    "acceptance": t.get("acceptance", ""), "skills": [skills[i] for i in studio._split(t.get("skill_ids", "")) if i in skills]})
    used = {s["stageId"] for s in out}
    return {"workflow": {k: wf[k] for k in ("id", "name", "section", "description", "input_spec")} | {"kind": wf.get("kind") or "generate"},
            "stages": [{"id": i, "name": x["name"], "position": int(x["position"] or 0), "description": x["description"], "output": x["output"]} for i, x in sorted(stages.items(), key=lambda kv: int(kv[1]["position"] or 0)) if i in used],
            "steps": out}


def studio_map(ctx, req: dict) -> dict:
    """The studio at a glance, per app and section (for a workflow view): the stages in order, the workflows with their step counts per stage and per kind
    of step (work, QA, audit, fix), and the divisions that do the work. `{app?}`: one app, else every app the caller may see."""
    studio._gate(ctx, req)
    apps = [studio._one_of(req["app"], studio.known_apps(ctx), "app")] if req.get("app") else [a for a in studio.known_apps(ctx) if getattr(ctx, "scope", None) in (None, a)]
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    packs = {g["id"]: g["name"] for g in studio._rows(ctx, "genre_packs")}
    stages = {s["id"]: s for s in studio._rows(ctx, "stages") if s["status"] != "retired"}
    emps = [e for e in studio._rows(ctx, "virtual_employees") if e["status"] == "active"]
    out = []
    names_of = studio.app_names(ctx)
    for app in apps:
        divs = [d for d in studio._rows(ctx, "divisions") if d["app"] == app and d["status"] == "active"]
        names = {x for x in [s["section"] for s in stages.values() if s["app"] == app] + [w["section"] for w in studio._rows(ctx, "workflows") if w["app"] == app and w["section"]]
                 + [studio.division_section(ctx, d) for d in divs] if x}
        sections = []
        for sec in sorted(names, key=lambda n: (n == "HR", n.lower())):
            st = sorted((s for s in stages.values() if s["app"] == app and s["section"].lower() == sec.lower()), key=lambda s: int(s["position"] or 0))
            wfs = []
            for w in (w for w in studio._rows(ctx, "workflows") if w["app"] == app and w["status"] == "active" and w["section"].lower() == sec.lower()):
                steps = json.loads(w["steps"] or "[]")
                by_stage: dict[str, int] = {}
                kinds: dict[str, int] = {}
                for s in steps:
                    t = templates.get(s["taskTemplateId"], {})
                    sid = s.get("stage") or next(iter(studio._split(t.get("stage", ""))), "")
                    by_stage[sid] = by_stage.get(sid, 0) + 1
                    kinds[t.get("kind") or "work"] = kinds.get(t.get("kind") or "work", 0) + 1
                wfs.append({"id": w["id"], "name": w["name"], "kind": w.get("kind") or "generate", "description": w["description"], "input": w["input_spec"], "steps": len(steps), "kinds": kinds,
                            "stages": [{"id": i, "name": stages[i]["name"] if i in stages else "", "steps": n} for i, n in by_stage.items()]})
            ds = [{"id": d["id"], "name": d["name"], "genre": packs.get(d["genre_pack_id"], ""), "people": sum(e["division_id"] == d["id"] for e in emps)}
                  for d in divs if studio.division_section(ctx, d).lower() == sec.lower()]
            shared = [{"id": e["id"], "name": e["name"], "level": e["level"]} for e in emps if e["app"] == app and not e["division_id"] and (e["level"] == "director" or e["section"].lower() == sec.lower())]
            sections.append({"section": sec, "stages": [{"id": s["id"], "position": int(s["position"] or 0), "name": s["name"], "description": s["description"], "output": s["output"]} for s in st],
                             "workflows": wfs, "divisions": ds, "leaders": shared})
        out.append({"app": app, "name": names_of.get(app, app), "sections": sections})
    return {"apps": out}


def overrides(s: dict) -> dict:
    """What a step says in place of its task template."""
    return {col: s[key] for key, col in (("title", "title"), ("stage", "stage"), ("objective", "objective"), ("output", "output_schema")) if s.get(key)}


def _make_tasks(ctx, base: dict, steps: list[dict], templates: dict, who: dict, team: list[dict], settings: dict, brief: str, inputs, extra: dict | None = None, earlier: list[str] = (), *, brainstorm_workflow_id: str = "", plans_later: bool = False,
                resume_key: str = "") -> tuple[dict, list[str]]:
    """The tasks of a workflow's steps, in order; each team (department) of each stage plans and agrees before its first
    task. Returns (step key -> task id, every task made, plans included)."""
    def part(s: dict) -> tuple[str, str] | None:
        t = templates[s["taskTemplateId"]]
        if plans_later or brainstorm_workflow_id or "deterministic" in t["runtimes"].split(";"):
            return None
        return s.get("stage") or next(iter(studio._split(t["stage"])), ""), who[s["key"]]["department"]

    ids: dict[str, str] = {}
    made: list[str] = []
    plans: dict[tuple, list[str]] = {}
    existing = {}
    if resume_key and extra and extra.get("item_id"):
        p = studioprojects._p(ctx, base, manager=True)
        existing = {t["workflow_step_key"]: t["id"] for t in p.rows("Backlog") if t.get("item_id") == extra["item_id"] and t.get("workflow_step_key")}
    for s in steps:
        resume_step = f"{resume_key}:{s['key']}" if resume_key else ""
        if resume_step and resume_step in existing:
            ids[s["key"]] = existing[resume_step]
            made.append(ids[s["key"]])
            continue
        group = part(s)
        if group and group not in plans:
            mine = [x for x in steps if part(x) == group]
            doing = [(templates[x["taskTemplateId"]] | overrides(x), who[x["key"]]) for x in mine]
            before = [*(ids[d] for x in mine for d in x["dependsOn"] if d in ids), *earlier]
            added, plans[group] = planning.team_plan(ctx, base, team, group[1], group[0], doing, list(dict.fromkeys(before)), brief, settings)
            made += added
        t = templates[s["taskTemplateId"]]
        record = {"assignee_id": who[s["key"]]["id"], "depends_on": [*(plans[group] if group else []), *(ids[d] for d in s["dependsOn"]), *(() if s["dependsOn"] else earlier)],
                  "inputs": "\n\n".join(x for x in inputs(s) if x), **(extra or {}), **overrides(s),
                  **({"review_sheet": s["sheet"]} if s.get("sheet") else {})}  # the step names the questionnaire its output is reviewed with
        if s.get("template"):  # the output's fixed structure (a `template` policy row) goes into the task's output description
            record["output_template"] = s["template"]
            record["output_schema"] = evolve.with_template(ctx, record.get("output_schema") or t.get("output_schema", ""), s["template"], s["key"], base.get("projectId"))
        if brainstorm_workflow_id:
            record |= {"brainstorm_workflow_id": brainstorm_workflow_id, "workflow_step_key": s["key"]}
        if resume_step:
            record["workflow_step_key"] = resume_step
        ids[s["key"]] = studioprojects.task_add(ctx, base | {"fromTemplateId": t["id"], "record": record})["task"]["id"]
        made.append(ids[s["key"]])
    return ids, made


def workflow_run(ctx, req: dict) -> dict:
    from . import dhiproduct

    pending = dhiproduct.request(ctx, 'workflow-run', req)
    return pending if pending is not None else _workflow_run(ctx, req)


def _workflow_run(ctx, req: dict, *, protect=None) -> dict:
    """`{projectId, workflowId, itemId, after?}`: build one story with the product's workflow, in the project that holds it.
    `after` lists stories whose tasks must all finish first (integration waits for the tracks it joins).
    With `inputs` (the text) instead of `itemId`: an import into a project that has no result yet."""
    p = studioprojects._p(ctx, req, manager=True)
    if not req.get("itemId") and req.get("inputs"):
        return _import_into(ctx, req, p, protect=protect)
    item = p.need("Items", req.get("itemId"), "story")
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    brainstorm = wf.get("kind") == BRAINSTORM
    if not brainstorm and item["status"] not in ("draft", "ready"):
        raise ChakraError("validation_failed", f"story {item['id']} is already {item['status']}")
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    if wf["app"] != div["app"] or wf["status"] != "active":
        raise ChakraError("validation_failed", f"workflow '{wf['name']}' is not an active workflow of {div['app']}")
    steps = json.loads(wf["steps"])
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    members = {m["employee_id"] for m in p.pm}
    team = [e for e in studio.team_of(ctx, div) if e["id"] in members]
    who = assign_steps(steps, templates, team)
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    brief = "\n".join(x for x in (f"Story: {item['title']}", item["description"], f"Accepted when: {item['acceptance']}" if item["acceptance"] else "") if x)
    earlier: list[str] = []
    for other in req.get("after") or []:
        theirs = [t["id"] for t in [*p.rows("Backlog"), *p.rows("Archive")] if t.get("item_id") == other]
        if other == item["id"] or not theirs:
            raise ChakraError("validation_failed", f"after: story '{other}' has no work to wait for")
        earlier += theirs
    ids, made = _make_tasks(ctx, base, steps, templates, who, team, planning.workflow_settings(ctx, wf["id"]), brief,
                            lambda s: (templates[s["taskTemplateId"]]["input_spec"], s.get("note", ""), brief if not s["dependsOn"] else ""), {"item_id": item["id"]},
                            earlier=earlier, brainstorm_workflow_id=wf["id"] if brainstorm else "")
    if not brainstorm:  # what was delivered is compared with what was planned before the story can close
        made.append(planning.check_story(ctx, p, base, item, {who[s["key"]]["id"] for s in steps}, list(made)))
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": made})
    if not brainstorm:
        p.put("Items", item | {"status": "approved"})
    return {"tasks": ids, "allTasks": made}


def repo_work(ctx, req: dict) -> dict:
    from . import dhiproduct

    pending = dhiproduct.request(ctx, 'repo-work', req)
    return pending if pending is not None else _repo_work(ctx, req)


def _repo_work(ctx, req: dict, *, protect=None) -> dict:
    """`{projectId?, name, divisionId, workflowId, title, description?, productOwnerId?}`: one piece of work on a repository, as a story in the repository's own
    project. With no `projectId` the project of that `name` in the division is taken, or made: the caller keeps the returned id, so renaming
    either the repository or the project keeps them together."""
    studio._owner(ctx, req)
    title = studio._t(req, "title", required=True, limit=200)
    div = studio._get(ctx, "divisions", req.get("divisionId"), "division")
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    if wf["app"] != div["app"] or wf["status"] != "active":
        raise ChakraError("validation_failed", f"workflow '{wf['name']}' is not an active workflow of {div['app']}")
    base = {k: req[k] for k in ("appId", "actorId") if k in req}
    pid, made = str(req.get("projectId") or ""), False
    if not pid:
        name = studio._t(req, "name", required=True, limit=80)
        pid = next((r["id"] for r in studio._rows(ctx, "studio_projects") if r["name"].strip().lower() == name.lower() and r["division_id"] == div["id"]), "")
        if not pid:
            pid, made = studioprojects.project_create(ctx, base | {"name": name, "divisionId": div["id"], "productOwnerId": req.get("productOwnerId")})["projectId"], True
    base["projectId"] = pid
    try:
        p = studioprojects._p(ctx, base, manager=True)
        if not any(s["status"] == "active" for s in p.rows("Sprints")):  # tasks run from a sprint
            start = date.today()
            sprint = studioprojects._via(projects.sprint_create)(ctx, base | {"name": "Work", "start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat(), "goal": title})["sprint"]
            studioprojects._via(projects.sprint_start)(ctx, base | {"sprintId": sprint["id"]})
        description = studio._t(req, "description", limit=MAX_INPUT)
        if protect:
            description = protect(pid, description)
        story_id = studioprojects.item_save(dataclasses.replace(ctx, space=studioprojects.STUDIO),
                                            base | {"title": title, "description": description})["item"]["id"]
        run = _workflow_run(ctx, base | {"workflowId": wf["id"], "itemId": story_id})
    except BaseException:  # a project made for this call must not be left half set up
        if made:
            studioprojects.discard(ctx, pid)
        raise
    return {"projectId": pid, "storyId": story_id, "tasks": run["allTasks"]}


def _import_into(ctx, req: dict, p, *, protect=None) -> dict:
    """The import workflow's tasks join the project; the tasks that were waiting to write a plot of their own leave the sprint (they are kept)."""
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    if wf["app"] != div["app"] or wf["status"] != "active" or wf.get("kind") != "import":
        raise ChakraError("validation_failed", f"workflow '{wf['name']}' is not an active import workflow of {div['app']}")
    tasks = [*p.rows("Archive"), *p.rows("Backlog")]
    if any(t["status"] != "todo" for t in tasks):
        raise ChakraError("validation_failed", "this project already has work in it; import into a new project")
    brief = req["inputs"] if isinstance(req["inputs"], str) else json.dumps(req["inputs"], ensure_ascii=False)
    if len(brief) > MAX_INPUT:
        raise ChakraError("validation_failed", f"the input is {len(brief):,} characters; a task can carry at most {MAX_INPUT:,}. Split the story and import a part at a time")
    steps = json.loads(wf["steps"])
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    team = studio.team_of(ctx, div)
    who = assign_steps(steps, templates, team)
    if protect:
        brief = protect(p.id, brief)
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    genre = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")["name"]
    ids, made = _make_tasks(ctx, base, steps, templates, who, team, planning.workflow_settings(ctx, wf["id"]), brief, lambda s: (
        templates[s["taskTemplateId"]]["input_spec"], s.get("note", ""), f"Genre: {genre}", f"Project input:\n{brief}" if not s["dependsOn"] else ""))
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        waiting = [t["id"] for t in tasks if t.get("sprint_id") == sprint["id"]]
        if waiting:
            studioprojects._via(projects.task_unplan)(ctx, base | {"taskIds": waiting})
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": made})
    return {"tasks": ids, "allTasks": made}


def project_start(ctx, req: dict, *, research_link=None) -> dict:
    from . import dhiproduct

    pending = dhiproduct.request(ctx, 'project-start', req, research_link=research_link)
    return pending if pending is not None else _project_start(ctx, req)


def _project_start(ctx, req: dict, *, protect=None) -> dict:
    """Create a project for a division from a workflow, with every task assigned and ordered, and its first sprint running."""
    div = studio._get(ctx, "divisions", req.get("divisionId"), "division")
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    if wf["app"] != div["app"] or wf["status"] != "active":
        raise ChakraError("validation_failed", f"workflow '{wf['name']}' is not an active workflow of {div['app']}")
    if wf["section"] and wf["section"].lower() != studio.division_section(ctx, div).lower():
        raise ChakraError("validation_failed", f"workflow '{wf['name']}' is for the {wf['section']} section, not this division's")
    steps = json.loads(wf["steps"])
    plan_first = planning.workflow_settings(ctx, wf["id"])
    tale = None
    brainstorm = wf.get("kind") == BRAINSTORM
    if req.get("storyId"):
        tale = story._load(ctx, div["app"], req["storyId"])
    if tale and not brainstorm:  # production builds the setup first, then each part
        steps = story.setup_steps(ctx, wf)
        keys = {s["key"] for s in steps}
        steps = [s | {"dependsOn": [d for d in s["dependsOn"] if d in keys]} for s in steps]
        if not steps:
            raise ChakraError("validation_failed", f"the {wf['section']} section cannot yet be built part by part")
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    team = studio.team_of(ctx, div)  # the division's own people, then the app's directors and the section head
    who = assign_steps(steps, templates, team)
    inputs = req.get("inputs")
    if isinstance(inputs, dict) and not any(str(v or "").strip() for v in inputs.values()):
        inputs = ""  # an app sends its empty fields; the team must not read them as material that is missing
    brief = inputs if isinstance(inputs, str) else json.dumps(inputs, ensure_ascii=False) if inputs else ""
    if len(brief) > MAX_INPUT:
        raise ChakraError("validation_failed", f"the input is {len(brief):,} characters; a task can carry at most {MAX_INPUT:,}. Split the story and start a project per part")
    genre = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")["name"]
    plan = planning.rule(ctx, wf["section"])  # Policy `planning` in Samanvaya: whether this section plans a backlog first, and what to say when no input was given
    submitted_brief = bool(brief.strip())
    if not submitted_brief and not tale and plan.get("brief") and wf.get("kind") in ("", "generate"):
        brief = plan["brief"].format(genre=genre)
    made = studioprojects.project_create(ctx, {**req, "name": studio._t(req, "name", required=True, limit=80), "divisionId": div["id"]})
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": made["projectId"]}
    # a plot is planned first (brainstorm, milestones, epics, stories); its teams plan sprint by sprint after that
    staged = (bool(plan.get("backlog")) and wf.get("kind") in ("", "generate") and not tale
              and len({s.get("stage") or templates[s["taskTemplateId"]].get("stage", "") for s in steps}) > 1)
    try:
        tale_context = story.overview(tale) if tale else ""
        if protect:
            if submitted_brief:
                brief = protect(base["projectId"], brief)
            tale_context = protect(base["projectId"], tale_context)
        start = date.today()
        sprint = studioprojects._via(projects.sprint_create)(ctx, base | {"name": "Planning" if staged else "Sprint 1", "start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat(), "goal": wf["name"]})["sprint"]
        ids, new_tasks = _make_tasks(ctx, base, steps, templates, who, team, plan_first, brief, lambda s: (
            templates[s["taskTemplateId"]]["input_spec"], s.get("note", ""), f"Genre: {genre}", f"Project input:\n{brief}" if brief and not s["dependsOn"] else "",
            tale_context if not s["dependsOn"] else ""), brainstorm_workflow_id=wf["id"] if brainstorm else "", plans_later=staged)
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": new_tasks})
        studioprojects._via(projects.sprint_start)(ctx, base | {"sprintId": sprint["id"]})
        if staged:
            kickoff.begin(ctx, base, genre, brief)
        if tale and not brainstorm:
            vfs.write_json(ctx, f"projects/{made['projectId']}/story.json", {"storyId": tale["id"], "workflowId": wf["id"], "setup": list(ids.values()), "parts": []})
    except BaseException:  # a half-made project would keep the name and hold orphan tasks
        studioprojects.discard(ctx, made["projectId"])
        raise
    if req.get("reviewAfter"):  # stages after which the owner also reviews (default: only at the end)
        reviewpoints.set_points(ctx, base | {"stages": req["reviewAfter"]})
    return {"projectId": made["projectId"], "sprintId": sprint["id"], "tasks": ids}


def workflow_start_status(ctx, req: dict) -> dict:
    from . import dhiproduct

    return dhiproduct.status(ctx, req)


COMMANDS = {
    ("studio", "workflow-start-status"): workflow_start_status,
    ("studio", "studio-map"): studio_map,
    ("studio", "workflow-add"): workflow_add, ("studio", "workflow-update"): workflow_update, ("studio", "workflow-list"): workflow_list, ("studio", "workflow-show"): workflow_show,
    ("studio", "project-start"): project_start, ("studio", "workflow-run"): workflow_run, ("studio", "repo-work"): repo_work,
}
