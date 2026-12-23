"""A Dhi workflow runs as tasks of a Riddhi project, tracked in Yojana, where everything said and made can be read.

Samanvaya defines the workflow (its steps, who does each, which steps only a person can do). The CEO creates the section's common project
(`DHI-STRATEGY` and so on, or a project of a product) when there is none; a run adds one task per step to its sprint. Milestones, epics and stories
are made by the employees, never by the run. Every answer is saved as a file of its task (minutes as `minutes.md`), under the name of who
wrote it. An employee may create milestones, epics, stories and tasks with a `work` block (employeework.py, checked against its role); the run carries
those tasks out too, and reviews and audits wait for them. The review is not done until every added task has a `verify` by someone else. The company data given to advisors is not copied into the project.

The AI steps are run here, one after another, until one waits for a person (the owner's permission to start, a review point, the final review). The owner
decides in Dhi or on Telegram (dhireview); the run then goes on. A rejected step is redone with the owner's comment.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date, timedelta
from uuid import uuid4

from . import dhi, dhipeople, dhiproposal, employeework, evolve, handover, harness, kickoff, lmstudio, planning, policy, projects, proposal, studio, studioprojects, workflows
from .errors import ChakraError

KIND = "runs"
MAX_MADE = 60  # tasks employees may add to one run: stops a model that keeps planning
ATTEMPTS = 2  # a step whose work was refused or left out is asked once more
MINUTES = "Dhi minutes"  # the output template whose answer is kept as the minutes of its task


def _base(req: dict) -> dict:
    return {k: req[k] for k in ("appId", "actorId") if k in req}


def project_name(ctx, section: str, product: str = "") -> str:
    """The code name of the project (renamed later in Yojana): the section's own, from Policy `planning`, or one per product."""
    if product.strip():
        return "DHI-" + re.sub(r"[^A-Z0-9]+", "-", product.upper()).strip("-")
    return str(planning.rule(ctx, section).get("project") or f"DHI-{section.upper()}")


def _ceo_creates(ctx, req: dict, div: dict, section: str, suggested: str) -> str:
    """The Virtual CEO creates the project, with `chakra work` or a `work` block. No project, no run: nothing is made in its place."""
    s = studio.studio_ctx(ctx)
    roles = dhipeople._roles(s)
    ceo = next((e for e in studio.team_of(s, div) if roles.get(e["role_template_id"], {}).get("name") == "Virtual CEO"), None)
    if not ceo:
        raise ChakraError("validation_failed", "Dhi has no Virtual CEO to create the project")
    runtime = str(req.get("harness") or "lmstudio")
    persona = dhipeople._persona(s, ceo, roles[ceo["role_template_id"]])
    user = (f"The {section} section has no project yet for this work. Create it. Its usual code name is {suggested}. End your answer with exactly this block, the name yours to change:\n"
            f'```work\n{{"verb":"project-create","name":"{suggested}","section":"{section}"}}\n```')
    env = {"CHAKRA_EMPLOYEE": ceo["id"]} if runtime == "claude" else None
    said: list[str] = []
    for _ in range(ATTEMPTS):
        before = {r["id"] for r in studio._rows(s, "studio_projects")}
        answer = dhi.model_answer(ctx, runtime, str(req.get("model") or ""), persona, "\n\n".join([user, *said]), **({"env": env} if env else {}))
        if not {r["id"] for r in studio._rows(s, "studio_projects")} - before:  # not already created from the command line
            said = [f"Refused: {r}" for r in employeework.act(s, ceo["id"], "", "", answer)]
        if new := [r["id"] for r in studio._rows(s, "studio_projects") if r["id"] not in before]:
            return new[0]
    raise ChakraError("validation_failed", f"{ceo['name']} did not create the project. {' '.join(said)}".strip())


def _sprint(ctx, base: dict, p) -> dict:
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        return sprint
    start = date.today()
    sprint = studioprojects._via(projects.sprint_create)(ctx, base | {"name": "Dhi runs", "start": start.isoformat(), "end": (start + timedelta(days=30)).isoformat(), "goal": "Dhi workflow runs"})["sprint"]
    studioprojects._via(projects.sprint_start)(ctx, base | {"sprintId": sprint["id"]})
    return sprint


def ensure_project(ctx, req: dict, section: str, product: str = "", actor: str = "") -> str:
    """The project of a section (or product): made on first use under its code name. Dhi remembers the id, so a rename in Yojana changes nothing here.
    The Dharma project of the same name is made with it (local, the person who started the run owns it) and the pair is stored, so human tasks have a home."""
    name = project_name(ctx, section, product)
    key = "PROJ-" + re.sub(r"[^A-Z0-9]+", "-", name.upper())
    known = next((r for r in dhi.rows(ctx, "dhiprojects") if r["id"] == key), None)
    if known and any(r["id"] == known["project_id"] for r in studio._rows(ctx, "studio_projects")):
        _pair(ctx, known["project_id"], name, actor)
        return known["project_id"]
    div = next((d for d in studio._rows(ctx, "divisions") if d["app"] == dhipeople.APP and d["status"] == "active" and studio.division_section(ctx, d) == section), None)
    if not div:
        raise ChakraError("validation_failed", f"no Dhi division for the {section} section")
    old = next((r for r in studio._rows(ctx, "studio_projects") if r["name"].strip().lower() == name.lower()), None)
    pid = old["id"] if old else _ceo_creates(ctx, req, div, section, name)
    _pair(ctx, pid, name, actor)
    dhi.save(ctx, "dhiprojects", key, {"project_id": pid, "name": name, "section": section, "product": product}, "run", "project")
    return pid


def _pair(ctx, pid: str, name: str, actor: str) -> None:
    """The Dharma project for the human tasks of a Riddhi project: its stored pair, else one of the same name, else a new local one."""
    sctx, cctx = handover._ctxs(ctx)
    if handover.pair_of(sctx, pid):
        return
    found = next((r for r in projects.dbm.effective_rows(cctx.db, cctx.registry.get("projects")) if projects._is_active(r) and r["name"].strip().lower() == name.lower()), None)
    handover.pair_set(sctx, pid, found["id"] if found else proposal._dharma_project(cctx, name, actor, proposal._default_roles(cctx), []))


def start(ctx, req: dict, wf: dict, question: str, scope: list[str], actor: str, product: str = "", *, approval_id: str = "") -> dict:
    """Make the run: its project (created by the CEO when new) and tasks in Riddhi, and its record in Dhi."""
    section = wf["section"]
    pid = ensure_project(ctx, req, section, product, actor)
    base = _base(req) | {"projectId": pid}
    sc = studioprojects._sctx(ctx)
    p = studioprojects._p(ctx, base, manager=True)
    sprint = _sprint(ctx, base, p)
    p = studioprojects._p(ctx, base, manager=True)
    rid = dhi.next_id(ctx, KIND, "RUN")
    steps = json.loads(wf["steps"])
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    div = next(d for d in studio._rows(ctx, "divisions") if d["id"] == p.row["division_id"])
    who = workflows.assign_steps(steps, templates, studio.team_of(ctx, div))
    ids: dict[str, str] = {}
    for s in steps:
        t = templates[s["taskTemplateId"]]
        rec = {"assignee_id": who[s["key"]]["id"], "depends_on": [ids[d] for d in s["dependsOn"]], "inputs": question[:studioprojects.MAX_FIELD], **workflows.overrides(s)}
        if s.get("sheet"):
            rec["review_sheet"] = s["sheet"]
        if s.get("template"):
            rec["output_template"] = s["template"]
            rec["output_schema"] = evolve.with_template(ctx, rec.get("output_schema") or t["output_schema"], s["template"], project_id=pid)
        ids[s["key"]] = studioprojects.task_add(ctx, base | {"fromTemplateId": t["id"], "record": rec})["task"]["id"]
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": list(ids.values())})
    run = dhi.save(ctx, KIND, rid, {"workflow": wf["name"], "workflow_id": wf["id"], "section": section, "question": question, "scope": scope, "project_id": pid,
                                    "tasks": ids, "outputs": {}, "status": "running", "approval_id": approval_id, "evidence_project": req.get("evidence_project", ""), "recommendation": "", "settings": {k: req[k] for k in ("harness", "model", "web") if k in req}}, actor, "run-start")
    return run


def _deps(t: dict) -> list[str]:
    return [d for d in str(t.get("depends_on") or "").split(";") if d]


def _stage_names(ctx) -> dict[str, str]:
    return {s["id"]: s["name"] for s in studio._rows(ctx, "stages")}


def _final(ctx, steps: list[dict], templates: dict, human: set[str], section: str) -> str:
    """The step whose answer is the recommendation: the last work step of the result stage (Policy `planning`), else the last that is not a review."""
    names, want = _stage_names(ctx), str(planning.rule(ctx, section).get("result_stage") or "")
    work = [x for x in steps if x["key"] not in human and templates[x["taskTemplateId"]]["kind"] not in {"review", "audit"}]
    staged = [x for x in work if names.get(x.get("stage") or next(iter(studio._split(templates[x["taskTemplateId"]]["stage"])), "")) == want]
    return (staged or work or steps)[-1]["key"]


def advance(ctx, rid: str, req: dict) -> dict:
    """Advance a run from one service, reviewer or recovery process at a time."""
    if harness.background():  # stays ready; a person runs it from the notifications
        return {"run": {"id": rid, "status": "running"}}
    db = dhi.db(ctx)
    token = uuid4().hex
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS advisory_run_leases (run_id TEXT PRIMARY KEY, token TEXT NOT NULL, expires_at REAL NOT NULL)")
        now = time.time()
        changed = db.execute("""INSERT INTO advisory_run_leases VALUES (?,?,?)
            ON CONFLICT(run_id) DO UPDATE SET token=excluded.token, expires_at=excluded.expires_at
            WHERE advisory_run_leases.expires_at<=?""", (rid, token, now + 3600, now)).rowcount
    if not changed:
        return {"run": {"id": rid, "status": "running"}}
    try:
        return _advance(ctx, rid, req, token)
    finally:
        with db:
            db.execute("DELETE FROM advisory_run_leases WHERE run_id=? AND token=?", (rid, token))


def _unverified(p, made: dict) -> list[str]:
    """Added tasks that produced work and have no `verify` yet. A planning task (its work is its minutes) is not work to check."""
    rows = {t["id"]: t for t in p.rows("Backlog")}
    checked = {r.get("task_id") for r in p.rows("WorkLog") if ": verified: " in str(r.get("summary", ""))}
    return [i for i in made if i in rows and i not in checked and not str(rows[i].get("output_ref") or "").endswith("minutes.md")]


def _advance(ctx, rid: str, req: dict, token: str) -> dict:
    """Run what is ready, stopping when human review or an execution failure needs attention."""
    run = dhi.get(ctx, KIND, rid)
    if run["status"] == "finished":
        return {"run": run}
    base = _base(req) | {"projectId": run["project_id"]}
    s = studio.studio_ctx(ctx)
    wf = studio._get(s, "workflows", run["workflow_id"], "workflow")
    if approval_id := run.get("approval_id"):
        from . import dhiapproval

        record = dhiapproval._db(ctx).execute("SELECT request,fingerprint FROM workflow_approvals WHERE id=?", (approval_id,)).fetchone()
        if record and dhiapproval._fingerprint(s, wf, json.loads(record["request"])) != record["fingerprint"]:
            raise ChakraError("validation_failed", "The approved workflow or tool scope changed. Request authorization for the current definition.")
    steps = json.loads(wf["steps"])
    templates = {t["id"]: t for t in studio._rows(s, "task_templates")}
    roles = dhipeople._roles(s)
    emps = {e["id"]: e for e in dhipeople._active(s)}
    p = studioprojects._p(s, base, manager=True)
    tasks = {t["id"]: t for t in p.rows("Backlog")}
    ids, outputs = run["tasks"], dict(run["outputs"])
    human = {x["key"] for x in steps if policy.needs_person(s.db, tasks[ids[x["key"]]])}
    for key, tid in ids.items():  # we hold the run's lease, so whoever left an AI task on "doing" has stopped: run it again
        if key not in human and tasks.get(tid, {}).get("status") == "doing":
            studioprojects.task_update(s, base | {"taskId": tid, "record": {"status": "todo"}})
            tasks[tid]["status"] = "todo"
    final = _final(s, steps, templates, human, run["section"])
    settings = run.get("settings") or {}
    final_format = next((t["output_schema"] for x in steps if x["key"] == final and "JSON" in (t := templates[x["taskTemplateId"]])["output_schema"]), dhipeople._advice(s, "format")["text"])
    data = dhi._snapshot(ctx, dhipeople._areas(s, run["section"]), set(run["scope"]))
    if run.get("evidence_project"):
        from . import dhievidence

        observed = dhievidence.gather(ctx, run["evidence_project"], run["scope"], run["section"])
        data += "\n\n### Project evidence\n" + json.dumps(observed, ensure_ascii=False)
    waiting = []
    progress = True
    while progress:
        db = dhi.db(ctx)
        with db:
            changed = db.execute("UPDATE advisory_run_leases SET expires_at=? WHERE run_id=? AND token=?",
                                 (time.time() + 3600, rid, token)).rowcount
        if not changed:
            raise ChakraError("validation_failed", "Another worker recovered this advisory run.")
        progress = False
        tasks = {t["id"]: t for t in p.rows("Backlog")}
        for pt in tasks.values():  # the backlog planning (brainstorm, milestones, epics, stories) runs as the project's own planning tasks, as in every other app
            if pt["status"] == "todo" and (pt.get("kind") in planning.KINDS or str(pt.get("plan_for", "")).startswith(kickoff.PREFIX)) and all(tasks[d]["status"] == "done" for d in _deps(pt) if d in tasks):
                lmstudio.run_task(s, base | {"taskId": pt["id"], "harness": str(settings.get("harness") or "lmstudio"), "model": str(settings.get("model") or "")})
                progress = True
        if progress:
            continue
        made = run.get("made") or {}  # task an employee added -> the step it came from
        for x in [*({"key": tid, "dependsOn": [parent], "made": True} for tid, parent in made.items()), *steps]:
            task = tasks[ids[x["key"]]]
            if task["status"] == "done":
                continue
            if any(d in tasks and tasks[d]["status"] != "done" for d in _deps(task)) or any(tasks[ids[d]]["status"] != "done" for d in x["dependsOn"]):
                continue
            if x["key"] in human:
                if task["status"] == "todo":
                    try:
                        handover.create(ctx, base | {"taskId": task["id"]})
                    except ChakraError:  # no Dharma project yet: the owner still decides in Dhi
                        studioprojects.task_update(s, base | {"taskId": task["id"], "record": {"status": "waiting_on_human"}})
                if run.get("proposal"):
                    dhiproposal.with_directors(s, run)
                waiting.append(task["id"])
                continue
            if task["status"] not in ("todo", "blocked"):
                continue
            t = {"title": task["title"], "objective": task["objective"], "output_schema": task.get("output_schema", ""), "tools": "", "kind": "", "runtimes": ""} if x.get("made") else templates[x["taskTemplateId"]]
            checks = t["kind"] in ("review", "audit")
            if checks and any(tasks[i]["status"] != "done" for i in made):  # nothing is verified before the added work is done
                continue
            e = emps.get(task["assignee_id"])
            if not e:  # added without a doer: the CEO takes it
                e = next(v for v in emps.values() if roles.get(v["role_template_id"], {}).get("name") == "Virtual CEO")
                studioprojects.task_update(s, base | {"taskId": task["id"], "record": {"assignee_id": e["id"]}})
            notes = [f["text"] for f in studio._rows(s, "feedback") if f["project_id"] == p.id and f["task_id"] == task["id"] and f["status"] != "dismissed"]
            seen = list(dict.fromkeys([*x["dependsOn"], *(made if checks else list(made)[-12:] if x.get("made") else [])]))  # added tasks read each other, so one can verify another
            upstream = "\n\n".join(f"## {tasks[ids[d]]['title']} ({ids[d]}), from {emps.get(tasks[ids[d]]['assignee_id'], {}).get('name', 'Dhi')}\n{outputs.get(d, '')[:dhi.MAX_TEXT]}" for d in seen if d in outputs)
            team = "\n".join(f"- {m['id']}: {m['name']}, {roles.get(m['role_template_id'], {}).get('name', '')} ({m['level']})"
                             for m in studio.team_of(s, next(d for d in studio._rows(s, "divisions") if d["id"] == p.row["division_id"])))
            evidence = evolve.retrieve(s, None, studio._split(t["tools"]), {"target": "", "question": run["question"]})
            user = "\n\n".join(y for y in (
                f"Today is {date.today()}.", f"Your task id: {task['id']}.", f"# People (use the id)\n{team}", f"# Company data\n{data}",
                f"# What you were given\n{task['inputs']}" if x.get("made") else "", f"# Colleagues' work\n{upstream}" if upstream else "", f"# Question\n{run['question']}",
                f"# Evidence\n{evidence}" if evidence else "", "# The owner's comments on your earlier answer; answer them\n" + "\n".join(f"- {n}" for n in notes) if notes else "",
                f"# Your task\n{x.get('title') or t['title']}: {x.get('objective') or t['objective']}",
                f"# Output structure\n{task['output_schema']}" if x.get("template") else "", final_format if x["key"] == final and not run.get("proposal") else "") if y)
            persona = dhiproposal.speaker(s, run["proposal"], x["key"]) if run.get("proposal") and x["key"] in dhiproposal.ANSWERED_BY else dhipeople._persona(s, e, roles.get(e["role_template_id"], {}))
            studioprojects.task_update(s, base | {"taskId": task["id"], "record": {"status": "doing"}})
            began = time.time()
            runtime = dhipeople._runtime(settings, t)
            acts = not run.get("proposal")
            env = {"CHAKRA_EMPLOYEE": e["id"], "CHAKRA_PROJECT": p.id, "CHAKRA_TASK": task["id"]} if acts and runtime == "claude" else None
            if env:
                user += "\n\nYou may run `chakra work <verb> --field value` yourself instead of writing a work block; use one way, not both."
            before = {i["id"] for i in p.rows("Backlog")}
            more: list[str] = []
            costs: list[dict] = []
            for _ in range(ATTEMPTS):
                unverified = _unverified(p, made) if t["kind"] == "review" else []
                form = ["# Write your answer as the minutes of this discussion, in exactly this Markdown format\n" + employeework.MINUTES_FORMAT] if task.get("output_template") == MINUTES else []
                ask = "\n\n".join([user, *form, *([f"# Verify each of these tasks with a verify line\n{', '.join(unverified)}"] if unverified else []), *more])
                try:
                    answer = dhi.model_answer(ctx, runtime, str(settings.get("model") or ""), persona, ask,
                                              bool(settings.get("web")) and t["kind"] != "review", **({"env": env} if env else {}))
                except ChakraError as err:
                    studioprojects.task_update(s, base | {"taskId": task["id"], "record": {"status": "blocked", "blocker_kind": "ai_unavailable", "blocker_reason": err.message[:200]}})
                    raise
                costs.append(getattr(answer, "used", {}))
                outputs[x["key"]] = answer if not more else f"{outputs[x['key']]}\n\n{answer}"
                kept = str(p.find("Backlog", task["id"]).get("output_ref") or "")
                minutes = task.get("output_template") == MINUTES or kept.endswith("minutes.md")  # it may have recorded them itself
                path = f"{task['id']}/{'minutes' if task.get('output_template') == MINUTES else 'answer'}.md"
                text = f"# {task['title']}\n\nBy {e['name']} ({roles.get(e['role_template_id'], {}).get('name', '')}), {date.today()}.\n\n{outputs[x['key']]}\n"
                studioprojects.artifact_save(s, base | {"taskId": task["id"], "path": path, "content": text, "reason": f"by {e['name']}"})
                ref = kept if minutes and kept.endswith("minutes.md") else path
                studioprojects.task_update(s, base | {"taskId": task["id"], "record": {"output_ref": ref}})
                refused = employeework.act(s, e["id"], p.id, task["id"], answer) if acts and len(made) < MAX_MADE else []
                unverified = _unverified(p, made) if t["kind"] == "review" else []
                if not refused and not unverified:
                    break
                more = ["# Not recorded yet. Send only the corrected or missing work lines\n" + "\n".join([*refused, *(f"no verify for {i}" for i in unverified)])]
            dhi.save(ctx, KIND, rid, run | {"outputs": outputs}, "run", "step")
            count = lambda key: str(sum(c[key] for c in costs if c.get(key) is not None)) if any(c.get(key) is not None for c in costs) else ""  # noqa: E731, B023 -- unknown stays blank
            studioprojects.worklog_add(s, base | {"taskId": task["id"], "runtime": runtime, "model": str((costs[-1].get("model") if costs else "") or settings.get("model") or ""), "outcome": "success",
                                                   "durationS": f"{time.time() - began:.1f}", "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(began)), "endedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                                   "tokens": count("total"), "tokensIn": count("prompt"), "tokensOut": count("completion"), "retries": str(len(costs) - 1),
                                                   "outputRef": path, "summary": f"{e['name']}: {' '.join(answer.split())[:280]}"})
            new = [i["id"] for i in p.rows("Backlog") if i["id"] not in before]
            if new:
                ids |= {i: i for i in new}
                made = made | {i: x["key"] for i in new}
                run = dhi.save(ctx, KIND, rid, run | {"outputs": outputs, "tasks": ids, "made": made}, "run", "added")
            if unverified:  # the review waits for a person rather than pass unchecked work
                studioprojects.task_update(s, base | {"taskId": task["id"], "record": {"status": "blocked", "blocker_kind": "unverified", "blocker_reason": f"not verified: {', '.join(unverified)}"[:200]}})
                continue
            studioprojects.task_update(s, base | {"taskId": task["id"], "record": {"status": "done", "blocker_reason": ""}})
            progress = True
            if run.get("proposal") and x["key"] == dhiproposal.RECOMMENDS and dhiproposal.dismissed(answer):
                return dhiproposal.conclude(ctx, rid, dhi.get(ctx, KIND, rid) | {"outputs": outputs}, "declined")
            if new:
                break  # read the backlog again
    tasks = {t["id"]: t for t in p.rows("Backlog")}
    run = dhi.get(ctx, KIND, rid) | {"outputs": outputs}
    if any(t["status"] != "done" for t in (tasks[i] for i in ids.values())):
        dhi.save(ctx, KIND, rid, run | {"waiting": waiting}, "run", "waiting")
        return {"run": {k: v for k, v in run.items() if k != "outputs"}, "waiting": waiting}
    if run.get("proposal"):  # the directors' step is the decision: no second recommendation to decide
        return dhiproposal.conclude(ctx, rid, run, "approved")
    return _finish(ctx, s, rid, run, steps, templates, final, emps, outputs, set(run["scope"]))


def _finish(ctx, s, rid: str, run: dict, steps: list[dict], templates: dict, final: str, emps: dict, outputs: dict, scope: set) -> dict:
    """Every step is done: the final answer becomes a proposed recommendation, with the reviews and the audit; a person decides it."""
    reviews = [outputs[x["key"]] for x in steps if templates[x["taskTemplateId"]]["kind"] == "review" and x["key"] in outputs]
    audits = [outputs[x["key"]] for x in steps if x["key"] == "audit" and x["key"] in outputs]
    got = dhi._parse(outputs[final])
    got |= {"title": got["title"] or run["question"][:120], "summary": got["summary"] or outputs[final][:dhi.MAX_TEXT]}
    advisor = emps.get(studioprojects._p(s, {"projectId": run["project_id"]}).find("Backlog", run["tasks"][final])["assignee_id"], {}).get("name", "Dhi")
    row = dhi.propose(ctx, {**got}, advisor=advisor, scope=sorted(scope))["recommendation"]
    if reviews or audits:
        row = dhi.save(ctx, "recommendations", row["id"], {**row, "review": "\n\n".join([*reviews, *(f"Audit:\n{a}" for a in audits)])[:dhi.MAX_TEXT]}, "workflow", "review")
    dhi.save(ctx, KIND, rid, run | {"outputs": outputs, "status": "finished", "recommendation": row["id"]}, "run", "finished")
    return {"recommendation": row} | dhipeople._changes(ctx, outputs[final], row)


def run_of(ctx, project_id: str, task: dict) -> dict | None:
    """The run a task belongs to."""
    return next((r for r in dhi.rows(ctx, KIND) if r.get("project_id") == project_id and task.get("id") in r.get("tasks", {}).values()), None)


def ready(ctx) -> list[str]:
    """The runs that could go on now."""
    out = []
    for r in dhi.rows(ctx, KIND):
        if r["status"] == "running":
            p = studioprojects._p(studio.studio_ctx(ctx), {"projectId": r["project_id"]}, write=False)
            rows = {t["id"]: t for t in p.rows("Backlog")}
            if any(rows.get(task, {}).get("status") in {"todo", "waiting_on_human", "doing"} for task in r.get("waiting", [])):
                continue
            if "blocked" in {rows[task]["status"] for task in r["tasks"].values() if task in rows}:
                continue
            out.append(r["id"])
    return out


def carry_on(ctx, req: dict | None = None) -> list[str]:
    """Go on with every run that is waiting: after a decision, and when a person runs what waits."""
    went = []
    for rid in ready(ctx):
        try:
            advance(ctx, rid, req or {})
            went.append(rid)
        except ChakraError as e:
            dhi.log(ctx, "run", "failed", f"{KIND}/{rid}", e.message)
    return went
