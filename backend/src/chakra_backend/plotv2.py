"""The v2 plot workflow, the parts that run in code (spec `plot-v2-compiled-workflow`). Every entry point is gated on the project's plot setting `v2`
(default off), so a legacy project takes none of these paths.

- No task is added to a running sprint. Findings of QA and audit are kept here as pending; when the work sprint is done, one correction sprint holds the
  consolidated fixes and their checks, and the stage moves on only when it has passed. No model plans it.
- A lead's roster (how many characters, chapters, events ...) is checked by code: a schema, a cap, one repair, then plain defaults with a warning.
- One tracking story per project holds the steps that run without a model.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from . import planning, plotsettings, projects, studio, studioprojects, vfs

PENDING = "projects/{id}/plot-v2-pending.json"
CORRECTION = "Correction"  # the name of a correction sprint: "Correction 1 · <stage>"
MAX_ROSTER = 40  # most entries one roster may list; more is cut, and said


def enabled(ctx, project_id: str) -> bool:
    return bool((plotsettings.get(ctx, project_id) or {}).get("v2"))


# ---- the roster a lead answers with
ROSTER_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": ["plan", "entries"], "properties": {
    "plan": {"type": "string"},
    "entries": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["kind", "name", "brief"],
                                           "properties": {"kind": {"type": "string"}, "name": {"type": "string"}, "brief": {"type": "string"}}}}}})


def parse_roster(answer: str, kinds: list[str], cap: int = MAX_ROSTER) -> tuple[list[dict], list[str]]:
    """Entries a lead's answer lists, and what was wrong with it. Unknown kinds, empty names and repeats are dropped; more than `cap` is cut. An empty list is a problem the caller repairs once."""
    problems: list[str] = []
    try:
        found = planning._json(answer)["entries"]
    except (ValueError, KeyError, TypeError):
        return [], ["the answer is not the roster object {plan, entries}"]
    if not isinstance(found, list):
        return [], ["entries is not a list"]
    out, seen = [], set()
    for e in found:
        if not isinstance(e, dict):
            continue
        kind, name = str(e.get("kind", "")).strip().lower(), str(e.get("name", "")).strip()
        if kind not in kinds:
            problems.append(f"unknown kind '{kind}'")
        elif not name:
            problems.append(f"an entry of kind {kind} has no name")
        elif (kind, name.lower()) in seen:
            problems.append(f"{kind} '{name}' is listed twice")
        else:
            seen.add((kind, name.lower()))
            out.append({"kind": kind, "name": name[:120], "brief": str(e.get("brief", ""))[:1500]})
    if len(out) > cap:
        problems.append(f"{len(out)} entries; the first {cap} are used")
        out = out[:cap]
    return out, problems


def default_roster(kinds: dict[str, int]) -> list[dict]:
    """What a stage gets when the lead's roster cannot be used: `kinds` is kind -> how many, in plain order. The warning is the caller's to show."""
    return [{"kind": k, "name": f"{k.title()} {i}", "brief": ""} for k, n in kinds.items() for i in range(1, n + 1)]


# ---- the tracking story
def tracking_story(ctx, p, base: dict) -> dict:
    """The one story that holds every step run by code, so Yojana and Riddhi show the project end to end. Made once, in the project's first epic."""
    items = p.rows("Items")
    found = next((i for i in items if i["title"] == "Deterministic tracking"), None)
    if found:
        return found
    sctx = studioprojects._sctx(ctx)
    epic = next(iter(p.rows("Epics")), None) or studioprojects.epic_save(sctx, base | {"title": "Tracking", "goal": "Steps that run without a model.", "milestoneId": ""})["epic"]
    return studioprojects.item_save(sctx, base | {"title": "Deterministic tracking", "description": "Building the graph, the analysis and the commit of each stage; a failure here shows in the task list.", "epicId": epic["id"]})["item"]


# ---- findings and the correction sprint
def _pending(ctx, project_id: str) -> list[dict]:
    return vfs.read_json(ctx, PENDING.format(id=project_id), [])


def note_findings(ctx, p, stage: str, source: str, problems: list[dict]) -> int:
    """QA or audit found something while a sprint runs: it is kept for the correction sprint, and nothing is added to the running one. Returns how many were kept."""
    rows = _pending(ctx, p.id)
    for x in problems:
        if isinstance(x, dict):
            rows.append({"stage": stage, "source": source, "taskId": str(x.get("taskId", "")), "what": str(x.get("what", ""))[:700], "fix": str(x.get("fix", ""))[:700],
                         "severity": str(x.get("severity", "")).lower()})
    vfs.write_json(ctx, PENDING.format(id=p.id), rows)
    return len(problems)


def pending_for(ctx, p, stage: str) -> list[dict]:
    return [x for x in _pending(ctx, p.id) if x["stage"] == stage]


def clear(ctx, p, stage: str) -> None:
    vfs.write_json(ctx, PENDING.format(id=p.id), [x for x in _pending(ctx, p.id) if x["stage"] != stage])


def _start(ctx, req: dict, p, name: str, goal: str) -> dict:
    start = date.today()
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    s = studioprojects._via(projects.sprint_create)(ctx, base | {"name": name[:80], "start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat(), "goal": goal[:500]})["sprint"]
    studioprojects._via(projects.sprint_start)(ctx, base | {"sprintId": s["id"]})
    return s


def open_correction(ctx, req: dict, p, stage: str) -> dict | None:
    """One correction sprint for the stage: a fix task for each task that has findings (all its findings in one) and a check of each fix. None when nothing is pending."""
    rows = pending_for(ctx, p, stage)
    if not rows:
        return None
    tasks = {t["id"]: t for t in planning._tasks(p)}
    rounds = sum(1 for s in p.rows("Sprints") if s["name"].startswith(f"{CORRECTION} ") and s["name"].endswith(f"· {stage}"))
    sprint = _start(ctx, req, p, f"{CORRECTION} {rounds + 1} · {stage}", f"Fix what the checks found in {stage}.")
    base = {"projectId": p.id}
    by_task: dict[str, list[dict]] = {}
    for x in rows:
        by_task.setdefault(x["taskId"], []).append(x)
    made: list[str] = []
    for tid, xs in by_task.items():
        t = tasks.get(tid)
        if not t or not t.get("assignee_id"):
            continue
        why = "\n".join(f"- ({x['severity'] or '?'}) {x['what']}" + (f" Fix: {x['fix']}" if x["fix"] else "") for x in xs)
        rec = {"assignee_id": t["assignee_id"], "title": f"Fix {tid}: {len(xs)} finding{'s' if len(xs) > 1 else ''}"[:200], "depends_on": [tid], "kind": "fix", "stage": t.get("stage", ""),
               "inputs": f"Fixes: {tid}\nWhat is wrong:\n{why}\nRewrite the whole output in the same format; keep what is right.",
               "objective": f"{t.get('objective', '')}\n\nThis is a correction found by the checks: remove the problems named in the inputs, change nothing else."}
        fix = (studioprojects.task_add(ctx, base | {"fromTemplateId": t["task_template_id"], "record": rec}) if t.get("task_template_id") else studioprojects.task_add(ctx, base | {"record": rec}))["task"]["id"]
        made += [fix, *_verify(ctx, p, base, t, fix, why)]
    if not made:  # findings that name no task of this project cannot be worked: they go to the owner as they are
        clear(ctx, p, stage)
        return None
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": made})
    clear(ctx, p, stage)
    return sprint


def _verify(ctx, p, base: dict, target: dict, fix: str, why: str) -> list[str]:
    """The QA check of one fix, from the QA template that reviews the target's template (the same lookup the audit uses); none when there is no such template or person."""
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    team = studio.team_of(ctx, div)
    tpl = next((t for t in studio._rows(ctx, "task_templates") if t["kind"] == "qa_review" and target.get("task_template_id") in studio._split(t["reviews"]) and "in depth" in t["title"]), None) \
        or next((t for t in studio._rows(ctx, "task_templates") if t["kind"] == "qa_review" and target.get("task_template_id") in studio._split(t["reviews"])), None)
    who = next((e for e in team if tpl and e["role_template_id"] == tpl["role_template_id"]), None)
    if not (tpl and who):
        return []
    return [studioprojects.task_add(ctx, base | {"fromTemplateId": tpl["id"], "record": {
        "assignee_id": who["id"], "depends_on": [fix], "title": f"Verify the fix of {target['id']}", "stage": target.get("stage", ""),
        "inputs": f"Verify the fix of {target['id']}. The findings were:\n{why}\nSay whether each problem is gone and whether the fix broke anything. Name {fix} as the task of every problem you find."}})["task"]["id"]]


def after(ctx, req: dict, p, sprint: dict) -> tuple[bool, dict | None]:
    """The v2 move after a sprint is done (called by `plotaudit.after`): a work sprint with findings opens a correction sprint; a correction sprint is checked, repeated up to the
    limit when it left findings, and otherwise the next sprint starts. Past the limit the project stops for the owner: no gap is passed on as done."""
    from . import plotaudit

    cfg = plotsettings.get(ctx, p.id) or {}
    if any(t["status"] != "done" for t in p.rows("Backlog") if t.get("sprint_id") == sprint["id"]):
        return True, None
    name = sprint["name"]
    stage = name.split("·", 1)[1].strip() if "·" in name else name
    if name.startswith("Sprint ") or name.startswith(CORRECTION + " "):
        for s in p.rows("Sprints"):
            if s["id"] == sprint["id"]:
                p.put("Sprints", s | {"status": "closed"})
        if pending_for(ctx, p, stage):
            limit = int((cfg.get("limits") or {}).get("correctionRounds", 2))
            used = sum(1 for s in p.rows("Sprints") if s["name"].startswith(f"{CORRECTION} ") and s["name"].endswith(f"· {stage}"))
            if used >= limit:
                return True, None  # stays open for the owner: the gaps are in the pending list and the stage is not accepted
            return True, open_correction(ctx, req, p, stage)
        new = plotaudit._start_next(ctx, req, p)
        return True, (new | {"status": "active"}) if new else None
    return False, None
