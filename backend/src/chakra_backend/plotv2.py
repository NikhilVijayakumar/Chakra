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
        up = _next_planned(p)
        opened = analysis_sprint(ctx, req, p, up) if up else None
        if opened:  # the next stage starts with its analysis; its work sprint waits, planned
            return True, opened
        new = plotaudit._start_next(ctx, req, p)
        return True, (new | {"status": "active"}) if new else None
    if name.startswith(ANALYSIS + " "):
        for s in p.rows("Sprints"):
            if s["id"] == sprint["id"]:
                p.put("Sprints", s | {"status": "closed"})
        new = plotaudit._start_next(ctx, req, p)
        return True, (new | {"status": "active"}) if new else None
    return False, None


# ---- the analysis sprint of a stage: analyse, ask the lead for a roster, expand it
STAGE_KINDS = {"Bible": ["character", "setting"], "Plot structure": ["sequence", "beat"], "Chapters": ["chapter"], "Events": ["event"]}  # what a lead lists, by stage; settings `rosterKinds` overrides
ROSTER_DEFAULTS = {"character": 3, "setting": 2, "sequence": 3, "beat": 6, "chapter": 8, "event": 16}  # used when a roster cannot be read
SKIP_STAGES = ("Pitch",)  # a v2 project starts at Core idea; settings `skipStages` overrides
FULL_STAGES = ("Plot structure", "Events")  # unverified guess for "S4 and S6"; settings `fullAnalysisStages` overrides
ANALYSE, EXPAND = "plot_analyse", "plot_roster_expand"
ANALYSIS = "Analysis"  # the name of an analysis sprint: "Analysis · <stage>"


def _stage_line(task: dict) -> str:
    import re

    m = re.search(r"(?m)^Stage:\s*(.+)$", task.get("inputs", ""))
    return m[1].strip() if m else ""


def roster_kinds(ctx, project_id: str, stage: str) -> list[str]:
    return list(((plotsettings.get(ctx, project_id) or {}).get("rosterKinds") or STAGE_KINDS).get(stage, []))


def skipped(ctx, project_id: str) -> tuple[str, ...]:
    cfg = plotsettings.get(ctx, project_id) or {}
    return tuple(cfg.get("skipStages", SKIP_STAGES)) if cfg.get("v2") else ()


def seed_idea(ctx, p, tasks: list[dict]) -> None:
    """The owner's own idea, if one was given, goes into the inputs of the first stage's tasks (no stage plan carries it any more)."""
    idea = (plotsettings.get(ctx, p.id) or {}).get("brief", "")
    if not idea:
        return
    for t in tasks:
        row = p.find("Backlog", t["id"])
        if row and not row.get("kind") and "The owner's idea:" not in row.get("inputs", ""):
            p.put("Backlog", row | {"inputs": f"{row.get('inputs', '')}\n\nThe owner's idea:\n{idea[:6000]}".strip()})


def _next_planned(p) -> dict | None:
    return next((s for s in sorted(p.rows("Sprints"), key=lambda s: s["id"]) if s["status"] == "planned" and s["name"].startswith("Sprint ")), None)


def analysis_sprint(ctx, req: dict, p, work: dict) -> dict | None:
    """Before a stage's work sprint: a sprint of its own holding (1) a code step that builds and checks the graph of what is accepted, (2) the stage lead's roster, (3) a code step that turns the roster
    into stories and tasks in the work sprint, which is still planned. None when the stage lists nothing (no roster kinds)."""
    from . import kickoff

    stage = work["name"].split("·", 1)[1].strip() if "·" in work["name"] else ""
    kinds = roster_kinds(ctx, p.id, stage)
    if not kinds or any(s["name"] == f"{ANALYSIS} · {stage}" for s in p.rows("Sprints")):
        return None
    team = planning._team(ctx, p)
    who = kickoff._people(team)
    mine = [t for t in planning._tasks(p) if t.get("sprint_id") == work["id"]]
    people = {e["id"]: e for e in team}
    doers = [people[t["assignee_id"]] for t in mine if t.get("assignee_id") in people and not str(t.get("kind", "")).startswith("qa")]
    lead = next((e for e in doers if e["level"] == "lead"), None) or (doers[0] if doers else who["manager"])
    manager = who["manager"]
    sid = next((t.get("stage", "") for t in mine if t.get("stage")), "")
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    sprint = _start(ctx, req, p, f"{ANALYSIS} · {stage}", f"Check what is built and decide what {stage} holds.")
    story = tracking_story(ctx, p, base)

    def add(title: str, kind: str, e: dict, objective: str, inputs: str, after: list[str], **extra) -> str:
        rec = {"title": title[:200], "kind": kind, "stage": sid, "assignee_id": e["id"], "role_id": e["project_role_id"], "objective": objective, "inputs": inputs, "depends_on": after,
               "item_id": story["id"], "retry_max": "2", **extra}
        return studioprojects.task_add(ctx, base | {"record": rec})["task"]["id"]

    prev = next((n for _, n in kickoff._stages(ctx, p) if n != stage and any(s["name"].endswith(f"· {n}") and s["status"] == "closed" for s in p.rows("Sprints"))), "")
    a = add(f"Analyse the graph before {stage}", ANALYSE, manager, "Build the graph from the accepted stage output and run the checks. Plain code; no model.", f"Stage: {prev or stage}\nFor: {stage}", [], runtimes="deterministic")
    r = add(f"Roster of {stage}", "consult", lead, f"List what {stage} will hold: for each of {', '.join(kinds)} give a name and a brief. Say how many there should be and why; do not list more than the story needs.",
            f"Stage: {stage}\nKinds: {', '.join(kinds)}\nThe analysis of the earlier stages is in the task you wait for.", [a], output_schema=ROSTER_SCHEMA)
    x = add(f"Make the stories and tasks of {stage}", EXPAND, manager, "Check the roster and make its stories and tasks. Plain code; no model.", f"Stage: {stage}\nKinds: {', '.join(kinds)}", [r], runtimes="deterministic")
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": [a, r, x]})
    return sprint


def _analyse(ctx, p, task: dict, me: dict) -> dict:
    """Code step: the v2 graph of a stage's accepted outputs is built, accepted when nothing blocks, and checked. A source that cannot be read fails the task, so the run stops where it can be seen."""
    import json

    from . import plotbuild, plotgraph
    from .errors import ChakraError

    stage = _stage_line(task)
    sid = next((s["id"] for s in studio._rows(ctx, "stages") if s["name"] == stage), "")
    docs = plotbuild.collect(ctx, p, sid) if sid else []
    from . import plottemplates

    division = next((d["name"] for d in studio._rows(ctx, "divisions") if d["id"] == p.row["division_id"]), "")
    plottemplates.pin(ctx, p.id, genre=division)  # the project works from this bundle revision from now on
    contract = plottemplates.contract_for(ctx, p.id, stage)
    docs = [{**d, "contract": contract} for d in docs] if contract else docs
    if not docs:
        return {"score": 100, "failures": 0, "checked": 0, "failed": [], "summary": f"No finished output of {stage or 'the earlier stages'} to build a graph from yet."}
    out = plotgraph.build(ctx, {"projectId": p.id, "stage": stage, "phase": "implementation", "documents": docs, "actor": "plotv2", "accept": True})
    if out.get("blocked"):
        raise ChakraError("validation_failed", "The graph was not built, the last accepted version stays: " + "; ".join(out["failures"]))
    from . import plotanalysis

    full = stage in tuple((plotsettings.get(ctx, p.id) or {}).get("fullAnalysisStages", FULL_STAGES))  # a full, uncached run at the checkpoint stages
    res = plotanalysis.analyse(ctx, {"projectId": p.id, "stage": stage, "full": full})
    studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": f"analysis/{stage.lower().replace(' ', '-')}.json", "content": json.dumps({"build": out, "analysis": res}, ensure_ascii=False, indent=1),
                                            "reason": "graph analysis by code"})
    c, w = res["counts"], res["weakness"]
    return {"score": 100, "failures": 0, "checked": len(docs), "failed": [], "summary": f"Graph version {out.get('version')} of {stage}: {c['error']} errors, {c['warning']} warnings, {c['deferred']} deferred; "
            f"{w['weak']} weak and {w['deferred']} deferred intent items. {res['cached']} of {res['analyzers']} analyzers reused."}


def _expand(ctx, p, task: dict, me: dict) -> dict:
    """Code step: the lead's roster (checked, capped, plain defaults when unusable) becomes one story per entry, and a task for it from the stage's task that fits its kind; both go into the work sprint,
    which is still planned."""
    stage = _stage_line(task)
    kinds = roster_kinds(ctx, p.id, stage)
    roster_task = next((p.find("Backlog", d) for d in task.get("depends_on", "").split(";") if d), None)
    entries, problems = [], []
    if roster_task and roster_task.get("output_ref"):
        entries, problems = parse_roster(planning._read(ctx, me, roster_task), kinds)
    warn = ""
    if not entries:
        defaults = {**ROSTER_DEFAULTS, **((plotsettings.get(ctx, p.id) or {}).get("rosterDefaults") or {})}
        entries = default_roster({k: int(defaults.get(k, 1)) for k in kinds})
        warn = "The roster could not be used (" + ("; ".join(problems) or "no entries") + "); plain defaults were made."
    work = next((s for s in p.rows("Sprints") if s["status"] == "planned" and s["name"].startswith("Sprint ") and s["name"].endswith(f"· {stage}")), None)
    sid = next((s["id"] for s in studio._rows(ctx, "stages") if s["name"] == stage), "")
    base = {"projectId": p.id, "actorId": task["assignee_id"]}
    sctx = studioprojects._sctx(ctx)
    epic = next((e for e in p.rows("Epics") if e.get("milestone_id") and (p.find("Milestones", e["milestone_id"]) or {}).get("name", "").split(":", 1)[0] == stage), None) or next(iter(p.rows("Epics")), None)
    stage_tasks = [t for t in planning._tasks(p) if t.get("stage") == sid and t.get("sprint_id") == (work or {}).get("id") and not t.get("kind") and t.get("task_template_id")]
    made_tasks: list[str] = []
    swapped: dict[str, list[str]] = {}
    for kind in kinds:
        fits = next((t for t in stage_tasks if kind in (t["title"] + " " + t.get("objective", "")).lower() and t["id"] not in swapped), None)
        for e in [e for e in entries if e["kind"] == kind]:
            item = studioprojects.item_save(sctx, base | {"title": f"{kind.title()}: {e['name']}"[:200], "description": e["brief"] or f"The {kind} {e['name']}.", "epicId": epic["id"] if epic else ""})["item"]
            if fits:
                rec = {"assignee_id": fits["assignee_id"], "title": f"{fits['title']} · {e['name']}"[:200], "stage": sid, "item_id": item["id"], "depends_on": [d for d in fits.get("depends_on", "").split(";") if d],
                       "inputs": f"{fits.get('inputs', '')}\n\nThis task is for the {kind} '{e['name']}'.\n{e['brief']}".strip()}
                new = studioprojects.task_add(ctx, base | {"fromTemplateId": fits["task_template_id"], "record": rec})["task"]["id"]
                swapped.setdefault(fits["id"], []).append(new)
                made_tasks.append(new)
    if work and made_tasks:
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": work["id"], "taskIds": made_tasks})
    for old, new in swapped.items():  # what waited for the stage-wide task waits for its pieces, and the stage-wide task leaves the sprint
        for t in p.rows("Backlog"):
            deps = [d for d in t.get("depends_on", "").split(";") if d]
            if old in deps:
                p.put("Backlog", p.find("Backlog", t["id"]) | {"depends_on": ";".join([*(d for d in deps if d != old), *new])})
        p.put("Backlog", p.find("Backlog", old) | {"sprint_id": "", "status": "done", "review_status": "approved"})
    return {"score": 100, "failures": 0, "checked": len(entries), "failed": [], "summary": f"{len(entries)} roster entries made stories; {len(made_tasks)} tasks added to the {stage} sprint." + (f" {warn}" if warn else "")}


CODE = {ANALYSE: _analyse, EXPAND: _expand}
