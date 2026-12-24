"""What a team does before the first stage of a plot: brainstorm and pick an idea, agree the milestones, then the epics, then
each epic's stories. Each is a planning round (draft, discussion, final, agreement); the next one is made when one is agreed.

Once the backlog is agreed, every milestone becomes a sprint with its own sprint plan (the team lead's), its work, a QA plan and
the QA. A QA rework gets a fix plan. When the last sprint is finished the audit starts in a sprint of its own.

The workflow's stages and steps stay the contract for the work. A milestone belongs to one stage (its name starts with the
stage), a story names the workflow steps it covers, and no stage work starts before the whole backlog is agreed.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from . import planning, plotsettings, projects, studio, studioprojects, vfs

PREFIX = "kickoff:"
_TEXT = {"type": "string"}


def _list_schema(key: str, fields: dict) -> str:
    entry = {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}
    return json.dumps({"type": "object", "additionalProperties": False, "required": ["plan", key], "properties": {"plan": _TEXT, key: {"type": "array", "items": entry}}})


def _enum(values: list[str]) -> dict:
    return {"type": "string", "enum": values} if values else _TEXT


def _people(team: list[dict]) -> dict:
    team = [e for e in team if e["app"] != "naradasutra"] or team  # the linked Narada people join a plot as advisers: they never take the owner's, manager's or leads' places
    owner = planning._find(team, ("product owner", "owner", "lead"))
    manager = planning._find(team, (planning.MANAGER, "lead", "owner"))
    seniors = [e for e in team if e["level"] in ("head", "director") and e["id"] not in (owner["id"], manager["id"])]
    named = [e for e in seniors if any(w in e["project_role"].lower() for w in ("creative", "marketing"))]
    heads = named or [e for e in seniors if "analyst" not in e["project_role"].lower()][:2]
    leads = [e for e in team if e["level"] == "lead" and not any(w in e["department"].lower() for w in ("quality", "audit"))]
    return {"owner": owner, "manager": manager, "heads": heads or [owner], "leads": leads or [owner]}


def _stage_tasks(p) -> list[dict]:
    """The writing tasks of the workflow, the ones a story can cover."""
    return [t for t in planning._tasks(p) if t.get("stage") and t.get("kind", "") not in (*planning.KINDS, "consult_up") and not str(t.get("kind", "")).startswith(("qa", "audit"))]


def _stages(ctx, p) -> list[tuple[str, str]]:
    """(id, name) of the stages the project works through, in order."""
    rows = {s["id"]: s for s in studio._rows(ctx, "stages")}
    return [(i, rows[i]["name"]) for i in dict.fromkeys(t["stage"] for t in _stage_tasks(p)) if i in rows]


def _round(ctx, base: dict, key: str, label: str, about: str, author: dict, discuss: list[dict], agree: list[dict], draft: str, final: str, schema: str = "") -> list[str]:
    def add(title: str, kind: str, who: dict, objective: str, after: list[str], **extra) -> str:
        record = {"title": f"{title}: {label}"[:200], "kind": kind, "plan_for": f"{PREFIX}{key}:{base['projectId']}", "assignee_id": who["id"], "role_id": who["project_role_id"],
                  "objective": objective, "inputs": about[:studioprojects.MAX_FIELD], "depends_on": after, "retry_max": "2", **extra}
        return studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]

    first = add("Draft", "plan", author, draft, [])
    views = [add("Discuss", "consult", e, "Challenge the draft from your speciality: what is missing, wrong, weak or risky, and what you would change or add. Do not simply agree.", [first])
             for e in discuss if e["id"] != author["id"]]
    last = add("Final", "plan_final", author, final, [first, *views], **({"output_schema": schema} if schema else {}))
    checks = [add("Agree", "plan_approval", e, planning.AGREE, [last], output_schema=planning.VERDICT_SCHEMA) for e in agree]
    return [first, *views, last, *checks]


def _hold(p, ids: list[str], gate: list[str]) -> None:
    """The first stage tasks wait for the new round; the round goes into the running sprint."""
    wait = [i for i in ids if p.find("Backlog", i)["kind"] in ("plan_final", "plan_approval")]
    for i in gate:
        t = p.find("Backlog", i)
        p.put("Backlog", t | {"depends_on": ";".join(filter(None, [t.get("depends_on", ""), *wait]))})
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        for i in ids:
            p.put("Backlog", p.find("Backlog", i) | {"sprint_id": sprint["id"]})


def _gate(p) -> list[str]:
    """The first tasks of the work: those that waited for nothing but the planning before the stages."""
    tasks = planning._tasks(p)
    before = {t["id"] for t in tasks if str(t.get("plan_for", "")).startswith(PREFIX)}
    return [t["id"] for t in tasks if t["id"] not in before and t.get("stage") and t["status"] == "todo" and set(filter(None, t.get("depends_on", "").split(";"))) <= before]


def begin(ctx, base: dict, genre: str, brief: str) -> None:
    from . import plotflow  # the agile genres start with their own setup and a scored brainstorm

    if plotsettings.uses_agile(genre):
        return plotflow.begin(ctx, base, genre, brief)
    p = studioprojects._p(ctx, base)
    gate = _gate(p)
    who = _people(planning._team(ctx, p))
    stages = ", ".join(n for _, n in _stages(ctx, p))
    about = "\n".join(x for x in (f"Project: {p.row['name']}. Genre: {genre}.", brief, f"The product is made in these stages: {stages}.") if x)
    ids = _round(ctx, base, "brainstorm", "Brainstorm the idea", about, who["owner"], [*who["heads"], *who["leads"]], who["heads"],
                 "You are the product owner. Say what you need from this product and the criteria an idea must meet. Then give at least four clearly different story ideas, "
                 "each with a title, premise, protagonist, central pressure and hook.",
                 "Weigh the team's ideas and objections. List the options considered, select exactly one, and give it in full (title, premise, protagonist, central pressure, "
                 "stakes, hook) with why it won. Every later stage builds on this one.")
    _hold(p, ids, gate)


def _make(ctx, p, base: dict, key: str) -> None:
    """The next round after `key` was agreed."""
    who = _people(planning._team(ctx, p))
    stages = _stages(ctx, p)
    gate = _gate(p)
    if key == "brainstorm":
        about = f"Project: {p.row['name']}.\nStages, in order: {', '.join(n for _, n in stages)}.\nThe selected idea is in the work you depend on."
        ids = _round(ctx, base, "milestones", "Milestones", about, who["manager"], who["leads"], [who["owner"]],
                     "Draft the milestones that deliver the selected idea. Every stage needs at least one milestone; a big stage may need several. Each has a name, a goal and its stage.",
                     "Resolve the section leads' comments and give all the milestones in order. `plan` says what you decided and why; `milestones` lists each with name, goal and stage.",
                     _list_schema("milestones", {"name": _TEXT, "goal": _TEXT, "stage": _enum([n for _, n in stages])}))
    elif key == "milestones":
        mine = [m for m in p.rows("Milestones") if not m["name"].startswith("Setup:")]
        names = [m["name"] for m in mine]
        about = f"Project: {p.row['name']}.\nThe agreed milestones:\n" + "\n".join(f"- {m['name']}: {m['goal']}" for m in mine)
        ids = _round(ctx, base, "epics", "Epics of the backlog", about, who["manager"], who["leads"], [who["owner"]],
                     "Draft the epics of the backlog: for every milestone one or more epics, each with a title, a goal and its milestone.",
                     "Resolve the team leads' comments and give the agreed epics. `plan` says what you decided and why; `epics` lists each with title, goal and milestone.",
                     _list_schema("epics", {"title": _TEXT, "goal": _TEXT, "milestone": _enum(names)}))
    else:
        found = _next_epic(ctx, p, stages)
        if not found:
            _sprints(ctx, p, base)
            return
        epic, stage, free = found
        about = (f"Project: {p.row['name']}.\nEpic: {epic['title']}. {epic['goal']}\nStage: {stage}.\nThe work of the stage no story covers yet:\n"
                 + "\n".join(f"- {t['title']}: {t['objective'].splitlines()[0] if t['objective'] else ''}" for t in free))
        team = planning._team(ctx, p)
        doers = list({e["id"]: e for t in free for e in team if e["id"] == t["assignee_id"]}.values())[:4]
        titles = list(dict.fromkeys(t["title"] for t in free))
        ids = _round(ctx, base, f"stories:{epic['id']}", f"Stories of {epic['title']}"[:120], about, who["manager"], doers, doers[:1] or [who["owner"]],
                     "Draft the stories of this epic. Each has a title, a description with how to tell it is done, and the steps of the stage it covers.",
                     "Resolve the team's comments and give the agreed stories. `plan` says what you decided and why; `stories` lists each with title, description and steps.",
                     _list_schema("stories", {"title": _TEXT, "description": _TEXT, "steps": {"type": "array", "items": _enum(titles)}}))
    _hold(p, ids, gate)


def _stage_of(p, epic: dict) -> str:
    milestone = p.find("Milestones", epic["milestone_id"]) or {}
    return milestone.get("name", "").split(":", 1)[0]


def _next_epic(ctx, p, stages: list[tuple[str, str]]) -> tuple[dict, str, list[dict]] | None:
    planned = {t["plan_for"] for t in planning._tasks(p)}
    for sid, name in stages:
        free = [t for t in _stage_tasks(p) if t["stage"] == sid and not t.get("item_id")]
        for epic in p.rows("Epics"):
            if free and _stage_of(p, epic) == name and f"{PREFIX}stories:{epic['id']}:{p.id}" not in planned:
                return epic, name, free
    return None


def _entries(answer: str, key: str) -> list[dict]:
    try:
        found = planning._json(answer)[key]
    except (ValueError, KeyError, TypeError):
        return []
    return [e for e in found if isinstance(e, dict)][: planning.MAX_NEW] if isinstance(found, list) else []


def _apply(ctx, p, base: dict, key: str, answer: str) -> None:
    """Create what an agreed round lists. Whatever it leaves out is filled in plainly, so the run never stops on a thin plan."""
    sctx = studioprojects._sctx(ctx)
    stages = _stages(ctx, p)
    if key == "brainstorm":
        from . import plotflow

        plotflow.name_project(ctx, p, answer)  # a project started without a name takes the plot's title
    if key == "milestones":
        entries = _entries(answer, "milestones")
        for _, name in stages:  # in stage order
            for e in [e for e in entries if e.get("stage") == name] or [{"name": name, "goal": f"The {name} stage is done."}]:
                studioprojects.milestone_save(sctx, base | {"name": f"{name}: {e.get('name') or name}"[:200], "goal": str(e.get("goal") or "")[:4000]})
    elif key == "epics":
        entries = _entries(answer, "epics")
        for m in [m for m in p.rows("Milestones") if not m["name"].startswith("Setup:")]:  # the setup epic of an agile project is made at the start
            for e in [e for e in entries if e.get("milestone") == m["name"]] or [{"title": m["name"], "goal": m["goal"]}]:
                studioprojects.epic_save(sctx, base | {"title": str(e.get("title") or m["name"])[:200], "goal": str(e.get("goal") or "")[:4000], "milestoneId": m["id"]})
    elif key.startswith("stories:"):
        epic = p.find("Epics", key.split(":", 1)[1])
        name = _stage_of(p, epic)
        sid = next((i for i, n in stages if n == name), "")
        free = [t for t in _stage_tasks(p) if t["stage"] == sid and not t.get("item_id")]
        made = []
        for e in _entries(answer, "stories") or [{"title": epic["title"], "description": epic["goal"]}]:
            item = studioprojects.item_save(sctx, base | {"title": str(e.get("title") or epic["title"])[:200], "description": str(e.get("description") or "")[:4000], "epicId": epic["id"]})["item"]
            made.append(item["id"])
            wanted = set(e.get("steps") or []) if isinstance(e.get("steps"), list) else set()
            for t in [t for t in free if t["title"] in wanted]:
                p.put("Backlog", p.find("Backlog", t["id"]) | {"item_id": item["id"]})
                free.remove(t)
        others = [e for e in p.rows("Epics") if e["id"] != epic["id"] and _stage_of(p, e) == name and f"{PREFIX}stories:{e['id']}:{p.id}" not in {t["plan_for"] for t in planning._tasks(p)}]
        if made and not others:  # the last epic of the stage takes what is left
            for t in free:
                p.put("Backlog", p.find("Backlog", t["id"]) | {"item_id": made[-1]})


def advance(ctx, base: dict, plan_for: str) -> None:
    """A round is agreed (or decided from above): create what it lists and open the next one."""
    if not plan_for.startswith(PREFIX):
        return
    p = studioprojects._p(ctx, base)
    steps = planning._round(p, plan_for)
    final = planning._final(steps)
    if not final or any(t["status"] != "done" for t in steps) or final.get("review_status") == "approved":
        return
    key = plan_for[len(PREFIX):].rsplit(":", 1)[0]
    owner = base | {"actorId": p.row["creator_id"]}
    p.put("Backlog", p.find("Backlog", final["id"]) | {"review_status": "approved"})  # agreed by the team; also stops a second advance
    if key.startswith("stage:"):  # a stage's plan is agreed: its work waits for it and nothing else follows from it
        return
    from . import plotflow

    if key == "intake":  # the owner's material is tagged: the plan follows, with the stages it covers handed over
        plotflow.after_intake(ctx, studioprojects._p(ctx, base), owner, planning._read(ctx, owner, final))
        return
    _apply(ctx, p, owner, key, planning._read(ctx, owner, final))

    if key == "brainstorm" and plotsettings.get(ctx, p.id):  # the agile projects make the backlog by code and plan each stage when it starts
        plotflow.after_brainstorm(ctx, studioprojects._p(ctx, base), owner)
        return
    _make(ctx, studioprojects._p(ctx, base), owner, key if key in ("brainstorm", "milestones") else "stories")


def again(p, old: list[dict], new: list[str]) -> None:
    """A refused round was replaced: whatever waited for it waits for the new one."""
    gone = {t["id"] for t in old if t["kind"] in ("plan_final", "plan_approval")}
    gate = [i for i in new if p.find("Backlog", i)["kind"] in ("plan_final", "plan_approval")]
    for t in p.rows("Backlog"):
        deps = [d for d in t.get("depends_on", "").split(";") if d]
        if t["id"] not in new and not str(t.get("plan_for", "")).startswith(PREFIX) and gone & set(deps):
            p.put("Backlog", t | {"depends_on": ";".join([*(d for d in deps if d not in gone), *gate])})


def _after(t: dict) -> list[str]:
    return [d for d in t.get("depends_on", "").split(";") if d]


def placement(tasks: list[dict], milestone_of: dict[str, int], last: int) -> dict[str, int]:
    """Which sprint (0 first) of its stage each task goes into: its story's milestone, never before what it waits for.
    `tasks` are one stage's, in id order; a check without a story goes with the work it checks, a sign-off at the end."""
    out: dict[str, int] = {}
    for t in tasks:
        kind = t.get("kind", "")
        waited = [out[d] for d in _after(t) if d in out]
        own = last if kind == "qa_signoff" else milestone_of.get(t["id"], 0 if kind.startswith("qa") and waited else last)
        out[t["id"]] = max([own, *waited])
    return out


def _drop(p, skip: set[str]) -> None:
    """The steps this plot does not run: what waited for one waits for what it waited for, and it is closed without being done."""
    for title in skip:
        for t in [t for t in planning._tasks(p) if t.get("title") == title]:
            before = _after(t)
            for row in p.rows("Backlog"):
                if t["id"] in _after(row):
                    deps = dict.fromkeys([*(d for d in _after(row) if d != t["id"]), *before])
                    p.put("Backlog", row | {"depends_on": ";".join(deps)})
            p.put("Backlog", p.find("Backlog", t["id"]) | {"sprint_id": "", "status": "done", "review_status": "approved"})


def _sprints(ctx, p, base: dict) -> None:
    """One sprint per milestone that has work, in stage order, each planned by its teams."""
    if any(s["name"].startswith("Sprint ") for s in p.rows("Sprints")):
        return
    team = planning._team(ctx, p)
    people = {e["id"]: e for e in team}
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    epics, items = {e["id"]: e for e in p.rows("Epics")}, {i["id"]: i for i in p.rows("Items")}
    start = date.today()
    previous: list[str] = []  # what the sprint before leaves behind: this one waits for it
    n = 0
    from . import plotv2

    first = True
    skip = set((plotsettings.get(ctx, p.id) or {}).get("skipSteps") or [])
    skip |= {f"QA: {title.lower().replace(':', '')}" for title in skip}  # a step that does not run is not checked either
    _drop(p, skip)
    for sid, stage in _stages(ctx, p):
        milestones = [m for m in p.rows("Milestones") if m["name"].split(":", 1)[0] == stage]
        tasks = [t for t in planning._tasks(p) if t.get("stage") == sid and t.get("title") not in skip and t.get("kind", "") not in (*planning.KINDS, "consult_up")
                 and ((plotsettings.get(ctx, p.id) or {}).get("qa", True) or not str(t.get("kind", "")).startswith("qa"))]  # a project that turned QA off has none of its tasks
        order = {m["id"]: i for i, m in enumerate(milestones)}
        of = {t["id"]: order[m] for t in tasks if (m := epics.get(items.get(t.get("item_id", ""), {}).get("epic_id", ""), {}).get("milestone_id")) in order}
        at = placement(tasks, of, max(len(milestones) - 1, 0))
        for i in sorted(set(at.values())):
            mine = [t for t in tasks if at[t["id"]] == i]
            milestone = milestones[i] if milestones else {"name": f"{stage}: {stage}", "goal": ""}
            n += 1
            goal = milestone["name"].split(":", 1)[-1].strip()
            sprint = studioprojects._via(projects.sprint_create)(ctx, base | {"name": f"Sprint {n} · {stage}"[:80], "start": start.isoformat(),
                                                                          "end": (start + timedelta(days=14)).isoformat(), "goal": goal[:500]})["sprint"]
            stories = [items[x] for x in dict.fromkeys(t.get("item_id", "") for t in mine) if x in items]
            brief = "\n".join([f"Sprint {n}, stage {stage}. Sprint goal: {goal}. {milestone['goal']}", "The stories taken from the backlog, and the tasks that serve each:",
                               *(f"- {s['title']}: {s['description'][:300]} Tasks: {', '.join(t['title'] for t in mine if t.get('item_id') == s['id']) or 'checks'}" for s in stories)])
            ids = {t["id"] for t in mine}
            planned: list[str] = []
            departments = list(dict.fromkeys(people[t["assignee_id"]]["department"] for t in mine if t["assignee_id"] in people))
            from . import plotflow

            if stage in ((plotsettings.get(ctx, p.id) or {}).get("handover") or []):  # the owner's own text stands for the stage's work: no plan, no rewrite, it starts at QA
                plotflow.hand_over(ctx, p, base, stage, mine)
                planned, departments = [], []  # no team plan either
            elif plotsettings.get(ctx, p.id):  # the stage's structure is made by code, no model plan
                planned, departments = [], []
                if first:
                    plotv2.seed_idea(ctx, p, mine)
                first = False
                if i == max(at.values()):  # the stage's last sprint also holds its graph check, QA ordering and audit
                    planned += plotv2.checkpoint_tasks(ctx, p, base, sid, stage, mine)
            for dept in departments:
                group = [t for t in mine if people.get(t["assignee_id"], {}).get("department") == dept]
                steps = [(templates.get(t.get("task_template_id"), {}) | {"title": t["title"], "objective": t["objective"], "output_schema": t.get("output_schema", "")}, people[t["assignee_id"]]) for t in group]
                waits = list(dict.fromkeys([*previous, *(d for t in group for d in _after(t) if d in ids and d not in {x["id"] for x in group})]))
                added, gate = planning.team_plan(ctx, base, team, dept, sid, steps, waits, brief, {}, label=f"Sprint {n}")
                planned += added
                for t in group:
                    row = p.find("Backlog", t["id"])
                    p.put("Backlog", row | {"depends_on": ";".join(dict.fromkeys([*_after(row), *gate]))})
            for tid in [*planned, *ids]:
                p.put("Backlog", p.find("Backlog", tid) | {"sprint_id": sprint["id"]})
            waited = {d for t in mine for d in _after(t)}
            previous = [t["id"] for t in mine if t["id"] not in waited]


def close_finished(p) -> None:
    """The running sprint, when nothing is left to do in it, is closed; its tasks stay in it."""
    for s in p.rows("Sprints"):
        if s["status"] == "active" and not s["name"].startswith("Audit") and all(t["status"] == "done" for t in p.rows("Backlog") if t.get("sprint_id") == s["id"]):
            p.put("Sprints", s | {"status": "closed"})


def next_sprint(ctx, req: dict, p, sprint: dict) -> dict | None:
    """Called when nothing is ready in the running sprint. A finished one is closed and the next started with the same
    harness choice; after the last, the audit starts. None when there is nothing to move on to."""
    from . import plotaudit  # an agile plot project audits each stage when its sprint is done

    handled, new = plotaudit.after(ctx, req, p, sprint)
    if not handled:
        if not any(s["name"] == "Planning" for s in p.rows("Sprints")) or sprint["name"].startswith("Audit"):
            return None
        if any(t["status"] != "done" for t in p.rows("Backlog") if t.get("sprint_id") == sprint["id"]):
            return None
        close_finished(p)
        new = next((s for s in sorted(p.rows("Sprints"), key=lambda s: s["id"]) if s["status"] == "planned"), None)
        if new:
            studioprojects._via(projects.sprint_start)(ctx, {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id, "sprintId": new["id"]})
        elif not any(s["name"].startswith("Audit") for s in p.rows("Sprints")) and any(s["name"].startswith("Sprint ") for s in p.rows("Sprints")):
            from . import audit  # here: audit builds on planning, which builds on this
            started = audit.start(ctx, {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id})
            new = next(s for s in p.rows("Sprints") if s["id"] == started["sprintId"])
    if not new:
        return None
    settings = f"projects/{p.id}/delivery.json"  # delivery._settings: the choice per sprint
    data = vfs.read_json(ctx, settings, {})
    if sprint["id"] in data:
        vfs.write_json(ctx, settings, data | {new["id"]: data[sprint["id"]]})
    return new | {"status": "active"}
