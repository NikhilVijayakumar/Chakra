"""Where Dhi's work stands, for the Dhi screens: each run step by step (who, how long, what they wrote), what was sent to the
owner, who approved what, and what is still missing. It only reads; decisions go through the same operations as before."""
from __future__ import annotations

import json
import re

from . import dhi, dhiapproval, dhipeople, localmode, studio, studioprojects
from .orgmap import FORMATS, FRAMEWORKS, operations as _operations  # noqa: F401
from .errors import ChakraError

STAGES = (("view", "Views"), ("discuss", "Discuss"), ("plan", "Plan"), ("review", "Verify"), ("audit", "Audit"), ("owner", "Your review"))
ORDER = ("Views", "Discuss", "Plan", "Work", "Verify", "Audit", "Your review")


def _stage(key: str) -> str:
    return next((name for prefix, name in STAGES if key.startswith(prefix)), "Work")


def _who(names: dict, actor: str) -> str:
    return "You (this computer)" if actor == localmode.USER else names.get(actor, actor)


def _messages(db, prefix: str, names: dict) -> list[dict]:
    rows = db.execute("SELECT person, text, at, status FROM outbox WHERE key LIKE ? ORDER BY n", (prefix + "%",))
    return [{"to": _who(names, r["person"].removeprefix(dhi.MAIL)), "channel": "mail" if r["person"].startswith(dhi.MAIL) else "telegram",
             "text": r["text"].split("\n", 1)[0][:200], "at": float(r["at"]), "status": r["status"]}
            for r in rows if r["person"].removeprefix(dhi.MAIL) != localmode.USER]  # the computer's own entry has no chat to send to


def _approvals(ctx, names: dict, actor: str) -> list[dict]:
    allowed, db = dhi.allowed(ctx, actor), dhiapproval._db(ctx)
    out = []
    for r in db.execute("SELECT id, request, status, decided_by, created_at, decided_at, note, run_id FROM workflow_approvals ORDER BY created_at DESC, rowid DESC LIMIT 100"):
        req = json.loads(r["request"])
        if set(req["scope"]) <= allowed:
            out.append({"id": r["id"], "workflow": req["name"], "question": req["question"], "status": r["status"], "runId": r["run_id"] or "",
                        "askedBy": _who(names, req.get("requested_by", "")), "askedAt": r["created_at"],
                        "decidedBy": _who(names, r["decided_by"]) if r["decided_by"] else "", "decidedAt": r["decided_at"], "note": r["note"] or "",
                        "messages": _messages(dhi.db(ctx), f"workflow-start:{r['id']}:", names)})
    return out


def _run(ctx, s, run: dict, names: dict, roles: dict, people: dict) -> dict:
    """One run with its steps in order, and what is missing before it is complete."""
    pid = run["project_id"]
    rows = lambda tab: studioprojects.projects._rows(s, pid, tab)  # noqa: E731
    tasks = {t["id"]: t for t in rows("Backlog")}
    log: dict[str, list[dict]] = {}
    for w in rows("WorkLog"):
        log.setdefault(w["task_id"], []).append(w)
    steps = []
    for key, tid in run["tasks"].items():
        if not (t := tasks.get(tid)):
            continue
        entries = log.get(tid, [])
        model = [w for w in entries if w.get("runtime") not in ("", "deterministic")]  # the lines written by code carry no time or tokens
        person = people.get(t.get("assignee_id"), {})
        ref = str(t.get("output_ref") or "")
        row = s.db.execute("SELECT body FROM artifact_versions WHERE project_id=? AND path=? ORDER BY version DESC LIMIT 1", (pid, ref)).fetchone() if ref else None
        steps.append({"id": tid, "stage": _stage(key), "title": t["title"], "objective": t.get("objective", ""), "status": t["status"],
                      "personId": person.get("id", ""), "person": person.get("name", ""), "role": roles.get(person.get("role_template_id"), {}).get("name", ""),
                      "waitsFor": [tasks[d]["title"] for d in str(t.get("depends_on") or "").split(";") if d in tasks],
                      "added": key == tid,  # an employee made this task during the run
                      "model": model[-1].get("model", "") if model else "", "seconds": sum(float(w.get("duration_s") or 0) for w in model),
                      "tokens": sum(int(float(w.get("tokens") or 0)) for w in model), "output": row["body"] if row else "",
                      "isMinutes": ref.endswith("minutes.md"), "log": [w.get("summary", "")[:300] for w in entries]})
    steps.sort(key=lambda x: ORDER.index(x["stage"]))
    missing = [f"{x['person'] or 'Nobody'}: {x['title']} ({x['status']})" for x in steps if x["status"] != "done" and x["stage"] != "Your review"]
    missing += [f"Your decision: {x['title']}" for x in steps if x["status"] != "done" and x["stage"] == "Your review"]
    rec = next((r for r in dhi.rows(ctx, "recommendations") if r["id"] == run.get("recommendation")), None)
    if rec and rec["status"] == "proposed":
        missing.append(f"Your decision on the result {rec['id']}")
    own = [x["id"] for x in steps]  # runs of one section share a project: only this run's tasks
    messages = [m for tid in own for m in _messages(dhi.db(ctx), f"review:{pid}:{tid}:", names)] + (_messages(dhi.db(ctx), f"rec:{rec['id']}:", names) if rec else [])
    missing += [f"Message not sent yet to {m['to']}: {m['text']}" for m in messages if m["status"] != "sent"]
    decisions = [{"who": _who(names, a["actor"]), "action": a["action"], "at": a["at"], "note": a["detail"]}
                 for a in dhi.db(ctx).execute("SELECT actor, action, at, detail, ref FROM audit WHERE ref LIKE ? AND action LIKE 'review:%' ORDER BY n", (f"{pid}:%",)) if a["ref"].split(":")[1] in own]
    return {"steps": steps, "missing": missing, "messages": messages, "decisions": decisions,
            "recommendation": {k: rec.get(k, "") for k in ("id", "title", "summary", "status", "decided_by", "decision_note")} if rec else None}


def board(ctx, req: dict) -> dict:
    """`{runId?, view?}`: the runs, the start requests, the workflows and the team. With `runId`, that run step by step; with
    `view: "operations"`, every unit of work of both companies."""
    actor = dhi.actor_of(ctx, req)
    s = studio.studio_ctx(ctx)
    if req.get("view") == "operations":
        return _operations(ctx, s, dhi.allowed(ctx, actor))
    people = {e["id"]: e for e in studio._rows(s, "virtual_employees")}
    names = dhi.employees(ctx) | {i: e["name"] for i, e in people.items()}
    roles = {r["id"]: r for r in studio._rows(s, "role_templates")}
    allowed = dhi.allowed(ctx, actor)
    runs = [r for r in dhi.rows(ctx, "runs") if set(r["scope"]) <= allowed]
    approvals = _approvals(ctx, names, actor)
    if rid := str(req.get("runId") or ""):
        run = next((r for r in runs if r["id"] == rid), None)
        if not run:
            raise ChakraError("not_found", f"no run '{rid}'")
        return {"run": _summary(ctx, s, run, approvals) | _run(ctx, s, run, names, roles, people)}
    flows = [w for w in studio._rows(s, "workflows") if w["app"] == "dhi" and w["status"] == "active"]
    templates = {t["id"]: t for t in studio._rows(s, "task_templates")}
    mine = [e for e in dhipeople._active(s) if e["app"] == "dhi"]
    role_person = {e["role_template_id"]: e for e in mine}
    workflows = []
    for w in flows:
        steps = []
        for x in json.loads(w["steps"] or "[]"):
            t = templates.get(x["taskTemplateId"], {})
            role_id = t.get("role_template_id", "")
            person = people.get(x.get("employeeId")) or role_person.get(role_id, {})
            steps.append({"key": x["key"], "stage": _stage(x["key"]), "title": x.get("title") or t.get("title") or t.get("name", ""),
                          "objective": x.get("objective") or t.get("objective", ""), "gives": t.get("output_schema", ""),
                          "role": roles.get(role_id, {}).get("name", ""), "person": person.get("name", ""), "waitsFor": x["dependsOn"]})
        workflows.append({"id": w["id"], "name": w["name"], "section": w["section"], "description": w.get("description", ""), "steps": steps})
    team = [{"id": e["id"], "name": e["name"], "role": roles.get(e["role_template_id"], {}).get("name", ""), "section": e["section"], "level": e["level"]}
            for e in mine]
    # the product owner of each story division: who has to take work on before it is done
    divisions = {d["id"]: d["name"] for d in studio._rows(s, "divisions")}
    owners = [{"id": e["id"], "name": e["name"], "role": roles.get(e["role_template_id"], {}).get("name", ""), "division": divisions.get(e["division_id"], "").removeprefix("KathaSutra ")}
              for e in dhipeople._active(s) if e["app"] == "kathasutra" and roles.get(e["role_template_id"], {}).get("name", "").endswith("Product Owner")]
    projects = {r["section"]: r["name"] for r in dhi.rows(ctx, "dhiprojects") if not r.get("product") and any(p["id"] == r["project_id"] for p in studio._rows(s, "studio_projects"))}
    return {"projects": projects, "owners": sorted(owners, key=lambda o: o["division"]), "runs": [_summary(ctx, s, r, approvals) for r in reversed(runs)], "requests": [a for a in approvals if not a["runId"]],
            "workflows": sorted(workflows, key=lambda w: (w["section"], w["name"])), "team": sorted(team, key=lambda e: (e["section"], e["name"]))}


def _summary(ctx, s, run: dict, approvals: list[dict]) -> dict:
    tasks = {t["id"]: t for t in studioprojects.projects._rows(s, run["project_id"], "Backlog")}
    mine = [(key, tasks[tid]) for key, tid in run["tasks"].items() if tid in tasks]
    mine.sort(key=lambda x: ORDER.index(_stage(x[0])))
    done = sum(t["status"] == "done" for _, t in mine)
    nxt = next(((key, t) for key, t in mine if t["status"] != "done"), None)
    return {"id": run["id"], "projectId": run["project_id"], "workflow": run["workflow"], "section": run["section"], "question": run["question"], "status": run["status"],
            "done": done, "total": len(mine), "stage": _stage(nxt[0]) if nxt else "", "next": nxt[1]["title"] if nxt else "",
            "waitingForYou": bool(nxt) and _stage(nxt[0]) == "Your review",
            "start": next((a for a in approvals if a["runId"] == run["id"]), None)}


def division_project(ctx, req: dict) -> dict:
    """`{section}`: the general project of an operations division, where all its activity is tracked. Its lead is its product owner and creates it."""
    from . import dhirun

    actor = dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    section = dhi._text(req, "section", required=True)
    roles = dhipeople._roles(s)
    lead = next((e for e in dhipeople._active(s) if e["app"] == "dhi" and e["section"] == section and e["level"] == "owner"
                 and roles.get(e["role_template_id"], {}).get("name") != "Virtual CEO"), None)
    div = next((d for d in studio._rows(s, "divisions") if d["app"] == "dhi" and d["status"] == "active" and studio.division_section(s, d) == section), None)
    if not lead or not div:
        raise ChakraError("validation_failed", f"{section} has no division lead")
    name = dhirun.project_name(ctx, section)  # the name the division's workflow runs use, so they land in this project
    old = next((r for r in studio._rows(s, "studio_projects") if r["name"].strip().lower() == name.lower()), None)
    pid = old["id"] if old else studioprojects.project_create(s, {"actorId": lead["id"], "name": name, "divisionId": div["id"], "productOwnerId": lead["id"]})["projectId"]
    dhirun._pair(ctx, pid, name, actor)
    dhi.save(ctx, "dhiprojects", "PROJ-" + re.sub(r"[^A-Z0-9]+", "-", name.upper()), {"project_id": pid, "name": name, "section": section, "product": ""}, actor, "project")
    return {"projectId": pid, "name": name}


COMMANDS = {("dhi", "board"): board, ("dhi", "division-project"): division_project}
