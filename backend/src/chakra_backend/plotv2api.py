"""The calls the plot v2 screens make that no other module owns (spec `plot-v2-ui-events`): the project's v2 settings, and one overview that says where a v2 project stands."""
from __future__ import annotations

from . import plotdomains, plotgraph, plotissues, plotsettings, plottemplates, records, studio, studioprojects, vfs
from .errors import ChakraError

SETTABLE = {"v2": bool, "auditStages": list, "fullAnalysisStages": list, "correctSeverities": list, "lookupRounds": int, "skipStages": list, "semanticStages": list, "semanticCompare": str}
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


COMMANDS = {("studio", "plot2-settings"): settings_cmd, ("studio", "plot2-overview"): overview}
