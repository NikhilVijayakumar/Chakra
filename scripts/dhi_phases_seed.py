"""Give every Dhi workflow the same phases, as data in Samanvaya: propose, owner permission, plan, the work, verify, audit, owner review.

Run after dhi_studio_seed.py. Safe to run again: a workflow that already has a `plan` step is left as you edited it. Everything this creates (stages, task
templates, steps) is edited afterwards in Samanvaya; nothing about the phases is in the code.

  python scripts/dhi_phases_seed.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

APP = "dhi"
PM, AUDIT = "Project Manager / Scrum Master", "Audit Lead"
# phase -> (stage name, what the stage delivers)
STAGES = [("Propose", "What will be done and why, for the owner's permission."), ("Plan", "The work as epics, stories and tasks."),
          ("Implement", "The work itself."), ("Verify", "The result checked against the plan."), ("Audit", "The work and the way it was made, judged."),
          ("Owner review", "The owner decides on the result.")]
SECTIONS = ("Strategy", "Commercial", "Operations", "Technology", "Finance", "Legal", "Funding")
LEAD_OF = {"Strategy": "Strategy Director", "Commercial": "Commercial Director", "Operations": "Operations Director", "Technology": "Technology & R&D Director",
           "Finance": "Finance Lead", "Legal": "Legal Research Lead", "Funding": "Funding Research Lead"}


def seed(ctx) -> list[str]:
    studio.planning_team(ctx, {"app": APP})  # the manager, the analyst and the audit lead every app has (left alone when they exist)
    roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
    tasks = {(t["role_template_id"], t["title"]): t["id"] for t in studio._rows(ctx, "task_templates")}
    stages = {(s["section"], s["name"]): s["id"] for s in studio._rows(ctx, "stages") if s["app"] == APP}
    done = []

    def stage(section, name, goal):
        if (section, name) not in stages:
            pos = [n for n, _ in STAGES].index(name) + 1
            stages[(section, name)] = studio._simple_add("stages")(ctx, {"app": APP, "section": section, "position": pos, "name": name, "description": goal, "output": goal})["stage"]["id"]
        return stages[(section, name)]

    def task(role, title, objective, stage_id, *, human=False, kind=""):
        key = (roles[role]["id"], title)
        if key not in tasks:
            tasks[key] = studio._simple_add("task_templates")(ctx, {
                "roleTemplateId": key[0], "title": title, "objective": objective, "kind": kind, "source": "dhi", "stage": stage_id,
                "runtimes": "human" if human else "", "inputSpec": "The question, the company data this section may read, and the earlier steps' work.",
                "outputSchema": "Findings with evidence." if not human else "The owner's decision and comments.",
                "acceptance": "Every claim names its evidence; unknown is said to be unknown." if not human else "The owner approves, rejects or changes."})["task_template"]["id"]
        return tasks[key]

    for wf in [w for w in studio._rows(ctx, "workflows") if w["app"] == APP and w["status"] == "active"]:
        steps = json.loads(wf["steps"])
        if any(s["key"] == "plan" for s in steps):
            continue
        sec, lead = wf["section"], LEAD_OF[wf["section"]]
        st = {n: stage(sec, n, g) for n, g in STAGES}
        head = [
            {"key": "propose", "taskTemplateId": task(lead, "Propose and justify", "Say what will be done, why it is recommended, the alternatives and the risks, so the owner can decide whether to start.", st["Propose"]),
             "dependsOn": [], "stage": st["Propose"]},
            {"key": "permit", "taskTemplateId": task(lead, "Owner permission to start", "The owner reads the proposal and approves, rejects or changes it. Nothing starts before this.", st["Propose"], human=True),
             "dependsOn": ["propose"], "stage": st["Propose"]},
            {"key": "plan", "taskTemplateId": task(PM, "Plan the work as epics, stories and tasks",
                                                    "Break the question into epics (the lead and the manager), stories from each epic (the lead and the team) and tasks from each story, with acceptance for each. QA may add epics, stories and tasks of its own, such as regression.", st["Plan"]),
             "dependsOn": ["permit"], "stage": st["Plan"]}]
        body = []
        for s in steps:
            kind = "Verify" if s["key"] == "review" else "Implement"
            deps = s["dependsOn"] or ["plan"]
            body.append(s | {"dependsOn": deps, "stage": st[kind]} | ({"title": "Verify against the plan: independent review"} if s["key"] == "review" else {}))
        tail = [
            {"key": "audit", "taskTemplateId": task(AUDIT, "Audit the work and how it was made", "Check the result and the process against the plan and the verification: evidence, sources, decisions, trail.", st["Audit"]),
             "dependsOn": ["review"], "stage": st["Audit"]},
            {"key": "owner_review", "taskTemplateId": task(lead, "Owner reviews the result", "The owner reviews the verified and audited result and approves, rejects or changes it.", st["Owner review"], human=True),
             "dependsOn": ["audit"], "stage": st["Owner review"]}]
        workflows.workflow_update(ctx, {"workflowId": wf["id"], "steps": head + body + tail})
        done.append(wf["name"])
    ctx.db.commit()
    return done


def main() -> int:
    ctx = studio.studio_ctx(default_context())
    ctx.db.commit()
    root = studio.studio_root(ctx)
    shutil.copy2(root / "riddhi.sqlite", root / "riddhi.sqlite.before-dhi-phases.bak")
    print("phases added to:", ", ".join(seed(ctx)) or "nothing (already done)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
