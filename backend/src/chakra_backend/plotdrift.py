"""The periodic review of a v2 project (spec `plot-v2-semantic-review`, "Periodic project review"): what changed between two graph versions, in plain code.

`plot2-drift {projectId, from?, to?, stage?}` compares two versions of the graph: facts that changed (a field of a node that exists in both), and story-intent items (themes, subgenres, protagonists,
villains) that had support in the earlier version and have less in the later one. An intent item that lost support becomes a proposed issue (reporter `drift`); a changed fact is only listed, since
a revision is how a story is meant to move. The run is recorded. No model runs here; a model reading of the same two versions is the semantic review task.
"""
from __future__ import annotations

import json
import time

from . import plotanalysis, plotgraph, plotissues, records, studioprojects

DRIFT = """CREATE TABLE IF NOT EXISTS drift_run (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, from_v INTEGER NOT NULL, to_v INTEGER NOT NULL, stage TEXT NOT NULL, changed INTEGER NOT NULL, lost INTEGER NOT NULL, result TEXT NOT NULL)"""
SUPPORT = ("setUp", "developed", "paidOff")


def drift(ctx, req: dict) -> dict:
    p = studioprojects._p(ctx, req, write=False)
    folder = plotgraph.folder_of(ctx, p.id)
    db = plotissues.db_of(folder)
    db.execute(DRIFT)
    versions = [r["n"] for r in db.execute("SELECT n FROM version WHERE state IN ('accepted','superseded','candidate') ORDER BY n")]
    if len(versions) < 2:
        return {"from": None, "to": None, "changed": [], "lost": [], "note": "fewer than two versions: nothing to compare yet"}
    to = int(req.get("to") or versions[-1])
    frm = int(req.get("from") or max(v for v in versions if v < to))
    stage = str(req.get("stage") or "Events")
    ga, _ = plotgraph.load(folder, frm)
    gb, _ = plotgraph.load(folder, to)
    changed = []
    for i, b in gb.nodes(data=True):
        a = ga.nodes.get(i)
        if not a:
            continue
        diff = {k: [a["fields"].get(k, ""), b["fields"].get(k, "")] for k in sorted({*a["fields"], *b["fields"]}) if a["fields"].get(k, "") != b["fields"].get(k, "")}
        if diff:
            changed.append({"id": i, "title": b.get("title", i), "fields": diff})
    wa = {x["id"]: x for x in plotanalysis.weakness(ga, stage)["items"]}
    wb = {x["id"]: x for x in plotanalysis.weakness(gb, stage)["items"]}
    lost = []
    for i, a in wa.items():
        b = wb.get(i)
        gone = [k for k in SUPPORT if a.get(k) and not (b or {}).get(k)] if b else ["removed"]
        if gone:
            lost.append({"id": i, "title": a["title"], "kind": a["kind"], "lost": gone})
            plotissues.add(db, stage=stage, severity="medium", text=f"{a['kind']} {a['title']} lost support between v{frm} and v{to}: {', '.join(gone)}", entity=i, domain="intent", version=to,
                           rule="drift:intent-lost-support", action="restore what supported it, or confirm that the story meant to drop it", verification="the weakness report shows it set up and developed again",
                           reporter={"source": "drift", "ref": f"v{frm}-v{to}", "at": plotissues._now()}, cls="creative_inconsistency")
    with db:
        db.execute("INSERT INTO drift_run (at, from_v, to_v, stage, changed, lost, result) VALUES (?,?,?,?,?,?,?)",
                   (time.strftime("%Y-%m-%d %H:%M:%S"), frm, to, stage, len(changed), len(lost), json.dumps({"changed": changed[:30], "lost": lost}, ensure_ascii=False)))
    return {"from": frm, "to": to, "stage": stage, "changed": changed[:60], "lost": lost}


COMMANDS = {("studio", "plot2-drift"): drift}
