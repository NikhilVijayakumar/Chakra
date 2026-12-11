"""Set up the HR division of an app (KathaSutra first): an HR Director who answers to the owner, four analysts, the 'HR review' workflow, and its genre pack.
HR reviews are projects of this division (sprint, backlog, work log like any other). Safe to run again.

  python scripts/hr_seed.py [--app kathasutra]
Then:  studio hr-review {projectId, stage?}     studio hr-register-list     studio hr-register-update {itemId, status, note}
       studio time-list {projectId}             studio hr-settings-set {hourlyCost, currency}
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

SECTION, PACK = "HR", "Studio operations"
OK = "Every finding names its evidence and its sample size; nothing is invented."
FINDINGS = ('{"type":"object","required":["summary","findings"],"properties":{"summary":{"type":"string"},"findings":{"type":"array","items":{"type":"object","properties":'
            '{"priority":{"type":"string","enum":["high","medium","low"]},"area":{"type":"string"},"what":{"type":"string"},"evidence":{"type":"string"},"recommend":{"type":"string"}}}}}}')
RULES = ("Read the evidence report. Separate the level of each problem: the employee's definition, a skill, the task, the model, the harness, the workflow or the context supplied; "
         "name the level before proposing a fix. Say the sample size behind every finding; with few runs say it is a hint. A number marked unavailable or a missing token count is unknown, never 0. "
         "Never recommend skipping a quality gate to save time. Prioritise by severity, how often it recurs, what it blocks downstream, effort, and expected savings.")

# (role, department, responsibility, perspective, [(task title, kind, runtimes, objective, input, output)])
ROLES = [
    ("Employee Performance Analyst", "Performance", "Judge how reliable and how good each employee's work was, and what keeps going wrong.", "reliability and recurring mistakes", [
        ("Collect the evidence", "hr_evidence", "deterministic", "Gather the project's numbers: runs, time, tokens, retries, outcomes, feedback and audit rounds, each with its state.", "Which project to review.", "JSON evidence report."),
        ("Assess employee performance", "", "", "From the evidence, judge each employee and role: first-time rate, retries, open feedback from QA, audit and the owner, and mistakes that recur. " + RULES,
         "The evidence report.", FINDINGS)]),
    ("Model and Workflow Analyst", "Models and workflow", "Judge which models and harnesses suit which tasks, and where the workflow wastes time.", "models, harnesses, bottlenecks", [
        ("Assess models, harnesses and workflow", "", "", "Compare models and harnesses only on the same kind of task. Find bottlenecks, redundant reviews, excess rework, and time lost to model loading or retries. " + RULES,
         "The evidence report.", FINDINGS)]),
    ("Learning and Improvement Specialist", "Learning and improvement", "Turn feedback and findings into concrete changes to employee, skill and task definitions.", "better definitions", [
        ("Propose improvements to definitions", "", "", "From the open feedback and findings in the evidence, propose exact changes to a role, a skill or a task template: what text to change and why. " + RULES,
         "The evidence report.", FINDINGS)]),
    ("Production Advisor", "Production planning", "Say what a project cost in time and money and what to choose next time for a deadline or a budget.", "time, cost and routes", [
        ("Advise on how to run the next project", "", "", "From the time and local cost in the evidence, say where the time went by stage and what route to take next time: the fast path when time is short, the full path when quality leads. "
         "Local cost uses the owner's hourly rate; other harnesses have no cost here. " + RULES, "The evidence report.", FINDINGS)]),
]
DIRECTOR = ("HR Director", "HR", "Consolidate the analysts' findings, prioritise them and advise the owner; change nothing until the owner decides.", "the studio's way of working",
            ("Consolidate the HR review", "hr_report", "", "Merge the analysts' findings: drop duplicates and weak claims, keep each finding's evidence and sample size, rank by priority, and give the owner a short summary. " + RULES,
             "The analysts' findings.", FINDINGS))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="kathasutra")
    app = ap.parse_args().app
    ctx = studio_ctx(default_context())  # the studio has its own database
    try:
        ctx.db.commit()
        shutil.copy2(studio_root(ctx) / "riddhi.sqlite", studio_root(ctx) / "riddhi.sqlite.before-hr.bak")
        pack = next((p for p in studio._rows(ctx, "genre_packs") if p["name"] == PACK), None) or studio._simple_add("genre_packs")(ctx, {"name": PACK, "description": "How the studio works: people, models, time and cost."})["genre_pack"]
        have_sk = {s["name"]: s["id"] for s in studio._rows(ctx, "skills")}
        sk = have_sk.get("Read an HR evidence report") or studio.skill_add(ctx, {"name": "Read an HR evidence report", "description": "Judge process, not story: separate employee, skill, task, model, harness, workflow and context; state sample sizes; unknown is not zero.", "text": RULES})["skill"]["id"]
        roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == app and r["section"] == SECTION and r["status"] == "active"}

        def put(name, level, dept, resp, view, tasks):
            req = {"name": name, "app": app, "section": SECTION, "department": dept, "level": level, "responsibility": resp, "skillIds": [sk],
                   "goalTemplate": resp[:-1] + ".", "rubric": view, "source": "hr"}
            row = roles.get(name)
            role = (studio._simple_update("role_templates")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("role_templates")(ctx, req))["role_template"]
            roles[name] = role
            have = {x["title"]: x for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == role["id"]}
            out = {}
            for title, kind, rt, obj, inp, schema in tasks:
                treq = {"roleTemplateId": role["id"], "title": title, "objective": obj, "inputSpec": inp, "outputSchema": schema, "acceptance": OK, "kind": kind, "skillIds": [sk],
                        "source": "hr", **({"runtimes": rt} if rt else {})}
                row = have.get(title)
                out[title] = (studio._simple_update("task_templates")(ctx, {"id": row["id"]} | treq) if row else studio._simple_add("task_templates")(ctx, treq))["task_template"]["id"]
            return out
        tid = {}
        for name, dept, resp, view, tasks in ROLES:
            tid |= put(name, "lead", dept, resp, view, tasks)
        n, dept, resp, view, task = DIRECTOR
        tid |= put(n, "owner", dept, resp, view, [task])
        steps = [{"key": "e", "taskTemplateId": tid["Collect the evidence"], "dependsOn": []}]
        steps += [{"key": k, "taskTemplateId": tid[t], "dependsOn": ["e"]} for k, t in (("p", "Assess employee performance"), ("m", "Assess models, harnesses and workflow"),
                                                                                         ("l", "Propose improvements to definitions"), ("a", "Advise on how to run the next project"))]
        steps.append({"key": "d", "taskTemplateId": tid["Consolidate the HR review"], "dependsOn": ["p", "m", "l", "a"]})
        req = {"name": "HR review", "app": app, "section": SECTION, "steps": steps, "inputSpec": "Which project to review, and the scope (a stage or the whole project).",
               "description": "Evidence by plain code, four analysts read it, the HR director consolidates findings into the improvement register for the owner."}
        old = next((w for w in studio._rows(ctx, "workflows") if w["app"] == app and w["name"] == "HR review"), None)
        workflows.workflow_update(ctx, {"workflowId": old["id"]} | req) if old else workflows.workflow_add(ctx, req)
        name = f"{app.capitalize()} HR" if app != "kathasutra" else "KathaSutra HR"
        div = next((d for d in studio._rows(ctx, "divisions") if d["name"] == name and d["status"] == "active"), None)
        if not div:
            made = studio.division_create(ctx, {"name": name, "app": app, "genrePackId": pack["id"], "roleTemplateIds": [r["id"] for r in roles.values()]})
            for e in made["employees"]:  # the HR director answers to the owner (you), not to a production director
                if e["level"] == "owner":
                    studio._save(ctx, "virtual_employees", studio._get(ctx, "virtual_employees", e["id"], "employee") | {"reports_to": ""})
            print("division", made["divisionId"], [e["name"] for e in made["employees"]])
        else:
            print("division exists", div["id"], "+", len(studio.division_grow(ctx, {"divisionId": div["id"]})["employees"]), "people")
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
