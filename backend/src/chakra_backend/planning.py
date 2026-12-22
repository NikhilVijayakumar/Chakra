"""Plan before doing, top to bottom: one drafts, others challenge the draft, the author finalises, both sides agree.

The hand-overs of a product: the product owner turns the idea into milestones, the project manager (scrum master) a
milestone into epics and an epic into stories, the business analyst expands a story and gives it to a team lead. The
story is then built by the product's workflow (where each team plans its own part, see `team_plan`) or by the team lead's
own task plan, with separate QA and audit plans (`track`) made from the original requirement.

The planning steps are ordinary studio tasks, so they run, log, version and take feedback like any other. The final plan
is JSON: the document and what to create. Planning is not optional. Each level consults the level below (product owner the
project manager, manager the team leads, team lead the team) and every one of them has to agree. A refusal redoes the whole
round by itself; after the `max_rounds` of the Policy `planning` row it goes up a level. Nothing is created until approval: a person's, or the agreement
alone when the project says so. In the other direction, whoever cannot follow a plan asks the level above (`consult_up`).
"""
from __future__ import annotations

import json
import re

from . import brainstorming, lmstudio, messages, planframe, policy, projects, studio, studioprojects, vfs
from .errors import ChakraError

TEMPLATE_PATH = "templates/plan.md"
TEMPLATE = """# Plan
## Objective
## How the team understands it
## What was considered, and what shaped the decisions
## Assumptions
## Approach
## Alternatives considered, and why this one
## Risks and limitations
## Who does what
## Deliverables
## Acceptance criteria
## How the lead will verify the results
## Specialist feedback and what was decided
"""
KINDS = ("plan", "consult", "plan_final", "plan_approval")  # the planning round; `consult_up` is a question asked upward
TRACKS = ("work", "detail", "qa", "audit")
APPROVERS = ("person", "lead")
SENIOR = ("lead", "owner", "head", "director")
MAX_NEW = 30
DEVIATION = "DEVIATION:"
CHECK = "plan_check"  # after the work: what was delivered, against the approved plan
CHECK_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": ["verdict", "understanding", "checks"], "properties": {
    "verdict": {"type": "string", "enum": ["matches", "deviates"]}, "understanding": {"type": "string"},
    "checks": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["planned", "delivered", "status", "evidence"], "properties": {
        "planned": {"type": "string"}, "delivered": {"type": "string"}, "status": {"type": "string", "enum": ["met", "changed", "missing", "unplanned"]},
        "evidence": {"type": "string"}}}}}})
CHECK_ASK = ("Check the delivered work against the approved plan and the story's acceptance criteria. First say in `understanding` what you take the plan to require. "
             "Then give one entry in `checks` for every planned item, and one for anything delivered that was not planned, each with evidence from the work. "
             "The verdict is `matches` only when every entry is `met`.")


def rule(ctx, section: str = "") -> dict:
    """How a team plans: Samanvaya's `planning` row for the section over the `default` row (Policy)."""
    rows = {r["name"]: r["data"] for r in policy.rows(studio.studio_db(ctx), "planning")}
    return rows.get("default", {}) | rows.get((section or "").lower(), {})


def section_of(ctx, p) -> str:
    return studio.division_section(ctx, studio._get(ctx, "divisions", p.row["division_id"], "division"))

MAX_TEXT = 4000
# level -> (key of the list in the final plan, fields of an entry, the fields it cannot do without, what to ask for)
LEVELS = {
    "project": ("milestones", ("name", "goal"), ("name",), "`milestones`: the major outcomes in order, each with a `name` and a `goal`."),
    "milestone": ("epics", ("title", "goal"), ("title",), "`epics`: one or more epics that deliver the milestone, each with a `title` and a `goal`."),
    "epic": ("items", ("title", "description"), ("title",), "`items`: the stories of the epic, each with a `title` and a short `description`."),
    "detail": ("", ("description", "acceptance", "teamLead"), ("description", "acceptance", "teamLead"),
               "no list: give `description` (the story in full depth), `acceptance` (its criteria) and `teamLead` (who takes it)."),
    "item": ("tasks", ("key", "title", "role", "objective", "acceptance"), ("key", "title", "role", "objective"),
             "`tasks`: small tasks, each with a unique `key`, `title`, the `role` that does it, `objective`, `acceptance`, and `dependsOn` "
             "(keys of tasks that must finish first)."),
}
PURPOSE = {
    "work": "Plan how to deliver it.",
    "detail": "Expand this story in depth: behaviour, edge cases, constraints and acceptance criteria, and choose the team lead for it.",
    "qa": "You lead quality assurance. Plan, on your own, how to establish that what is delivered is correct: coverage, checks and defects to look for.",
    "audit": "You lead the audit. Plan, on your own, how to judge whether the deliverable and the way it was made and checked can be trusted.",
}


def template_text(ctx) -> str:
    return vfs.read(ctx, TEMPLATE_PATH) or TEMPLATE


def _person(ctx, req: dict) -> str:
    actor, kind = studio._gate(ctx, req)
    if kind != "owner":
        raise ChakraError("forbidden", "only a person may do this, not an AI employee")
    return actor


def plan_template(ctx, req: dict) -> dict:
    """The plan template; with `text`, a person replaces it."""
    if "text" in req:
        _person(ctx, req)
        vfs.write(ctx, TEMPLATE_PATH, studio._t(req, "text", required=True, limit=8000) + "\n")
    return {"text": template_text(ctx)}


def _settings(ctx, p) -> dict:
    return vfs.read_json(ctx, f"projects/{p.id}/planning.json") or {"approver": "person"}


def plan_settings(ctx, req: dict) -> dict:
    """`{projectId, approver?, idea?, workflowId?}`: the product owner's idea, the workflow that makes the product, and who
    approves its plans: a person (default) or, on the other side's agreement, the AI team itself."""
    changing = [k for k in ("approver", "idea", "workflowId") if k in req]
    p = studioprojects._p(ctx, req, manager=True, write=bool(changing))
    if changing:
        _person(ctx, req)  # an AI employee must not hand approval to AI
        new = _settings(ctx, p)
        if "approver" in req:
            new["approver"] = studio._one_of(studio._t(req, "approver"), APPROVERS, "approver")
        if "idea" in req:
            new["idea"] = studio._t(req, "idea")
        if "workflowId" in req:
            new["workflowId"] = studio._t(req, "workflowId")
            if new["workflowId"]:
                studio._get(ctx, "workflows", new["workflowId"], "workflow")
        vfs.write_json(ctx, f"projects/{p.id}/planning.json", new)
    return _settings(ctx, p)


# ---- team plans inside a workflow
MAX_GUIDANCE = 2000


def workflow_settings(ctx, workflow_id: str) -> dict:
    return {"template": "", "guidance": {}} | (vfs.read_json(ctx, f"workflows/{workflow_id}/planning.json") or {})


def workflow_planning(ctx, req: dict) -> dict:
    """`{workflowId, guidance?, template?}`. Teams always plan: the standard plan comes from the workflow, the lead answers
    what depends on the input. `guidance` is `{stageId: text}` ("" for every stage), the know-how added to the standard plan;
    an empty text removes it. `template` (headings) makes the teams write their whole plan instead."""
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    new = workflow_settings(ctx, wf["id"])
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    names = {s["id"]: s for s in studio._rows(ctx, "stages")}
    used = list(dict.fromkeys(s.get("stage") or next(iter(studio._split(templates.get(s["taskTemplateId"], {}).get("stage", ""))), "")
                              for s in json.loads(wf["steps"] or "[]")))
    stages = [{"id": i, "name": names[i]["name"], "goal": names[i]["description"]} for i in used if i in names]
    if "template" in req or "guidance" in req:
        _person(ctx, req)
        if "template" in req:
            new["template"] = studio._t(req, "template", limit=8000)
        if "guidance" in req:
            if not isinstance(req["guidance"], dict) or set(req["guidance"]) - {"", *(s["id"] for s in stages)}:
                raise ChakraError("validation_failed", "guidance is {stageId: text} for stages of this workflow")
            merged = new["guidance"] | {k: studio._t(req["guidance"], k, limit=MAX_GUIDANCE) for k in req["guidance"]}
            new["guidance"] = {k: v for k, v in merged.items() if v}
        vfs.write_json(ctx, f"workflows/{wf['id']}/planning.json", new)
    return new | {"defaultTemplate": template_text(ctx), "stages": stages}


def team_plan(ctx, base: dict, people: list[dict], department: str, stage: str, steps: list[tuple[dict, dict]], depends: list[str], brief: str, settings: dict, label: str = "") -> tuple[list[str], list[str]]:
    """One team's plan for its part of a stage. `steps` are its tasks with who does each. Normally the standard plan is
    written by code (`planframe`), the lead answers what depends on this input and one teammate checks it. With headings
    set on the workflow the team writes the whole plan: draft, challenge, final, agreement.
    Returns (all ids, the ids the work waits for)."""
    doers = [e for _, e in steps]
    mine = [e for e in people if e["department"] == department]
    lead = next((e for lv in SENIOR for e in mine if e["level"] == lv), doers[0])
    stage_row = next((s for s in studio._rows(ctx, "stages") if s["id"] == stage), {})
    head = "\n".join(x for x in (brief, f"Stage: {stage_row['name']}. Goal: {stage_row['description']}. Output: {stage_row['output']}" if stage_row else "") if x)
    room = studioprojects.MAX_FIELD - len(head) - 200
    name = " · ".join(filter(None, (label, department, stage_row.get('name') or 'plan')))
    key = ":".join(filter(None, ("team", stage, department, label, base['projectId']))) if label else f"team:{stage}:{department}:{base['projectId']}"
    full = settings.get("template", "")
    if full:
        work = [f"{t['title']}: {t['objective']}. Input: {t.get('input_spec') or 'none'}. Output: {t.get('output_schema') or 'text'}" for t, _ in steps]
        each = max(80, room // max(1, len(work)) - 3)  # a big team's task list is shortened, never the requirement
        about = "\n".join(x for x in (head, f"Your team: {department}. Its tasks:\n" + "\n".join(f"- {w if len(w) <= each else w[:each - 1] + '…'}" for w in work)) if x)
    else:
        guidance = "\n".join(x for x in (settings.get("guidance", {}).get(k) for k in ("", stage)) if x)
        frame = planframe.build(ctx, stage_row, department, steps, guidance, max(4000, room // 2))
        about = f"{head}\n\n# Standard plan\n{frame}"
    about = about[:studioprojects.MAX_FIELD]

    def add(title: str, kind: str, who: dict, objective: str, after: list[str], schema: str = "") -> str:
        record = {"title": f"{title}: {name}"[:200], "kind": kind, "plan_for": key, "stage": stage, "assignee_id": who["id"],
                  "objective": objective, "inputs": about, "depends_on": after, "retry_max": "2"}
        tid = studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]
        if schema:
            p = studioprojects._p(ctx, base)
            p.put("Backlog", p.find("Backlog", tid) | {"output_schema": schema})
        return tid

    others = {e["id"]: e for e in doers if e["id"] != lead["id"]}
    if not others:
        others = {e["id"]: e for e in mine if e["id"] != lead["id"] and e["level"] == "specialist"}
    if not others:  # a team of one: the level above takes the team's place
        above = next((e for lv in ("lead", "owner", "head", "director") for e in people if e["level"] == lv and e["id"] != lead["id"]), None)
        others = {above["id"]: above} if above else {}

    if not full:
        fill = add("Plan", "plan_final", lead, planframe.OBJECTIVE, depends, planframe.SLOTS_SCHEMA)
        p = studioprojects._p(ctx, base)
        planframe.keep(ctx, p, p.find("Backlog", fill), frame)
        checked = [add("Check plan", "plan_approval", e, planframe.CHECK, [fill], VERDICT_SCHEMA) for e in list(others.values())[:1]]
        return [fill, *checked], [fill, *checked]

    draft = add("Draft plan", "plan", lead, f"Plan your team's part before it is done. Say what you considered and why you chose this way. Headings:\n{full}", depends)
    reviews = [add("Review plan", "consult", e, "Challenge your team's draft plan: what is missing, wrong or risky, and what you would change. "
                   "Do not simply agree.", [draft]) for e in others.values()]
    final = add("Final plan", "plan_final", lead, "Give the final plan: the same headings, saying what you decided about each review comment and why.", [draft, *reviews])
    agreed = [add("Agree plan", "plan_approval", e, AGREE, [final], VERDICT_SCHEMA) for e in others.values()]
    return [draft, *reviews, final, *agreed], [final, *agreed]


# ---- what is planned
def _target(p, req: dict) -> tuple[str, str, str, dict]:
    """(level, key kept on the tasks, track, the story, epic or milestone record)."""
    track = studio._one_of(studio._t(req, "track") or "work", TRACKS, "track")
    if req.get("itemId"):
        item = p.need("Items", req["itemId"], "story")
        return "detail" if track == "detail" else "item", item["id"] + ("" if track == "work" else f":{track}"), track, item
    if track != "work":
        raise ChakraError("validation_failed", "detail, QA and audit plans belong to a story")
    if req.get("epicId"):
        e = p.need("Epics", req["epicId"], "epic")
        return "epic", e["id"], track, e
    if req.get("milestoneId"):
        m = p.need("Milestones", req["milestoneId"], "milestone")
        return "milestone", m["id"], track, m
    return "project", "project", track, {}


def _number(task: dict) -> int:
    return int(re.sub(r"\D", "", task["id"]) or 0)


def _tasks(p) -> list[dict]:
    """Every task in id order (rows come back in the order they were last written)."""
    return sorted([*p.rows("Backlog"), *p.rows("Archive")], key=_number)


def _opens(task: dict) -> bool:
    """The task a planning round starts with: the draft, or the lead's answers to a standard plan."""
    return task.get("kind") == "plan" or planframe.is_fill(task)


def _round(p, key: str) -> list[dict]:
    """The planning tasks of the latest round of a target."""
    steps = [t for t in _tasks(p) if t.get("plan_for") == key and t.get("kind") in KINDS]
    start = max((i for i, t in enumerate(steps) if _opens(t)), default=0)
    return steps[start:]


def _final(steps: list[dict]) -> dict | None:
    return next((t for t in steps if t["kind"] == "plan_final"), None)


def _team(ctx, p) -> list[dict]:
    """The project's active members with their project role."""
    people = {e["id"]: e for e in studio._rows(ctx, "virtual_employees") if e["status"] == "active"}
    names = {r["id"]: r["name"] for r in p.rows("Roles")}
    roles = {m["employee_id"]: m["role_id"] for m in p.rows("Members")}
    team = [people[m["employee_id"]] | {"project_role_id": roles[m["employee_id"]], "project_role": names.get(roles[m["employee_id"]], "")}
            for m in p.pm if projects._is_active(m) and m["employee_id"] in people and m["employee_id"] in roles]
    return sorted(team, key=lambda e: e["id"])


def _lead(team: list[dict], lead_id: str, level: str, track: str, target: dict) -> dict:
    if not lead_id and level == "item" and track == "work":
        lead_id = target.get("lead_id", "")  # the lead the story was given to
    if lead_id:
        found = next((e for e in team if e["id"] == lead_id), None)
    elif track in ("work", "detail"):
        found = _find(team, AUTHOR[level])
    else:  # an independent plan needs its own lead: somebody of the QA or audit department or role
        word = re.compile(rf"\b{'qa|quality' if track == 'qa' else 'audit'}", re.I)
        found = next((e for lv in SENIOR for e in team if e["level"] == lv and word.search(f"{e['department']} {e['project_role']}")), None)
    if not found:
        raise ChakraError("validation_failed", "no lead for this plan: pass leadId, a member of this project")
    return found


def _schema(level: str, roles: list[str], leads: list[str], flows: list[str] = ()) -> str:
    key, fields, _, _ = LEVELS[level]
    text = {"type": "string"}
    props = {f: text for f in fields}
    still = {"openItems": {"type": "array", "items": text}}  # of the whole plan, never of one entry
    if level == "detail":
        props |= {"teamLead": {"type": "string", "enum": leads}}
        return json.dumps({"type": "object", "additionalProperties": False, "required": ["plan", *props, *still], "properties": {"plan": text, **props, **still}})
    if level == "item":
        props |= {"role": {"type": "string", "enum": roles}, "dependsOn": {"type": "array", "items": text}}
    entry = {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}
    extra = {"workflow": {"type": "string", "enum": list(flows)}} if flows else {}
    return json.dumps({"type": "object", "additionalProperties": False, "required": ["plan", key, *still, *extra],
                       "properties": {"plan": text, key: {"type": "array", "items": entry}, **still, **extra}})


AGREE = ("You work from this plan. Do you agree with it: does it meet the requirement above and can you carry on from it? "
         "`approve` only if nothing important is missing or wrong; otherwise `revise`, saying exactly what to change.")
VERDICT_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": ["verdict", "notes"],
                             "properties": {"verdict": {"type": "string", "enum": ["approve", "revise"]}, "notes": {"type": "string"}}})


def superior(team: list[dict], emp_id: str) -> dict | None:
    """The level above: a member's team lead, a lead's project manager, the manager's product owner; nobody above the owner."""
    me = next((e for e in team if e["id"] == emp_id), None)
    if not me or me["level"] == "owner":
        return None
    if re.search(MANAGER, f"{me['project_role']} {me['department']}", re.I):
        return _find(team, ("owner",), emp_id)
    if me["level"] == "specialist":
        own = [e for e in team if e["department"] == me["department"]]
        return _find(own, ("lead", "head"), emp_id) or _find(team, ("lead", MANAGER, "owner"), emp_id)
    return _find(team, (MANAGER, "owner"), emp_id)


def _below(team: list[dict], level: str, author: dict) -> list[dict]:
    """The people the author consults and must agree with. With nobody below, the level above takes their place."""
    others = [e for e in team if e["id"] != author["id"]]
    if level == "project":
        found = _find(others, (MANAGER, "lead"))
        people = [found] if found else []
    elif level in ("milestone", "epic", "detail"):
        people = [e for e in others if e["level"] == "lead"]
    else:  # a team lead and the team
        people = [e for e in others if e["department"] == author["department"] and e["level"] == "specialist"]
    if not people:
        above = superior(team, author["id"]) or _find(others, SENIOR)
        people = [above] if above else []
    return people


def _workflow_text(ctx, workflow_id: str) -> str:
    """The product's workflow as a planner needs it: each stage with its goal, its output and the teams working in it."""
    wf = next((w for w in studio._rows(ctx, "workflows") if w["id"] == workflow_id), None)
    if not wf:
        return ""
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    stages = {s["id"]: s for s in studio._rows(ctx, "stages")}
    order: dict[str, dict] = {}
    for step in json.loads(wf["steps"] or "[]"):
        t = templates.get(step["taskTemplateId"], {})
        sid = step.get("stage") or next(iter(studio._split(t.get("stage", ""))), "")
        role = roles.get(t.get("role_template_id"), {})
        order.setdefault(sid, {}).setdefault(role.get("department") or "team", set()).add(role.get("name", ""))
    lines = [f"The product is made by the workflow '{wf['name']}': {wf['description']}".rstrip(": ")]
    for sid, teams in order.items():
        st = stages.get(sid, {})
        who = "; ".join(f"{d} ({', '.join(sorted(r))})" for d, r in teams.items())
        lines.append(f"- Stage {st.get('name') or 'other'}. Goal: {st.get('description') or 'not written'}. Output: {st.get('output') or 'not written'}. Teams: {who}")
    return "\n".join(lines)


def _brief(ctx, p, level: str, target: dict, roles: list[str], notes: str) -> str:
    settings = _settings(ctx, p)
    lines = [f"Project: {p.row['name']}", f"The idea: {settings['idea']}" if settings.get("idea") else ""]
    if level in ("item", "detail"):
        milestone = p.find("Milestones", target["milestone_id"]) or {}
        epic = p.find("Epics", target.get("epic_id")) or {}
        lines += [f"Story: {target['title']}", target["description"],
                  f"Accepted when: {target['acceptance']}" if target["acceptance"] else "",
                  f"Epic: {epic['title']}. {epic.get('goal', '')}" if epic else "",
                  f"Milestone: {milestone['name']}. {milestone.get('goal', '')}" if milestone else ""]
    elif level == "epic":
        milestone = p.find("Milestones", target["milestone_id"]) or {}
        have = [i["title"] for i in p.rows("Items") if i.get("epic_id") == target["id"]]
        lines += [f"Epic: {target['title']}", target["goal"], f"Milestone: {milestone.get('name', '')}. {milestone.get('goal', '')}",
                  f"Stories it already has, do not repeat them: {', '.join(have)}" if have else ""]
    elif level == "milestone":
        have = [e["title"] for e in p.rows("Epics") if e["milestone_id"] == target["id"]]
        lines += [f"Milestone: {target['name']}", target["goal"], f"Epics it already has, do not repeat them: {', '.join(have)}" if have else ""]
    else:
        have = [m["name"] for m in p.rows("Milestones")]
        lines += [f"Milestones it already has, do not repeat them: {', '.join(have)}" if have else ""]
    lines += [_workflow_text(ctx, settings.get("workflowId", "")), f"Roles in the team: {', '.join(roles)}",
              f"Change this from the earlier plan: {notes}" if notes else ""]
    return "\n".join(x for x in lines if x)


# who does a hand-over, by what the person is called or their level, and the level below that is consulted and must agree
MANAGER, ANALYST = r"project manager|scrum", r"business (analyst|lead)"
AUTHOR = {"project": ("owner", "lead"), "milestone": (MANAGER, "owner", "lead"), "epic": (MANAGER, "owner", "lead"),
          "detail": (ANALYST, "lead", "owner"), "item": ("lead", "owner")}


def _find(team: list[dict], wanted: tuple, not_id: str = "") -> dict | None:
    for want in wanted:
        for e in team:
            hit = e["level"] == want if want in studio.LEVELS else re.search(want, f"{e['project_role']} {e['department']}", re.I)
            if hit and e["id"] != not_id:
                return e
    return None


def plan_start(ctx, req: dict) -> dict:
    with ctx.db:
        ctx.db.execute("BEGIN IMMEDIATE")
        return _start_round(ctx, req)


def _start_round(ctx, req: dict) -> dict:
    """`{projectId, itemId?|epicId?|milestoneId?, track?, leadId?, consultantIds?, notes?}`. Without any of them the
    project itself is planned. The level below the author is consulted and must agree; `consultantIds` names other members
    for that, and cannot be empty."""
    p = studioprojects._p(ctx, req, manager=True)
    level, key, track, target = _target(p, req)
    allowed = {"item": ("draft", "ready") if track == "work" else ("draft", "ready", "approved"), "detail": ("draft", "ready"),
               "milestone": ("open",), "epic": ("open",)}.get(level)
    if allowed and target["status"] not in allowed:
        raise ChakraError("validation_failed", f"{target['id']} is {target['status']}: there is nothing to plan")
    before = _round(p, key)
    asked = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    state, refused = _state(ctx, asked, before)
    if state != "revise" and any(t["status"] != "done" for t in before):
        raise ChakraError("validation_failed", f"{key} is already being planned")
    team = _team(ctx, p)
    lead = _lead(team, studio._t(req, "leadId"), level, track, target)
    if "consultantIds" in req:
        wanted = set(studio._ids(req, "consultantIds")) - {lead["id"]}
        below = [e for e in team if e["id"] in wanted]
        if len(below) != len(wanted):
            raise ChakraError("validation_failed", "every consultant must be a member of this project")
    else:
        below = _below(team, level, lead)
    if not below:
        raise ChakraError("validation_failed", "somebody has to be consulted and agree: the author cannot plan alone")
    leads = sorted(f"{e['name']} ({e['id']})" for e in team if e["level"] == "lead")
    if level == "detail" and not leads:
        raise ChakraError("validation_failed", "the project has no team lead to give the story to")

    roles = sorted({e["project_role"] for e in team if e["project_role"]})
    notes = studio._t(req, "notes", limit=MAX_TEXT)
    session = None
    if "brainstormingId" in req:
        session, approved = brainstorming.handoff(ctx, p, req, level, target)
        notes = "\n\n".join(x for x in (approved, notes) if x)
    flows = []
    if level == "project" and not _settings(ctx, p).get("workflowId"):
        app = next((d["app"] for d in studio._rows(ctx, "divisions") if d["id"] == p.row["division_id"]), "")
        flows = [f"{w['name']} ({w['id']})" for w in studio._rows(ctx, "workflows") if w["app"] == app and w["status"] == "active" and (w.get("kind") or "generate") == "generate"]
    brief = _brief(ctx, p, level, target, roles, "; ".join(x for x in (refused, notes) if x))  # a redo hears why it was not agreed
    name = target.get("title") or target.get("name") or p.row["name"]
    label = {"work": "", "detail": " (detail)", "qa": " (QA)", "audit": " (audit)"}[track]
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}

    def add(title: str, kind: str, who: dict, objective: str, depends: list[str], **extra) -> str:
        record = {"title": f"{title}{label}: {name}"[:200], "kind": kind, "plan_for": key, "assignee_id": who["id"], "role_id": who["project_role_id"],
                  "item_id": target["id"] if level in ("item", "detail") else "", "objective": objective, "inputs": brief[:studioprojects.MAX_FIELD], "depends_on": depends,
                  "retry_max": "2", **extra}
        return studioprojects.task_add(ctx, base | {"record": record}, commit=False)["task"]["id"]

    previous = [t["id"] for t in before if t["kind"] == "plan_final"]
    draft = add("Draft plan", "plan", lead, f"{PURPOSE[track]} Write the plan with these headings:\n{template_text(ctx)}", previous)
    reviews = [add("Review plan", "consult", e, "Challenge the draft plan from your speciality: what is missing, wrong, risky or unclear, "
                   "and what you would change. Do not simply agree.", [draft]) for e in below]
    final = add("Final plan", "plan_final", lead,
                "Resolve the review comments and give the final plan. `openItems` lists every question still unanswered; while it is not empty nothing is built. `plan` is the whole document in the template's headings, saying what you "
                f"decided about each comment and why. Then, at most {MAX_NEW} entries: {LEVELS[level][3]}"
                + (" Also choose `workflow`: the product workflow that will make this." if flows else ""), [draft, *reviews],
                output_schema=_schema(level, roles, leads, flows))
    ids = [draft, *reviews, final, *(add("Agree plan", "plan_approval", e, AGREE, [final], output_schema=VERDICT_SCHEMA) for e in below)]
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        for task_id in ids:
            p.put("Backlog", p.find("Backlog", task_id) | {"sprint_id": sprint["id"]}, commit=False)
    if session is not None:
        brainstorming.record_handoff(ctx, p, session, final)
    return {"tasks": ids, "finalTaskId": final} | ({"brainstormingId": session["id"]} if session else {})


# ---- approval
def _json(answer: str):
    return json.loads(re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", answer.strip()))


def _parse(answer: str, level: str, team: list[dict]) -> list[dict]:
    """The list of a final plan, checked completely (tasks also put in dependency order) before anything is created."""
    def bad(why: str):
        raise ChakraError("validation_failed", f"the final plan cannot be used: {why}")

    key, fields, required, _ = LEVELS[level]
    if level == "detail":
        try:
            one = _json(answer)
            lead = re.search(r"\(([^()]+)\)\s*$", one["teamLead"]).group(1)
        except (ValueError, KeyError, TypeError, AttributeError):
            bad("it is not JSON with `description`, `acceptance` and a `teamLead` of the team")
        if lead not in {e["id"] for e in team if e["level"] == "lead"}:
            bad("the team lead it names is not a lead of this project")
        if not all(isinstance(one.get(f), str) and one[f].strip() for f in required) or any(len(one[f]) > MAX_TEXT for f in fields):
            bad("`description` and `acceptance` must be text of at most 4000 characters")
        return [one | {"lead_id": lead}]
    try:
        entries = _json(answer)[key]
    except (ValueError, KeyError, TypeError):
        bad(f"it is not JSON with a `{key}` list")
    if not isinstance(entries, list) or not 0 < len(entries) <= MAX_NEW:
        bad(f"it must list 1 to {MAX_NEW} {key}")
    for e in entries:
        if not isinstance(e, dict) or not all(isinstance(e.get(f), str) and e[f].strip() for f in required):
            bad(f"each of the {key} needs {', '.join(required)}")
        if any(len(str(e.get(f) or "")) > (200 if f in ("title", "name") else MAX_TEXT) for f in fields):
            bad(f"an entry of {key} is too long")
    if level != "item":
        return entries
    by_role = {}
    for member in team:
        by_role.setdefault(member["project_role"], member)
    keys = [t["key"] for t in entries]
    for t in entries:
        if keys.count(t["key"]) > 1:
            bad(f"key '{t['key']}' is used twice")
        if t["role"] not in by_role:
            bad(f"nobody in the project has the role '{t['role']}'")
        deps = t.get("dependsOn") or []
        if not isinstance(deps, list) or not all(isinstance(d, str) and d in keys for d in deps):
            bad(f"task '{t['key']}' depends on a task that is not in the list")
    ordered, done = [], set()
    while len(ordered) < len(entries):
        ready = [t for t in entries if t["key"] not in done and set(t.get("dependsOn") or []) <= done]
        if not ready:
            bad("the dependencies go in a circle")
        ordered += ready
        done |= {t["key"] for t in ready}
    return [t | {"employee": by_role[t["role"]]} for t in ordered]


def _read(ctx, base: dict, task: dict) -> str:
    return studioprojects.artifact_read(ctx, base | {"path": task["output_ref"]})["content"]


def _checker(team: list[dict], involved: set[str]) -> dict:
    """Who compares the work with the plan: someone who neither wrote the plan nor does the work; QA first, then the most senior."""
    free = [e for e in team if e["id"] not in involved]
    if not free:
        raise ChakraError("validation_failed", "nobody is left to check the work against the plan: add a member who neither plans nor does it")
    return min(free, key=lambda e: (not re.search(r"\b(qa|quality)", f"{e['department']} {e['project_role']}", re.I),
                                    SENIOR.index(e["level"]) if e["level"] in SENIOR else len(SENIOR), e["id"]))


def _add_check(ctx, base: dict, item: dict, checker: dict, key: str, depends: list[str]) -> str:
    record = {"title": f"Check against plan: {item['title']}"[:200], "kind": CHECK, "item_id": item["id"], "plan_for": f"check:{key}", "assignee_id": checker["id"],
              "role_id": checker.get("project_role_id", ""), "objective": CHECK_ASK, "output_schema": CHECK_SCHEMA, "retry_max": "2", "depends_on": depends}
    return studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]


def check_story(ctx, p, base: dict, item: dict, doers: set[str], depends: list[str]) -> str:
    """The plan check of a story built by a workflow: after all its tasks, by someone who did none of them."""
    return _add_check(ctx, base, item, _checker(_team(ctx, p), doers), item["id"], depends)


def _approve(ctx, p, req: dict, reviewer: str, notes: str) -> dict:
    level, key, track, target = _target(p, req)
    steps = _round(p, key)
    final = _final(steps)
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    state, said = _state(ctx, base, steps)
    if state == "revise":
        raise ChakraError("validation_failed", f"the plan was not agreed, so it is done again (plan-start): {said}")
    if not final or any(t["status"] != "done" for t in steps) or not final.get("output_ref"):
        raise ChakraError("validation_failed", "the planning is not finished")
    if final.get("review_status") == "approved":
        raise ChakraError("validation_failed", "this plan is already approved")
    if level == "detail" and target["status"] not in ("draft", "ready"):
        raise ChakraError("validation_failed", f"{target['id']} is already {target['status']}")
    work = [t for t in _tasks(p) if level == "item" and t.get("item_id") == target["id"] and t.get("kind") not in KINDS]
    if level == "item":
        if track == "work" and target["status"] not in ("draft", "ready"):
            raise ChakraError("validation_failed", f"{target['id']} is already {target['status']}")
        if track != "work" and target["status"] != "approved":
            raise ChakraError("validation_failed", "approve the work plan first: QA and audit check its tasks")
    answer = _read(ctx, base, final)
    entries = _parse(answer, level, _team(ctx, p))
    if still := [str(x) for x in _json(answer).get("openItems") or []]:  # definition of done: nothing is built on an open question
        raise ChakraError("validation_failed", f"the plan has open items, resolve them and plan again: {'; '.join(still)}")

    created: list[str] = []
    if level == "detail":
        one = entries[0]
        p.put("Items", target | {"description": one["description"], "acceptance": one["acceptance"], "lead_id": one["lead_id"], "status": "ready"})
    elif level == "item":
        # what is checked comes first: QA waits for the work, the audit for the work and the QA
        checked = {"work": (), "qa": (target["id"],), "audit": (target["id"], f"{target['id']}:qa")}[track]
        waits = [t["id"] for t in work if t.get("plan_for") in checked]
        ids: dict[str, str] = {}
        checker = _checker(_team(ctx, p), {final["assignee_id"], *(t["employee"]["id"] for t in entries)}) if track == "work" else None
        for t in entries:
            who = t["employee"]
            record = {"title": t["title"], "objective": t["objective"], "acceptance": str(t.get("acceptance") or ""), "item_id": target["id"],
                      "plan_for": key, "assignee_id": who["id"], "role_id": who["project_role_id"], "retry_max": "2",
                      "depends_on": [final["id"], *waits, *(ids[d] for d in t.get("dependsOn") or [])]}  # the brief then carries the plan
            ids[t["key"]] = studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]
        created = list(ids.values())
        if checker:
            _add_check(ctx, base, target, checker, key, [final["id"], *created])
    else:
        sctx = studioprojects._sctx(ctx)
        for e in entries:
            if level == "project":
                row = studioprojects.milestone_save(sctx, base | {"name": e["name"], "goal": str(e.get("goal") or "")})["milestone"]
            elif level == "milestone":
                row = studioprojects.epic_save(sctx, base | {"title": e["title"], "goal": str(e.get("goal") or ""), "milestoneId": target["id"]})["epic"]
            else:
                row = studioprojects.item_save(sctx, base | {"title": e["title"], "description": str(e.get("description") or ""), "epicId": target["id"]})["item"]
            created.append(row["id"])
    version = studioprojects.artifact_history(ctx, base | {"path": final["output_ref"]})["versions"][0]["version"]
    if reviewer != base.get("actorId"):
        p.put("Backlog", p.find("Backlog", final["id"]) | {"reviewer_id": reviewer})  # the one who agreed may record the review
    studioprojects.review_add(ctx, base | {"actorId": reviewer, "taskId": final["id"], "verdict": "approved", "version": str(version), "notes": notes})
    if level == "project":
        chosen = re.search(r"\((WF[^()]*)\)\s*$", str(_json(_read(ctx, base, final)).get("workflow") or ""))
        settings = _settings(ctx, p)
        if chosen and not settings.get("workflowId") and any(w["id"] == chosen.group(1) for w in studio._rows(ctx, "workflows")):
            vfs.write_json(ctx, f"projects/{p.id}/planning.json", settings | {"workflowId": chosen.group(1)})
    if level == "item" and track == "work":
        p.put("Items", target | {"status": "approved"})
    return {"planVersion": version, "created": created}


def plan_approve(ctx, req: dict) -> dict:
    """`{projectId, itemId?|milestoneId?, track?, notes?}`: a person approves the latest final plan and what it lists is
    created. To change the plan first, save a new version of its output (`artifact-save`)."""
    actor = _person(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    return _approve(ctx, p, req, actor, studio._t(req, "notes", limit=MAX_TEXT))


# ---- running and watching
def _verdicts(ctx, base: dict, steps: list[dict]) -> list[tuple[bool, str]]:
    """(agreed, what was said) of every answered agreement of a round."""
    out = []
    for t in steps:
        if t["kind"] != "plan_approval" or not t.get("output_ref"):
            continue
        try:
            said = _json(_read(ctx, base, t))
            out.append((said.get("verdict") == "approve", str(said.get("notes") or "")))
        except (ValueError, AttributeError):
            out.append((False, "the answer could not be read"))
    return out


def _state(ctx, base: dict, steps: list[dict]) -> tuple[str, str]:
    """(none | planning | blocked | ready | revise | approved, why it was not agreed)."""
    if not steps:
        return "none", ""
    refused = "; ".join(said for agreed, said in _verdicts(ctx, base, steps) if not agreed)
    waiting = [t for t in steps if t["status"] != "done"]
    if refused and (not waiting or all(t["kind"] == "plan_approval" and t["status"] == "blocked" for t in waiting)):
        return "revise", refused
    if any(t["status"] == "blocked" for t in waiting):
        return "blocked", ""
    if waiting or not _final(steps):
        return "planning", ""
    if _final(steps).get("review_status") == "approved":
        return "approved", ""
    return "ready", ""


def _repoint(ctx, p, old: list[dict], new: list[str], made: set[str]) -> None:
    """Work waiting for a refused plan now waits for the new one."""
    gone = {t["id"] for t in old if t["kind"] in ("plan_final", "plan_approval")}
    for t in p.rows("Backlog"):
        deps = [d for d in t.get("depends_on", "").split(";") if d]
        if t["id"] not in made and t.get("kind") not in KINDS and gone & set(deps):
            kept = [d for d in deps if d not in gone]
            p.put("Backlog", t | {"depends_on": ";".join([*new, *kept])})


def _again(ctx, p, base: dict, steps: list[dict], why: str) -> list[str]:
    """The whole round once more, same people, hearing why it was not agreed."""
    final = _final(steps)
    own = {t["id"] for t in _tasks(p) if t.get("plan_for") == final["plan_for"] and t.get("kind") in KINDS}
    ids: dict[str, str] = {}
    for t in steps:
        deps = [d for d in t.get("depends_on", "").split(";") if d]
        if _opens(t):
            deps = [final["id"], *(d for d in deps if d not in own)]  # the new draft reads the refused plan
        record = {k: t.get(k, "") for k in ("title", "kind", "plan_for", "stage", "item_id", "assignee_id", "role_id", "objective", "inputs", "output_schema", "retry_max")}
        record["depends_on"] = [ids.get(d, d) for d in deps]
        if _opens(t):
            record["inputs"] = f"{t.get('inputs', '')}\nNot agreed last time, change this: {why}"[:20000]
        ids[t["id"]] = studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]
    if final["plan_for"].startswith("team:"):  # a team's work follows its plan; a hand-over creates nothing before approval
        gate = [ids[t["id"]] for t in steps if t["kind"] in ("plan_final", "plan_approval")]
        _repoint(ctx, p, steps, gate, set(ids.values()))
    elif final["plan_for"].startswith("kickoff:"):
        from . import kickoff
        kickoff.again(p, steps, list(ids.values()))
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": list(ids.values())})
    return list(ids.values())


def settle(ctx, project_req: dict, task: dict) -> None:
    """After an agreement is answered: once all have answered and one refused, redo the round, or go up a level.
    After the level above answers, the refused checks it was asked about are released: its decision is final."""
    from . import kickoff  # here: kickoff builds on this module
    plain = {k: project_req[k] for k in ("appId",) if k in project_req} | {"projectId": project_req["projectId"]}
    if task.get("kind") == "consult_up":
        p = studioprojects._p(ctx, project_req)
        held = {t.get("plan_for", "") for t in _tasks(p) if t.get("kind") == "plan_approval" and task["id"] in t.get("depends_on", "").split(";")}
        _release(p, task["id"])
        for plan_for in held:
            kickoff.advance(ctx, plain | {"actorId": p.row["creator_id"]}, plan_for)
    if task.get("kind") == "plan_final" and str(task.get("plan_for", "")).startswith(f"{kickoff.PREFIX}intake:"):  # the Section Head's tag of the owner's material needs no agreement
        p = studioprojects._p(ctx, project_req)
        kickoff.advance(ctx, {k: project_req[k] for k in ("appId",) if k in project_req} | {"projectId": p.id, "actorId": p.row["creator_id"]}, task["plan_for"])
        return
    if task.get("kind") != "plan_approval":
        return
    p = studioprojects._p(ctx, project_req)
    base = {k: project_req[k] for k in ("appId",) if k in project_req} | {"projectId": p.id, "actorId": p.row["creator_id"]}
    steps = _round(p, task["plan_for"])
    if any(t["kind"] == "plan_approval" and (t["status"] != "done" or not t.get("output_ref")) for t in steps):
        return
    why = "; ".join(said for agreed, said in _verdicts(ctx, base, steps) if not agreed)
    if not why:
        kickoff.advance(ctx, base, task["plan_for"])
        return
    rounds = sum(1 for t in _tasks(p) if t.get("plan_for") == task["plan_for"] and _opens(t))
    if rounds < rule(ctx, section_of(ctx, p))["max_rounds"]:
        _again(ctx, p, base, steps, why)
        return
    for t in steps:  # held: nothing that waits for the agreement may start
        if t["kind"] == "plan_approval":
            p.put("Backlog", t | {"status": "blocked"})
    asked = consult_up_task(ctx, p, base, _final(steps), f"The plan was not agreed after {rounds} rounds. The objections: {why}", hold=False)
    if asked:
        for t in [t for t in _tasks(p) if t["id"] in {s["id"] for s in steps} and t["kind"] == "plan_approval"]:
            p.put("Backlog", t | {"depends_on": ";".join(filter(None, [t.get("depends_on", ""), asked]))})


def _release(p, decision: str) -> None:
    held = {t["id"] for t in _tasks(p) if t.get("kind") == "plan_approval" and t["status"] == "blocked" and decision in t.get("depends_on", "").split(";")}
    if not held:
        return
    for t in _tasks(p):
        waits = t.get("depends_on", "").split(";")
        if t["id"] in held:
            p.put("Backlog", t | {"status": "done"})
        elif held & set(waits) and t["status"] == "todo":
            p.put("Backlog", t | {"depends_on": ";".join([*waits, decision])})  # the work reads what was decided


def need_agreed(p, task: dict) -> None:
    """No work starts before its plan is final and agreed, or before a question it asked upward is answered."""
    if task.get("kind") in KINDS:
        return
    waits = {d for d in task.get("depends_on", "").split(";") if d}
    if task.get("brainstorm_workflow_id"):
        missing = waits - {t["id"] for t in _tasks(p) if t["status"] == "done" and t.get("output_ref")}
        if missing:
            raise ChakraError("validation_failed", f"brainstorming task {task['id']} waits for the saved output of {', '.join(sorted(missing))}")
        return
    held = [t["id"] for t in _tasks(p) if t["id"] in waits and t.get("kind") in ("plan_final", "plan_approval", "consult_up") and t["status"] != "done"]
    if held:
        raise ChakraError("validation_failed", f"task {task['id']} waits for an agreed plan or an answer: {', '.join(held)}")


# ---- up the line: whoever cannot follow the plan asks the level above
def consult_up_task(ctx, p, base: dict, task: dict, question: str, hold: bool = True) -> str:
    """A task for the level above to decide. With `hold` the asking task waits for the answer and reads it. Returns the new
    task's id, or "" when there is nobody above: the task is then blocked for the person."""
    above = superior(_team(ctx, p), task["assignee_id"])
    row = p.find("Backlog", task["id"])
    if not above:
        if hold and row:
            p.put("Backlog", row | {"status": "blocked"})
        return ""
    record = {"title": f"Decide: {task['title']}"[:200], "kind": "consult_up", "assignee_id": above["id"], "role_id": above["project_role_id"],
              "item_id": task.get("item_id", ""), "stage": task.get("stage", ""), "depends_on": [d for d in task.get("depends_on", "").split(";") if d],
              "inputs": f"Task: {task['title']}\n{task.get('objective', '')}\n\nWhat is asked of you: {question}"[:20000], "retry_max": "2",
              "objective": "Somebody below you cannot carry on as planned. Decide what is to be done and why, and say whether the plan changes."}
    new = studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]
    messages.send(ctx, p, task["assignee_id"], above["id"], "question", f"About '{task['title']}': {question}", new)
    if hold and row:
        p.put("Backlog", row | {"status": "todo", "depends_on": ";".join([*record["depends_on"], new])})
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": [new]})
    return new


def consult_up(ctx, req: dict) -> dict:
    """`{projectId, taskId, question}`: ask the level above about a task; it waits for the answer."""
    actor, kind = studio._gate(ctx, req)
    p = studioprojects._p(ctx, req)
    task = p.need("Backlog", req.get("taskId"), "task in the backlog")
    studioprojects._need_owner_or_assignee(p, kind, task)
    if task["status"] == "done":
        raise ChakraError("validation_failed", f"task {task['id']} is already done")
    question = studio._t(req, "question", required=True, limit=MAX_TEXT)
    base = {k: req[k] for k in ("appId",) if k in req} | {"projectId": p.id, "actorId": p.row["creator_id"]}
    new = consult_up_task(ctx, p, base, task, question)
    return {"taskId": new, "forPerson": not new}


def plan_run(ctx, req: dict) -> dict:
    """`{projectId, itemId?|epicId?|milestoneId?, track?, max?, harness?, model?}`: run the planning tasks still to do, in
    order, stopping at the first that does not finish. When the project lets the AI approve, agreement creates it all."""
    p = studioprojects._p(ctx, req, manager=True)
    key = _target(p, req)[1]
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    if not _round(p, key):
        raise ChakraError("validation_failed", "start the plan first")
    limit = int(req["max"]) if str(req.get("max") or "").isdigit() else 200
    ran: list[str] = []
    while len(ran) < limit:  # a refused round is replaced by a new one, so the list is read afresh each time
        t = next((t for t in _round(p, key) if t["status"] != "done" and t["id"] not in ran), None)
        if not t or _state(ctx, base, _round(p, key))[0] == "revise":
            break
        out = lmstudio.run_task(ctx, base | {k: req[k] for k in ("harness", "model", "baseUrl") if k in req} | {"taskId": t["id"]})
        ran.append(t["id"])
        if out["status"] != "done":
            break
    steps = _round(p, key)
    state, said = _state(ctx, base, steps)
    created = []
    if state == "ready" and _settings(ctx, p)["approver"] == "lead":
        agreed = [t for t in steps if t["kind"] == "plan_approval"]
        notes = "; ".join(n for _, n in _verdicts(ctx, base, steps))
        created = _approve(ctx, p, req, agreed[0]["assignee_id"], f"Agreed by the AI team: {notes}"[:MAX_TEXT])["created"]
        state = "approved"
    return {"ran": ran, "state": state, "notes": said, "created": created}


def plan_status(ctx, req: dict) -> dict:
    """Everything a planning screen shows: the setting, milestones, work items and the latest round of each target."""
    p = studioprojects._p(ctx, req, write=False)
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    names = {e["id"]: e["name"] for e in studio._rows(ctx, "virtual_employees")}
    rounds = []
    for key in sorted({t["plan_for"] for t in _tasks(p) if t.get("plan_for") and t.get("kind") in KINDS}):
        steps = _round(p, key)
        state, said = _state(ctx, base, steps)
        final = _final(steps)
        path = final.get("output_ref", "") if final else ""
        rounds.append({"key": key, "state": state, "notes": said, "path": path, "output": _read(ctx, base, final) if path else "",
                       "finalTaskId": final["id"] if final else "",
                       "tasks": [{"id": t["id"], "title": t["title"], "kind": t["kind"], "status": t["status"], "who": names.get(t["assignee_id"], "")} for t in steps]})
    team = [{"id": e["id"], "name": e["name"], "role": e["project_role"]} for e in _team(ctx, p)]  # to choose a plan's lead from
    return {**_settings(ctx, p), "team": team, "sprints": p.rows("Sprints"), "milestones": p.rows("Milestones"), "epics": p.rows("Epics"), "items": p.rows("Items"), "rounds": rounds}


COMMANDS = {("studio", "plan-template"): plan_template, ("studio", "plan-settings"): plan_settings, ("studio", "plan-start"): plan_start,
            ("studio", "plan-run"): plan_run, ("studio", "plan-approve"): plan_approve, ("studio", "plan-status"): plan_status,
            ("studio", "workflow-planning"): workflow_planning, ("studio", "consult-up"): consult_up}
