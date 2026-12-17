"""`chakra work`: what an AI employee may create and record itself. The employee decides; this checks its role and writes it under its name.

Nothing is created from a discussion that was not written down: epics, stories and a lead's tasks name the task whose minutes they come from.

  chakra work <verb> --as <employee id> [--project P] [--task T] [--field value ...]     long text: --field -  reads standard input

  project-create --name [--section]           product owner (a shared one names the section)
  task-create --title --objective [--assignee] [--item] [--minutes]     product owner, scrum master; a lead with --minutes
  minutes --task --goal --attendees --points --decisions --open --next              anyone on the project
  milestone-create --name --goal              product owner, scrum master
  epic-create --milestone --title --goal --minutes                    product owner, scrum master
  story-create --epic --title --description --acceptance --assignee --minutes    product owner, scrum master
  plan --task --text                          the task's assignee
  verify --task --verdict pass|fail --notes   a lead or QA, never the one who did the work
  log --project                               anyone on the project: who did what
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from . import projects, studio, studioprojects
from .errors import ChakraError

SCRUM = "project manager / scrum master"


def _who(ctx, req: dict) -> tuple[dict, dict]:
    emp = studio.active_employee(ctx, req.get("as"))
    return emp, studio._get(ctx, "role_templates", emp["role_template_id"], "role template")


def _is_owner(role: dict) -> bool:
    if role["app"] == "dhi" and role["name"] == "Virtual CEO":  # Dhi has no product owners: its CEO owns its projects
        return True
    return role["level"] == "owner" and role["name"].endswith("Product Owner")


def _need(allowed: bool, who: str) -> None:
    if not allowed:
        raise ChakraError("forbidden", f"only {who} may do this")


def _project(ctx, req: dict, emp: dict):
    """The project, for someone who is a member of it."""
    pid = studio._t(req, "project", required=True)
    p = studioprojects._p(ctx, {"projectId": pid}, manager=True)
    _need(any(m["employee_id"] == emp["id"] for m in studioprojects.projects._pm(studioprojects._sctx(ctx), pid)), "a member of this project")
    return pid, p


def _minutes(p, task_id: str) -> str:
    task = p.find("Backlog", task_id) or p.find("Archive", task_id)
    if not task or not str(task.get("output_ref", "")).endswith("minutes.md"):
        raise ChakraError("validation_failed", f"name a task with written minutes (--minutes): '{task_id}' has none")
    return task_id


def _stamp(ctx, emp: dict, role: dict, minutes: str = "") -> str:
    return f"Created by {emp['name']} ({role['name']}) on {date.fromtimestamp(ctx.now()).isoformat()}" + (f" from the minutes of {minutes}." if minutes else ".")


def _done(ctx, pid: str, tid: str, emp: dict, what: str, ref: str = "") -> None:
    studioprojects.worklog_add(ctx, {"projectId": pid, "taskId": tid, "runtime": "deterministic", "outcome": "success", "outputRef": ref, "summary": f"{emp['name']}: {what}"[:500]})


def _schedule(ctx, pid: str, tid: str, by: str) -> None:
    """A new task joins the running sprint, one being started when there is none, so that "Run all" reaches it."""
    sc = studioprojects._sctx(ctx)
    p = studioprojects._p(ctx, {"projectId": pid}, manager=True)
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if not sprint:
        start = date.today()
        sprint = studioprojects._via(projects.sprint_create)(sc, {"projectId": pid, "name": "Work", "start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat(), "goal": "Agreed work"})["sprint"]
        studioprojects._via(projects.sprint_start)(sc, {"projectId": pid, "sprintId": sprint["id"]})
    studioprojects._via(projects.task_plan)(sc, {"projectId": pid, "sprintId": sprint["id"], "taskIds": [tid]})
    p = studioprojects._p(ctx, {"projectId": pid}, manager=True)
    p.put("Backlog", p.find("Backlog", tid) | {"created_by": by})  # adding a task stamps the person at the machine; the employee made this one


def _save(ctx, pid: str, tid: str, name: str, text: str, reason: str) -> str:
    path = f"{tid}/{name}.md"
    studioprojects.artifact_save(ctx, {"projectId": pid, "taskId": tid, "path": path, "content": text, "reason": reason})
    return path


def project_create(ctx, req: dict) -> dict:
    emp, role = _who(ctx, req)
    _need(_is_owner(role), "a product owner")
    division = emp["division_id"]
    if not division:  # the Dhi CEO is shared by every section: the project goes to the named one
        section = studio._t(req, "section", required=True).lower()
        division = next((d["id"] for d in studio._rows(ctx, "divisions") if d["app"] == emp["app"] and d["status"] == "active" and studio.division_section(ctx, d).lower() == section), "")
    made = studioprojects.project_create(ctx, {"name": studio._t(req, "name", required=True, limit=80), "divisionId": division, "productOwnerId": emp["id"]})
    return {"projectId": made["projectId"], "requestedBy": emp["name"]}


def task_create(ctx, req: dict) -> dict:
    emp, role = _who(ctx, req)
    pid, p = _project(ctx, req, emp)
    senior = _is_owner(role) or role["name"].lower() == SCRUM
    lead = role["level"] == "lead"
    _need(senior or lead, "a product owner, the scrum master or a lead")
    minutes = studio._t(req, "minutes")
    if minutes or not senior:  # a lead creates only what the team agreed
        minutes = _minutes(p, minutes)
    stamp = _stamp(ctx, emp, role, minutes)
    record = {"title": studio._t(req, "title", required=True, limit=200), "objective": studio._t(req, "objective", required=True), "inputs": stamp,
              "created_by": emp["id"], "item_id": studio._t(req, "item"), "assignee_id": studio._t(req, "assignee")}
    tid = studioprojects.task_add(ctx, {"projectId": pid, "record": record})["task"]["id"]
    _schedule(ctx, pid, tid, emp["id"])
    _done(ctx, pid, tid, emp, f"created the task. {stamp}")
    return {"taskId": tid}


# the minutes of every discussion, whoever writes them (Dhi docs/operating-model.md)
MINUTES_FORMAT = """# Minutes: <meeting> - <task>

**Date:** <date>  **Recorded by:** <name> (<role>)

## Meeting goal

<what this meeting had to settle>

## Attendees

| Name | Role | Why they were there |
|---|---|---|

## Who said what

| # | Who | Said (proposal, objection, question, answer) | Outcome: taken or not, and why |
|---|---|---|---|

## Decisions

| Decision | Decided by | Why |
|---|---|---|

## Action items

| Who | What to do next, from the discussion | By when |
|---|---|---|

## Further meeting

**Needed:** yes / no
**If yes:** <about what, who attends, when>
"""


def _table(value: str, *columns: str) -> str:
    """Lines as table rows, cells split on `|`; a line without one fills the last-but-obvious first cell and the rest stay empty."""
    lines = [x.strip().lstrip("-* ").strip("| ") for x in str(value or "").splitlines() if x.strip().strip("|-: ")]
    rows = [([c.strip() for c in x.split("|")] + [""] * len(columns))[: len(columns)] for x in lines]
    head = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    return "\n".join(head + ["| " + " | ".join(r) + " |" for r in rows]) if rows else "None."


def minutes(ctx, req: dict) -> dict:
    emp, role = _who(ctx, req)
    pid, p = _project(ctx, req, emp)
    tid = studio._t(req, "task", required=True)
    parts = {key: studio._t(req, key, required=key in ("attendees", "points", "decisions"), limit=8000) for key in ("goal", "attendees", "points", "decisions", "open", "next")}
    text = "\n\n".join((
        f"# Minutes of {tid}",
        f"**Date:** {date.fromtimestamp(ctx.now()).isoformat()}  **Recorded by:** {emp['name']} ({role['name']})",
        "## Meeting goal", parts["goal"] or "Not stated.",
        "## Attendees", _table(parts["attendees"], "Name", "Role", "Why they were there"),
        "## Who said what", _table(parts["points"], "Who", "Said", "Outcome and why"),
        "## Decisions", _table(parts["decisions"], "Decision", "Decided by", "Why"),
        "## Action items", _table(parts["open"], "Who", "What to do next", "By when"),
        "## Further meeting", parts["next"] or "Not stated.")) + "\n"
    path = _save(ctx, pid, tid, "minutes", text, f"minutes by {emp['name']}")
    studioprojects.task_update(ctx, {"projectId": pid, "taskId": tid, "record": {"output_ref": path}})
    _done(ctx, pid, tid, emp, "recorded the minutes", path)
    return {"path": path}


def _planner(role: dict) -> bool:
    return _is_owner(role) or role["name"].lower() == SCRUM


def milestone_create(ctx, req: dict) -> dict:
    emp, role = _who(ctx, req)
    pid, _p = _project(ctx, req, emp)
    _need(_planner(role), "a product owner or the scrum master")
    goal = f"{studio._t(req, 'goal', required=True)}\n\n{_stamp(ctx, emp, role)}"
    return {"milestoneId": studioprojects.milestone_save(studioprojects._sctx(ctx), {"projectId": pid, "name": studio._t(req, "name", required=True), "goal": goal})["milestone"]["id"]}


def epic_create(ctx, req: dict) -> dict:
    emp, role = _who(ctx, req)
    pid, p = _project(ctx, req, emp)
    _need(_planner(role), "a product owner or the scrum master")
    goal = f"{studio._t(req, 'goal', required=True)}\n\n{_stamp(ctx, emp, role, _minutes(p, studio._t(req, 'minutes')))}"
    made = studioprojects.epic_save(studioprojects._sctx(ctx), {"projectId": pid, "title": studio._t(req, "title", required=True), "goal": goal, "milestoneId": studio._t(req, "milestone", required=True)})
    return {"epicId": made["epic"]["id"]}


def story_create(ctx, req: dict) -> dict:
    emp, role = _who(ctx, req)
    pid, p = _project(ctx, req, emp)
    _need(_planner(role), "a product owner or the scrum master")
    source = _minutes(p, studio._t(req, "minutes"))
    lead, lead_role = _who(ctx, {"as": studio._t(req, "assignee", required=True)})
    _need(lead_role["level"] == "lead", "a lead may be given a story; name one with --assignee")
    text = f"{studio._t(req, 'description', required=True)}\n\nLead: {lead['name']} ({lead['id']}). {_stamp(ctx, emp, role, source)}"
    sc = studioprojects._sctx(ctx)
    made = studioprojects.item_save(sc, {"projectId": pid, "title": studio._t(req, "title", required=True), "description": text, "acceptance": studio._t(req, "acceptance", required=True),
                                         "epicId": studio._t(req, "epic", required=True), "status": "approved"})["item"]
    # the lead's own planning task: it meets the team, records the minutes and creates the tasks from them
    record = {"title": f"Plan the story: {made['title']}"[:200], "objective": "Discuss the story with your team, record the minutes, then create the tasks from them.",
              "inputs": text, "created_by": emp["id"], "item_id": made["id"], "assignee_id": lead["id"]}
    tid = studioprojects.task_add(ctx, {"projectId": pid, "record": record})["task"]["id"]
    _schedule(ctx, pid, tid, emp["id"])
    _done(ctx, pid, tid, emp, f"created story {made['id']} and gave it to {lead['name']}")
    return {"storyId": made["id"], "planningTaskId": tid}


def plan(ctx, req: dict) -> dict:
    emp, _role = _who(ctx, req)
    pid, p = _project(ctx, req, emp)
    tid = studio._t(req, "task", required=True)
    _need((p.find("Backlog", tid) or {}).get("assignee_id") == emp["id"], "the task's assignee")
    path = _save(ctx, pid, tid, "plan", studio._t(req, "text", required=True, limit=18000), f"plan by {emp['name']}")
    _done(ctx, pid, tid, emp, "wrote the plan", path)
    return {"path": path}


def verify(ctx, req: dict) -> dict:
    emp, role = _who(ctx, req)
    pid, p = _project(ctx, req, emp)
    tid = studio._t(req, "task", required=True)
    task = p.find("Backlog", tid) or p.find("Archive", tid)
    if not task:
        raise ChakraError("not_found", f"no task '{tid}'")
    _need(task.get("assignee_id") != emp["id"], "someone who did not do the work")
    _need(role["level"] == "lead" or "QA" in role["name"] or role["name"] == "Independent Reviewer", "a lead, QA or the independent reviewer")
    verdict = studio._one_of(studio._t(req, "verdict", required=True), ("pass", "fail"), "verdict")
    notes = studio._t(req, "notes", required=True, limit=8000)
    path = _save(ctx, pid, tid, f"verification-{emp['id']}", f"# Verification of {tid}: {verdict}\n\nBy {emp['name']} ({role['name']}).\n\n{notes}\n", f"verification by {emp['name']}")
    _done(ctx, pid, tid, emp, f"verified: {verdict}", path)
    return {"verdict": verdict, "path": path}


def log(ctx, req: dict) -> dict:
    emp, _role = _who(ctx, req)
    pid, p = _project(ctx, req, emp)
    return {"entries": [{"at": r.get("at", ""), "task": r.get("task_id", ""), "what": r.get("summary", "")} for r in p.rows("WorkLog")]}


VERBS = {"project-create": project_create, "task-create": task_create, "minutes": minutes, "milestone-create": milestone_create, "epic-create": epic_create,
         "story-create": story_create, "plan": plan, "verify": verify, "log": log}


def run(ctx, req: dict) -> dict:
    verb = VERBS.get(str(req.get("verb") or ""))
    if not verb:
        raise ChakraError("validation_failed", f"say one of: {', '.join(VERBS)}")
    return verb(studio.studio_ctx(ctx), req)


MADE = ("taskId", "milestoneId", "epicId", "storyId", "projectId")  # what a later line may refer to as $n
MAX_ACTIONS = 30
BLOCK = re.compile(r"^```work[ \t]*\n(.*?)^```[ \t]*$", re.S | re.M)


def act(ctx, employee: str, pid: str, tid: str, answer: str) -> list[str]:
    """Carry out the ```work lines of an answer as the employee who wrote it. Each is checked like the command; a refusal is logged, not retried.

    The employee and the task come from the run, never from the answer."""
    lines = [line for block in BLOCK.findall(answer) for line in block.splitlines() if line.strip()]
    made: list[str] = []
    refused: list[str] = []
    for number, line in enumerate(lines[:MAX_ACTIONS], 1):
        try:
            req = json.loads(line)
            req = {key: (made[int(value[1:]) - 1] if isinstance(value, str) and re.fullmatch(r"\$\d+", value) else value) for key, value in req.items()}
            req |= {"as": employee, "project": req.get("project") if req.get("verb") == "project-create" else pid}
            req.setdefault("task", tid)
            out = run(ctx, req)
            made.append(next((out[key] for key in MADE if key in out), ""))
        except (ChakraError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            made.append("")
            refused.append(f"line {number}: {getattr(error, 'message', str(error))}")
    if refused and pid:  # before there is a project there is no log to write in; the caller has the list
        emp = studio._get(studio.studio_ctx(ctx), "virtual_employees", employee, "employee")
        _done(studio.studio_ctx(ctx), pid, tid, emp, "could not record - " + "; ".join(refused))
    return refused


COMMANDS = {("work", "run"): run}
