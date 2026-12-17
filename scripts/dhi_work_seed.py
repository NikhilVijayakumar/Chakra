"""Dhi's way of working, as Samanvaya data: the people involved give their view, the CEO holds the discussion and writes the minutes, the manager plans and hands
epics and stories to leads, leads break stories into tasks, and each task is verified. Everything here is edited afterwards in Samanvaya.

Run after dhi_phases_seed.py; only workflows with a `plan` step change. Safe to run again: what exists is left as you edited it.

  CHAKRA_HOME=<data> python scripts/dhi_work_seed.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import policy, studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

APP, CEO, PM, REVIEWER = "dhi", "Virtual CEO", "Project Manager / Scrum Master", "Independent Reviewer"
TEMPLATES = {
    "Dhi minutes": ["Attendees", "Who said what", "Decisions and why", "Open points and who closes them", "What happens next"],
    "Dhi plan": ["Goal", "Approach", "Who does what", "Epics and stories", "How it is verified", "Risks"],
    "Dhi task detail": ["What to do", "Inputs", "Steps", "Done when", "How QA checks it"],
}
SKILL = "Recording work in Yojana (Dhi)"
TEXT = f"""
Everything you say is saved on your task in Yojana under your name. To create or record work, end your answer with a ```work block, one JSON object
per line. "$1" is the id the first line made. Use the ids from "People" and your task id.
- {{"verb":"milestone-create","name":"","goal":""}}                                     CEO or scrum master
- {{"verb":"epic-create","milestone":"","title":"","goal":"","minutes":"<task with minutes>"}}   CEO or scrum master
- {{"verb":"story-create","epic":"","title":"","description":"","acceptance":"","assignee":"<a lead>","minutes":""}}   CEO or scrum master
- {{"verb":"minutes","attendees":"","points":"<who said what>","decisions":"","open":""}}          anyone on the project
- {{"verb":"task-create","title":"","objective":"","assignee":"","item":"<story id>","minutes":""}}   CEO, scrum master, or a lead with minutes
- {{"verb":"plan","text":""}}                                                         only on your own task
- {{"verb":"verify","task":"","verdict":"pass or fail","notes":""}}                     a lead or the {REVIEWER}, never your own work

The {REVIEWER} verifies every added task before the review is done.

Planning a story as lead: discuss it with your team, record the minutes, then create the tasks. Write each objective with these headings:
{", ".join(TEMPLATES["Dhi task detail"])}.
Create only what the work needs: advice and brainstorming end with minutes and a plan, not with epics.
"""
VIEW = ("Give your view before the work is planned", "Say from your own role what the question needs, your ideas, the risks, and what you would do. Disagree where you do.")
DISCUSS = ("Discuss with the people involved and decide what next",
           "You own this project. Record who said what from their views, weigh it, and decide what happens next: brainstorm further, or plan and build.")
PLAN = ("Plan the work and hand it to the leads",
        "Plan from the minutes of the discussion: the overall idea, who does what and how it is verified. If something has to be built, create the milestone, "
        "epics and stories, each story given to a lead. If it is advice or brainstorming, write the plan only.")


def seed(ctx) -> list[str]:
    have = {r["name"].lower() for r in policy.rows(ctx.db, "template")}
    for name, heads in TEMPLATES.items():
        if name.lower() not in have:
            policy.save(ctx, {"kind": "template", "name": name, "data": {"sections": [{"heading": h, "static": "", "slot": True} for h in heads]}, "dataSource": "virtual"})

    roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
    skill = next((s["id"] for s in studio._rows(ctx, "skills") if s["name"] == SKILL), None)
    if not skill:
        skill = studio.skill_add(ctx, {"name": SKILL, "description": "How a Dhi employee records and creates work.", "text": f"# {SKILL}\n{TEXT}"})["skill"]["id"]
        for role in roles.values():
            studio._simple_update("role_templates")(ctx, {"id": role["id"], "skillIds": [*filter(None, role["skill_ids"].split(";")), skill]})

    tasks = {(t["role_template_id"], t["title"]): t["id"] for t in studio._rows(ctx, "task_templates")}
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}

    def task(role_id, title, objective):
        if (role_id, title) not in tasks:
            tasks[(role_id, title)] = studio._simple_add("task_templates")(ctx, {
                "roleTemplateId": role_id, "title": title, "objective": objective, "source": APP, "inputSpec": "The question and the earlier steps' work.",
                "outputSchema": "As the output structure says.", "acceptance": "Every point names who made it; what was not agreed is not created."})["task_template"]["id"]
        return tasks[(role_id, title)]

    skip = {roles[n]["id"] for n in (CEO, REVIEWER) if n in roles}
    done = []
    for wf in [w for w in studio._rows(ctx, "workflows") if w["app"] == APP and w["status"] == "active"]:
        steps = json.loads(wf["steps"])
        plan = next((s for s in steps if s["key"] == "plan"), None)
        if not plan or any(s["key"] == "discuss" for s in steps):
            continue
        working = [s for s in steps if s["key"] == "lead" or s["key"].startswith("s")]
        people = [r for r in dict.fromkeys(templates[s["taskTemplateId"]]["role_template_id"] for s in working) if r not in skip]
        stage = {"stage": plan["stage"]} if plan.get("stage") else {}
        views = [{"key": f"view{i}", "taskTemplateId": task(r, *VIEW), "dependsOn": [], **stage} for i, r in enumerate(people)]
        discuss = {"key": "discuss", "taskTemplateId": task(roles[CEO]["id"], *DISCUSS), "dependsOn": [v["key"] for v in views], "template": "Dhi minutes", **stage}
        planned = plan | {"taskTemplateId": task(roles[PM]["id"], *PLAN), "dependsOn": ["discuss"], "template": "Dhi plan"}
        workflows.workflow_update(ctx, {"workflowId": wf["id"], "steps": [*views, discuss, planned, *(s for s in steps if s["key"] != "plan")]})
        done.append(wf["name"])
    ctx.db.commit()
    return done


def main() -> int:
    ctx = studio.studio_ctx(default_context())
    ctx.db.commit()
    root = studio.studio_root(ctx)
    shutil.copy2(root / "riddhi.sqlite", root / "riddhi.sqlite.before-dhi-work.bak")
    print("discussion and handover added to:", ", ".join(seed(ctx)) or "nothing (already done)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
