"""The agile start and finish of a plot project (specs `plot-project-setup`, `plot-brainstorm-epic`, `plot-signoff-handover`). Used only for the genres in `plotsettings.AGILE_GENRES`.

Start (`begin`, called by `kickoff.begin`):
  1. the settings of the project are made from the recommended defaults (`plotsettings`);
  2. the owners and leads of NaradaSutra's creative and marketing teams for the genre join the project (the whole teams stay where they are; only they take part in the planning);
  3. an epic "Planning setup" is made, with a story for each group of people that forms the team;
  4. the brainstorm is a scored round: a brief by the product owner, ideas from every member, a record by the project manager, a score from every member, the ranking by plain code
     (`plotrank`), a discussion of the shortlist by the project manager, the heads and the Narada leads, a final decision by the product owner (who also breaks a tie), and the agreement.
  The round uses the planning-round mechanism (`kickoff`), so the milestones, epics and stories follow when it is agreed, as before.

Finish (`accept`, `handover`, `signoff`): the project manager accepts each epic, hands all of them to the product owner, and the product owner's sign-off makes the plot live.
"""
from __future__ import annotations

import json
import re
import time

from . import employeework, planning, plotintake, plotsettings, plotstores, projects, studio, studioprojects, vfs, writes
from .errors import ChakraError

LINKED_APP = "naradasutra"
LINKED_UNITS = ("Direction", "Audience", "Publishing")
LINKED_LEVELS = ("owner", "lead")
SCORE_SCHEMA = json.dumps({"type": "object", "required": ["scores"], "properties": {"scores": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 1, "maximum": 5}},
                                                                                   "reason": {"type": "string"}}})
RECORD_SCHEMA = json.dumps({"type": "object", "required": ["record", "ideas"], "properties": {"record": {"type": "string"}, "ideas": {"type": "array", "items": {"type": "string"}}}})
SETUP_STORIES = (
    ("Add the Plot Section Head and the App Director", "Both join the project and take part in the brainstorm and the plan.", "Both are members of the project."),
    ("Add the Business Analyst and the Project Manager", "The Project Manager runs the planning rounds; the Business Analyst details the stories.", "Both are members of the project."),
    ("Add every lead of the division", "Each lead owns the epic of their section and the tasks of their team.", "Every lead of the division is a member."),
    ("Add the Narada creative team for the genre", "The owner and leads of NaradaSutra's Direction team for the genre.", "They are members and are asked in the brainstorm and the plan."),
    ("Add the Narada marketing teams for the genre", "The owners and leads of NaradaSutra's Audience and Publishing teams for the genre.", "They are members and are asked in the brainstorm and the plan."),
)


# The skills of the steps of the agile plot workflow. A step is found by its plan (`kickoff:<plan>:<project>`) and the word before the colon in its title; `briefs` adds the text to the prompt of
# that step, and `skills/<plan>.<step>.md` in the studio replaces one. Only projects with plot settings get them.
SKILLS = {
    "brainstorm.draft": ("Brief the brainstorm", """- You are the product owner. State what the product must give its audience and the criteria an idea must meet: genre promise, tone, what is out of bounds.
- Do not propose ideas. Your brief is what every idea is judged against."""),
    "brainstorm.ideas": ("Propose story ideas", """- Propose at least two ideas that differ in premise, not in wording. Draw on your own speciality: what would make this story work for the reader, the screen, the market or the craft.
- Each idea: title, premise in two sentences, protagonist, the central pressure on them, the hook that makes someone want to read on.
- Use the same titles each time you mention an idea; the scoring is by title.
- Do not judge other people's ideas here."""),
    "brainstorm.record": ("Record the brainstorm", """- You are the project manager. Write the record in Markdown: one section per idea with its title, who proposed it, its premise, and the points the team made about it.
- Merge ideas that are the same under one title and name everyone who proposed it. Do not drop or rank an idea, and add none of your own.
- `ideas` lists every idea title exactly once, as written in the record. These titles are what everyone scores."""),
    "brainstorm.score": ("Score the ideas", """- Score every idea in the record, using its exact title as the key. Whole numbers 1 to 5 against the product owner's brief:
  1 does not meet the brief; 2 weak, with a serious flaw; 3 workable, unremarkable; 4 strong; 5 the one you would back.
- Score the idea, not the person. Do not give every idea the same score; if you must choose, the scores must show it.
- One short reason for your scores overall. Plain code adds the scores up, so a missing idea counts against nobody but is reported."""),
    "brainstorm.discuss": ("Discuss the shortlist", """- You see the ranking. Argue from your speciality for or against each idea on the shortlist: what makes it work, what could break it, what it needs from the next stages.
- Say which one you would choose and why. Do not repeat the scores; add what they cannot show."""),
    "brainstorm.final": ("Select the idea", """- You are the product owner. Choose exactly one idea from the shortlist. If the ranking shows a tie, your choice settles it and stands; say that you did.
- Give the chosen idea in full: title, premise, protagonist, central pressure, stakes, hook, and why it won. Every later stage starts from this text."""),
    "brainstorm.agree": ("Agree the selection", """- Agree if you can start your part from the chosen idea today. Otherwise say exactly what is missing or wrong, not what you would have preferred."""),
    "rating": ("Rate emotion, pacing and suspense", """- Rate one dimension of one scope (beginning, middle, end, an event, or the whole) as a whole number 1 to 5, using the rubric in the project settings. Quote the anchor you used.
- Give one line of reason that names what you saw in the text. A rating with no reason is not recorded.
- Rate what is on the page, not what the stage intended. Rate emotion by what the reader would feel, pacing by rhythm and release, suspense by the open question and its stakes.
- If you are the lead of the stage, the same rubric applies: do not rate your own team's work higher for being yours."""),
    "gaps": ("Name the gaps left after the last round", """- List each gap still open: where it is, what is wrong, why it matters to the next stage, and a fix if you know one.
- These are written into the stage's output and handed on; the next stage's leads may fix them. Do not hide a gap to make the stage look finished."""),
}


def add_linked(ctx, p, base: dict) -> list[str]:
    """The owners and leads of NaradaSutra's Direction, Audience and Publishing teams of the project's genre become members. Returns their names."""
    div = next(d for d in studio._rows(ctx, "divisions") if d["id"] == p.row["division_id"])
    teams = {d["id"] for d in studio._rows(ctx, "divisions") if d["status"] == "active" and d["app"] == LINKED_APP and d["genre_pack_id"] == div["genre_pack_id"]
             and any(d["name"].split(" - ")[0].endswith(u) for u in LINKED_UNITS)}
    have = {m["employee_id"] for m in p.pm}
    templates = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    roles = {r["name"]: r["id"] for r in p.rows("Roles")}
    added = []
    for e in studio._rows(ctx, "virtual_employees"):
        if e["status"] != "active" or e["division_id"] not in teams or e["level"] not in LINKED_LEVELS or e["id"] in have:
            continue
        name = templates[e["role_template_id"]]["name"]
        if name not in roles:
            roles[name] = f"R{len(roles) + 1:03d}"
            p.put("Roles", {"id": roles[name], "name": name})
        studioprojects._via(projects.set_member)(ctx, base | {"employeeId": e["id"], "roleId": roles[name], "allocation": "25"})
        added.append(e["name"])
    return added


def setup_epic(ctx, p, base: dict) -> dict:
    """The epic 'Planning setup' with its stories. It sits in a milestone of its own, outside the stages."""
    sctx, owner = studioprojects._sctx(ctx), base
    milestone = studioprojects.milestone_save(sctx, owner | {"name": "Setup: Planning setup", "goal": "The team that makes the plot is formed."})["milestone"]
    epic = studioprojects.epic_save(sctx, owner | {"title": "Planning setup", "goal": "Form the team: leaders, analysts, leads and the Narada creative and marketing teams.", "milestoneId": milestone["id"]})["epic"]
    made = []
    for title, description, acceptance in SETUP_STORIES:
        item = studioprojects.item_save(sctx, owner | {"title": title, "description": description, "acceptance": acceptance, "epicId": epic["id"]})["item"]
        try:  # the people are members already; a story that cannot be closed here stays open for the product owner
            studioprojects.item_save(sctx, owner | {"itemId": item["id"], "status": "done"})
        except ChakraError:
            pass
        made.append(item["id"])
    return {"epicId": epic["id"], "stories": made}


def _selectors(team: list[dict], who: dict) -> list[dict]:
    """Who discusses the shortlist: the project manager, the heads, and the Narada owners and leads of the creative and marketing teams."""
    narada = [e for e in team if e["app"] == LINKED_APP and e["level"] in LINKED_LEVELS][:4]
    out = {e["id"]: e for e in [who["manager"], *who["heads"], *narada]}
    return list(out.values())


def scored_brainstorm(ctx, p, base: dict, genre: str, brief: str) -> None:
    from . import kickoff  # here: kickoff calls this module

    team = planning._team(ctx, p)
    who = kickoff._people(team)
    gate = kickoff._gate(p)
    stages = ", ".join(n for _, n in kickoff._stages(ctx, p))
    about = "\n".join(x for x in (f"Project: {p.row['name']}. Genre: {genre}.", brief, f"The product is made in these stages: {stages}.") if x)
    key, label = "brainstorm", "Brainstorm the idea"
    first = (kickoff._stages(ctx, p) or [("", "")])[0][0]  # shown in the first stage on the board, as the plan and QA tasks are shown in theirs
    owner, manager = who["owner"], who["manager"]

    def add(title: str, kind: str, e: dict, objective: str, after: list[str], **extra) -> str:
        record = {"title": f"{title}: {label}"[:200], "kind": kind, "plan_for": f"{kickoff.PREFIX}{key}:{p.id}", "stage": first, "assignee_id": e["id"], "role_id": e["project_role_id"],
                  "objective": objective, "inputs": about[:studioprojects.MAX_FIELD], "depends_on": after, "retry_max": "2", **extra}
        return studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]

    brief_id = add("Draft", "plan", owner, "You are the product owner. Say what you need from this product and the criteria an idea must meet. Do not propose ideas yourself yet.", [])
    narada = [e for e in team if e["app"] == LINKED_APP and e["level"] in LINKED_LEVELS][:4]
    voices = list({e["id"]: e for e in [*who["heads"], *who["leads"], *narada]}.values())  # the heads, the leads and the linked leads speak; not every member
    scorers = list({e["id"]: e for e in [*who["heads"], *narada]}.values())[:6]
    ideas = [add("Ideas", "consult", e, "Propose at least two clearly different story ideas from your own speciality, each with a title, premise, protagonist, central pressure and hook.", [brief_id])
             for e in voices]
    record_id = add("Record", "consult", manager, "You are the project manager. Write the record of the brainstorm in markdown: every idea with who proposed it and the notes of the discussion. `ideas` lists every idea title once.",
                    ideas, output_schema=RECORD_SCHEMA)
    scores = [add("Score", "consult", e, "Score every idea in the record from 1 to 5 for how well it serves the audience and the genre (1 weak, 5 strong). Give one whole number per idea title and one line of reason.",
                  [record_id], output_schema=SCORE_SCHEMA) for e in scorers]
    rank = add("Rank", "brainstorm_rank", manager, "Rank the ideas from the scores. Plain code adds the scores; this step uses no model.", [record_id, *scores], runtimes="deterministic")
    discuss = [add("Discuss", "consult", e, "Discuss the shortlist with the project manager, the heads and the Narada leads: strengths, risks, and which one you would choose and why.", [rank]) for e in _selectors(team, who)]
    final = add("Final", "plan_final", owner, "You are the product owner. Read the ranking and the discussion. Select exactly one idea from the shortlist and give it in full (title, premise, protagonist, central "
                "pressure, stakes, hook) with why it won. If the ranking reports a tie, you choose and your choice stands. Every later stage builds on this one.", [rank, *discuss])
    checks = [add("Agree", "plan_approval", e, planning.AGREE, [final], output_schema=planning.VERDICT_SCHEMA) for e in who["heads"]]
    ids = [brief_id, *ideas, record_id, *scores, rank, *discuss, final, *checks]
    kickoff._hold(p, ids, gate)


def begin(ctx, base: dict, genre: str, brief: str) -> None:
    """The agile start of a project: settings, linked leads, the setup epic and the scored brainstorm."""
    p = studioprojects._p(ctx, base)
    plotsettings.ensure(ctx, p.id)
    working_title(ctx, p)
    add_linked(ctx, p, base)
    p = studioprojects._p(ctx, base)
    setup_epic(ctx, p, base)
    p = studioprojects._p(ctx, base)
    try:  # the app sends the input as {"story": "..."}
        data = json.loads(brief)
        brief = "\n".join(str(v) for v in data.values()) if isinstance(data, dict) else brief
    except ValueError:
        pass
    seen = plotintake.analyse(brief) if brief.strip() else None
    if seen and seen["finished"]:
        raise ChakraError("validation_failed", "This looks like a finished plot (chapters, scenes or events in detail). Use Import, which works a finished plot into this format. "
                                               "New project takes a pitch, a core idea or a plot summary.")
    if brief.strip():
        plotsettings.update(ctx, p.id, {"brief": brief.strip()[:20000]})  # the owner's own idea, if one was given: the Pitch stage starts from it
        if seen:
            seen["graph"] = owner_stores(ctx, p, brief)  # version 1 of the stores: the owner's text mapped by its headings, nothing written
    if seen and seen["words"] >= plotintake.MIN_WORDS and any(s["covered"] for s in seen["stages"].values()) and not (plotsettings.get(ctx, p.id) or {}).get("brainstorm"):
        intake_round(ctx, p, base, genre, brief, seen)  # the owner gave more than a seed: the Plot Section Head tags how much, then the first two stages are checked, not rewritten
    elif (plotsettings.get(ctx, p.id) or {}).get("brainstorm"):
        scored_brainstorm(ctx, p, base, genre, brief)
    else:  # the Pitch stage makes the idea: the backlog and the sprints are made now, and each stage is planned when it starts
        after_brainstorm(ctx, p, base | {"actorId": p.row["creator_id"]})


# ---- the stage plan and the backlog
PLOT_AGREE = ("You work from this plan. Can the stage's work start from it as it stands? `approve` unless something would make the work wrong or impossible: a missing decision the work cannot make itself, "
              "or a contradiction with the story so far. Smaller remarks go in `notes` and are applied during the work. Do not ask for records, owners, sign-off paperwork, dates or process: "
              "the plan is about the story's work, and this project's owner is you. `revise` only for a blocker, saying exactly what to change.")
STAGE_DRAFT = ("Plan this stage before it is done. Say: what the stage must deliver (name each deliverable and what makes it good); what earlier stages already settled that this stage must keep; "
               "which ideas of the knowledge pack apply (name the genre and product craft you rely on, by id); who does what and in what order; how QA will verify it (the checks it will use) and what the "
               "audit will look for; the risks. Be specific to this story. Stay under 600 words.")
STAGE_CHALLENGE = ("Challenge the draft plan from your side: what you could not verify or judge from it, what is missing, wrong or risky, and what acceptance check you would add. Do not simply agree.")
STAGE_FINAL = ("Answer every challenge: accept it (and change the plan) or reject it with a reason. Give the final plan with the same headings. QA and the audit will hold the work to this plan.")


def stage_plan(ctx, p, base: dict, sid: str, stage: str, tasks: list[dict], previous: list[str], brief: str) -> tuple[list[str], list[str]]:
    """One plan round for a stage, made when its sprint is made: the stage lead drafts, the QA lead and a linked audit lead challenge, the lead finalises, the product owner agrees.
    Returns (all ids, the ids the work waits for)."""
    from . import kickoff

    team = planning._team(ctx, p)
    people = {e["id"]: e for e in team}
    who = kickoff._people(team)
    doers = [people[t["assignee_id"]] for t in tasks if t.get("assignee_id") in people and not str(t.get("kind", "")).startswith("qa")]
    depts = {e["department"] for e in doers}
    lead = next((e for e in doers if e["level"] == "lead"), None) or next((e for e in team if e["level"] == "lead" and e["app"] != LINKED_APP and e["department"] in depts), None) \
        or (doers[0] if doers else who["manager"])
    qa = next((people[t["assignee_id"]] for t in tasks if t.get("kind") == "qa_signoff" and t.get("assignee_id") in people), None)
    linked = [e for e in team if e["app"] == LINKED_APP and e["level"] in LINKED_LEVELS]
    audit = next((e for e in linked if "qa lead" in e["project_role"].lower() and "direction" in e["project_role"].lower()), None) or next((e for e in linked if "qa lead" in e["project_role"].lower()), None)
    idea = (plotsettings.get(ctx, p.id) or {}).get("brief", "") if not previous else ""  # the owner's own idea reaches the first stage's plan
    about = "\n".join([f"Project: {p.row['name']}. Stage: {stage}.", *([f"The owner's idea: {idea}"] if idea else []), brief, "The work of the stage:", *(f"- {t['title']}" for t in tasks if not str(t.get("kind", "")).startswith("qa"))])[:studioprojects.MAX_FIELD]
    key = f"{kickoff.PREFIX}stage:{sid}:{p.id}"

    def add(title: str, kind: str, who_: dict, objective: str, after: list[str], schema: str = "") -> str:
        record = {"title": f"{title}: {stage}"[:200], "kind": kind, "plan_for": key, "stage": sid, "assignee_id": who_["id"], "role_id": who_["project_role_id"], "objective": objective, "inputs": about,
                  "depends_on": after, "retry_max": "2", **({"output_schema": schema} if schema else {})}
        return studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]

    draft = add("Plan", "plan", lead, STAGE_DRAFT, previous)
    others = list({e["id"]: e for e in (qa, audit) if e and e["id"] != lead["id"]}.values())
    challenges = [add("Challenge", "consult", e, STAGE_CHALLENGE, [draft]) for e in others]
    final = add("Final plan", "plan_final", lead, STAGE_FINAL, [draft, *challenges])
    agreed = [add("Agree", "plan_approval", who["owner"], PLOT_AGREE, [final], planning.VERDICT_SCHEMA)]
    return [draft, *challenges, final, *agreed], [final, *agreed]


INTAKE_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": ["pitch", "coreIdea", "plotSummary", "beyond", "gaps", "note"], "properties": {
    "pitch": {"type": "string", "enum": ["none", "partial", "full"]}, "coreIdea": {"type": "string", "enum": ["none", "partial", "full"]},
    "plotSummary": {"type": "string", "enum": ["none", "partial", "full"]}, "beyond": {"type": "boolean"}, "gaps": {"type": "array", "items": {"type": "string"}}, "note": {"type": "string"}}})
HANDED = ("Pitch", "Core idea")   # the stages a handed-over idea can stand for; a plot summary is knowledge for the stages after them


def section_head(team: list[dict], who: dict) -> dict:
    return next((e for e in team if "section head" in e["project_role"].lower() and e["app"] != LINKED_APP), None) or who["heads"][0]


def owner_stores(ctx, p, brief: str) -> str:
    """Version 1 of the project stores, made by code from the owner's own text: each heading goes to the store it names (plotstores.ROUTES). Returns what landed where, for the Section Head."""
    try:
        laid, mapped, skipped = plotintake.store_text(brief)
        text = {"stage": "Owner's text", "text": laid or brief}
        nodes = plotstores.build_nodes([text])
        plotstores.build(ctx, {"projectId": p.id, "stage": "Owner's text", "phase": "implementation", "documents": [text], "actor": "plotbuild"})
    except Exception as e:  # the stores are knowledge, not the work: a failure is written down and the intake goes on
        path = f"projects/{p.id}/plot/store-errors.json"
        vfs.write_json(ctx, path, [*vfs.read_json(ctx, path, []), {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "stage": "Owner's text", "phase": "implementation", "error": str(e)[:500]}])
        return ""
    by: dict[str, list[str]] = {}
    for n in nodes.values():
        by.setdefault(n["store"], []).append(n["title"])
    lines = [f"- {store}: {len(titles)} ({', '.join(titles[:6])})" for store, titles in by.items()]
    return "\n".join([*lines, *([f"- not placed (no store fits the heading): {', '.join(skipped[:8])}"] if skipped else [])])


def intake_round(ctx, p, base: dict, genre: str, brief: str, seen: dict) -> None:
    """The Plot Section Head reads what the owner handed over, beside the map code made of its headings, and tags how much detail it has. The tag stands (no second opinion: a model asked to agree sent it back again and again); then `after_intake`."""
    from . import kickoff

    team = planning._team(ctx, p)
    who = kickoff._people(team)
    gate = kickoff._gate(p)
    head, owner = section_head(team, who), who["owner"]
    parts = "\n".join(f"- {stage}: " + ", ".join(f"{part} {'found' if ok else 'not found'}" for part, ok in s["parts"].items()) for stage, s in seen["stages"].items())
    about = (f"Project: {p.row['name']}. Genre: {genre}.\nWhat the owner handed over ({seen['words']} words). Code found, by its headings and labels:\n{parts}\n"
             f"The owner's text mapped into the project stores (version 1), by store: how many entries and which:\n{seen.get('graph') or 'nothing mapped'}\n"
             f"A plot summary heading: {'yes' if seen['summary'] else 'no'}. Headings of chapters, scenes, beats or events: {seen['detail']}.\n\nTHE OWNER'S TEXT:\n{brief}")
    key, label = "intake", "Read what the owner gave"
    first = (kickoff._stages(ctx, p) or [("", "")])[0][0]  # shown in the first stage on the board, as the plan and QA tasks are shown in theirs

    def add(title: str, kind: str, e: dict, objective: str, after: list[str], **extra) -> str:
        record = {"title": f"{title}: {label}"[:200], "kind": kind, "plan_for": f"{kickoff.PREFIX}{key}:{p.id}", "stage": first, "assignee_id": e["id"], "role_id": e["project_role_id"],
                  "objective": objective, "inputs": about[:studioprojects.MAX_FIELD], "depends_on": after, "retry_max": "2", **extra}
        return studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]

    tag = add("Tag", "plan_final", head, "You are the Plot Section Head. Read what the owner handed over and say how much detail it has, judging only from the text and the map above. "
              "For each of `pitch` (a logline and variants), `coreIdea` (premise with protagonist, goal, obstacle and stakes; the holes in it; the stakes ladder; what is lost on failure) and "
              "`plotSummary` (the story told through, in outline) answer none, partial or full. `beyond` is true only if the text is already written out chapter by chapter or scene by scene, each with its own full text. A timeline or outline of the story's beats, even a detailed one, is a plot summary and not beyond. "
              "`gaps` lists what the pitch and the core idea still lack, as short plain phrases. Do not rewrite or add to the owner's text.", [], output_schema=INTAKE_SCHEMA)
    kickoff._hold(p, [tag], gate)


def after_intake(ctx, p, base: dict, answer: str) -> None:
    """The tag is made: the stages it says the owner covered are handed over (their work is the owner's own text; QA and the audit then fix what is missing), the rest of the plan is made as usual."""
    try:
        said = json.loads(re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", answer.strip()))
    except ValueError:
        said = {}
    seen = plotintake.analyse(str((plotsettings.get(ctx, p.id) or {}).get("brief", "")))
    levels = {"Pitch": said.get("pitch", "none"), "Core idea": said.get("coreIdea", "none")}
    handed = [s for s in HANDED if levels.get(s) in ("partial", "full") and seen["stages"][s]["covered"]]  # the tag and the headings must both say it is there
    plotsettings.update(ctx, p.id, {"handover": handed, "intake": {"tag": said, "found": {s: v["parts"] for s, v in seen["stages"].items()}}})
    after_brainstorm(ctx, studioprojects._p(ctx, base), base)


def hand_over(ctx, p, base: dict, stage: str, tasks: list[dict]) -> None:
    """A handed-over stage: its work step is done with the owner's own text for each part (nothing rewritten), so the stage begins at its QA. The stores are built from it at once."""
    brief = str((plotsettings.get(ctx, p.id) or {}).get("brief", ""))
    text = plotintake.handover_text(brief, stage)
    title = idea_title(brief, strict=True)
    if title and stage == HANDED[0]:
        text = f"Title: {title}\n\n{text}"
    for t in tasks:
        if t.get("kind") or not text:
            continue
        path = f"{t['id']}/owner-{stage.lower().replace(' ', '-')}.md"
        studioprojects.artifact_save(ctx, base | {"taskId": t["id"], "path": path, "content": text, "reason": "the owner's own text, kept as written"})
        studioprojects.task_update(ctx, base | {"taskId": t["id"], "record": {"status": "done", "output_ref": path, "runtime": "owner", "model": "handed over"}})
    if title and stage == HANDED[0] and is_working(ctx, p):
        try:
            studioprojects._via(projects.update)(ctx, base | {"name": title[:80]})
        except ChakraError:
            pass


def after_brainstorm(ctx, p, base: dict) -> None:
    """The idea is agreed. The backlog is made by code, one milestone, epic and story to a stage, and the sprints follow; each stage is planned by its own round when its sprint is made."""
    from . import kickoff

    for key in ("milestones", "epics"):
        kickoff._apply(ctx, studioprojects._p(ctx, base), base, key, "")
    p = studioprojects._p(ctx, base)
    names = {n for _, n in kickoff._stages(ctx, p)}
    for epic in p.rows("Epics"):
        if kickoff._stage_of(p, epic) in names:
            kickoff._apply(ctx, studioprojects._p(ctx, base), base, f"stories:{epic['id']}", "")
    kickoff._sprints(ctx, studioprojects._p(ctx, base), base)


# ---- the name
AUTO_NAME = "New plot"


def idea_title(answer: str, strict: bool = False) -> str:
    """The title of the selected idea in the product owner's final answer: a `Title:` line, else the first heading. Empty when none is found."""
    for pattern in (r"(?im)^[\s>*#_-]*(?:selected idea|selected|title)\b[\s*_]*[:\-–][\s*_]*(.+)$", *(() if strict else (r"(?m)^#{1,3}\s+(.+)$",))):
        for m in re.finditer(pattern, answer):
            t = re.sub(r"^(?:selected idea|title)\s*[:\-–]\s*", "", m.group(1).strip().strip("*_\"'“”# ").strip(), flags=re.I).strip("*_\"'“” ")
            if 2 < len(t) and not re.match(r"(?i)(selected|why|ranking|options|the idea|final|decision|choice|summary|brainstorm|premise)\b", t):
                return t[:80]
    return ""


def is_working(ctx, p) -> bool:
    """True while the project still has the name it was started with (the automatic name, or the code name made for it); a name the owner chose is not."""
    name = str(p.row["name"])
    return name.startswith(AUTO_NAME) or name == (plotsettings.get(ctx, p.id) or {}).get("workingTitle")


def working_title(ctx, p) -> str:
    """A project started with the automatic name gets a made-up code name (`plotnames`), kept in its settings as the working title; the Core idea's title replaces it. Returns the name, or ''."""
    if not str(p.row["name"]).startswith(AUTO_NAME):
        return ""
    from . import plotnames

    name = plotnames.working_title(ctx, {r["name"].strip() for r in studio._rows(ctx, "studio_projects") if r["id"] != p.id})
    if not name:
        return ""
    writes.store(ctx, ctx.registry.get("studio_projects"), {**p.row, "name": name})
    plotsettings.update(ctx, p.id, {"workingTitle": name})
    return name


def name_project(ctx, p, answer: str, strict: bool = False) -> str:
    """A project that still has its working name is named for the plot once its idea is made. A project the owner named is left alone. Returns the new name, or ''."""
    if not is_working(ctx, p):
        return ""
    title = idea_title(answer, strict)
    if not title:
        return ""
    taken = {r["name"].strip().lower() for r in studio._rows(ctx, "studio_projects") if r["id"] != p.id}
    name, n = title, 2
    while name.lower() in taken:
        name, n = f"{title[:74]} ({n})", n + 1
    writes.store(ctx, ctx.registry.get("studio_projects"), {**p.row, "name": name})
    return name


# ---- the finish
FILE = "projects/{id}/plot-signoff.json"


def _state(ctx, pid: str) -> dict:
    return vfs.read_json(ctx, FILE.format(id=pid), {"accepted": [], "handedOver": False, "live": False})


def _is_manager(role: dict) -> bool:
    return bool(re.search(planning.MANAGER, role["name"], re.I))


def accept(ctx, req: dict) -> dict:
    """`{project, epic, as}`: the project manager accepts a finished epic."""
    emp, role = employeework._who(ctx, req)
    employeework._need(_is_manager(role), "the project manager")
    pid, p = employeework._project(ctx, req, emp)
    epic = p.find("Epics", str(req.get("epic") or ""))
    if not epic:
        raise ChakraError("not_found", "no such epic")
    if any(i["status"] != "done" for i in p.rows("Items") if i.get("epic_id") == epic["id"]):
        raise ChakraError("validation_failed", "the epic still has stories that are not done")
    from . import kickoff, plotissues, plotv2

    if plotv2.enabled(ctx, pid):  # v2: the stage gate is computed from the open issues
        gate = plotissues.gate(ctx, p, kickoff._stage_of(p, epic))
        if gate["state"] == "blocked":
            raise ChakraError("validation_failed", f"the stage gate is blocked by {', '.join(gate['blocking'])}")
    s = _state(ctx, pid)
    s["accepted"] = sorted(set(s["accepted"]) | {epic["id"]})
    vfs.write_json(ctx, FILE.format(id=pid), s)
    return {"accepted": s["accepted"]}


def handover(ctx, req: dict) -> dict:
    """`{project, as}`: the project manager gives every epic to the product owner. Every epic must be accepted."""
    emp, role = employeework._who(ctx, req)
    employeework._need(_is_manager(role), "the project manager")
    pid, p = employeework._project(ctx, req, emp)
    s = _state(ctx, pid)
    missing = [e["title"] for e in p.rows("Epics") if e["id"] not in s["accepted"]]
    if missing:
        raise ChakraError("validation_failed", "these epics are not accepted yet: " + ", ".join(missing))
    s |= {"handedOver": True, "handedOverBy": emp["id"], "handedOverAt": time.strftime("%Y-%m-%d %H:%M:%S")}
    vfs.write_json(ctx, FILE.format(id=pid), s)
    return s


def signoff(ctx, req: dict) -> dict:
    """`{project, as}`: the product owner signs the plot off. It is live from then on, and the gaps carried from every stage stay with it."""
    emp, role = employeework._who(ctx, req)
    employeework._need(employeework._is_owner(role), "the product owner")
    pid, _ = employeework._project(ctx, req, emp)
    s = _state(ctx, pid)
    if not s["handedOver"]:
        raise ChakraError("validation_failed", "the project manager has not handed the epics over yet")
    s |= {"live": True, "signedBy": emp["id"], "signedAt": time.strftime("%Y-%m-%d %H:%M:%S"), "leftovers": plotsettings.leftovers(ctx, pid)}
    vfs.write_json(ctx, FILE.format(id=pid), s)
    return s


def status(ctx, req: dict) -> dict:
    return _state(ctx, str(req.get("projectId") or req.get("project") or "")) | {"leftovers": plotsettings.leftovers(ctx, str(req.get("projectId") or req.get("project") or ""))}


COMMANDS = {("studio", "plot-accept"): accept, ("studio", "plot-handover"): handover, ("studio", "plot-signoff"): signoff, ("studio", "plot-live"): status}
