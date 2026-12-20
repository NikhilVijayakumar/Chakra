"""The layers a company's knowledge is made in, each from the one before: `knowledge layers {company}`.

1. Catalogue: what Samanvaya holds (apps, divisions, workflows, roles, skills, tasks, employees, products, releases) as small linked nodes of the graph. Made from the data, nothing to run.
2. Common knowledge: what the company, each app and each team (division) is and does, written from the catalogue by the knowledge workflow. Everyone reads it. One story for each app and each division.
3. App knowledge: what is specific to one app (its roles, its ways of working), for its own employees and owners. One story for each app.
4. Employees and memory: what each employee needs from the layers above, and their memory. Made per employee, once layer 3 is done.

A layer opens only when the one before it is complete: every story of it has finished. The stories that count are the ones about a node of the graph (they name it as their `parent`); older stories made
for the document stores are not part of any layer and are not shown.
"""
from __future__ import annotations

from . import knowdelivery, knowflow, knowgraph, knowlegacy, stores, studio
from .errors import ChakraError


def _targets(db, kind: str, store: str, parent_kind: tuple[str, ...]) -> list[dict]:
    rows = db.execute(f"SELECT id, title, app, kind FROM node WHERE kind IN ({','.join('?' * len(parent_kind))}) ORDER BY app, kind, title", parent_kind).fetchall()
    return [{"node": r["id"], "title": r["title"], "app": r["app"], "nodeKind": r["kind"], "kind": kind, "store": store.replace("{app}", r["app"])} for r in rows]


def _settle_done(ctx, req: dict, company: str, runs: dict) -> None:
    """A story whose tasks are all done but whose saved status was never brought up to date (its run was cut off, or its tasks were finished elsewhere) is settled now:
    its answer is written to the graph's record and it becomes live. Reads only, no model runs."""
    stale = [r for r in runs.values() if not r.get("dispatch") and r["status"] != "live" and r["total"] and r["done"] == r["total"]]
    if not stale:
        return
    s, base, cfg = studio.studio_ctx(ctx), knowflow._base(req), knowflow._config(ctx, company)
    rows = knowflow._tasks(s, cfg["project_id"])
    for r in stale:
        row = {k: v for k, v in r.items() if k not in ("done", "total", "steps")}  # what listing adds is not part of the saved story
        runs[(r["kind"], r["store"], r["parent"])] = r | knowflow._settle(ctx, s, base, cfg, row, rows, "", stores._writer(req))


def layers(ctx, req: dict) -> dict:
    """`{company}`: the four layers: what each is for, its stories (made, finished, failed), whether it is open, and what is left to make."""
    stores._reader(req)
    company = str(req.get("company") or req.get("app") or "")
    if not company:
        raise ChakraError("validation_failed", "company is required")
    try:
        db = knowgraph.sync(knowgraph._folder(ctx, company))
        total = db.execute("SELECT COUNT(*) FROM node").fetchone()[0]
    except ChakraError:
        db, total = None, 0
    slug = stores.slug(company)
    enabled = bool(knowdelivery.profile(ctx, company))
    legacy = knowlegacy.by_target(ctx, company)
    old_nodes = knowlegacy.published(db) if db else {}
    runs = {}
    for r in knowflow.listing(ctx, {"app": company})["runs"]:
        if r.get("parent") and (not enabled or r.get("dispatch")):
            runs.setdefault((r["kind"], r["store"], r["parent"]), r)
    _settle_done(ctx, req, company, runs)
    have = lambda t: runs.get((t["kind"], t["store"], t["node"]))  # noqa: E731
    out = []
    kinds = dict(db.execute("SELECT kind, COUNT(*) FROM node GROUP BY kind").fetchall()) if db else {}
    out.append({"id": "catalogue", "built": total > 0, "total": total, "counts": kinds, "targets": [], "open": True, "complete": total > 0})
    spec = [("common", "common", f"{slug}-common", ("app", "division")), ("private", "private", f"{slug}-app-{{app}}", ("app",))]
    before = total > 0
    for id_, kind, store, nodes in spec:
        targets = _targets(db, kind, store, nodes) if db else []
        for t in targets:
            r = have(t)
            history = legacy.get((t["kind"], t["store"], t["node"]), []) if enabled else []
            t["legacy"] = {"runs": len(history), "publishedNodes": len({node for row in history for node in old_nodes.get(row["story_id"], [])})} if history else None
            t["story"] = {"id": r["id"], "status": r["status"], "done": r["done"], "total": r["total"], "note": r.get("note", ""), "phase": r.get("phase", ""),
                          "storyId": r.get("story_id", ""), "migrationStory": r.get("migrationStory", ""), "migratedNodes": r.get("migratedNodes", 0),
                          "graphLive": bool(r.get("graphLive"))} if r else None
        live = sum(1 for t in targets if (r := have(t)) and (r["status"] == "live" or r.get("graphLive") or r.get("migratedNodes")))
        out.append({"id": id_, "targets": targets, "made": sum(1 for t in targets if t["story"]), "live": live, "failed": sum(1 for t in targets if t["story"] and t["story"]["status"] == "failed"),
                    "open": before, "complete": bool(targets) and live == len(targets)})
        before = before and bool(targets) and live == len(targets)
    people = kinds.get("employee", 0)
    out.append({"id": "employees", "targets": [], "people": people, "open": before, "complete": False})
    if db:
        db.close()
    return {"company": company, "dispatcher": enabled, "layers": out}


COMMANDS = {("knowledge", "layers"): layers}
