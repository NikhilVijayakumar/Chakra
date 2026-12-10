"""Everything about one employee, one workflow or one stage in a single call, and the studio as a graph an agent can query.

All of it is read from the studio database; nothing here writes. `profile-get` (an employee with tasks, skills, workflows, assignments, runs, tokens,
feedback), `workflow-get` (a workflow step by step with the people who may do each step), `stage-workflows` (which workflows pass through a stage),
`graph-query` (nodes and edges of people, roles, tasks, skills, stages and workflows, filtered by a word).
"""
from __future__ import annotations

import json

from . import hr, studio, studioprojects, workflows
from .errors import ChakraError


def _steps(wf: dict) -> list[dict]:
    return json.loads(wf["steps"] or "[]")


def _of(ctx) -> dict:
    return {k: {r["id"]: r for r in studio._rows(ctx, k)} for k in ("task_templates", "role_templates", "stages", "skills", "divisions", "genre_packs", "virtual_employees")}


def _stage(t: dict, s: dict) -> str:
    return s.get("stage") or next(iter(studio._split(t.get("stage", ""))), "")


def profile_get(ctx, req: dict) -> dict:
    """`{employeeId}`: the profile (role, goal, backstory, portrait prompt and relative image path), their tasks and skills one by one, the workflows they take
    part in, the tasks assigned to them in projects, their runs (time, tokens), and the feedback they got."""
    studio._gate(ctx, req)
    emp = studio.employee_get(ctx, {"employeeId": req.get("employeeId")})["employee"]
    m = _of(ctx)
    boss = m["virtual_employees"].get(emp["reports_to"])
    div = m["divisions"].get(emp["division_id"])
    wfs = []
    for w in studio._rows(ctx, "workflows"):
        mine = [s["key"] for s in _steps(w) if workflows.step_assignee(s, m["task_templates"].get(s["taskTemplateId"], {}), [emp])]
        if mine and w["app"] == emp["app"]:
            wfs.append({"id": w["id"], "name": w["name"], "kind": w.get("kind") or "generate", "steps": mine})
    work = []
    for pr in studio._rows(ctx, "studio_projects"):
        p = studioprojects._p(ctx, {"projectId": pr["id"]}, write=False)
        for t in [*p.rows("Backlog"), *p.rows("Archive")]:
            if t["assignee_id"] == emp["id"]:
                work.append({"projectId": pr["id"], "project": pr["name"], "taskId": t["id"], "title": t["title"], "status": t["status"], "templateId": t.get("task_template_id", "")})
    stats = next((e for e in hr._metrics(ctx, {})["employees"] if e["employeeId"] == emp["id"]), None)
    fb = [{k: r[k] for k in ("id", "source", "author", "rating", "category", "text", "status", "task_id", "run_id", "created_at")} for r in studio._rows(ctx, "feedback") if r["employee_id"] == emp["id"]]
    return {"employee": emp | {"division": div["name"] if div else "", "genre": m["genre_packs"].get(div["genre_pack_id"], {}).get("name", "") if div else "",
                               "reportsToName": boss["name"] if boss else "",
                               "directReports": [{"id": e["id"], "name": e["name"]} for e in m["virtual_employees"].values() if e["reports_to"] == emp["id"]]},
            "workflows": wfs, "assignments": work, "runs": stats, "feedback": fb}


def workflow_get(ctx, req: dict) -> dict:
    """`{workflowId}`: the workflow with each step's task, stage, skills and every active person whose role does it (grouped by division)."""
    studio._gate(ctx, req)
    out = workflows.workflow_show(ctx, {k: req[k] for k in ("appId", "actorId", "workflowId", "divisionId") if k in req})
    m = _of(ctx)
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    brainstorm = wf.get("kind") == workflows.BRAINSTORM
    done: dict[str, list] = {}
    for pr in studio._rows(ctx, "studio_projects"):
        p = studioprojects._p(ctx, {"projectId": pr["id"]}, write=False)
        if req.get("divisionId") and brainstorm and pr["division_id"] != req["divisionId"]:
            continue
        tasks = [*p.rows("Backlog"), *p.rows("Archive")]
        keys = {t["id"]: t.get("workflow_step_key", "") for t in tasks if t.get("brainstorm_workflow_id") == wf["id"]} if brainstorm else {
            t["id"]: t.get("task_template_id", "") for t in tasks if not t.get("brainstorm_workflow_id")
        }
        for w in p.rows("WorkLog"):
            key = keys.get(w["task_id"])
            if not key:
                continue
            e = m["virtual_employees"].get(w["employee_id"], {})
            done.setdefault(key, []).append({
                "project": pr["name"], "projectId": pr["id"], "employeeId": w["employee_id"], "employee": e.get("name", ""), "outcome": w["outcome"], "runtime": w["runtime"],
                "model": w["model"], "durationS": float(w["duration_s"] or 0), "tokensIn": int(float(w["tokens_in"] or 0)), "tokensOut": int(float(w["tokens_out"] or 0)), "at": w["at"]})
    for st, raw in zip(out["steps"], _steps(wf)):
        t = m["task_templates"].get(raw["taskTemplateId"], {})
        st["runs"] = sorted(done.get(raw["key"] if brainstorm else raw["taskTemplateId"], []), key=lambda r: r["at"], reverse=True)[:10]
        st["agents"] = [{"id": e["id"], "name": e["name"], "divisionId": e["division_id"]} for e in m["virtual_employees"].values()
                        if e["role_template_id"] == t.get("role_template_id") and e["status"] == "active" and e["app"] == wf["app"]]
        st["skillIds"] = studio._split(t.get("skill_ids", ""))
        st["roleTemplateId"] = t.get("role_template_id", "")
    if brainstorm:
        roster = {}
        for step in out["steps"]:
            who = step["who"]
            key = who["id"] if who else step["assigneeId"] or step["roleTemplateId"]
            entry = roster.setdefault(key, {"employeeId": who["id"] if who else step["assigneeId"],
                                            "name": who["name"] if who else "", "role": step["role"], "steps": []})
            entry["steps"].append(step["key"])
        out["participants"] = list(roster.values())
        contributors = {}
        for runs in done.values():
            for run in runs:
                if run["outcome"] == "success":
                    contributors[run["employeeId"]] = {"employeeId": run["employeeId"], "name": run["employee"]}
        out["contributors"] = list(contributors.values())
    return out


def stage_workflows(ctx, req: dict) -> dict:
    """`{app?, section?}`: for each stage, the workflows that have a step in it (with how many and of what kind): several per stage is normal."""
    studio._gate(ctx, req)
    m = _of(ctx)
    scope = getattr(ctx, "scope", None)
    by: dict[str, list] = {}
    for w in studio._rows(ctx, "workflows"):
        if w["status"] != "active" or (req.get("app") and w["app"] != req["app"]) or (scope and w["app"] != scope):
            continue
        count: dict[str, int] = {}
        for s in _steps(w):
            sid = _stage(m["task_templates"].get(s["taskTemplateId"], {}), s)
            count[sid] = count.get(sid, 0) + 1
        for sid, n in count.items():
            by.setdefault(sid, []).append({"id": w["id"], "name": w["name"], "kind": w.get("kind") or "generate", "steps": n})
    stages = [s for s in m["stages"].values() if s["status"] != "retired" and (not req.get("app") or s["app"] == req["app"]) and (not scope or s["app"] == scope)
              and (not req.get("section") or s["section"].lower() == str(req["section"]).lower())]
    return {"stages": [{"id": s["id"], "app": s["app"], "section": s["section"], "position": int(s["position"] or 0), "name": s["name"], "workflows": by.get(s["id"], [])}
                       for s in sorted(stages, key=lambda s: (s["app"], s["section"], int(s["position"] or 0)))]}


def graph_query(ctx, req: dict) -> dict:
    """`{app?, q?}`: nodes (employee, role, task, skill, stage, workflow) and edges (reports_to, has_role, does, uses, in_stage, step_of); with `q`, only nodes whose
    name contains it and their direct neighbours. For an agent that wants to know who does what and with which skill, without reading every file."""
    studio._gate(ctx, req)
    m = _of(ctx)
    scope = getattr(ctx, "scope", None)
    ok = lambda a: (not req.get("app") or a == req["app"]) and (not scope or a == scope)  # noqa: E731
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(kind: str, i: str, name: str) -> str:
        nodes.setdefault(f"{kind}:{i}", {"id": f"{kind}:{i}", "kind": kind, "name": name})
        return f"{kind}:{i}"

    def edge(a: str, rel: str, b: str) -> None:
        edges.append({"from": a, "rel": rel, "to": b})
    for e in m["virtual_employees"].values():
        if e["status"] == "active" and ok(e["app"]):
            a = node("employee", e["id"], e["name"])
            if e["role_template_id"] in m["role_templates"]:
                edge(a, "has_role", node("role", e["role_template_id"], m["role_templates"][e["role_template_id"]]["name"]))
            if e["reports_to"] in m["virtual_employees"]:
                edge(a, "reports_to", node("employee", e["reports_to"], m["virtual_employees"][e["reports_to"]]["name"]))
    for r in m["role_templates"].values():
        if ok(r["app"]):
            for sk in studio._split(r["skill_ids"]):
                if sk in m["skills"]:
                    edge(node("role", r["id"], r["name"]), "uses", node("skill", sk, m["skills"][sk]["name"]))
    for t in m["task_templates"].values():
        r = m["role_templates"].get(t["role_template_id"])
        if r and ok(r["app"]):
            a = node("task", t["id"], t["title"])
            edge(node("role", r["id"], r["name"]), "does", a)
            for sk in studio._split(t["skill_ids"]):
                if sk in m["skills"]:
                    edge(a, "uses", node("skill", sk, m["skills"][sk]["name"]))
            for sid in studio._split(t["stage"]):
                if sid in m["stages"]:
                    edge(a, "in_stage", node("stage", sid, m["stages"][sid]["name"]))
    for w in studio._rows(ctx, "workflows"):
        if w["status"] == "active" and ok(w["app"]):
            a = node("workflow", w["id"], w["name"])
            for s in _steps(w):
                if s["taskTemplateId"] in m["task_templates"]:
                    edge(node("task", s["taskTemplateId"], m["task_templates"][s["taskTemplateId"]]["title"]), "step_of", a)
    q = str(req.get("q") or "").strip().lower()
    if q:
        hit = {i for i, n in nodes.items() if q in n["name"].lower()}
        edges = [x for x in edges if x["from"] in hit or x["to"] in hit]
        keep = hit | {x["from"] for x in edges} | {x["to"] for x in edges}
        nodes = {i: n for i, n in nodes.items() if i in keep}
    if len(nodes) > 2000:
        raise ChakraError("validation_failed", "too many nodes: narrow with app or q")
    return {"nodes": list(nodes.values()), "edges": edges}


COMMANDS = {("studio", "profile-get"): profile_get, ("studio", "workflow-get"): workflow_get, ("studio", "stage-workflows"): stage_workflows, ("studio", "graph-query"): graph_query}
