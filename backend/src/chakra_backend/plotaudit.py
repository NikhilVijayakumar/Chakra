"""Audit of each stage of an agile plot project (spec `plot-stage-delivery`).

For a project with plot settings (`auditPerStage`), the audit is not one round after the last sprint: every stage is audited when its sprint is done.
- the stage's sprint is done: a round starts (`audit.start` with `stageName`); besides the division's auditors, the creative lead (Narada Direction) and the marketing leads (Narada Audience and
  Publishing) of the genre audit the stage as well, by the same audit task template, with a focus of their own;
- the round's tasks (audit, the chief's report, the fixes of its issues and their checks) are all done: when the chief passed the stage, or the limit of rounds (`limits.auditRounds`) is reached, the next
  stage's sprint starts; otherwise the next round of the same stage starts;
- gaps that remain when the limit is reached are not a block: they go to the project's leftovers (`plotsettings.add_leftovers`) and to a Markdown file for the stage, and the work goes on.
`after` is called by `kickoff.next_sprint` and returns `(handled, new sprint)`.
"""
from __future__ import annotations

from .errors import ChakraError
from . import audit, kickoff, planning, plotbuild, plotflow, plotsettings, projects, studio, studioprojects, vfs

CREATIVE, MARKETING = ("Direction",), ("Audience", "Publishing")
FOCUS = {"creative": "You audit as the creative direction of this genre: does the stage's work hold up as story craft and as a direction the next stages can build on? Name what is weak and where.",
         "marketing": "You audit as the marketing of this genre: would this stage's work draw and hold the audience, and can it be pitched, positioned and published as it stands? Name what is weak and where."}


def _unit(ctx, e: dict) -> str:
    return next((d["name"] for d in studio._rows(ctx, "divisions") if d["id"] == e["division_id"]), "")


def narada_tasks(ctx, p, base: dict, tpl: dict, stage: str, n: int, mapped: str, after: list[str], aimed: list[str]) -> list[str]:
    """One audit task for the creative lead and one for each marketing lead of the genre's Narada teams, who are members of the project."""
    made = []
    team = [e for e in planning._team(ctx, p) if e["app"] == "naradasutra" and e["level"] in ("owner", "lead")]
    for side, units in (("creative", CREATIVE), ("marketing", MARKETING)):
        for unit in units:
            who = next((e for e in sorted(team, key=lambda e: (e["level"] != "lead", e["id"])) if unit in _unit(ctx, e)), None)
            if not who:
                continue
            rec = {"assignee_id": who["id"], "depends_on": [*after, *aimed], "title": f"{side.title()} audit of {stage} ({unit}) · round {n}"[:200],
                   "inputs": f"{tpl['input_spec']}\n\n{FOCUS[side]}\nStage under audit: {stage}.\n\nThe steps of this project:\n{mapped}"}
            made.append(studioprojects.task_add(ctx, base | {"fromTemplateId": tpl["id"], "record": rec})["task"]["id"])
    return made


def _start_next(ctx, req: dict, p) -> dict | None:
    for s in p.rows("Sprints"):  # close_finished leaves an audit round open (a repeat round reuses it); moving on closes it, or the next sprint cannot start
        if s["status"] == "active" and s["name"].startswith("Audit") and all(t["status"] == "done" for t in p.rows("Backlog") if t.get("sprint_id") == s["id"]):
            p.put("Sprints", s | {"status": "closed"})
    kickoff.close_finished(p)
    new = next((s for s in sorted(p.rows("Sprints"), key=lambda s: s["id"]) if s["status"] == "planned"), None)
    if new:
        studioprojects._via(projects.sprint_start)(ctx, {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id, "sprintId": new["id"]})
    return new


def _leftovers(ctx, p, stage: str, rnd: dict, data: dict) -> None:
    issues = [i for f in data["findings"] if f.get("round") == rnd["n"] and f["kind"] == "audit_report" for i in f["issues"]]
    if not issues:
        return
    plotsettings.add_leftovers(ctx, p.id, stage, "audit", rnd["n"], issues)
    lines = [f"# Gaps left after the audit of {stage}", "", f"Found in audit round {rnd['n']}, the last allowed. They did not block the stage; the next stage's leads may fix them.", ""]
    lines += [f"- ({i.get('severity', '?')}) {i.get('taskId', '')}: {i.get('what', '')}" + (f" Fix: {i['fix']}" if i.get("fix") else "") for i in issues]
    vfs.write(ctx, f"projects/{p.id}/plot/leftovers-{stage.lower().replace(' ', '-')}.md", "\n".join(lines) + "\n")


def after(ctx, req: dict, p, sprint: dict) -> tuple[bool, dict | None]:
    if not plotsettings.get(ctx, p.id):
        return False, None
    from . import plotv2

    done = plotv2.after(ctx, req, p, sprint)  # the plot flow: corrections in a sprint of their own (plotv2.py); the old audit rounds below are for a sprint it does not handle
    if done[0]:
        return done
    cfg = plotsettings.get(ctx, p.id)
    if not cfg.get("auditPerStage") or not any(s["name"] == "Planning" for s in p.rows("Sprints")):
        return False, None
    if any(t["status"] != "done" for t in p.rows("Backlog") if t.get("sprint_id") == sprint["id"]):
        return True, None
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    name = sprint["name"]
    if name.startswith("Sprint "):  # a stage is built: audit it
        stage = name.split("·", 1)[1].strip() if "·" in name else name
        kickoff.close_finished(p)
        if p.row["name"].startswith(plotflow.AUTO_NAME):  # the plot's working title, from the Pitch stage's own `Title:` line
            for t in p.rows("Backlog"):
                if t.get("sprint_id") == sprint["id"] and not t.get("kind") and t.get("output_ref"):
                    try:
                        if plotflow.name_project(ctx, p, planning._read(ctx, base | {"actorId": p.row["creator_id"]}, t), strict=True):
                            break
                    except ChakraError:
                        continue
        plotbuild.refresh(ctx, p, next((s["id"] for s in studio._rows(ctx, "stages") if s["name"] == stage), ""), "implementation")  # the stage's version of the stores
        started = audit.start(ctx, base | {"stageName": stage})
        return True, next(s for s in p.rows("Sprints") if s["id"] == started["sprintId"]) | {"status": "active"}
    if name.startswith("Audit round"):
        audit.apply_fixes(ctx, p, req)
        plotbuild.refresh(ctx, p, next((s["id"] for s in studio._rows(ctx, "stages") if s["name"] == (audit._load(ctx, p)["rounds"][-1].get("stage") or "")), ""), f"audit-{audit._load(ctx, p)['rounds'][-1]['n']}")
        data = audit._load(ctx, p)
        rnd = data["rounds"][-1]
        stage = rnd.get("stage", "")
        done = [r for r in data["rounds"] if r.get("stage") == stage]
        if rnd.get("verdict") != "pass" and len(done) < int((cfg.get("limits") or {}).get("auditRounds", 3)):
            started = audit.start(ctx, base | {"stageName": stage})
            return True, next(s for s in p.rows("Sprints") if s["id"] == started["sprintId"]) | {"status": "active"}
        if rnd.get("verdict") != "pass" and cfg.get("carryLeftovers"):
            _leftovers(ctx, p, stage, rnd, data)
        new = _start_next(ctx, req, p)
        return True, (new | {"status": "active"}) if new else None
    return False, None
