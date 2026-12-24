"""The task brief: the exact system and user prompt for one task, built the same way for every harness.

System prompt = the employee (role, goal, backstory) + the genre's rules + the text of the skills the role and task use.
User prompt = the task (objective, inputs, the finished work it builds on, output format, acceptance rules).
Nothing here calls a model; `lmstudio.py` (or a person, or an agent harness) sends it. A hash of the two prompts is the prompt version.
"""
from __future__ import annotations

import hashlib
import re

from pathlib import Path

from . import knowchunks, messages, planframe, plotsettings, qa, studio, studiodocs, studioprojects, toolsets, vfs
from .errors import ChakraError

CONTEXT_TOKENS = 40000  # what the local models are run with
ANSWER_TOKENS = 6000  # kept free for the reply
MEMORY_CHARS = 4000  # the newest part of the project memory a brief carries
CHARS_PER_TOKEN = 3  # a cautious estimate for mixed text
CUT = "\n[... cut to fit the context ...]"


# Planning steps have no task template, so their skill comes with the step's kind. `skills/<kind>.md` in the studio replaces one.
PLAN_SKILLS = {
    "plan": ("Draft a plan", """- Start from the requirement, not from what is easy: restate the objective and what is out of scope.
- Write what you considered, what you chose and why, so a reader can see how you think and correct it.
- Split the work so that each part has one owner, one deliverable and a way to check it. A milestone is an outcome; an epic delivers part of a milestone; a story is one usable result with acceptance criteria; a task is one person's single step.
- Name what you need from another team, in what form and by when, and what you hand over to whom.
- List assumptions and open questions instead of inventing an answer."""),
    "consult": ("Review a plan", """- Do not simply agree. Check it from your speciality: missing requirements, wrong assumptions, risks, work nobody owns, tasks too big to verify.
- Check the hand-overs: does your part receive what it needs, and does the next team get what it needs?
- Each comment says what is wrong, why it matters and what to change."""),
    "plan_fill": ("Fit the standard plan to this input", """- Answer from the input only; quote names, numbers and limits exactly.
- Short entries, one fact each. Do not repeat the standard plan.
- If the input does not say something the work needs, list it as missing instead of inventing it."""),
    "plan_final": ("Finalise a plan and fill the backlog", """- Answer every review comment: what you changed, or why you did not.
- The entries you list become the backlog. Each needs a clear title, an outcome that can be checked and the right role.
- Order them by dependency; depend on another entry only when its output is really needed.
- Keep entries small and few: do not repeat what already exists and do not add work the requirement does not ask for."""),
    "plan_approval": ("Agree a plan", """- Approve only if you can start your part from it today and it meets the requirement.
- Revise for what would make the result wrong or leave you blocked, not for style. Say exactly what to change."""),
    "consult_up": ("Decide for the level below", """- Decide; do not return the question. Say what to do, why, and whether the plan changes.
- If it changes the work of another team, say which team and what they now receive."""),
    "correction": ("Correct your work", """- Fix what the feedback names and nothing else; keep the format and everything that was right.
- If the feedback cannot be met, say why instead of pretending."""),
    "verification": ("Verify a correction", """- Check the named problem first, then that nothing else changed for the worse.
- Never approve while the problem is still there."""),
}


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


SCORED = ("qa_signoff", "audit", "audit_report")
CHECKS = ("qa_review", "qa_signoff")


def _plans_of(p, task: dict) -> list[dict]:
    """The finished team plans behind the work a QA task checks: from the check, through the work it waits for, to the plan that work waited for."""
    tasks = {t["id"]: t for t in [*p.rows("Archive"), *p.rows("Backlog")]}
    deps = lambda t: [tasks[d] for d in t.get("depends_on", "").split(";") if d in tasks]  # noqa: E731
    near = deps(task)
    work = [t for t in near if not t.get("kind")] + [x for t in near if (t.get("kind") or "").startswith("qa") for x in deps(t) if not x.get("kind")]
    found = {x["id"]: x for t in work for x in deps(t) if x.get("kind") == "plan_final" and x.get("output_ref")}
    return list(found.values())


def build(ctx, p, task: dict, req: dict, *, resolve_private=False, full_source_window=False) -> dict:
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
    from . import evolve
    skill_ids = list(dict.fromkeys([*skill_ids, *evolve.template_skills(ctx, task.get("output_template", ""))]))  # the template brings the skills to use it
    skills = {s["id"]: s for s in studio._rows(ctx, "skills")}
    warnings: list[str] = []
    values = {"genre": pack["name"], "role": role["name"], "department": emp["department"], "name": emp["name"], **(req.get("variables") or {})}
    left: set = set()
    parts = {}
    private = {}
    for key in ("objective", "inputs", "output_schema", "acceptance"):
        parts[key], miss = _fill(task.get(key, ""), values)
        left |= miss
    if resolve_private:
        from . import dhiproduct

        parts["inputs"], private = dhiproduct.resolve_input(ctx, p.id, p.actor, parts["inputs"])
        if private:
            parts["inputs"] += "\n\nUse the private brief for the task. Keep its source text out of the output and shared work notes."
    if task.get("kind", "").startswith("brainstorm_") and task["kind"] not in ("brainstorm_ideate", "brainstorm_consolidate"):
        session = vfs.read_json(ctx, f"projects/{p.id}/brainstorming/{task['plan_for']}.json", {})
        if session.get("humanFeedback"):
            parts["inputs"] += f"\n\nHuman feedback on the consolidated ideas:\n{session['humanFeedback']}"
    if left:
        warnings.append("unfilled placeholders: " + ", ".join(sorted(left)) + " (pass them as variables)")

    kind_of = task.get("kind") or ""
    source_window = knowchunks.WINDOW.search(parts["inputs"]) if kind_of == "knowledge_extract" else None
    if source_window:
        # Older generated extraction tasks copied this instruction from their template.
        parts["objective"] = parts["objective"].removesuffix(" Keep the result under 1,500 tokens.")
        story, piece = source_window[1], int(source_window[2]) - 1
        if story != task.get("item_id"):
            raise ChakraError("validation_failed", "source window must belong to this task's story")
        chunks = knowchunks.load(ctx, p.id, story)
        if not 0 <= piece < len(chunks):
            raise ChakraError("validation_failed", "source window index is outside its snapshot")
        original_inputs = knowchunks.WINDOW.sub("", parts["inputs"]).rstrip()
        primary = "\n\nCURRENT SOURCE CHUNK\n" + chunks[piece]["text"]
        parts["inputs"] = original_inputs + primary
    if kind_of in SCORED:
        parts["objective"] += "\n\nThe score is a whole number from 0 to 100, not out of 10."

    # a check is made against the plan the checked work was done from; the plan goes first
    earlier = []
    artifact_inputs = []
    artifact_base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}

    def take_artifact(source):
        artifact = studioprojects.artifact_read(ctx, artifact_base | {"path": source["output_ref"]}, include_version=True)
        artifact_inputs.append({"path": artifact["path"], "version": artifact["version"], "taskId": source["id"]})
        return artifact["content"]

    plans = _plans_of(p, task) if kind_of in CHECKS else []
    if plans:
        parts["objective"] += ("\n\nCheck the work against its plan (given first below): name every point of the plan that the work missed or contradicts, "
                               "as a problem of the task that did it.")
    for plan in plans:
        text = take_artifact(plan)
        earlier.append([f"The plan to check against: {plan['title']}", text])

    # earlier work this task builds on: the saved output of each dependency
    for dep_id in (d for d in task.get("depends_on", "").split(";") if d):
        dep = studioprojects._own_task(p, dep_id)
        if not dep.get("output_ref"):
            warnings.append(f"dependency {dep_id} ({dep['title']}) has no output yet")
            continue
        text = take_artifact(dep)
        earlier.append([f"{dep['title']} ({dep['output_ref']})", text])

    info = evolve.task_info(ctx, p, task)  # the upstream map and what the template's tools fetch from the project
    if info:
        earlier.append(["Information about this task", info])
    independent = task.get("kind") == "brainstorm_ideate" or (task.get("brainstorm_workflow_id") and not task.get("depends_on"))
    memory = "" if independent else studiodocs.memory_read(ctx, {**{k: req[k] for k in ("appId", "actorId") if k in req}, "projectId": p.id}).strip()
    lessons = [] if independent else qa.lessons(ctx, emp["id"], task.get("task_template_id", ""), task["id"])
    inbox = [] if independent else messages.inbox(ctx, p, task)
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

    kind = "plan_fill" if planframe.is_fill(task) else task.get("kind") or ""
    if kind in PLAN_SKILLS:
        title, text = PLAN_SKILLS[kind]
        skill_texts.append([title, (vfs.read(ctx, skill_file(ctx, kind)) or text).strip(), kind])
    plan_for = str(task.get("plan_for", ""))
    if plan_for.startswith("kickoff:"):  # the steps of an agile plot project have skills of their own
        from . import plotflow  # not plotsettings: a local import here made the name local to the whole function, and every task without a kickoff plan failed on it

        key = f"{plan_for.split(':')[1]}.{str(task.get('title', '')).split(':')[0].strip().lower()}"
        if key in plotflow.SKILLS and plotsettings.get(ctx, p.id):
            title, text = plotflow.SKILLS[key]
            skill_texts.append([title, (vfs.read(ctx, skill_file(ctx, key)) or text).strip(), key])
    cfg = plotsettings.get(ctx, p.id)
    if cfg:  # a plot project: the skills of this step only
        from . import plotguide, plotknowledge, plotlibrary, plotskills

        skill_texts[:] = [s for s in skill_texts if s[0] != plotguide.NAME]
        skill_texts.extend(plotskills.for_task(ctx, p, task))
        off = plotsettings.off_topics(cfg, stage)
        step_rules = plotlibrary.for_step(ctx, plotknowledge.genre_of(div["name"]), str(task.get("output_template") or ""), off, cfg.get("ideaTags") or [], p.id)
        rules_text = plotlibrary.plot_text(rules_text)  # the content ceiling is for what gets shown, not for the plot
        skill_texts[:] = [[s[0], plotlibrary.plot_text(s[1]), *s[2:]] for s in skill_texts]
        if step_rules:
            skill_texts.append(["Rules for this step", step_rules, "plot-rules"])

    lookup = ""  # a harness that can run commands is told how to look things up; the local model cannot call anything
    if (req.get("runtime") or task.get("runtime") or "") in toolsets.HARNESSES:
        rs = toolsets.resolve(ctx, task, role)
        lookup = (f"You can ask for things about this project (project {p.id}, task {task['id']}): {', '.join(rs['tools'])}, search <text>, output <task id>"
                  + (", plot, genre, product, team" if plotsettings.get(ctx, p.id) else "") + (f", analyse {', '.join(rs['analyses'])}" if rs["analyses"] else "") + ". Ask with NEED lines, as explained below.")

    if emp["app"] == "vyasa":
        lookup += (f"\n\nTo create or record something in Yojana (project {p.id}, task {task['id']}), end your answer with a block that Chakra carries out as you, "
                   "one JSON object per line:\n```work\n{\"verb\": \"task-create\", \"title\": \"...\", \"objective\": \"...\"}\n```\n"
                   "The verbs and their fields are in your skill `Recording work in Yojana`. \"$1\" means the id made by the first line, \"$2\" by the second. "
                   "Write only what your task asks and your role allows; no block when there is nothing to record.")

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
        if inbox:
            out += f"\n# Messages for you\n{inbox}\n"
            sections["user"].append(["Messages", len(inbox)])
        for title, text in earlier_t:
            out += f"\n# Earlier work: {title}\n{text}\n"
            sections["user"].append([f"Earlier work: {title}", len(text)])
        if known:
            out += f"\n# What the company has written down\n{known}\n"
            sections["user"].append(["Knowledge map", len(known)])
        if kpack:
            out += f"\n# Knowledge pack\n{kpack}\n"
            sections["user"].append(["Knowledge pack", len(kpack)])
            from . import plotevidence

            sections["user"].extend([f"  part: {n}", c] for n, c in plotevidence.LAST.pop(str(task.get("id", "")), []))  # v2: the size of each part of the evidence
        if lookup:
            out += f"\n# Looking things up\n{lookup}\n"
            sections["user"].append(["Looking things up", len(lookup)])
        if parts["output_schema"]:
            out += f"\n# Output format\n{parts['output_schema']}\n"
            sections["user"].append(["Output format", len(parts["output_schema"])])
        if parts["acceptance"]:
            out += f"\n# It is accepted when\n{parts['acceptance']}\n"
            sections["user"].append(["Acceptance rules", len(parts["acceptance"])])
        return out.strip()

    from . import stores

    knowledge_inputs = []
    try:  # the two documents of the employee's own view that fit the task best; a task never fails for want of them
        known = stores.recall(ctx, studio.studio_ctx(ctx), emp, f"{task['title']} {task.get('objective', '')}", most=2, size=1500, written=True, knowledge_inputs=knowledge_inputs)
    except ChakraError:
        known = ""
        knowledge_inputs.clear()
    kpack, kpack_budget = "", 0
    try:  # an agile plot project: what its graphs and the genre and product stores hold for this task, chosen by code; a task never fails for want of it
        from . import plotpack

        kpack_budget = plotpack.budget_for(req, task)
        kpack = plotpack.build(ctx, p, task, kpack_budget)
        if kpack:  # one line in the task itself, by stage, so it is not only in a skill
            parts["objective"] += ("\n\nKnowledge: read the Knowledge pack below before you write (the skill \"Plot knowledge guide\" says what each kind is). "
                                   + plotpack.stage_line(stage, str(task.get("kind", ""))))
    except Exception as e:
        warnings.append(f"knowledge pack left out: {str(e)[:120]}")
    context = int(req.get("contextTokens") or CONTEXT_TOKENS)
    answer_tokens = ANSWER_TOKENS
    limit = (context - answer_tokens) * CHARS_PER_TOKEN
    if req.get("transportChars"):
        limit = min(limit, int(req["transportChars"]))
    if source_window:
        limit -= 1_200  # protocol, prompt notes and a bounded correction on retry
    if source_window and full_source_window:
        limit, answer_tokens = None, 0
    sys_t, usr_t = system(rules_text, skill_texts), user(earlier)
    over = len(sys_t) + len(usr_t) - limit if limit is not None else 0
    if over > 0 and known:  # the first thing to go
        known = ""
        knowledge_inputs.clear()
        usr_t = user(earlier)
        over = len(sys_t) + len(usr_t) - limit
    if over > 0 and kpack:  # the pack is made smaller, not dropped: its cards of the story and the canon stay
        from . import plotpack

        kpack = plotpack.build(ctx, p, task, max(1_500, len(kpack) - over))
        warnings.append("the knowledge pack was made smaller to fit the context")
        usr_t = user(earlier)
        over = len(sys_t) + len(usr_t) - limit
    if over > 0 and earlier:  # the finished work is cut first, evenly
        share = max(0, sum(len(t) for _, t in earlier) - over) // len(earlier)
        earlier = [[n, _cut(t, share)] for n, t in earlier]
        artifact_inputs = [ref | {"truncated": True} for ref in artifact_inputs] if share else []
        warnings.append("earlier work was cut to fit the context")
        usr_t = user(earlier)
        over = len(sys_t) + len(usr_t) - limit
    if over > 0 and rules_text:
        rules_text = _cut(rules_text, max(1000, len(rules_text) - over))
        warnings.append("genre rules were cut to fit the context")
        sys_t = system(rules_text, skill_texts)
        over = len(sys_t) + len(usr_t) - limit
    if over > 0:
        raise ChakraError("validation_failed", f"task {task['id']} exceeds the runtime prompt budget of {limit:,} estimated characters; use smaller source chunks or a larger context")
    if source_window:
        available = None if limit is None else limit - (len(sys_t) + len(usr_t) - len(primary)) - 4
        window, reduced = knowchunks.window(chunks, piece, available)
        parts["inputs"] = original_inputs + window
        usr_t = user(earlier)
        artifact_inputs.append({"path": knowchunks.artifact_path(story), "version": 1, "taskId": task["id"], "piece": piece + 1, "truncated": reduced})
        if reduced:
            warnings.append("adjacent source context was shortened to fit the runtime budget")
    return {"system": sys_t, "user": usr_t, "schema": parts["output_schema"], "tools": (tpl["tools"] if tpl else ""),
            "skills": [{"id": s[2], "name": s[0], "chars": len(s[1])} for s in skill_texts], "tokensEstimate": (len(sys_t) + len(usr_t)) // CHARS_PER_TOKEN,
            "artifactInputs": artifact_inputs, "knowledgeInputs": knowledge_inputs, "privateInputs": private, "promptVersion": hashlib.sha256((sys_t + "\0" + usr_t).encode()).hexdigest()[:12], "warnings": warnings,
            "sections": sections, "contextTokens": context, "answerTokens": answer_tokens,
            "employee": {"id": emp["id"], "name": emp["name"], "role": role["name"], "department": emp["department"]}, "taskTemplateId": task.get("task_template_id", "")}


def task_brief(ctx, req: dict) -> dict:
    p = studioprojects._p(ctx, req, write=False)
    return build(ctx, p, studioprojects._own_task(p, req.get("taskId")), req)


COMMANDS = {("studio", "task-brief"): task_brief, ("studio", "asset-import"): asset_import}
