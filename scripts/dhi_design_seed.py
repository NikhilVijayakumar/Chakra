"""Dhi's workforce design team in the shared studio: the people who design AI employees and their tasks, and the workflows they follow. All of it is data: edit the
roles, the task text, the examples and the workflows afterwards in Samanvaya, or in the `alignment`/`tool` policy rows; no code changes.

  python scripts/dhi_design_seed.py

Run scripts/dhi_studio_seed.py first (the Dhi app and its shared directors). Safe to run again: anything that exists is left as you edited it.
Use:  dhi advise {workflow: "Design a role", question: "Design a Clue Trail Editor for the Plot section of KathaSutra"}   (name an existing role by its id, RT004, to improve it)
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

APP, PACK, SECTION = "dhi", "Company management", "Design"
LIMIT = " You propose; a person approves. Never apply a change yourself."

NAMES = ("Names follow the studio's rules: a ROLE is 2 to 5 words each starting with a capital, saying the work and its level (Thriller Pacing Editor); a TASK is a short instruction "
         "starting with a verb and no full stop (Write the logline); a SKILL is lower case words joined by hyphens, at most 5 (cause-and-effect-chain). A person's name is given by the studio.")
SHARE = ("Reuse what already exists, but never copy a persona. Output templates and tools are shared: when a task has the same shape as others (QA and review, brainstorming, backlog, epic, story or sprint planning, "
         "research, populating a backstory), use an existing output template and tool from the evidence, or if none fits propose one with add_output_template so the next role can use it. "
         "The persona and the task's objective stay specific to this role: a different person with their own goal, perspective and wording, because depth comes from that, not from the shared shape.")
PERSONA = ("Design the persona like the best person in the world at this work. Say who that is in one line (the real-world expert it is modelled on) and what makes them excellent. "
           "GOAL: the outcome they own, as 3 to 5 numbered imperative steps a small model can follow. RESPONSIBILITY: what they own and what they do not own, so no other role overlaps. "
           "PERSPECTIVE (backstory): their experience, the standards they hold, the habits that make their work reliable, and what they never do. Specific beats grand: no 'passionate expert'. "
           "For each line, be able to say why it makes the work better. " + SHARE)
TASKS = ("Define every task the role does. For each task give: TITLE (a verb phrase); OBJECTIVE (what to do in numbered steps; name the skills and tools the persona uses and say why each helps); "
         "INPUT (exactly what the task is given); OUTPUT (the exact structure, then one worked example); ACCEPTANCE (how anyone can tell it is good enough); VALIDATION (what code can check). "
         "One job per task: if it does two things, make two tasks. A task a small model can do in one answer is the goal.")
CHANGES = ('Then give "changes": the steps that make this real. Steps, in order: {"op":"add_skill","name":"","description":""} for each skill that does not exist yet; '
           '{"op":"add_role","ref":"r","name":"","section":"","department":"","level":"specialist","app":"","goalTemplate":"","responsibility":"","rubric":"<the perspective>","skills":["skill-name"]}; '
           'then, for each shared structure that does not exist yet, {"op":"add_output_template","name":"<the shape, not the role: Review findings, Brainstorm options, Epic plan>","sections":[{"heading":"","static":"","slot":true}]}; '
           'then one {"op":"add_template","roleRef":"r","title":"","objective":"","inputSpec":"","outputSchema":"<structure plus example>","acceptance":"","validationRules":"","skills":["skill-name"],"tools":["alignment"]} per task. '
           'To improve an existing role instead, give {"op":"set","table":"role_templates","id":"RT004","fields":{"goal_template":""}} or {"op":"set","table":"task_templates","id":"TT001","fields":{"objective":""}} '
           'or {"op":"append","table":"role_templates","id":"RT004","field":"skill_ids","value":"SK001"}. ' + NAMES)
FINAL = ('Answer with one JSON object with the string keys title, summary, evidence, assumptions, alternatives, risks, and the list "changes" described in your task. '
         "JSON only, no text around it.")

# section roles: (role, responsibility, [(task title, kind, tools, objective, input, output, acceptance)])
TEAM = [
    ("Persona Designer", "Design an AI employee's persona and tasks so a small model does excellent, reliable work.", [
        ("Design the persona and its tasks", "", "role_definition;role_tasks;skill_catalog;alignment;output_templates",
         PERSONA + " " + TASKS + " " + NAMES + " If the question names an existing role, start from its definition and its findings and change only what is wrong.",
         "The question, and the evidence on the role if it exists.", "A persona (goal, responsibility, perspective) and a list of tasks, each with the fields above.",
         "Every line of the persona is specific and says why it helps; every task has structure and an example.")]),
    ("Template Expert", "Make each task's expected output structured, checkable and shared wherever the same shape recurs.", [
        ("Improve the tasks' templates", "", "role_tasks;alignment;skill_catalog;output_templates",
         "Read the persona designer's tasks. For each: is the output a fixed structure with an example a small model can copy? Can code validate it? Does the objective say which skill and tool to use and why? "
         "Is any task two jobs? " + SHARE + " Name the shared output template and tools each task should use, or the new one to add. Rewrite only what is weak. " + NAMES, "The persona designer's work and the evidence.", "The improved tasks, each with what you changed and why.",
         "Each task has a structure, an example, acceptance and something code can check.")]),
    ("Alignment Reviewer", "Find where the persona, skills, tasks and expected outputs disagree or confuse.", [
        ("Check the design for conflicts", "review", "alignment;role_definition;role_tasks",
         "Check the design against the evidence. Does the goal match the tasks? Does any skill contradict a task's output or go unused? Does the persona prepare them for the task? "
         "Do two tasks or two roles overlap? Is anything ambiguous to a small model? Do all names follow the rules? List each problem with the line it is in and the fix. " + NAMES,
         "The design and the alignment findings.", "A list of problems, each with where and the fix; or 'no conflicts' with what you checked.",
         "Each problem names the exact text it is about.")]),
]
LEAD = ("Workforce Design Lead", "Consolidate the design into one proposed change for a person to approve.", (
    "Make the final design", "", "", "Take the persona designer's design, the template expert's improvements and the reviewer's problems. Settle each problem; keep what is best. " + CHANGES,
    "The team's work.", FINAL, "The changes are valid steps, in order, and follow the naming rules."))
WORKFLOWS = {
    "Design a role": ["Persona Designer", "Template Expert", "Alignment Reviewer"],
    "Improve a role": ["Persona Designer", "Alignment Reviewer"],
}


def seed(ctx) -> None:
    pack = next(p for p in studio._rows(ctx, "genre_packs") if p["name"] == PACK)
    roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
    tasks = {(t["role_template_id"], t["title"]): t["id"] for t in studio._rows(ctx, "task_templates")}

    def role(name, level, resp):
        if name not in roles:
            roles[name] = studio._simple_add("role_templates")(ctx, {"name": name, "app": APP, "section": SECTION, "department": SECTION, "level": level, "responsibility": resp + LIMIT,
                                                                     "goalTemplate": resp, "source": "dhi"})["role_template"]
        return roles[name]

    def task(rname, title, kind, tools, objective, inp, out, ok):
        key = (roles[rname]["id"], title)
        if key not in tasks:
            tasks[key] = studio._simple_add("task_templates")(ctx, {"roleTemplateId": key[0], "title": title, "objective": objective, "kind": kind, "tools": tools.split(";") if tools else [],
                                                                    "inputSpec": inp, "outputSchema": out, "acceptance": ok, "source": "dhi"})["task_template"]["id"]
        return tasks[key]

    ids = [role(LEAD[0], "owner", LEAD[1])["id"], *(role(n, "lead", r)["id"] for n, r, _ in TEAM)]
    name = f"Dhi {SECTION}"
    div = next((d for d in studio._rows(ctx, "divisions") if d["name"] == name and d["status"] == "active"), None)
    studio.division_grow(ctx, {"divisionId": div["id"]}) if div else studio.division_create(ctx, {"name": name, "app": APP, "genrePackId": pack["id"], "roleTemplateIds": ids})
    existing = {w["name"] for w in studio._rows(ctx, "workflows") if w["app"] == APP}
    for wname, members in WORKFLOWS.items():
        if wname in existing:
            continue
        by = {n: (title, kind, tools, obj, inp, out, ok) for n, _, ts in TEAM for title, kind, tools, obj, inp, out, ok in ts}
        steps = [{"key": f"s{i}", "taskTemplateId": task(n, *by[n]), "dependsOn": [f"s{i - 1}"] if i else []} for i, n in enumerate(members)]
        steps.append({"key": "lead", "taskTemplateId": task(LEAD[0], *LEAD[2]), "dependsOn": [s["key"] for s in steps]})
        workflows.workflow_add(ctx, {"name": wname, "app": APP, "section": SECTION, "steps": steps, "inputSpec": "What role to design (or the id of the role to improve).",
                                     "description": "Design or improve an AI employee: persona, tasks, skills and expected outputs, as one change for a person to approve."})
    ctx.db.commit()


def main() -> int:
    ctx = studio.studio_ctx(default_context())
    root = studio.studio_root(ctx)
    ctx.db.commit()
    shutil.copy2(root / "riddhi.sqlite", root / "riddhi.sqlite.before-dhi-design.bak")
    seed(ctx)
    print("Design team:", sum(e["app"] == APP and e["section"] == SECTION and e["status"] == "active" for e in studio._rows(ctx, "virtual_employees")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
