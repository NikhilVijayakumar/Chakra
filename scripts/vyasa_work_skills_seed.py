"""Skills that tell Vyasa's employees how to record their work and audit guidelines, attached to their roles; and the `Guideline authoring` workflow.

Safe to run again: a skill or workflow that exists is left as you edited it.

  CHAKRA_HOME=<data> python scripts/vyasa_work_skills_seed.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

APP = "vyasa"
EVERYONE = "*"
LEADS = "lead"
# name -> (who gets it: role names, "*" everyone, "lead" every lead; description; text)
SKILLS = {
    "Recording work in Yojana": (EVERYONE, "How an employee creates and records its own work.", """
Everything you decide is recorded under your name. End your answer with a ```work block, one JSON object per line, with "verb" and the fields below.
("$1" is the id the first line made.) A person at a terminal uses `chakra work <verb> --field value` instead.
- task-create --title --objective [--assignee] [--item] [--minutes]
- minutes --task --attendees --points --decisions --open
- plan --task --text            only on your own task
- verify --task --verdict pass|fail --notes      never your own work
- log                            read who did what before you start
Only product owners create projects. Product owners and the scrum master create milestones, epics and stories, always from minutes."""),
    "Writing minutes": (EVERYONE, "What a discussion must leave behind.", """
Record: who took part; the points each raised; what was decided and why; what is still open and who will close it.
Write what was said, not what you wish had been. A disagreement that was not resolved stays in `open`."""),
    "Planning a story as lead": (LEADS, "From a story to tasks, with the team.", """
1. Read the story and its minutes. 2. Ask your developers and the QA lead what is unclear; at most 3 rounds, then take it to the product owner.
3. Record the minutes on your planning task. 4. Create one task per piece of work with `task-create --minutes <your planning task>`, size it S, M or L
in the title, and name the developer. The QA lead creates the QA tasks from the story, not from the code."""),
    "Verification and sign off": (("QA Lead", "QA Tester", "Audit Lead"), "Check work against the story.", """
Check every acceptance criterion, not the code's intention. Record with `verify`: what you checked, what you could not check, and pass or fail.
A lead signs off only when every task of the story is done and every finding is closed."""),
    "Authoring a guideline": (LEADS, "A principle that can be checked.", """
Collect evidence first. A principle is one sentence that someone can check: say how (code, graph or judgement). Ask your specialists to challenge
each one; drop what they cannot check. Keep what did not change. Publish only what the minutes agreed."""),
    "Auditing against guidelines": (EVERYONE, "Judge a repository against the locked principles.", """
Run `vyasa principles <repository>`. Judge each principle of your own area: pass, fail or not checked, with file and line. Change nothing.
Not checked is never a pass."""),
}
AUTHORING = [  # key, role, title, objective, stage, depends on
    ("raise", "Guidelines Product Owner", "Guidelines: raise and discuss", "Say what guideline work is needed. Gather the leads' views and record the minutes on this task.", "Understand", []),
    ("need", "Business Analyst", "Guidelines: what is needed", "From the minutes, say what each lead area needs and what is out of scope.", "Understand", ["raise"]),
    ("stories", "Project Manager / Scrum Master", "Guidelines: epics and stories",
     "From the minutes, create the milestone, epics and one story per lead area, each given to its lead with `story-create`.", "Plan", ["need"]),
    ("publish", "Guidelines Steward", "Guidelines: publish new versions",
     'When the leads have finished their tasks: resolve conflicts and answer with JSON only: {"guidelines": [{"scope": "...", "aspect": "...", '
     '"add": [{"text": "...", "check": "code|graph|judgement"}], "replace": [{"number": 1, "text": "...", "check": "..."}], "remove": []}]}.', "Sign off", ["stories"]),
]


def seed(ctx) -> dict:
    roles = [r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"]
    have = {s["name"]: s["id"] for s in studio._rows(ctx, "skills")}
    added = {"skills": 0, "roles": 0, "workflows": 0}
    give: dict[str, list[str]] = {}
    for name, (who, about, text) in SKILLS.items():
        if name not in have:
            have[name] = studio.skill_add(ctx, {"name": name, "description": about, "text": f"# {name}\n{text}"})["skill"]["id"]
            added["skills"] += 1
        for role in roles:
            if who == EVERYONE or (who == LEADS and role["level"] == "lead") or (isinstance(who, tuple) and role["name"] in who):
                give.setdefault(role["id"], []).append(have[name])
    for role in roles:
        mine = [i for i in role["skill_ids"].split(";") if i]
        wanted = list(dict.fromkeys([*mine, *give.get(role["id"], [])]))
        if wanted != mine:
            studio._simple_update("role_templates")(ctx, {"id": role["id"], "skillIds": wanted})
            ctx.db.execute("UPDATE c_role_templates SET is_dirty=0 WHERE id=?", (role["id"],))
            added["roles"] += 1
    if not any(w["app"] == APP and w["name"] == "Guideline authoring" for w in studio._rows(ctx, "workflows")):
        by = {r["name"]: r["id"] for r in roles}
        stages = {s["name"]: s["id"] for s in studio._rows(ctx, "stages") if s["app"] == APP}
        steps = []
        for key, role, title, objective, stage, after in AUTHORING:
            tid = studio._simple_add("task_templates")(ctx, {"roleTemplateId": by[role], "title": title, "objective": objective, "source": APP,
                                                             "inputSpec": "The request and the minutes.", "outputSchema": "As the task says.",
                                                             "acceptance": "What was not agreed is not created."})["task_template"]["id"]
            ctx.db.execute("UPDATE c_task_templates SET is_dirty=0 WHERE id=?", (tid,))
            steps.append({"key": key, "taskTemplateId": tid, "dependsOn": after, **({"stage": stages[stage]} if stage in stages else {})})
        made = workflows.workflow_add(ctx, {"name": "Guideline authoring", "app": APP, "section": "Engineering", "steps": steps, "kind": "generate",
                                            "inputSpec": "What prompted it.", "description": "Discuss, plan by lead, and publish new guideline versions."})["workflow"]
        ctx.db.execute("UPDATE c_workflows SET is_dirty=0 WHERE id=?", (made["id"],))
        added["workflows"] += 1
    ctx.db.execute("UPDATE c_skills SET is_dirty=0 WHERE name IN (" + ",".join("?" * len(SKILLS)) + ")", list(SKILLS))
    ctx.db.commit()
    return added


if __name__ == "__main__":
    print(seed(studio.studio_ctx(default_context())))
