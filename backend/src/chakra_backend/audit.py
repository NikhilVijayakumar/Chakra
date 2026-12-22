"""Audit of a finished result: a second team, apart from the team that did the work and from QA.

QA checks every step while it is made (qa.py). Audit comes once the work is complete, whether it was made here or imported. Auditors read the
final result (and the map of steps), judge it as a whole, and point at the steps that are weak. They do not polish.
- `plot-audit` starts a round: one audit task per auditor (each aimed at the work that matters to its aspect), then the chief auditor's task that consolidates them;
- the chief's answer becomes issues in the backlog: a fix task for the person who made the weak step, and a QA task that verifies the fix;
- a fixed output replaces the weak one (same path, new version), and anything named as affected is fixed after it;
- when every task of the round is done, `plot-audit` starts the next round, until the result passes.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

from . import planning, plotsettings, projects, qa, studio, studioprojects, vani_quality, vfs
from .errors import ChakraError

KINDS = ("audit", "audit_report")
SEVERITIES = ("high", "medium", "low")
IMPORT_FACTS = "TT098"  # the first step of the import workflow: the facts of an existing story
FIXES = re.compile(r"^Fixes: (\S+)", re.M)


def _file(ctx, p) -> str:
    return f"projects/{p.id}/qa/audits.json"


def _load(ctx, p) -> dict:
    return vfs.read_json(ctx, _file(ctx, p), {"rounds": [], "applied": [], "findings": []})


def _save(ctx, p, data: dict) -> None:
    vfs.write_json(ctx, _file(ctx, p), data)


def _tasks(p) -> dict:
    return {t["id"]: t for t in [*p.rows("Archive"), *p.rows("Backlog")]}


def _base(req: dict, p) -> dict:
    return {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}


def _sprint(ctx, p, base: dict, name: str) -> str:
    """The running sprint, or a new one for this round."""
    cur = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if cur:
        return cur["id"]
    start = date.today()
    s = studioprojects._via(projects.sprint_create)(ctx, base | {"name": name, "start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat(), "goal": name})["sprint"]
    studioprojects._via(projects.sprint_start)(ctx, base | {"sprintId": s["id"]})
    return s["id"]


def _members(ctx, p, team: list[dict]) -> None:
    """People grown into the division after the project started join it."""
    have = {m["employee_id"] for m in p.rows("Members")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    rid = {r["name"]: r["id"] for r in p.rows("Roles")}
    for e in team:
        if e["id"] in have:
            continue
        rt = roles[e["role_template_id"]]
        if rt["name"] not in rid:
            rid[rt["name"]] = f"R{len(rid) + 1:03d}"
            projects._put(studioprojects._sctx(ctx), p.id, "Roles", {"id": rid[rt["name"]], "name": rt["name"]})
        projects._store_member(studioprojects._sctx(ctx), {"project_id": p.id, "employee_id": e["id"], "is_product_owner": "FALSE", "allocation": "50", "status": "active"})
        projects._put(studioprojects._sctx(ctx), p.id, "Members", {"employee_id": e["id"], "role_id": rid[rt["name"]]})


def step_map(ctx, p, limit: int = 7000) -> str:
    """Every task of the project in a line, so an auditor can name the weak step: stage, who, and what hints at trouble (retries, cut off, open notes)."""
    stages = {s["id"]: s["name"] for s in studio._rows(ctx, "stages")}
    people = {e["id"]: e["name"] for e in studio._rows(ctx, "virtual_employees")}
    open_fb = {}
    for r in studio._rows(ctx, "feedback"):
        if r["status"] == "open" and r["task_id"]:
            open_fb[r["task_id"]] = open_fb.get(r["task_id"], 0) + 1
    lines = []
    for t in sorted(_tasks(p).values(), key=lambda t: t["id"]):
        if t.get("kind") in ("qa_check", "qa_review", "qa_signoff") or t.get("kind") in KINDS:
            continue
        run = qa._latest_run(ctx, p, t["id"])
        att = (run or {}).get("attempts") or []
        flags = [x for x in (f"retries {len(att) - 1}" if len(att) > 1 else "", "cut off" if any(a.get("cutOff") for a in att) else "",
                             f"{open_fb[t['id']]} open notes" if t["id"] in open_fb else "") if x]
        lines.append(f"{t['id']} · {stages.get(t.get('stage', ''), '-')} · {t['title'][:70]} · {people.get(t.get('assignee_id', ''), '-')} · {t['status']}" + (f" · {', '.join(flags)}" if flags else ""))
    text = "\n".join(lines)
    return text if len(text) <= limit else text[:limit] + "\n... (map cut)"


def _audit_templates(ctx, p, req: dict) -> list[dict]:
    """The audit tasks of the round: the steps of an audit workflow (`workflowId`, else the active audit workflow of the division's genre; else the generic one of the app: the imported one when the project
    began with the facts of an imported story, the generated one otherwise); every audit task template when no workflow is defined."""
    tpl = {t["id"]: t for t in studio._rows(ctx, "task_templates") if t["kind"] in KINDS and t["status"] != "retired"}
    if req.get("workflowId"):
        wfs = [studio._get(ctx, "workflows", req["workflowId"], "workflow")]
    else:
        imported = any(t.get("task_template_id") == IMPORT_FACTS for t in _tasks(p).values())
        div = studio._get(ctx, "divisions", p.row["division_id"], "division")
        mine = [w for w in studio._rows(ctx, "workflows") if w.get("kind") == "audit" and w["status"] == "active" and w["app"] == div["app"]
                and (not w["section"] or w["section"].lower() == studio.division_section(ctx, div).lower())]
        genre = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")["name"]
        wfs = [w for w in mine if w["name"].endswith(f"· {genre}")] or [w for w in mine if ("import" in w["name"].lower()) == imported] or mine  # a section with one audit workflow uses it for both kinds
    if not wfs:
        return list(tpl.values())
    out = []
    for st in json.loads(wfs[0]["steps"]):
        t = tpl.get(st["taskTemplateId"])
        if t:
            out.append(t | ({"input_spec": t["input_spec"] + chr(10) * 2 + st["note"]} if st.get("note") else {})
                       | {"workflow_assignee": st.get("assigneeId", "")})
    return out


def _covered(ctx) -> dict[str, set]:
    """task template -> every template a step of it also does (merged steps of the workflows), itself included."""
    out: dict[str, set] = {}
    for w in studio._rows(ctx, "workflows"):
        for s in json.loads(w["steps"] or "[]"):
            out.setdefault(s["taskTemplateId"], {s["taskTemplateId"]}).update(s.get("covers", []))
    return out


def start(ctx, req: dict) -> dict:
    """Start an audit round on a finished project: `{projectId, force?}`. Refused while the previous round still has open tasks."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    pack = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")
    apply_fixes(ctx, p, req)
    data = _load(ctx, p)
    tasks = _tasks(p)
    open_ = [i for r in data["rounds"] for i in r["tasks"] if tasks.get(i, {}).get("status") != "done"]
    if open_ and not req.get("force"):
        raise ChakraError("validation_failed", f"the last audit round still has open tasks: {', '.join(open_[:8])}")
    limit = planning.rule(ctx, planning.section_of(ctx, p))["max_audit_rounds"]  # Policy `planning`, edited in Samanvaya
    stage = str(req.get("stageName") or "")  # an agile plot project audits each stage, with the limit of its settings
    cfg = plotsettings.get(ctx, p.id) if stage else None
    if cfg:
        limit = int((cfg.get("limits") or {}).get("auditRounds", limit))
    mine = [r for r in data["rounds"] if r.get("stage") == stage] if cfg else data["rounds"]
    stage_id = next((s["id"] for s in studio._rows(ctx, "stages") if s["name"] == stage), "") if cfg else ""
    if len(mine) >= limit and not req.get("force"):
        raise ChakraError("validation_failed", f"{limit} audit rounds are done; the owner decides what is left (force=true runs another)")
    n = len(data["rounds"]) + 1
    targets = None
    if vani_quality.is_project(ctx, p):  # a Vani audit is paired with its workflow, starts only on finished work, and is bound to those versions
        req = {**req, "workflowId": vani_quality.audit_workflow(ctx, p, tasks, req.get("workflowId"))["id"]}
        targets = vani_quality.audit_targets(ctx, p, {i: t for i, t in tasks.items() if t.get("kind") not in (*planning.KINDS, "consult_up")}, data)
    team = studio.team_of(ctx, div)
    tpls = [t for t in _audit_templates(ctx, p, req) if (not studio._split(t["genres"]) or pack["id"] in studio._split(t["genres"]))]
    from .workflows import step_assignee
    who = {t["id"]: step_assignee({"assigneeId": t.get("workflow_assignee")}, t, team) for t in tpls}
    lacking = sorted({t["title"] for t in tpls if not who[t["id"]]})
    if not tpls or lacking:
        raise ChakraError("validation_failed", "the division has no auditors" + (f" for: {', '.join(lacking)}" if lacking else " (run scripts/plot_audit_seed.py --grow)"))
    _members(ctx, p, team)
    covered = _covered(ctx)
    does = {i: covered.get(x.get("task_template_id"), {x.get("task_template_id")}) for i, x in tasks.items()}
    ran = set().union(*does.values()) if does else set()  # an auditor aimed only at work this project does not have sits this one out
    tpls = [t for t in tpls if t["kind"] != "audit" or not studio._split(t["reviews"]) or ran & set(studio._split(t["reviews"]))]
    base = _base(req, p)
    from . import kickoff
    kickoff.close_finished(p)  # the audit gets a sprint of its own
    sprint = _sprint(ctx, p, base, f"Audit round {n}")
    mapped = step_map(ctx, p)
    made, specialists = [], []
    flows = [w for w in studio._rows(ctx, "workflows") if w.get("kind") == "audit" and w["app"] == div["app"] and w["status"] == "active"
             and (w["id"] == req.get("workflowId") or not req.get("workflowId")) and {t["id"] for t in tpls} & {s["taskTemplateId"] for s in json.loads(w["steps"] or "[]")}]
    settings = next((x for x in (planning.workflow_settings(ctx, w["id"]) for w in flows) if x["template"] or x["guidance"]), {})
    doers = [who[t["id"]] for t in tpls]
    planned, after = planning.team_plan(ctx, base, team, doers[0]["department"], "", [(t, who[t["id"]]) for t in tpls], [],
                                        f"Audit round {n}. The steps of this project:\n{mapped}", settings)
    for t in sorted((t for t in tpls if t["kind"] == "audit"), key=lambda t: t["id"]):
        aimed = [i for i, x in tasks.items() if does[i] & set(studio._split(t["reviews"])) and x["status"] == "done" and x.get("output_ref") and (not stage_id or x.get("stage") == stage_id)]
        rec = {"assignee_id": who[t["id"]]["id"], "depends_on": [*after, *aimed], "title": f"{t['title']} · round {n}", "inputs": f"{t['input_spec']}\n\nThe steps of this project:\n{mapped}"}
        specialists.append(studioprojects.task_add(ctx, base | {"fromTemplateId": t["id"], "record": rec})["task"]["id"])
    if cfg and tpls:
        from . import plotaudit
        first = next((t for t in tpls if t["kind"] == "audit"), None)
        if first:
            specialists += plotaudit.narada_tasks(ctx, p, base, first, stage, n, mapped, after, [i for i, x in tasks.items() if x["status"] == "done" and x.get("output_ref") and x.get("stage") == stage_id])
    made += specialists
    for t in (t for t in tpls if t["kind"] == "audit_report"):
        rec = {"assignee_id": who[t["id"]]["id"], "depends_on": specialists, "title": f"{t['title']} · round {n}", "inputs": f"{t['input_spec']}\n\nThe steps of this project:\n{mapped}"}
        made.append(studioprojects.task_add(ctx, base | {"fromTemplateId": t["id"], "record": rec})["task"]["id"])
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint, "taskIds": [*planned, *made]})
    data["rounds"].append({"n": n, "at": qa._now(), "tasks": [*planned, *made], "issues": [], "verdict": ""} | ({"stage": stage} if cfg else {}) | ({} if targets is None else {"targets": targets}))
    _save(ctx, p, data)
    return {"projectId": p.id, "round": n, "sprintId": sprint, "auditTasks": made, "planTasks": planned}


def _json(answer: str) -> dict:
    return qa._json_of(answer)


def record(ctx, p, task: dict, answer: str, run: dict) -> dict:
    """An auditor's answer is kept. The chief auditor's answer also opens the issues: a fix task for each real problem, a QA task to verify it."""
    data = _load(ctx, p)
    res = _json(answer)
    rnd = next((r for r in data["rounds"] if task["id"] in r["tasks"]), None)
    row = {"taskId": task["id"], "round": rnd["n"] if rnd else 0, "at": qa._now(), "kind": task["kind"], "verdict": "pass" if str(res.get("verdict", "")).lower() == "pass" else "fix",
           "score": int(res["score"]) if str(res.get("score", "")).isdigit() else None, "summary": str(res.get("summary", ""))[:1500],
           "weakSteps": [x for x in res.get("weakSteps", []) if isinstance(x, dict)], "issues": [x for x in res.get("issues", []) if isinstance(x, dict)],
           "by": {"employeeId": task["assignee_id"], "role": run["employee"]["role"]}, "harness": {"runtime": run["runtime"], "model": run["model"]}}
    data["findings"] = [f for f in data["findings"] if f["taskId"] != task["id"]] + [row]
    opened = []
    if task["kind"] == "audit_report" and vani_quality.is_project(ctx, p):
        wrong = vani_quality.findings(ctx, p, task, answer)
        if wrong:
            raise ChakraError("validation_failed", " ".join(wrong))
        if rnd and row["verdict"] != "pass" and not rnd.get("repairs"):
            opened = vani_quality.open_repairs(ctx, p, rnd, row["issues"])
    elif task["kind"] == "audit_report" and rnd and row["verdict"] != "pass":
        opened = [i for x in row["issues"] for i in _open_issue(ctx, p, rnd["n"], x)]
    if rnd:
        rnd["issues"] += opened
        rnd["tasks"] += opened
        if task["kind"] == "audit_report":
            rnd["verdict"], rnd["score"] = row["verdict"], row["score"]
    _save(ctx, p, data)
    return row | {"opened": opened}


def _open_issue(ctx, p, n: int, x: dict) -> list[str]:
    """One audit issue into the backlog. Low severity is polish: kept in the report, not worked. Returns the ids of the tasks made."""
    tasks = _tasks(p)
    target = tasks.get(str(x.get("taskId", "")))
    sev = str(x.get("severity", "")).lower()
    written = lambda t: t["status"] == "done" and t.get("output_ref")  # noqa: E731
    if not target or not target.get("assignee_id") or sev not in ("high", "medium") or not written(target):
        return []  # a step not written yet is not a defect to fix: it will be written
    from . import plotv2

    if plotv2.enabled(ctx, p.id):  # v2: no task is added to a running sprint and no fix cascades; the finding waits for the correction sprint
        plotv2.note_findings(ctx, p, target.get("stage", ""), "audit", [x])
        return []
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    team = studio.team_of(ctx, div)
    base = {"projectId": p.id}
    sprint = _sprint(ctx, p, base, f"Audit round {n}")
    what, fix = str(x.get("what", ""))[:700], str(x.get("fix", ""))[:700]
    made = []

    def fix_task(t: dict, why: str, after: list[str]) -> str:
        rec = {"assignee_id": t["assignee_id"], "title": f"Fix {t['id']} ({sev}): {why[:60]}", "depends_on": [t["id"], *after], "kind": "fix", "stage": t.get("stage", ""),
               "inputs": f"Fixes: {t['id']}\nAudit round {n}, {sev}.\nWhat is wrong: {why}\nWhat to do: {fix or 'fix it'}\nRewrite the whole output in the same format; keep what is right.",
               "objective": f"{t.get('objective', '')}\n\nThis is a fix of an earlier output found by the audit: remove the problem named in the inputs, change nothing else."}
        out = studioprojects.task_add(ctx, base | {"fromTemplateId": t["task_template_id"], "record": rec})["task"] if t.get("task_template_id") else studioprojects.task_add(ctx, base | {"record": {**rec, "objective": rec["objective"]}})["task"]
        return out["id"]

    main = fix_task(target, what, [])
    made.append(main)
    _feedback(ctx, p, n, target, sev, what, fix, tasks, team)
    for oid in (str(i) for i in x.get("alsoUpdate", []) if str(i) in tasks and str(i) != target["id"]):
        other = tasks[oid]
        if other.get("assignee_id") and written(other):
            made.append(fix_task(other, f"update to match the fix of {target['id']}: {what}", [main]))
    verify_tpl = next((t for t in studio._rows(ctx, "task_templates") if t["kind"] == "qa_review" and target.get("task_template_id") in studio._split(t["reviews"]) and "in depth" in t["title"]), None) \
        or next((t for t in studio._rows(ctx, "task_templates") if t["kind"] == "qa_review" and target.get("task_template_id") in studio._split(t["reviews"])), None)
    qa_emp = next((e for e in team if verify_tpl and e["role_template_id"] == verify_tpl["role_template_id"]), None)
    if verify_tpl and qa_emp:
        v = studioprojects.task_add(ctx, base | {"fromTemplateId": verify_tpl["id"], "record": {
            "assignee_id": qa_emp["id"], "depends_on": made[:1], "title": f"Verify the fix of {target['id']}", "stage": target.get("stage", ""),
            "inputs": f"Verify the fix of {target['id']}. The audit said: {what} It asked for: {fix or 'a fix'}. Say whether the problem is gone and whether the fix broke anything. "
                      f"Name {made[0]} as the task of every problem you find."}})["task"]
        made.append(v["id"])
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint, "taskIds": made})
    return made


def _feedback(ctx, p, n: int, target: dict, sev: str, what: str, fix: str, tasks: dict, team: list[dict]) -> None:
    """What the audit found goes back to both: the person who made the step (it got past them) and the QA people who checked it (it got past them too).
    Kept as lasting notes on the person and the kind of task, so the next brief of each carries it."""
    note = f"Audit round {n} ({sev}) on {target['id']} '{target['title']}': {what}" + (f" Fix: {fix}" if fix else "")
    common = {"app": studio._get(ctx, "divisions", p.row["division_id"], "division")["app"], "projectId": p.id, "source": "audit", "author": f"Audit round {n}", "rating": 2}
    qa.feedback_add(ctx, common | {"employeeId": target["assignee_id"], "taskTemplateId": target.get("task_template_id", ""), "category": "quality", "text": note[:1900]})
    seen = set()
    for t in tasks.values():  # the QA tasks that read this step: measure, benchmark, in-depth review
        if t.get("kind") in ("qa_check", "qa_review") and target["id"] in t.get("depends_on", "").split(";") and t["status"] == "done" and t.get("assignee_id")                 and (t["assignee_id"], t.get("task_template_id", "")) not in seen:
            seen.add((t["assignee_id"], t.get("task_template_id", "")))
            qa.feedback_add(ctx, common | {"employeeId": t["assignee_id"], "taskTemplateId": t.get("task_template_id", ""), "category": "missed",
                                           "text": f"Missed by your check '{t['title']}': " + note[:1800]})


def apply_fixes(ctx, p, req: dict | None = None) -> list[str]:
    """A fix that is done and verified by its own work replaces the weak output: same path, new version, so every task that reads it sees the fix."""
    if vani_quality.is_project(ctx, p):
        return []  # Vani adopts a repair only through its verifier
    data = _load(ctx, p)
    tasks = _tasks(p)
    out = []
    for t in tasks.values():
        if t.get("kind") != "fix" or t["status"] != "done" or not t.get("output_ref"):
            continue
        m = FIXES.search(t.get("inputs", ""))
        orig = tasks.get(m.group(1)) if m else None
        if orig and orig.get("output_ref"):
            me = {k: (req or {})[k] for k in ("appId",) if k in (req or {})} | {"projectId": p.id, "actorId": t["assignee_id"]}  # the fix and the weak step have the same maker
            content = studioprojects.artifact_read(ctx, me | {"path": t["output_ref"]})["content"]
            key = f"{t['id']}:{hashlib.md5(content.encode()).hexdigest()[:10]}"  # a fix sent back and redone is applied again
            if key in data["applied"]:
                continue
            data["applied"].append(key)
            studioprojects.artifact_save(ctx, me | {"taskId": orig["id"], "path": orig["output_ref"], "content": content, "reason": f"audit fix {t['id']}"})
            qa.close_feedback(ctx, orig["id"])
            out.append(orig["id"])
    if out:
        _save(ctx, p, data)
    return out


def status(ctx, req: dict) -> dict:
    """Rounds of a project: verdict, score, the issues opened and how many tasks of each round are done; the findings of every auditor."""
    studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    data = _load(ctx, p)
    tasks = _tasks(p)
    rounds = [r | {"done": sum(tasks.get(i, {}).get("status") == "done" for i in r["tasks"]), "total": len(r["tasks"]), "open": [i for i in r["tasks"] if tasks.get(i, {}).get("status") != "done"]} for r in data["rounds"]]
    ready = {"ready": vani_quality.ready(ctx, p, data, tasks)} if vani_quality.is_project(ctx, p) else {}
    return {"rounds": rounds, "findings": data["findings"], "applied": data["applied"], **ready}


def record_cmd(ctx, req: dict) -> dict:
    """An auditor on any harness (claude, codex, a person...) hands in its answer: `{projectId, taskId, answer, runtime, model}`."""
    actor, kind = studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req)
    task = studioprojects._own_task(p, req.get("taskId"))
    studioprojects._need_owner_or_assignee(p, kind, task)
    if task.get("kind") not in KINDS:
        raise ChakraError("validation_failed", f"task {task['id']} is not an audit task")
    emp = studio._get(ctx, "virtual_employees", task["assignee_id"], "employee")
    role = studio._get(ctx, "role_templates", emp["role_template_id"], "role template")
    runtime = studio._one_of(studio._t(req, "runtime", required=True), studio.RUNTIMES, "runtime")
    run = {"id": f"{task['id']}-{int(time.time())}", "employee": {"id": emp["id"], "name": emp["name"], "role": role["name"]}, "runtime": runtime, "model": studio._t(req, "model", limit=120) or runtime}
    return {"audit": record(ctx, p, task, studio._t(req, "answer", required=True, limit=40000), run), "by": actor}


COMMANDS = {("studio", "plot-audit"): start, ("studio", "audit-status"): status, ("studio", "audit-record"): record_cmd}
