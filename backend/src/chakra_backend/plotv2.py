"""The v2 plot workflow, the parts that run in code (spec `plot-v2-compiled-workflow`). Every entry point is gated on the project's plot setting `v2`
(default off), so a legacy project takes none of these paths.

- No task is added to a running sprint. Findings of QA and audit are kept here as pending; when the work sprint is done, one correction sprint holds the
  consolidated fixes and their checks, and the stage moves on only when it has passed. No model plans it.
- A lead's roster (how many characters, chapters, events ...) is checked by code: a schema, a cap, one repair, then plain defaults with a warning.
- One tracking story per project holds the steps that run without a model.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from . import planning, plotgraph, plotpatch, plotsettings, projects, studio, studioprojects, vfs

AUDIT, PATCH, SEMANTIC = "plot_audit", "plot_patch_apply", "plot_semantic"
ENRICH = "plot_enrich"  # a code step that asks a model, one call per item, for the links the text needs a reader for (`plotenrich`)
ENRICH_STAGES = ("Core idea", "Bible", "Plot structure", "Chapters", "Events")  # the graph is linked after every stage (decision 36); settings `enrichStages` can name others
CORRECTION = "Correction"  # the name of a correction sprint: "Correction 1 · <stage>"
MAX_ROSTER = 40  # most entries one roster may list; more is cut, and said


def enabled(ctx, project_id: str) -> bool:
    """True for a plot project: the plot workflow is this one (spec `plot-v2-only-workflow`); a project of another product is not touched."""
    return bool(plotsettings.get(ctx, project_id))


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
def note_findings(ctx, p, stage: str, source: str, problems: list[dict]) -> int:
    """QA or audit found something while a sprint runs: it goes to the issue registry, and nothing is added to the running sprint. Returns how many were kept."""
    from . import plotissues

    return plotissues.from_review(ctx, p, stage, source, problems)


def _risk_audit(ctx, p, base: dict, stage: str, rows: list[dict], made: list[str]) -> list[str]:
    """A stage that is not an audit stage but has a critical issue, or `auditRisk` (default 3) high ones, gets the consolidated audit in its correction sprint, after the fixes. Once per stage."""
    from . import plotflow, plotissues

    cfg = plotsettings.get(ctx, p.id) or {}
    if stage in cfg.get("auditStages", AUDIT_STAGES) or any(t.get("kind") == AUDIT and t["title"] == f"Audit: {stage}" for t in p.rows("Backlog")):
        return []
    if not (any(x["severity"] == "critical" for x in rows) or sum(x["severity"] == "high" for x in rows) >= int(cfg.get("auditRisk", 3))):
        return []
    team = planning._team(ctx, p)
    wrote = {t["assignee_id"] for t in planning._tasks(p) if t.get("stage") and not str(t.get("kind", "")).startswith("qa") and _stage_name(ctx, t) == stage}
    linked = [e for e in team if e["app"] == plotflow.LINKED_APP and e["level"] in plotflow.LINKED_LEVELS and e["id"] not in wrote and "qa lead" in e["project_role"].lower()]
    auditor = next((e for e in linked if "direction" in e["project_role"].lower()), None) or next(iter(linked), None)
    if not auditor:
        return []
    return [studioprojects.task_add(ctx, base | {"record": {
        "title": f"Audit: {stage}", "kind": AUDIT, "assignee_id": auditor["id"], "role_id": auditor["project_role_id"], "depends_on": made,
        "objective": f"Audit {stage} as an independent reader after its corrections (risk trigger: serious findings). Give one consolidated report; each finding names its entities, evidence, rationale, action and the check that will show it fixed.",
        "inputs": f"Stage: {stage}", "output_schema": plotissues.FINDING_SCHEMA}})["task"]["id"]]


def pending_for(ctx, p, stage: str) -> list[dict]:
    """The open issues of a stage that a correction sprint should work (see `plotissues.to_correct`)."""
    from . import plotissues

    return plotissues.pending(ctx, p, stage)


def _start(ctx, req: dict, p, name: str, goal: str) -> dict:
    start = date.today()
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    s = studioprojects._via(projects.sprint_create)(ctx, base | {"name": name[:80], "start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat(), "goal": goal[:500]})["sprint"]
    studioprojects._via(projects.sprint_start)(ctx, base | {"sprintId": s["id"]})
    return s


def _workable(ctx, p, x: dict, tasks: dict) -> bool:
    return bool(x["scope"] and plotpatch._task_of(p, x["scope"].get("artifact", ""))) or x["taskId"] in tasks


def open_correction(ctx, req: dict, p, stage: str) -> dict | None:
    """One correction sprint for the stage. An issue that names a section is corrected by a section patch: a model gives the replacement (only for what code cannot fix), a code step applies it, and a
    QA check follows. An issue that names only a task is corrected the old way, by a fix task that rewrites the output. All issues of one artifact or task go in one round. None when nothing can be worked."""
    from . import plotissues

    tasks = {t["id"]: t for t in planning._tasks(p)}
    rows = [x for x in pending_for(ctx, p, stage) if _workable(ctx, p, x, tasks)]
    if not rows:
        return None
    db = plotissues.db_of(plotgraph.folder_of(ctx, p.id))
    rounds = sum(1 for s in p.rows("Sprints") if s["name"].startswith(f"{CORRECTION} ") and s["name"].endswith(f"· {stage}"))
    sprint = _start(ctx, req, p, f"{CORRECTION} {rounds + 1} · {stage}", f"Fix what the checks found in {stage}.")
    base = {"projectId": p.id}
    groups: dict[tuple[str, str], list[dict]] = {}
    for x in rows:
        groups.setdefault(("section", x["scope"]["artifact"]) if x["scope"] and plotpatch._task_of(p, x["scope"].get("artifact", "")) else ("task", x["taskId"]), []).append(x)
    made: list[str] = []
    manager = planning._team(ctx, p) and next((e for e in planning._team(ctx, p) if e["level"] == "owner" and e["app"] != "naradasutra"), None)
    for (kind, key), xs in groups.items():
        why = "\n".join(f"- {x['id']} ({x['severity']}) {x['what']}" + (f" Fix: {x['fix']}" if x["fix"] else "") for x in xs)
        if kind == "task":
            t = tasks[key]
            rec = {"assignee_id": t["assignee_id"], "title": f"Fix {key}: {len(xs)} finding{'s' if len(xs) > 1 else ''}"[:200], "depends_on": [key], "kind": "fix", "stage": t.get("stage", ""),
                   "inputs": f"Fixes: {key}\nWhat is wrong:\n{why}\nRewrite the whole output in the same format; keep what is right.",
                   "objective": f"{t.get('objective', '')}\n\nThis is a correction found by the checks: remove the problems named in the inputs, change nothing else."}
            fix = (studioprojects.task_add(ctx, base | {"fromTemplateId": t["task_template_id"], "record": rec}) if t.get("task_template_id") else studioprojects.task_add(ctx, base | {"record": rec}))["task"]["id"]
            made += [fix, *_verify(ctx, p, base, t, fix, why)]
            last = fix
        else:
            author = plotpatch._task_of(p, key)
            need_model = [x for x in xs if not plotpatch.deterministic(ctx, p, x)]
            fix = ""
            if need_model:
                parts = []
                for x in need_model:
                    text, _ = plotpatch._read(ctx, p, key)
                    a, b = plotpatch._span(text, x["scope"]["section"])
                    parts.append(f"Issue {x['id']} ({x['severity']}): {x['what']}" + (f"\nWhat to do: {x['fix']}" if x["fix"] else "") + f"\nSection {x['scope']['section']} now:\n{text[a:b][:2500]}")
                rec = {"assignee_id": author["assignee_id"], "title": f"Patch {key.rsplit('/', 1)[-1]}: {len(need_model)} section{'s' if len(need_model) > 1 else ''}"[:200], "depends_on": [author["id"]], "kind": "fix",
                       "stage": author.get("stage", ""), "output_schema": plotpatch.PATCH_SCHEMA, "objective": f"{author.get('objective', '')}\n\nCorrect only the sections below. Give, for each issue, the whole corrected section "
                       "(its heading line first, then its fields, in the same format). Change nothing that is not named.", "inputs": "\n\n".join(parts)}
                fix = studioprojects.task_add(ctx, base | {"record": rec})["task"]["id"]
                made.append(fix)
            ids = " ".join(x["id"] for x in xs)
            apply_ = studioprojects.task_add(ctx, base | {"record": {
                "title": f"Apply the patches of {key.rsplit('/', 1)[-1]}"[:200], "kind": PATCH, "stage": author.get("stage", ""), "assignee_id": (manager or {}).get("id", author["assignee_id"]), "runtimes": "deterministic",
                "depends_on": [fix] if fix else [], "inputs": f"Stage: {stage}\nIssues: {ids}", "objective": "Apply the patches. Plain code; no model."}})["task"]["id"]
            made += [apply_, *_verify(ctx, p, base, author, apply_, why)]
        for x in xs:
            plotpatch._mark(db, x["id"], "assigned", f"correction sprint {rounds + 1}")
    risk = _risk_audit(ctx, p, base, stage, rows, made)
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": [*made, *risk]})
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
        "inputs": f"Verify the fix of {target['id']}. The findings were:\n{why}\nSay whether each problem is gone and whether the fix broke anything. Name {target['id']} as the task of every problem you find."}})["task"]["id"]]


def enrich_stages(ctx, p) -> tuple[str, ...]:
    from . import plottemplates

    cfg = plotsettings.get(ctx, p.id) or {}
    return tuple(cfg["enrichStages"]) if "enrichStages" in cfg else ENRICH_STAGES


# ---- the predefined review work of a stage: graph check first, then QA, then the audit at the checkpoints
AUDIT_STAGES = ("Plot structure", "Events")  # independent audit by default; settings `auditStages` overrides, and an owner request or a risk trigger adds one


def checkpoint_tasks(ctx, p, base: dict, sid: str, stage: str, mine: list[dict]) -> list[str]:
    """Tasks made with the stage's last work sprint: (1) a code step that builds a candidate from the stage's outputs and runs the analyzers, which every QA task then waits for (deterministic analysis
    before any semantic review); (2) at an audit stage, one consolidated audit by someone who wrote none of the stage's work. Returns the new ids for the sprint."""
    from . import kickoff, plotflow, plotissues

    team = planning._team(ctx, p)
    who = kickoff._people(team)
    story = tracking_story(ctx, p, base)
    writers = {t["assignee_id"] for t in mine if not str(t.get("kind", "")).startswith("qa")}
    writing = [t["id"] for t in mine if not str(t.get("kind", "")).startswith("qa")]
    qa = [t for t in mine if str(t.get("kind", "")).startswith("qa")]

    def add(rec: dict) -> str:
        return studioprojects.task_add(ctx, base | {"record": {"stage": sid, "item_id": story["id"], "retry_max": "2", **rec}})["task"]["id"]

    check = add({"title": f"Graph check: {stage}", "kind": ANALYSE, "assignee_id": who["manager"]["id"], "role_id": who["manager"]["project_role_id"], "runtimes": "deterministic", "depends_on": writing,
                 "objective": "Build a candidate graph from the stage's outputs and run the analyzers. Plain code; no model.", "inputs": f"Stage: {stage}\nMode: candidate"})
    out = [check]
    after = check  # what review waits for: the graph check, and the linking step when there is one
    if stage in enrich_stages(ctx, p):
        by = next((t for t in mine if t["id"] in writing), {})
        link = add({"title": f"Link the graph: {stage}", "kind": ENRICH, "assignee_id": who["manager"]["id"], "role_id": who["manager"]["project_role_id"], "runtimes": "deterministic", "depends_on": [check],
                    "objective": "Ask a model, one item at a time and apart from the writer, for the links the text needs a reader for; code checks each one. Then analyse again.",
                    "inputs": f"Stage: {stage}\nHarness: {str(by.get('runtimes') or '').split(';')[0]}\nModel: {by.get('model') or ''}"})
        out.append(link)
        after = link
    for t in qa:
        row = p.find("Backlog", t["id"])
        p.put("Backlog", row | {"depends_on": ";".join(dict.fromkeys([*[d for d in row.get("depends_on", "").split(";") if d], check, after]))})
    cfg_ = plotsettings.get(ctx, p.id) or {}
    if cfg_.get("audit", True) and stage in cfg_.get("auditStages", AUDIT_STAGES):  # the audit is a project setting (decision 61)
        linked = [e for e in team if e["app"] == plotflow.LINKED_APP and e["level"] in plotflow.LINKED_LEVELS and e["id"] not in writers]
        auditor = next((e for e in linked if "qa lead" in e["project_role"].lower() and "direction" in e["project_role"].lower()), None) or next((e for e in linked if "qa lead" in e["project_role"].lower()), None)
        if auditor:
            signoff = [t["id"] for t in qa if t.get("kind") == "qa_signoff"]
            out.append(add({"title": f"Audit: {stage}", "kind": AUDIT, "assignee_id": auditor["id"], "role_id": auditor["project_role_id"], "depends_on": [check, after, *signoff],
                            "objective": f"Audit {stage} as an independent reader of the pinned candidate. Give one consolidated report; each finding names its entities, evidence, rationale, action and the check that will show it fixed.",
                            "inputs": f"Stage: {stage}", "output_schema": plotissues.FINDING_SCHEMA}))
    cfg = plotsettings.get(ctx, p.id) or {}
    if stage in cfg.get("semanticStages", AUDIT_STAGES):
        compare = str(cfg.get("semanticCompare", "graph"))
        reader = next((e for e in team if e["app"] == plotflow.LINKED_APP and e["level"] in plotflow.LINKED_LEVELS and e["id"] not in writers and "qa lead" in e["project_role"].lower()), None)
        if reader:
            what = {"graph": "the project's own graph only", "common": "the common craft knowledge only (label every point drawn from it as craft, never as story fact)",
                    "both": "the project's graph and the common craft knowledge (label each point by which it came from)"}.get(compare, "the project's own graph only")
            out.append(add({"title": f"Semantic review: {stage}", "kind": SEMANTIC, "assignee_id": reader["id"], "role_id": reader["project_role_id"], "depends_on": [check, after],
                            "objective": f"Read the candidate against {what}. Find contradictions between two passages, claims no passage supports, and weak spots the analyzers cannot see. "
                                         "Cite the node ids and the passages for each finding; two passages for a contradiction. You do not decide the gate: say what you found and why.",
                            "inputs": f"Stage: {stage}\nCompare: {compare}", "output_schema": plotissues.FINDING_SCHEMA}))
    return out


def ingest_audits(ctx, p, sprint: dict) -> int:
    """The consolidated audit reports of a sprint become issues, once each."""
    from . import plotgraph, plotissues

    db = plotissues.db_of(plotgraph.folder_of(ctx, p.id))
    n = 0
    for t in p.rows("Backlog"):
        if t.get("sprint_id") != sprint["id"] or t.get("kind") not in (AUDIT, SEMANTIC) or t["status"] != "done" or not t.get("output_ref"):
            continue
        sem = t.get("kind") == SEMANTIC
        key = f"{'semantic' if sem else 'audit'}:{t['id']}"
        if db.execute("SELECT 1 FROM pointer WHERE key=?", (key,)).fetchone():
            continue
        try:
            report = json.loads(studioprojects.artifact_read(ctx, {"projectId": p.id, "actorId": t["assignee_id"], "path": t["output_ref"]})["content"])
        except (ValueError, KeyError):
            continue
        stage = _stage_name(ctx, t)
        if sem:
            meta = {"compared": (str(t.get("inputs", "")).split("Compare:", 1) + ["graph"])[1].strip().split()[0] if "Compare:" in str(t.get("inputs", "")) else "graph",
                    "harness": str(t.get("runtimes", "")), "model": str(t.get("model", "")), "task": t["id"]}
            n += plotissues.from_report(ctx, p, stage, report, t["id"], source="semantic", meta=meta)
            try:
                g, _ = plotgraph.load_latest(plotgraph.folder_of(ctx, p.id))
                plotissues.check_report(db, g, stage, report, t["id"])
            except (ValueError, KeyError, OSError):  # no graph yet: nothing to check names against
                pass
        else:
            n += plotissues.from_report(ctx, p, stage, report, t["id"])
        with db:
            db.execute("INSERT OR REPLACE INTO pointer (key, value) VALUES (?, '1')", (key,))
    return n


def _stage_name(ctx, task: dict) -> str:
    return next((s["name"] for s in studio._rows(ctx, "stages") if s["id"] == task.get("stage")), "")


def settle(ctx, p, stage: str) -> None:
    """After a correction sprint: rebuild the candidate and run the analyzers (a rule issue they no longer report is resolved); an issue checked by QA that was not found again is resolved."""
    from . import plotanalysis, plotgraph, plotissues

    folder = plotgraph.folder_of(ctx, p.id)
    plotpatch.rebuild(ctx, p, stage)
    db = plotissues.db_of(folder)
    n = db.execute("SELECT MAX(n) FROM version").fetchone()[0]
    res = plotanalysis.analyse(ctx, {"projectId": p.id, "stage": stage, "version": n, "full": stage in tuple((plotsettings.get(ctx, p.id) or {}).get("fullAnalysisStages", FULL_STAGES))})
    plotissues.from_analysis(ctx, p, stage, n, res["findings"])
    with db:
        db.execute("UPDATE issue SET status='resolved', resolved_in=?, result='checked by QA; not found again', updated=? WHERE stage=? AND rule='' AND status='verification_pending'", (n, plotissues._now(), stage))


def finish_stage(ctx, p, stage: str) -> dict:
    """A stage with nothing left to correct: its candidate becomes the accepted version unless the gate is blocked. Returns the gate."""
    from . import plotgraph, plotissues

    g = plotissues.gate(ctx, p, stage)
    if g["state"] != "blocked":
        db = plotissues.db_of(plotgraph.folder_of(ctx, p.id))
        if db.execute("SELECT 1 FROM version WHERE state='candidate'").fetchone():
            plotgraph.accept(ctx, {"projectId": p.id})
    return g


def auto_accept(ctx, p, stage: str) -> list[str]:
    """No sign-off: when a stage is finished its epics are accepted by code (the legacy flow had the project manager do it)."""
    from . import kickoff, plotflow

    state = plotflow._state(ctx, p.id)
    done = []
    for e in p.rows("Epics"):
        if kickoff._stage_of(p, e) == stage and all(i["status"] == "done" for i in p.rows("Items") if i.get("epic_id") == e["id"]) and e["id"] not in state["accepted"]:
            done.append(e["id"])
    if done:
        state["accepted"] = sorted({*state["accepted"], *done})
        vfs.write_json(ctx, plotflow.FILE.format(id=p.id), state)
    return done


def after(ctx, req: dict, p, sprint: dict) -> tuple[bool, dict | None]:
    """The v2 move after a sprint is done (called by `plotaudit.after`): a work sprint with findings opens a correction sprint; a correction sprint is checked, repeated up to the
    limit when it left findings, and otherwise the next sprint starts. Past the limit, code carries what is left (nobody signs off) and the next stage starts; carried issues stay in the registry."""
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
        try:
            ingest_audits(ctx, p, sprint)
            if name.startswith(CORRECTION + " "):
                settle(ctx, p, stage)
        except Exception as e:  # a failed rebuild or read leaves the issues open: the gate stays blocked and the owner sees why
            plotissues_note(ctx, p, stage, f"settling the sprint failed: {str(e)[:300]}")
        from . import plotissues

        try:
            plotissues.triage(ctx, p, stage)  # a semantic finding that can be checked is confirmed by code
        except Exception as e:  # noqa: BLE001  no graph to check against: the proposals stay warnings
            plotissues_note(ctx, p, stage, f"checking the semantic findings failed: {str(e)[:200]}")
        if pending_for(ctx, p, stage):
            limit = int((cfg.get("limits") or {}).get("correctionRounds", 2))
            used = sum(1 for s in p.rows("Sprints") if s["name"].startswith(f"{CORRECTION} ") and s["name"].endswith(f"· {stage}"))
            why = f"carried by code after {limit} correction rounds"
            if used < limit:
                nxt = open_correction(ctx, req, p, stage)
                if nxt:
                    return True, nxt
                why = "carried by code: no correction sprint can work it"
            plotissues.carry(ctx, p, stage, why)  # nobody signs off: what is left goes on, in the registry and to the next stage's lead
        elif finish_stage(ctx, p, stage)["state"] == "blocked":
            plotissues.carry(ctx, p, stage, "carried by code: no correction sprint can work it")
        finish_stage(ctx, p, stage)
        auto_accept(ctx, p, stage)
        up = _next_planned(p, ctx)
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
ROSTER_DEFAULTS = {"technology": 1, "crime": 1, "belief": 1, "character": 3, "setting": 2, "sequence": 3, "beat": 6, "chapter": 8, "event": 16}  # used when a roster cannot be read
FULL_STAGES = ("Plot structure", "Events")  # unverified guess for "S4 and S6"; settings `fullAnalysisStages` overrides
ANALYSE, EXPAND = "plot_analyse", "plot_roster_expand"
ANALYSIS = "Analysis"  # the name of an analysis sprint: "Analysis · <stage>"


def _stage_line(task: dict) -> str:
    import re

    m = re.search(r"(?m)^Stage:\s*(.+)$", task.get("inputs", ""))
    return m[1].strip() if m else ""


EXTRA_KINDS = ("technology", "crime", "belief")  # Bible sections that are not characters or settings


def roster_kinds(ctx, project_id: str, stage: str) -> list[str]:
    from . import plottemplates

    kinds = list(((plotsettings.get(ctx, project_id) or {}).get("rosterKinds") or STAGE_KINDS).get(stage, []))
    have = [s["id"] for s in ((plottemplates.contract_for(ctx, project_id, stage) or {}).get("template", {}).get("sections", []))]
    return kinds + [k for k in EXTRA_KINDS if stage == "Bible" and k in have and k not in kinds]  # only when a template has the section


def seed_idea(ctx, p, tasks: list[dict]) -> None:
    """The owner's own idea, if one was given, goes into the inputs of the first stage's tasks (no stage plan carries it any more)."""
    idea = (plotsettings.get(ctx, p.id) or {}).get("brief", "")
    if not idea:  # an empty project: the first stage's writers make the idea itself, from the genre knowledge
        idea = ""
    for t in tasks:
        row = p.find("Backlog", t["id"])
        if row and not row.get("kind") and "The owner's idea:" not in row.get("inputs", "") and "No idea was given" not in row.get("inputs", ""):
            note = f"The owner's idea:\n{idea[:6000]}" if idea else ("No idea was given. This is the first stage: make the idea yourself from the genre knowledge and the product's direction, "
                                                                   "state it plainly (premise, protagonist, central pressure, stakes, hook) and keep it to what the genre promises.")
            p.put("Backlog", row | {"inputs": f"{row.get('inputs', '')}\n\n{note}".strip()})


def _accepted_stage(ctx, p, stage: str) -> bool:
    """A stage whose epics code has accepted and whose items are all done: a resumed project never runs it again."""
    from . import kickoff, plotflow

    state = plotflow._state(ctx, p.id)["accepted"]
    epics = [e for e in p.rows("Epics") if kickoff._stage_of(p, e) == stage]
    return bool(epics) and all(e["id"] in state for e in epics)


def _next_planned(p, ctx=None) -> dict | None:
    for s in sorted(p.rows("Sprints"), key=lambda s: s["id"]):
        if s["status"] != "planned" or not s["name"].startswith("Sprint "):
            continue
        stage = s["name"].split("·", 1)[1].strip() if "·" in s["name"] else ""
        if ctx is not None and stage and _accepted_stage(ctx, p, stage):
            p.put("Sprints", s | {"status": "closed"})  # resume: this stage is already accepted
            continue
        return s
    return None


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
    r = add(f"Roster of {stage}", "consult", lead, f"List what {stage} will hold: for each of {', '.join(kinds)} give a name and a brief. List every one that the layer above needs: every part of it, and every milestone it placed for this layer, must be carried out by at least one entry. "
            "Each brief says what the entry carries out from the layer above (the part, the milestone) and what it does. There is no number to reach and none to stay under: the count is what the layer above needs, and none of its parts is left out.",
            f"Stage: {stage}\nKinds: {', '.join(kinds)}\nThe analysis of the earlier stages is in the task you wait for.", [a], output_schema=ROSTER_SCHEMA)
    x = add(f"Make the stories and tasks of {stage}", EXPAND, manager, "Check the roster and make its stories and tasks. Plain code; no model.", f"Stage: {stage}\nKinds: {', '.join(kinds)}", [r], runtimes="deterministic")
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": [a, r, x]})
    return sprint


def _analyse(ctx, p, task: dict, me: dict) -> dict:
    """Code step. `Mode: candidate` (the graph check inside a stage's work sprint): a candidate version is built from the stage's outputs by its pinned template, the analyzers run on it, and what they find
    becomes issues; a source that cannot be read fails the task so the run stops where it can be seen. Otherwise (the analysis sprint before a stage): the accepted version is analysed and its weakness
    report saved for the lead's roster."""
    import json
    import re

    from . import plotanalysis, plotbuild, plotissues, plotrepair, plottemplates
    from .errors import ChakraError

    stage = _stage_line(task)
    repaired: list[str] = []
    candidate = bool(re.search(r"(?m)^Mode:\s*candidate", task.get("inputs", "")))
    full = stage in tuple((plotsettings.get(ctx, p.id) or {}).get("fullAnalysisStages", FULL_STAGES))  # a full, uncached run at the checkpoint stages
    out, version, docs = {}, None, []
    if candidate:
        sid = next((s["id"] for s in studio._rows(ctx, "stages") if s["name"] == stage), "")
        docs = plotbuild.collect(ctx, p, sid) if sid else []
        contract = plottemplates.contract_for(ctx, p.id, stage)
        docs = [{**d, "contract": contract} for d in docs] if contract else docs
        if stage == "Core idea" and docs:  # the premise's proper title replaces the working title the project started with (a title the owner chose is left alone)
            from . import plotflow

            plotflow.name_project(ctx, p, docs[0].get("text", ""), strict=True)
        if not docs:
            return {"score": 100, "failures": 0, "checked": 0, "failed": [], "summary": f"No finished output of {stage} to build a graph from yet."}
        plotissues.from_review(ctx, p, stage, "system", plotbuild.off_topic(docs, plotsettings.off_topics(plotsettings.get(ctx, p.id) or {}, stage)))
        repaired = plotrepair.repair(ctx, p, stage, docs) if plotgraph.problems(docs) else []  # the lead of each failing store is called to correct it (decision 77)
        out = plotgraph.build(ctx, {"projectId": p.id, "stage": stage, "phase": "implementation", "documents": docs, "actor": "plotv2"})
        if out.get("blocked"):
            raise ChakraError("validation_failed", "The graph was not built, the last accepted version stays: " + "; ".join(out["failures"]))
        version = plotissues.db_of(plotgraph.folder_of(ctx, p.id)).execute("SELECT MAX(n) FROM version").fetchone()[0]
        folder = plotgraph.folder_of(ctx, p.id)  # the graph's own checks (a gap in the layers, a contradiction in time, place or state, an unknown name): the lead is called once, and the graph built again
        g, _n = plotgraph.load(folder, version)
        again = plotrepair.repair_graph(ctx, p, stage, docs, g, plotgraph._checks(g, folder))
        if again:
            repaired += again
            out = plotgraph.build(ctx, {"projectId": p.id, "stage": stage, "phase": "implementation", "documents": docs, "actor": "plotv2"})
            if out.get("blocked"):
                raise ChakraError("validation_failed", "The graph was not built after the lead's correction, the last accepted version stays: " + "; ".join(out["failures"]))
            version = plotissues.db_of(folder).execute("SELECT MAX(n) FROM version").fetchone()[0]
            g, _n = plotgraph.load(folder, version)
        from . import plotregistry

        plotregistry.approve_unknown(folder, g)  # a name the lead left is the project's own from now on
    try:
        res = plotanalysis.analyse(ctx, {"projectId": p.id, "stage": stage, "full": full, **({"version": version} if version else {})})
    except ChakraError as e:
        if e.code != "not_found":
            raise
        return {"score": 100, "failures": 0, "checked": 0, "failed": [], "summary": f"Nothing is accepted yet to analyse before {stage}."}
    made = plotissues.from_analysis(ctx, p, stage, res["version"], res["findings"]) if candidate else {"new": 0, "resolved": 0}
    studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": f"analysis/{stage.lower().replace(' ', '-')}{'-candidate' if candidate else ''}.json", "reason": "graph analysis by code",
                                            "content": json.dumps({"build": out, "analysis": res, "issues": made, "carried": [{"id": x["id"], "stage": x["stage"], "severity": x["severity"], "text": x["text"][:200]} for x in plotissues.of(plotissues.db_of(plotgraph.folder_of(ctx, p.id)), "", ("carried",))]}, ensure_ascii=False, indent=1)})
    c, w = res["counts"], res["weakness"]
    return {"score": 100, "failures": 0, "checked": len(docs), "failed": [], "summary": f"{'Candidate' if candidate else 'Accepted'} graph version {res['version']} of {stage}: {c['error']} errors, {c['warning']} warnings, "
            f"{c['deferred']} deferred; {w['weak']} weak and {w['deferred']} deferred intent items; {made['new']} new issues, {made['resolved']} resolved. {res['cached']} of {res['analyzers']} analyzers reused." + (" Repaired by the leads: " + "; ".join(repaired) + "." if repaired else "")}


def _repair_roster(ctx, me, roster_task: dict, kinds: list[str], problems: list[str]) -> tuple[list[dict], list[str]]:
    """The one repair of an unusable roster: the same lead's runtime and model are asked again with the problems named. Returns what `parse_roster` makes of the new answer."""
    import tempfile
    from pathlib import Path

    from . import harness, lmstudio, modellist

    runtime = (str(roster_task.get("runtimes") or lmstudio.RUNTIME).split(";")[0] or lmstudio.RUNTIME)
    model = str(roster_task.get("model") or "")
    before = planning._read(ctx, me, roster_task)[:6000]
    system = "You correct a roster. Answer only with the corrected JSON, no other text."
    user = (f"Your roster for this stage could not be used.\nProblems: {'; '.join(problems)[:600]}\nAllowed kinds: {', '.join(kinds)}.\n"
            f"Give the whole roster again as JSON: {{\"plan\": string, \"entries\": [{{\"kind\": one of the kinds, \"name\": string, \"brief\": string}}]}}.\nYour earlier answer:\n{before}")
    if runtime == lmstudio.RUNTIME:
        base = str(ctx.settings.get("lmstudio_url") or lmstudio.DEFAULT_URL).rstrip("/")
        model, _ = modellist.local_configuration(base, model)
        from . import calllog

        calllog.note(purpose="roster-repair", attempt=1)
        reply = lmstudio._post(f"{base}/chat/completions", {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "temperature": 0}, 300.0)
        answer = ((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    else:
        answer = harness.execute(runtime, system + "\n\n" + user, model, Path(tempfile.gettempdir()) / "chakra-harness" / "roster-repair", 300.0)["answer"]
    return parse_roster(answer, kinds)


def _ask(ctx, runtime: str, model: str, system: str, user: str, tag: str) -> str:
    """One model call with its own context: the local server or a harness, as the stage's writer used."""
    import tempfile
    from pathlib import Path

    from . import calllog, harness, lmstudio, modellist

    calllog.note(purpose=tag, attempt=1)
    runtime = runtime or lmstudio.RUNTIME
    if runtime == lmstudio.RUNTIME:
        base = str(ctx.settings.get("lmstudio_url") or lmstudio.DEFAULT_URL).rstrip("/")
        model, _ = modellist.local_configuration(base, model)
        reply = lmstudio._post(f"{base}/chat/completions", {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "temperature": 0}, 600.0)
        return ((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    return harness.execute(runtime, system + "\n\n" + user, model, Path(tempfile.gettempdir()) / "chakra-harness" / tag, 600.0)["answer"]


def _enrich(ctx, p, task: dict, me: dict) -> dict:
    """Code step: for each item of the stage's candidate graph, one separate model call (never the writer's context) asks for the links its text needs a reader for; `plotenrich` checks every line,
    one repair call names the rejected ones, and the accepted links are published as a candidate version. Then the analyzers run again so review sees the linked graph. A call that fails is listed, it does
    not stop the stage."""
    import json

    from . import calllog, plotanalysis, plotenrich, plotgraph, plotissues, plotskills

    stage = _stage_line(task)
    inp = task.get("inputs", "")
    runtime = (re.search(r"(?m)^Harness:\s*(.*)$", inp) or [0, ""])[1].strip()
    model = (re.search(r"(?m)^Model:\s*(.*)$", inp) or [0, ""])[1].strip()
    folder = plotgraph.folder_of(ctx, p.id)
    g, _ = plotgraph.load_latest(folder)
    items = plotenrich.focus_of(g, stage)
    wanted = plotenrich.spec(ctx, p.id, stage)
    system = plotskills.skill(ctx, "plot2.enrich", plotskills.ENRICH)
    added = known = rejected = 0
    failed: list[str] = []
    for i in items:
        g, _ = plotgraph.load_latest(folder)  # the graph as it is now: links already added are seen by the next item
        if i not in g:
            continue
        ask = plotenrich.brief(g, [i], wanted)["text"]
        calllog.note(item=i)
        try:
            answer = _ask(ctx, runtime, model, system, ask, "enrich")
            res = plotenrich.apply(folder, stage, [i], answer, model, "plotv2", wanted)
            if res["rejected"]:  # one repair call, only the lines that failed
                answer = _ask(ctx, runtime, model, system, f"{ask}\n\nYour answer was:\n{answer}\n\n{res['repair']}", "enrich-repair")
                again = plotenrich.apply(folder, stage, [i], answer, model, "plotv2", wanted)
                res = {**again, "added": res["added"] + again["added"], "alreadyThere": res["alreadyThere"] + again["alreadyThere"]}
        except Exception as e:  # noqa: BLE001  no server, no answer: the item is listed, the stage goes on
            failed.append(f"{g.nodes[i]['title']}: {str(e)[:120]}")
            continue
        added, known, rejected = added + res["added"], known + res["alreadyThere"], rejected + len(res["rejected"])
    n = plotissues.db_of(folder).execute("SELECT MAX(n) FROM version").fetchone()[0]
    res = plotanalysis.analyse(ctx, {"projectId": p.id, "stage": stage, "version": n, "full": stage in tuple((plotsettings.get(ctx, p.id) or {}).get("fullAnalysisStages", FULL_STAGES))})
    plotissues.from_analysis(ctx, p, stage, n, res["findings"])
    studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": f"analysis/{stage.lower().replace(' ', '-')}-links.json", "reason": "graph links by a model, checked by code",
                                            "content": json.dumps({"items": len(items), "added": added, "alreadyThere": known, "rejectedLines": rejected, "failed": failed, "version": n}, ensure_ascii=False)})
    return {"score": 100, "failures": len(failed), "checked": len(items), "failed": failed,
            "summary": f"{len(items)} item(s) of {stage} asked about links: {added} added, {known} already there, {rejected} line(s) rejected after the repair call; {len(failed)} item(s) could not be asked. Graph version {n}."}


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
    if not entries and roster_task and roster_task.get("output_ref") and problems:
        try:  # one repair: the model is told exactly what was wrong and asked again, once
            entries, problems = _repair_roster(ctx, me, roster_task, kinds, problems)
            warn = "The roster needed one repair round." if entries else ""
        except Exception as e:  # noqa: BLE001  no server, no answer: plain defaults follow
            problems = [*problems, f"repair failed: {str(e)[:120]}"]
    if not entries:
        defaults = {**ROSTER_DEFAULTS, **((plotsettings.get(ctx, p.id) or {}).get("rosterDefaults") or {})}
        entries = default_roster({k: int(defaults.get(k, 1)) for k in kinds})
        warn = "The roster could not be used (" + ("; ".join(problems) or "no entries") + "); plain defaults were made."
    work = next((s for s in p.rows("Sprints") if s["status"] == "planned" and s["name"].startswith("Sprint ") and s["name"].endswith(f"· {stage}")), None)
    sid = next((s["id"] for s in studio._rows(ctx, "stages") if s["name"] == stage), "")
    base = {"projectId": p.id}  # the stories and tasks are made as the owner: a virtual employee may not manage the project, so the lead's own id would be refused
    sctx = studioprojects._sctx(ctx)
    epic = next((e for e in p.rows("Epics") if e.get("milestone_id") and (p.find("Milestones", e["milestone_id"]) or {}).get("name", "").split(":", 1)[0] == stage), None) or next(iter(p.rows("Epics")), None)
    stage_tasks = [t for t in planning._tasks(p) if t.get("stage") == sid and t.get("sprint_id") == (work or {}).get("id") and not t.get("kind") and t.get("task_template_id")]
    made_tasks: list[str] = []
    swapped: dict[str, list[str]] = {}
    for kind in kinds:
        word = {"setting": "location"}.get(kind, kind)  # the roster calls a place a setting; the step and its template call it a location
        fits = next((t for t in stage_tasks if word in (t["title"] + " " + t.get("objective", "")).lower() and t["id"] not in swapped), None)
        if not fits and kind in EXTRA_KINDS:  # no task template names it: the stage's first writer takes it, as the story is told for them
            fits = next((t for t in stage_tasks if t["id"] in swapped), None) or (stage_tasks[0] if stage_tasks else None)
        for e in [e for e in entries if e["kind"] == kind]:
            item = studioprojects.item_save(sctx, base | {"title": f"{kind.title()}: {e['name']}"[:200], "description": e["brief"] or f"The {kind} {e['name']}.", "epicId": epic["id"] if epic else ""})["item"]
            if fits:
                rec = {"assignee_id": fits["assignee_id"], "title": f"{fits['title']} · {e['name']}"[:200], "stage": sid, "item_id": item["id"], "depends_on": [d for d in fits.get("depends_on", "").split(";") if d],
                       **{k: fits[k] for k in ("output_template", "output_schema") if fits.get(k)},  # the entry's task fills the same template as the step it replaces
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


CODE = {ANALYSE: _analyse, EXPAND: _expand, ENRICH: _enrich, PATCH: lambda ctx, p, task, me: plotpatch.apply_round(ctx, p, task, me)}


def plotissues_note(ctx, p, stage: str, text: str) -> None:
    from . import plotissues

    plotissues.from_review(ctx, p, stage, "system", [{"what": text, "severity": "high", "entity": f"stage:{stage}"}])
