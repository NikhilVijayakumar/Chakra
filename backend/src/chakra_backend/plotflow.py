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

from . import employeework, planning, plotsettings, projects, studio, studioprojects, vfs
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
    owner, manager = who["owner"], who["manager"]

    def add(title: str, kind: str, e: dict, objective: str, after: list[str], **extra) -> str:
        record = {"title": f"{title}: {label}"[:200], "kind": kind, "plan_for": f"{kickoff.PREFIX}{key}:{p.id}", "assignee_id": e["id"], "role_id": e["project_role_id"],
                  "objective": objective, "inputs": about[:studioprojects.MAX_FIELD], "depends_on": after, "retry_max": "2", **extra}
        return studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]

    brief_id = add("Draft", "plan", owner, "You are the product owner. Say what you need from this product and the criteria an idea must meet. Do not propose ideas yourself yet.", [])
    ideas = [add("Ideas", "consult", e, "Propose at least two clearly different story ideas from your own speciality, each with a title, premise, protagonist, central pressure and hook.", [brief_id])
             for e in team]
    record_id = add("Record", "consult", manager, "You are the project manager. Write the record of the brainstorm in markdown: every idea with who proposed it and the notes of the discussion. `ideas` lists every idea title once.",
                    ideas, output_schema=RECORD_SCHEMA)
    scores = [add("Score", "consult", e, "Score every idea in the record from 1 to 5 for how well it serves the audience and the genre (1 weak, 5 strong). Give one whole number per idea title and one line of reason.",
                  [record_id], output_schema=SCORE_SCHEMA) for e in team]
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
    add_linked(ctx, p, base)
    p = studioprojects._p(ctx, base)
    setup_epic(ctx, p, base)
    scored_brainstorm(ctx, studioprojects._p(ctx, base), base, genre, brief)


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
