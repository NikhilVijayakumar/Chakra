"""The task brief: the exact system and user prompt for one task, built the same way for every harness.

System prompt = the employee (role, goal, backstory) + the genre's rules + the text of the skills the role and task use.
User prompt = the task (objective, inputs, the finished work it builds on, output format, acceptance rules).
Nothing here calls a model; `lmstudio.py` (or a person, or an agent harness) sends it. A hash of the two prompts is the prompt version.
"""
from __future__ import annotations

import hashlib
import re

from pathlib import Path

from . import qa, studio, studiodocs, studioprojects, vfs
from .errors import ChakraError

CONTEXT_TOKENS = 40000  # what the local models are run with
ANSWER_TOKENS = 6000  # kept free for the reply
MEMORY_CHARS = 4000  # the newest part of the project memory a brief carries
CHARS_PER_TOKEN = 3  # a cautious estimate for mixed text
CUT = "\n[... cut to fit the context ...]"


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(0, limit - len(CUT))] + CUT


def _body(text: str) -> str:
    """A skill file without its front matter."""
    m = re.match(r"\A---\s*\n.*?\n---\s*\n", text, re.S)
    return text[m.end():].strip() if m else text.strip()


def skill_file(ctx, skill_id: str) -> str:
    return f"skills/{skill_id}.md"


def genre_rules_file(ctx, pack_id: str) -> str:
    return f"genres/{pack_id}/rules.md"


def direction_file(ctx, pack_id: str, section: str, stage: str) -> str:
    """The genre's creative direction for one stage of a section; `<stage>.qa.md` beside it is for those who check the work."""
    return f"genres/{pack_id}/{section}/{stage}.md"


def import_assets(ctx, app: str, repo: Path) -> dict:
    """Copy the text of the ported skills and the genre rules into the studio folder, so a run never reads a product repository.
    Existing copies are replaced by the source's current text. The repository is only read."""
    skills = rules = 0
    for s in studio._rows(ctx, "skills"):
        prefix = f"{app}:"
        src = repo / s["source_path"][len(prefix):] if s["source_path"].startswith(prefix) else None
        if src and src.is_file():
            vfs.write(ctx, skill_file(ctx, s["id"]), _body(src.read_text("utf-8")))
            skills += 1
    for g in studio._rows(ctx, "genre_packs"):
        m = re.search(rf'"source": "{re.escape(app)}:([^"]+)"', g["parameters"] or "")
        src = (repo / m.group(1)).parent / "rules.md" if m else None
        if src and src.is_file():
            vfs.write(ctx, genre_rules_file(ctx, g["id"]), src.read_text("utf-8"))
            rules += 1
    return {"skills": skills, "genreRules": rules}


def asset_import(ctx, req: dict) -> dict:
    app = studio._one_of(studio._t(req, "app", required=True), studio.known_apps(ctx), "app")
    repo = Path(studio._t(req, "repoPath", required=True))
    if not repo.is_dir():
        raise ChakraError("not_found", f"no repository folder at {repo}")
    return import_assets(ctx, app, repo)


def _fill(text: str, values: dict) -> tuple[str, set]:
    left: set = set()

    def one(m):
        k = m.group(1)
        if k in values:
            return str(values[k])
        left.add(k)
        return m.group(0)
    return re.sub(r"\{([a-z_][a-z0-9_]*)\}", one, text), left


def build(ctx, p, task: dict, req: dict) -> dict:
    """The brief for `task` (a backlog row of project `p`)."""
    emp_id = task["assignee_id"]
    if not emp_id:
        raise ChakraError("validation_failed", f"task {task['id']} has no assignee")
    emp = studio._get(ctx, "virtual_employees", emp_id, "employee")
    role = studio._get(ctx, "role_templates", emp["role_template_id"], "role template")
    div = studio._get(ctx, "divisions", emp["division_id"] or p.row["division_id"], "division")  # a director or head works in the project's division
    pack = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")
    tpl = next((t for t in studio._rows(ctx, "task_templates") if t["id"] == task["task_template_id"]), None)
    skill_ids = list(dict.fromkeys(i for i in (role["skill_ids"] + ";" + (tpl["skill_ids"] if tpl else "")).split(";") if i))
    skills = {s["id"]: s for s in studio._rows(ctx, "skills")}
    warnings: list[str] = []
    values = {"genre": pack["name"], "role": role["name"], "department": emp["department"], "name": emp["name"], **(req.get("variables") or {})}
    left: set = set()
    parts = {}
    for key in ("objective", "inputs", "output_schema", "acceptance"):
        parts[key], miss = _fill(task.get(key, ""), values)
        left |= miss
    if task.get("kind", "").startswith("brainstorm_") and task["kind"] not in ("brainstorm_ideate", "brainstorm_consolidate"):
        session = vfs.read_json(ctx, f"projects/{p.id}/brainstorming/{task['plan_for']}.json", {})
        if session.get("humanFeedback"):
            parts["inputs"] += f"\n\nHuman feedback on the consolidated ideas:\n{session['humanFeedback']}"
    if left:
        warnings.append("unfilled placeholders: " + ", ".join(sorted(left)) + " (pass them as variables)")

    # earlier work this task builds on: the saved output of each dependency
    earlier = []
    for dep_id in (d for d in task.get("depends_on", "").split(";") if d):
        dep = studioprojects._own_task(p, dep_id)
        if not dep.get("output_ref"):
            warnings.append(f"dependency {dep_id} ({dep['title']}) has no output yet")
            continue
        text = studioprojects.artifact_read(ctx, {**{k: req[k] for k in ("appId", "actorId") if k in req}, "projectId": p.id, "path": dep["output_ref"]})["content"]
        earlier.append([f"{dep['title']} ({dep['output_ref']})", text])

    independent = task.get("kind") == "brainstorm_ideate"
    memory = "" if independent else studiodocs.memory_read(ctx, {**{k: req[k] for k in ("appId", "actorId") if k in req}, "projectId": p.id}).strip()
    lessons = [] if independent else qa.lessons(ctx, emp["id"], task.get("task_template_id", ""), task["id"])

    rules_text = (vfs.read(ctx, genre_rules_file(ctx, pack["id"])) or "").strip()
    if not rules_text:
        warnings.append(f"genre '{pack['name']}' has no rules text (run asset-import)")
    stage = next((s["name"] for s in studio._rows(ctx, "stages") if s["id"] == task.get("stage")), "")
    if stage:  # only the stage's own direction: all of it would not fit the context
        path = direction_file(ctx, pack["id"], studio.division_section(ctx, div), stage)
        also = [path[:-3] + ".qa.md"] if (task.get("kind") or "").startswith("qa") else []
        rules_text = "\n\n".join(x.strip() for x in [rules_text, *(vfs.read(ctx, f) or "" for f in [path, *also])] if x.strip())
    skill_texts = []
    for sid in skill_ids:
        text = vfs.read(ctx, skill_file(ctx, sid))
        if sid not in skills:
            continue
        if text is not None:
            skill_texts.append([skills[sid]["name"], text.strip(), sid])
        else:
            warnings.append(f"skill '{skills[sid]['name']}' has no text (run asset-import)")

    sections: dict = {}  # what each part of the prompt is and how long, for the run log

    def system(rules_t: str, skill_t: list) -> str:
        head = (f"You are {emp['name']}, {role['name']} in the {div['name']} division ({pack['name']}).\nGoal: {emp['goal']}\nBackground: {emp['backstory']}\n\n"
                "Rules:\n- Do only the task you are given.\n- Work only from the material provided; do not invent facts it does not contain.\n"
                "- If something you need is missing, say so in your answer instead of guessing.\n"
                + ("- Reply in exactly the output format given, with nothing before or after it.\n" if parts["output_schema"] else
                   "- If you cannot follow the task or the agreed plan, answer only `DEVIATION:` and what you need decided; the level above answers.\n"))
        out = head
        sections["system"] = [["The employee and the rules", len(head)]]
        if rules_t:
            out += f"\n# Genre rules: {pack['name']}\n{rules_t}\n"
            sections["system"].append([f"Genre rules: {pack['name']}", len(rules_t)])
        for name, text, *_ in skill_t:
            out += f"\n# Skill: {name}\n{text}\n"
            sections["system"].append([f"Skill: {name}", len(text)])
        return out.strip()

    def user(earlier_t: list) -> str:
        out = f"# Task: {task['title']}\n{parts['objective']}\n"
        sections["user"] = [["The task", len(out)]]
        if parts["inputs"]:
            out += f"\n# Input\n{parts['inputs']}\n"
            sections["user"].append(["Input", len(parts["inputs"])])
        if memory:
            out += f"\n# Project memory\n{memory[-MEMORY_CHARS:]}\n"
            sections["user"].append(["Project memory", len(memory[-MEMORY_CHARS:])])
        if lessons:
            out += f"\n# Feedback to act on\n{lessons}\n"
            sections["user"].append(["Feedback to act on", len(lessons)])
        for title, text in earlier_t:
            out += f"\n# Earlier work: {title}\n{text}\n"
            sections["user"].append([f"Earlier work: {title}", len(text)])
        if parts["output_schema"]:
            out += f"\n# Output format\n{parts['output_schema']}\n"
            sections["user"].append(["Output format", len(parts["output_schema"])])
        if parts["acceptance"]:
            out += f"\n# It is accepted when\n{parts['acceptance']}\n"
            sections["user"].append(["Acceptance rules", len(parts["acceptance"])])
        return out.strip()

    limit = (int(req.get("contextTokens") or CONTEXT_TOKENS) - ANSWER_TOKENS) * CHARS_PER_TOKEN
    sys_t, usr_t = system(rules_text, skill_texts), user(earlier)
    over = len(sys_t) + len(usr_t) - limit
    if over > 0 and earlier:  # the finished work is cut first, evenly
        share = max(0, sum(len(t) for _, t in earlier) - over) // len(earlier)
        earlier = [[n, _cut(t, share)] for n, t in earlier]
        warnings.append("earlier work was cut to fit the context")
        usr_t = user(earlier)
        over = len(sys_t) + len(usr_t) - limit
    if over > 0 and rules_text:
        rules_text = _cut(rules_text, max(1000, len(rules_text) - over))
        warnings.append("genre rules were cut to fit the context")
        sys_t = system(rules_text, skill_texts)
        over = len(sys_t) + len(usr_t) - limit
    if over > 0:
        raise ChakraError("validation_failed", f"task {task['id']} does not fit the {limit // CHARS_PER_TOKEN + ANSWER_TOKENS}-token context even after cutting; split it into smaller tasks")
    return {"system": sys_t, "user": usr_t, "schema": parts["output_schema"], "tools": (tpl["tools"] if tpl else ""),
            "skills": [{"id": s[2], "name": s[0], "chars": len(s[1])} for s in skill_texts], "tokensEstimate": (len(sys_t) + len(usr_t)) // CHARS_PER_TOKEN,
            "promptVersion": hashlib.sha256((sys_t + "\0" + usr_t).encode()).hexdigest()[:12], "warnings": warnings,
            "sections": sections, "contextTokens": limit // CHARS_PER_TOKEN + ANSWER_TOKENS, "answerTokens": ANSWER_TOKENS,
            "employee": {"id": emp["id"], "name": emp["name"], "role": role["name"], "department": emp["department"]}, "taskTemplateId": task.get("task_template_id", "")}


def task_brief(ctx, req: dict) -> dict:
    p = studioprojects._p(ctx, req, write=False)
    return build(ctx, p, studioprojects._own_task(p, req.get("taskId")), req)


COMMANDS = {("studio", "task-brief"): task_brief, ("studio", "asset-import"): asset_import}
