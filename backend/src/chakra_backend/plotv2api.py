"""The calls the plot v2 screens make that no other module owns (spec `plot-v2-ui-events`): the project's v2 settings, and one overview that says where a v2 project stands."""
from __future__ import annotations

import json

from . import plotask2, plotdomains, plotgraph, plotissues, plotpatch, plotsettings, plottemplates, records, studio, studioprojects, vfs
from .errors import ChakraError

SETTABLE = {"v2": bool, "auditStages": list, "fullAnalysisStages": list, "correctSeverities": list, "lookupRounds": int, "skipStages": list, "semanticStages": list, "enrichStages": list, "semanticCompare": str}
KIND = (("Analysis · ", "analysis"), ("Correction ", "correction"), ("Sprint ", "work"))


def settings_cmd(ctx, req: dict) -> dict:
    """`{projectId, changes?}`: the v2 settings of a plot project; with `changes` (the owner only) some of them are set. The `v2` flag decides whether the project takes the v2 paths from its next sprint."""
    p = studioprojects._p(ctx, req, manager=True, write=False)
    if req.get("changes"):
        studio._owner(ctx, req)
        bad = [k for k in req["changes"] if k not in SETTABLE and k != "correctionRounds"]
        if bad:
            raise ChakraError("validation_failed", f"cannot set: {', '.join(bad)}")
        ch = {k: v for k, v in req["changes"].items() if k in SETTABLE}
        for k, v in ch.items():
            if not isinstance(v, SETTABLE[k]):
                raise ChakraError("validation_failed", f"{k} must be a {SETTABLE[k].__name__}")
        if "correctionRounds" in req["changes"]:
            ch["limits"] = {"correctionRounds": int(req["changes"]["correctionRounds"])}
        plotsettings.update(ctx, p.id, ch)
    cfg = plotsettings.get(ctx, p.id) or {}
    return {"settings": {**{k: cfg.get(k) for k in SETTABLE}, "correctionRounds": (cfg.get("limits") or {}).get("correctionRounds", 2)}, "agile": bool(cfg)}


def overview(ctx, req: dict) -> dict:
    """`{projectId}`: whether the project is v2, its pinned template bundle, the graph versions, the gate of each stage, the sprints by kind and the open issues by severity."""
    p = studioprojects._p(ctx, req, write=False)
    cfg = plotsettings.get(ctx, p.id) or {}
    if not cfg.get("v2"):
        return {"v2": False, "agile": bool(cfg)}
    pin = vfs.read_json(ctx, plottemplates.PIN.format(id=p.id), None)
    if pin:  # the bundle is the latest saved: say what it is now
        b = plottemplates.load(ctx, pin["bundle"])
        pin = pin | {"hash": b["hash"], "savedAt": b.get("savedAt", "")}
    folder = plotgraph.folder_of(ctx, p.id)
    versions, accepted = [], None
    if (folder / "graph.sqlite").is_file():
        db = plotissues.db_of(folder)
        versions = [{"n": r["n"], "state": r["state"], "stage": r["stage"], "phase": r["phase"], "at": r["at"]} for r in db.execute("SELECT n, state, stage, phase, at FROM version ORDER BY n")]
        accepted = int(plotgraph._ptr(db, "accepted", "0")) or None
    names = [s["name"] for s in studio._rows(ctx, "stages")]
    stages = [s for s in plotdomains.STAGE_ORDER if s in names]
    sprints = []
    for s in sorted(p.rows("Sprints"), key=lambda x: x["id"]):
        kind = next((k for pre, k in KIND if s["name"].startswith(pre)), "other")
        sprints.append({"id": s["id"], "name": s["name"], "kind": kind, "stage": s["name"].split("·", 1)[1].strip() if "·" in s["name"] else "", "status": s["status"]})
    open_ = plotissues.of(plotissues.db_of(folder), "", plotissues.OPEN) if (folder / "graph.sqlite").is_file() else []
    return {"v2": True, "pin": pin, "versions": versions, "accepted": accepted, "stages": [plotissues.gate(ctx, p, s) for s in stages], "sprints": sprints,
            "open": {k: sum(1 for x in open_ if x["severity"] == k) for k in plotissues.SEVERITIES},
            "carried": sum(1 for x in plotissues.of(plotissues.db_of(folder), "", ("carried",)))}


def passage_cmd(ctx, req: dict) -> dict:
    """`{projectId, artifact, section}`: the text of one section of a saved output, as the graph's evidence names it."""
    p = studioprojects._p(ctx, req, write=False)
    text, _ = plotpatch._read(ctx, p, records.text(req, "artifact", required=True))
    a, b = plotpatch._span(text, records.text(req, "section", required=True))
    return {"artifact": req["artifact"], "section": req["section"], "text": text[a:b][:6000], "hash": plotgraph._hash(text[a:b])}


def patch_preview(ctx, req: dict) -> dict:
    """`{projectId, issue}`: what a patch for the issue would change, without applying anything: the section as it is now and, when code can fix it alone, the text it would make."""
    p = studioprojects._p(ctx, req, write=False)
    issue = next((x for x in plotissues.of(plotissues.db_of(plotgraph.folder_of(ctx, p.id))) if x["id"] == records.text(req, "issue", required=True)), None)
    if not issue:
        raise ChakraError("not_found", "no such issue")
    sc = issue["scope"]
    if not sc:
        return {"issue": issue["id"], "scope": {}, "note": "the issue names no section; a fix task rewrites the output"}
    text, _ = plotpatch._read(ctx, p, sc["artifact"])
    a, b = plotpatch._span(text, sc["section"])
    now = text[a:b]
    patch = plotpatch.deterministic(ctx, p, issue)
    after = now.replace(patch["old"], patch["replacement"], 1) if patch else ""
    return {"issue": issue["id"], "scope": sc, "now": now[:4000], "byCode": bool(patch), "after": after[:4000],
            "note": "code makes this change itself" if patch else "a model gives the replacement in the correction sprint; nothing is changed here"}


def lookups_cmd(ctx, req: dict) -> dict:
    """`{projectId, task?}`: what the steps read from the graph through `chakra ask plot`, newest first (at most 200)."""
    p = studioprojects._p(ctx, req, write=False)
    db = plotgraph.open_db(plotgraph.folder_of(ctx, p.id))
    db.execute(plotask2.LOG)
    rows = db.execute("SELECT * FROM lookup_log " + ("WHERE task=? " if req.get("task") else "") + "ORDER BY id DESC LIMIT 200", (str(req["task"]),) if req.get("task") else ()).fetchall()
    return {"lookups": [{**dict(r), "ids": json.loads(r["ids"]), "sources": json.loads(r["sources"])} for r in rows]}


def sprint_cost(ctx, req: dict) -> dict:
    """`{projectId}`: each sprint's tasks, executions, tokens and model time, from the work log."""
    p = studioprojects._p(ctx, req, write=False)
    tasks = {t["id"]: t for t in p.rows("Backlog")}
    out = []
    for s in sorted(p.rows("Sprints"), key=lambda x: x["id"]):
        mine = {i for i, t in tasks.items() if t.get("sprint_id") == s["id"]}
        log = [w for w in p.rows("WorkLog") if w["task_id"] in mine]
        num = lambda w, k: int(float(w.get(k) or 0)) if str(w.get(k) or "").replace(".", "", 1).isdigit() else 0  # noqa: E731
        out.append({"id": s["id"], "name": s["name"], "kind": next((k for pre, k in KIND if s["name"].startswith(pre)), "other"), "status": s["status"], "tasks": len(mine), "executions": len(log),
                    "tokensIn": sum(num(w, "tokens_in") for w in log), "tokensOut": sum(num(w, "tokens_out") for w in log), "seconds": round(sum(float(w.get("duration_s") or 0) for w in log if str(w.get("duration_s") or "").replace(".", "", 1).isdigit()), 1)})
    return {"sprints": out}


COMMANDS = {("studio", "plot2-settings"): settings_cmd, ("studio", "plot2-overview"): overview, ("studio", "plot2-passage"): passage_cmd, ("studio", "plot2-patch-preview"): patch_preview,
            ("studio", "plot2-lookups"): lookups_cmd, ("studio", "plot2-sprint-cost"): sprint_cost}
