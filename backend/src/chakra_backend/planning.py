"""Plan before doing, top to bottom: one drafts, others challenge the draft, the author finalises, both sides agree.

The hand-overs of a product: the product owner turns the idea into milestones, the project manager (scrum master) a
milestone into epics and an epic into stories, the business analyst expands a story and gives it to a team lead. The
story is then built by the product's workflow (where each team plans its own part, see `team_plan`) or by the team lead's
own task plan, with separate QA and audit plans (`track`) made from the original requirement.

The planning steps are ordinary studio tasks, so they run, log, version and take feedback like any other. The final plan
is JSON: the document and what to create. The other side of the hand-over then agrees or not; if not, the whole round is
done again. Nothing is created until approval: a person's, or on the other side's agreement when the project says so.
"""
from __future__ import annotations

import json
import re

from . import lmstudio, projects, studio, studioprojects, vfs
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
KINDS = ("plan", "consult", "plan_final", "plan_approval")
TRACKS = ("work", "detail", "qa", "audit")
APPROVERS = ("person", "lead")
SENIOR = ("lead", "owner", "head", "director")
MAX_NEW = 30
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
def workflow_settings(ctx, workflow_id: str) -> dict:
    return {"planFirst": False, "template": ""} | (vfs.read_json(ctx, f"workflows/{workflow_id}/planning.json") or {})


def workflow_planning(ctx, req: dict) -> dict:
    """`{workflowId, planFirst?, template?}`: whether each team plans its part before doing it, and with which headings
    (empty: the studio's plan template)."""
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    new = workflow_settings(ctx, wf["id"])
    if "planFirst" in req or "template" in req:
        _person(ctx, req)
        if "planFirst" in req:
            new["planFirst"] = req["planFirst"] is True
        if "template" in req:
            new["template"] = studio._t(req, "template", limit=8000)
        vfs.write_json(ctx, f"workflows/{wf['id']}/planning.json", new)
    return new | {"defaultTemplate": template_text(ctx)}


def team_plan(ctx, base: dict, people: list[dict], department: str, stage: str, doers: list[dict], work: list[str], depends: list[str], template: str, brief: str) -> tuple[list[str], str]:
    """One team's plan for its part of a stage: its lead drafts, its other members challenge, the lead finalises. The
    team's tasks then depend on the final plan, so each reads what was decided and why. Returns (all ids, the final id)."""
    mine = [e for e in people if e["department"] == department]
    lead = next((e for lv in SENIOR for e in mine if e["level"] == lv), doers[0])
    stage_row = next((s for s in studio._rows(ctx, "stages") if s["id"] == stage), {})
    about = "\n".join(x for x in (
        brief, f"Stage: {stage_row['name']}. Goal: {stage_row['description']}. Output: {stage_row['output']}" if stage_row else "",
        f"Your team: {department}. Its tasks:\n" + "\n".join(f"- {w}" for w in work)) if x)
    name = f"{department} · {stage_row.get('name') or 'plan'}"
    key = f"team:{stage}:{department}:{base['projectId']}"

    def add(title: str, kind: str, who: dict, objective: str, after: list[str]) -> str:
        record = {"title": f"{title}: {name}"[:200], "kind": kind, "plan_for": key, "stage": stage, "assignee_id": who["id"],
                  "objective": objective, "inputs": about, "depends_on": after, "retry_max": "2"}
        return studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]

    draft = add("Draft plan", "plan", lead, f"Plan your team's part before it is done. Say what you considered and why you chose this way. Headings:\n{template}", depends)
    others = {e["id"]: e for e in doers if e["id"] != lead["id"]}
    reviews = [add("Review plan", "consult", e, "Challenge your team's draft plan: what is missing, wrong or risky, and what you would change. "
                   "Do not simply agree.", [draft]) for e in others.values()]
    final = add("Final plan", "plan_final", lead, "Give the final plan: the same headings, saying what you decided about each review comment and why.", [draft, *reviews])
    return [draft, *reviews, final], final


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


def _round(p, key: str) -> list[dict]:
    """The planning tasks of the latest round of a target; each round starts with its draft."""
    steps = [t for t in _tasks(p) if t.get("plan_for") == key and t.get("kind") in KINDS]
    start = max((i for i, t in enumerate(steps) if t["kind"] == "plan"), default=0)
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


def _schema(level: str, roles: list[str], leads: list[str]) -> str:
    key, fields, _, _ = LEVELS[level]
    text = {"type": "string"}
    props = {f: text for f in fields}
    if level == "detail":
        props |= {"teamLead": {"type": "string", "enum": leads}}
        return json.dumps({"type": "object", "additionalProperties": False, "required": ["plan", *props], "properties": {"plan": text, **props}})
    if level == "item":
        props |= {"role": {"type": "string", "enum": roles}, "dependsOn": {"type": "array", "items": text}}
    entry = {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}
    return json.dumps({"type": "object", "additionalProperties": False, "required": ["plan", key],
                       "properties": {"plan": text, key: {"type": "array", "items": entry}}})


VERDICT_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": ["verdict", "notes"],
                             "properties": {"verdict": {"type": "string", "enum": ["approve", "revise"]}, "notes": {"type": "string"}}})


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


# who does a hand-over and who has to agree with it, by what the person is called or their level
MANAGER, ANALYST = r"project manager|scrum", r"business (analyst|lead)"
AUTHOR = {"project": ("owner", "lead"), "milestone": (MANAGER, "owner", "lead"), "epic": (MANAGER, "owner", "lead"),
          "detail": (ANALYST, "lead", "owner"), "item": ("lead", "owner")}
OTHER_SIDE = {"project": (MANAGER, "lead"), "milestone": ("owner", "head"), "epic": (ANALYST, "lead"),
              "detail": ("lead", "owner"), "item": (ANALYST, "owner")}


def _find(team: list[dict], wanted: tuple, not_id: str = "") -> dict | None:
    for want in wanted:
        for e in team:
            hit = e["level"] == want if want in studio.LEVELS else re.search(want, f"{e['project_role']} {e['department']}", re.I)
            if hit and e["id"] != not_id:
                return e
    return None


def plan_start(ctx, req: dict) -> dict:
    """`{projectId, itemId?|epicId?|milestoneId?, track?, leadId?, consultantIds?, notes?}`. Without any of them the
    project itself is planned. Without `consultantIds` the specialists of the author's department are consulted (leads, for
    a project, milestone or epic); an empty list skips consultation."""
    p = studioprojects._p(ctx, req, manager=True)
    level, key, track, target = _target(p, req)
    allowed = {"item": ("draft", "ready") if track == "work" else ("draft", "ready", "approved"), "detail": ("draft", "ready"),
               "milestone": ("open",), "epic": ("open",)}.get(level)
    if allowed and target["status"] not in allowed:
        raise ChakraError("validation_failed", f"{target['id']} is {target['status']}: there is nothing to plan")
    before = _round(p, key)
    if any(t["status"] != "done" for t in before):
        raise ChakraError("validation_failed", f"{key} is already being planned")
    team = _team(ctx, p)
    lead = _lead(team, studio._t(req, "leadId"), level, track, target)
    if "consultantIds" in req:
        wanted = set(studio._ids(req, "consultantIds")) - {lead["id"]}
        consultants = [e for e in team if e["id"] in wanted]
        if len(consultants) != len(wanted):
            raise ChakraError("validation_failed", "every consultant must be a member of this project")
    else:
        consultants = [e for e in team if e["id"] != lead["id"] and
                       (e["level"] == "specialist" and e["department"] == lead["department"] if level in ("item", "detail") else e["level"] == "lead")]
    wanted_side = OTHER_SIDE[level] if track in ("work", "detail") else ("owner", "head")
    approver = _find(team, (*wanted_side, *SENIOR), lead["id"])
    if not approver and _settings(ctx, p)["approver"] == "lead":
        raise ChakraError("validation_failed", "no second person to agree with the plan: set the approver back to a person")
    leads = sorted(f"{e['name']} ({e['id']})" for e in team if e["level"] == "lead")
    if level == "detail" and not leads:
        raise ChakraError("validation_failed", "the project has no team lead to give the story to")

    roles = sorted({e["project_role"] for e in team if e["project_role"]})
    notes = studio._t(req, "notes", limit=MAX_TEXT)
    refused = _state(ctx, {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}, before)[1]
    brief = _brief(ctx, p, level, target, roles, "; ".join(x for x in (refused, notes) if x))  # a redo hears why it was not agreed
    name = target.get("title") or target.get("name") or p.row["name"]
    label = {"work": "", "detail": " (detail)", "qa": " (QA)", "audit": " (audit)"}[track]
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}

    def add(title: str, kind: str, who: dict, objective: str, depends: list[str], **extra) -> str:
        record = {"title": f"{title}{label}: {name}"[:200], "kind": kind, "plan_for": key, "assignee_id": who["id"], "role_id": who["project_role_id"],
                  "item_id": target["id"] if level in ("item", "detail") else "", "objective": objective, "inputs": brief, "depends_on": depends,
                  "retry_max": "2", **extra}
        return studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]

    previous = [t["id"] for t in before if t["kind"] == "plan_final"]
    draft = add("Draft plan", "plan", lead, f"{PURPOSE[track]} Write the plan with these headings:\n{template_text(ctx)}", previous)
    reviews = [add("Review plan", "consult", e, "Challenge the draft plan from your speciality: what is missing, wrong, risky or unclear, "
                   "and what you would change. Do not simply agree.", [draft]) for e in consultants]
    final = add("Final plan", "plan_final", lead,
                "Resolve the review comments and give the final plan. `plan` is the whole document in the template's headings, saying what you "
                f"decided about each comment and why. Then, at most {MAX_NEW} entries: {LEVELS[level][3]}", [draft, *reviews],
                output_schema=_schema(level, roles, leads), reviewer_id=approver["id"] if approver else "")
    ids = [draft, *reviews, final]
    if approver:
        ids.append(add("Agree plan", "plan_approval", approver,
                       "You receive this work. Do you agree with the plan: does it meet the requirement above and can you carry on from it? "
                       "`approve` only if nothing important is missing or wrong; otherwise `revise`, saying exactly what to change.",
                       [final], output_schema=VERDICT_SCHEMA))
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": ids})
    return {"tasks": ids, "finalTaskId": final}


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


def _approve(ctx, p, req: dict, reviewer: str, notes: str) -> dict:
    level, key, track, target = _target(p, req)
    steps = _round(p, key)
    final = _final(steps)
    if not final or any(t["status"] != "done" for t in steps) or not final.get("output_ref"):
        raise ChakraError("validation_failed", "the planning is not finished")
    if final.get("review_status") == "approved":
        raise ChakraError("validation_failed", "this plan is already approved")
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    state, said = _state(ctx, base, steps)
    if state == "revise":
        raise ChakraError("validation_failed", f"the plan was not agreed, so it is done again (plan-start): {said}")
    if level == "detail" and target["status"] not in ("draft", "ready"):
        raise ChakraError("validation_failed", f"{target['id']} is already {target['status']}")
    work = [t for t in _tasks(p) if level == "item" and t.get("item_id") == target["id"] and t.get("kind") not in KINDS]
    if level == "item":
        if track == "work" and target["status"] not in ("draft", "ready"):
            raise ChakraError("validation_failed", f"{target['id']} is already {target['status']}")
        if track != "work" and target["status"] != "approved":
            raise ChakraError("validation_failed", "approve the work plan first: QA and audit check its tasks")
    entries = _parse(_read(ctx, base, final), level, _team(ctx, p))

    created: list[str] = []
    if level == "detail":
        one = entries[0]
        p.put("Items", target | {"description": one["description"], "acceptance": one["acceptance"], "lead_id": one["lead_id"], "status": "ready"})
    elif level == "item":
        # what is checked comes first: QA waits for the work, the audit for the work and the QA
        checked = {"work": (), "qa": (target["id"],), "audit": (target["id"], f"{target['id']}:qa")}[track]
        waits = [t["id"] for t in work if t.get("plan_for") in checked]
        ids: dict[str, str] = {}
        for t in entries:
            who = t["employee"]
            record = {"title": t["title"], "objective": t["objective"], "acceptance": str(t.get("acceptance") or ""), "item_id": target["id"],
                      "plan_for": key, "assignee_id": who["id"], "role_id": who["project_role_id"], "retry_max": "2",
                      "depends_on": [final["id"], *waits, *(ids[d] for d in t.get("dependsOn") or [])]}  # the brief then carries the plan
            ids[t["key"]] = studioprojects.task_add(ctx, base | {"record": record})["task"]["id"]
        created = list(ids.values())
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
    studioprojects.review_add(ctx, base | {"actorId": reviewer, "taskId": final["id"], "verdict": "approved", "version": str(version), "notes": notes})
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
def _state(ctx, base: dict, steps: list[dict]) -> tuple[str, str]:
    """(none | planning | blocked | ready | revise | approved, what the AI approver said)."""
    if not steps:
        return "none", ""
    if any(t["status"] == "blocked" for t in steps):
        return "blocked", ""
    if any(t["status"] != "done" for t in steps):
        return "planning", ""
    if not _final(steps):
        return "planning", ""
    if _final(steps).get("review_status") == "approved":
        return "approved", ""
    check = next((t for t in steps if t["kind"] == "plan_approval"), None)
    if check:
        try:
            said = _json(_read(ctx, base, check))
            if said.get("verdict") != "approve":
                return "revise", str(said.get("notes") or "")
        except (ValueError, AttributeError):
            return "revise", "the approver's answer could not be read"
    return "ready", ""


def plan_run(ctx, req: dict) -> dict:
    """`{projectId, itemId?|epicId?|milestoneId?, track?, max?, harness?, model?}`: run the planning tasks still to do, in
    order, stopping at the first that does not finish. When the project lets the AI approve, agreement creates it all."""
    p = studioprojects._p(ctx, req, manager=True)
    key = _target(p, req)[1]
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    steps = _round(p, key)
    if not steps:
        raise ChakraError("validation_failed", "start the plan first")
    pending = [t for t in steps if t["status"] != "done"]
    limit = int(req["max"]) if str(req.get("max") or "").isdigit() else len(pending)
    ran = []
    for t in pending[:limit]:
        out = lmstudio.run_task(ctx, base | {k: req[k] for k in ("harness", "model", "baseUrl") if k in req} | {"taskId": t["id"]})
        ran.append(t["id"])
        if out["status"] != "done":
            break
    steps = _round(p, key)
    state, said = _state(ctx, base, steps)
    check = next((t for t in steps if t["kind"] == "plan_approval"), None)
    created = []
    if state == "ready" and check and _settings(ctx, p)["approver"] == "lead":
        approver = check["assignee_id"]
        created = _approve(ctx, p, req, approver, f"Approved by the AI lead: {_json(_read(ctx, base, check)).get('notes', '')}"[:MAX_TEXT])["created"]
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
    return {**_settings(ctx, p), "team": team, "milestones": p.rows("Milestones"), "epics": p.rows("Epics"), "items": p.rows("Items"), "rounds": rounds}


COMMANDS = {("studio", "plan-template"): plan_template, ("studio", "plan-settings"): plan_settings, ("studio", "plan-start"): plan_start,
            ("studio", "plan-run"): plan_run, ("studio", "plan-approve"): plan_approve, ("studio", "plan-status"): plan_status,
            ("studio", "workflow-planning"): workflow_planning}
