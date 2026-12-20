"""Map legacy knowledge into the live graph and retain its exact Yojana lineage."""
from __future__ import annotations

import json
import re
from hashlib import sha256

from . import knowflow, knowgraph, records, stores, studio, studioprojects
from .errors import ChakraError


def by_target(ctx, company: str) -> dict[tuple[str, str, str], list[dict]]:
    grouped: dict[tuple[str, str, str], list[dict]] = {}
    for row in records.rows(ctx, knowflow.RUN):
        if row["app"] == company and row["kind"] in ("common", "private") and not row.get("dispatch") and not row.get("dispatchId"):
            grouped.setdefault((row["kind"], row["store"], row.get("parent") or "company"), []).append(row)
    return grouped


def published(db) -> dict[str, list[str]]:
    by_story: dict[str, list[str]] = {}
    for row in db.execute("SELECT id,sources FROM node WHERE sources LIKE '%story:%' ORDER BY id"):
        for source in row["sources"].split(","):
            if source.strip().startswith("story:"):
                by_story.setdefault(source.strip().removeprefix("story:"), []).append(row["id"])
    return by_story


def _artifacts(s, pid: str, rows: dict, run: dict) -> list[dict]:
    out = []
    for step, tid in run.get("tasks", {}).items():
        task = rows.get(tid, {})
        path = task.get("output_ref")
        if not path or task["status"] != "done":
            continue
        version = s.db.execute("SELECT MAX(version) FROM artifact_versions WHERE project_id=? AND path=?", (pid, path)).fetchone()[0]
        if version is not None:
            out.append({"step": step, "taskId": tid, "path": path, "version": version, "title": task["title"]})
    return out


def capture(s, pid: str, old: list[dict]) -> list[dict]:
    rows = _project_tasks(s, pid)
    return [{"runId": run["id"], "storyId": run["story_id"], "status": run["status"], "at": run.get("at", ""),
             "artifacts": _artifacts(s, pid, rows, run)} for run in old]


def _project_tasks(s, pid: str) -> dict:
    return {tid: json.loads(data) for tid, data in s.db.execute("SELECT row_id,data FROM project_rows WHERE project_id=? AND tab IN ('Backlog','Archive') AND NOT is_deleted", (pid,))}


def preview(ctx, req: dict) -> dict:
    """List legacy targets and their reusable outputs without starting work."""
    stores._reader(req)
    company = records.text(req, "company", required=True)
    cfg = knowflow._config(ctx, company)
    s = studio.studio_ctx(ctx)
    rows = _project_tasks(s, cfg["project_id"])
    folder = knowgraph._folder(ctx, company)
    db = knowgraph.sync(folder)
    nodes = published(db)
    db.close()
    targets = []
    for (kind, store, node), old in sorted(by_target(ctx, company).items()):
        refs = [ref for run in old for ref in _artifacts(s, cfg["project_id"], rows, run)]
        targets.append({"node": node, "kind": kind, "store": store, "title": old[-1]["title"], "legacyRuns": [run["id"] for run in old],
                        "publishedNodes": len({nid for run in old for nid in nodes.get(run["story_id"], [])}), "artifacts": len(refs),
                        "writerArtifacts": sum(ref["step"] == "write" for ref in refs)})
    from . import knowdelivery

    return {"company": company, "enabled": bool(knowdelivery.profile(ctx, company)), "targets": targets}


def _body(ctx, me: dict, ref: dict) -> str:
    return studioprojects.artifact_read(ctx, me | {"path": ref["path"], "version": ref["version"]})["content"]


def _items(text: str) -> list[dict]:
    try:
        answer = json.loads(re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", text.strip()))
    except ValueError:
        return []
    values = answer.get("nodes") if isinstance(answer, dict) else answer
    if not isinstance(values, list):
        return []
    return [x for x in values if isinstance(x, dict) and isinstance(x.get("title"), str) and x["title"].strip() and x.get("kind") in knowgraph.KINDS]


def _work(dispatch: dict, old: dict, p, task: dict, ref: dict) -> dict:
    return {"projectId": p.id, "storyId": old["storyId"], "runId": old["runId"], "taskId": ref["taskId"],
            "publishTaskId": task["id"], "artifact": ref["path"], "version": ref["version"], "store": dispatch["store"], "dispatchId": dispatch["id"]}


def _label(dispatch: dict, old: dict, p, task: dict) -> dict:
    return {"projectId": p.id, "storyId": old["storyId"], "runId": old["runId"], "migrationTaskId": task["id"], "dispatchId": dispatch["id"]}


def _attach(folder, id_: str, label: dict, work: dict | None):
    old = knowgraph._parse(folder / f"{id_}.md")
    tracking = old["tracking"]
    if tracking.get("legacy") or tracking.get("work"):
        return
    tracking = {"legacy": label} | ({"work": work} if work else {})
    knowgraph.put(folder, id_, old["title"], old["kind"], old["level"], old["parent"], old["summary"], old["body"],
                  [f"{rel}>{dst}" for rel, dst in old["links"]], old["tier"], old["tags"], old["app"], old["division"], old["owner"],
                  old["sources"], old["by"], str(old["head"].get("via") or "workflow"), keep_old=True, tracking=tracking)


def _import(folder, db, dispatch: dict, old: dict, p, task: dict, ref: dict, items: list[dict]) -> list[str]:
    target = dispatch["parent"]
    existing = {row["id"]: row for row in db.execute("SELECT id,level,app,division,sources FROM node")}
    if target not in existing:
        raise ChakraError("not_found", f"legacy parent '{target}' is missing from the catalogue")
    redirects, accepted = {}, {}
    for value in items:
        key = str(value.get("id") or value["title"])
        if key in redirects:
            continue
        digest = sha256(f"{dispatch['store']}\n{target}\n{old['storyId']}\n{key}".encode()).hexdigest()[:24]
        node_id = f"entity.legacy.{digest}"
        redirects[key] = node_id
        accepted[node_id] = value
    parent = existing[target]
    scoped_app = parent["app"] or (dispatch["store"].split("-app-", 1)[1] if dispatch["kind"] == "private" and "-app-" in dispatch["store"] else "")
    levels = {id_: row["level"] for id_, row in existing.items() if id_ not in accepted}
    tracking = {"legacy": _label(dispatch, old, p, task), "work": _work(dispatch, old, p, task, ref)}
    imported = []
    for id_, value in accepted.items():
        if id_ in existing:  # a retry already published this exact preserved entity
            levels[id_] = existing[id_]["level"]
            imported.append(id_)
            continue
        raw_parent = str(value.get("parent") or target)
        up = redirects.get(raw_parent, target)
        if up not in levels:
            up = target
        links = []
        for link in value.get("links", []) if isinstance(value.get("links"), list) else []:
            if not isinstance(link, dict):
                continue
            raw = str(link.get("to") or "")
            dst = redirects.get(raw, raw)
            rel = re.sub(r"[^a-z0-9_ -]", "", str(link.get("rel") or "related").lower())[:30]
            if rel and (dst in existing or dst in accepted):
                links.append(f"{rel}>{dst}")
        aliases = value.get("aliases")
        meta = tracking | {"aliases": [str(x)[:160] for x in aliases[:24]] if isinstance(aliases, list) else []}
        tier = value["tier"] if value.get("tier") in knowgraph.TIERS else "normal"
        levels[id_] = levels[up] + 1
        knowgraph.put(folder, id_, value["title"][:160], value["kind"], levels[id_], up, str(value.get("summary") or ""),
                      str(value.get("body") or "")[:knowgraph.LIMIT], list(dict.fromkeys(links)), tier, app=scoped_app, division=parent["division"],
                      sources=f"story:{old['storyId']}", by=task["assignee_id"], via="legacy-migration", tracking=meta)
        imported.append(id_)
    return imported


def report(ctx, p, task: dict, me: dict) -> dict:
    """Run as a tracked deterministic Yojana task before the new planning workflow."""
    dispatch = next((r for r in records.rows(ctx, knowflow.RUN) if r.get("migrationTask") == task["id"]), None)
    if not dispatch:
        raise ChakraError("not_found", "legacy mapping is not linked to a dispatch run")
    folder = knowgraph._folder(ctx, dispatch["app"])
    db = knowgraph.sync(folder)
    before = published(db)
    old_runs = dispatch["legacySnapshot"]
    reused = []
    imported = []
    notes = []
    try:
        for old in old_runs:
            artifact = next((x for x in old["artifacts"] if x["step"] == "write"), None)
            for id_ in before.get(old["storyId"], []):
                node = knowgraph._parse(folder / f"{id_}.md")
                if node["head"].get("via") == "legacy-migration" and node["tracking"].get("legacy", {}).get("migrationTaskId") == task["id"]:
                    continue  # resume the original import and finish any nodes it did not reach
                _attach(folder, id_, _label(dispatch, old, p, task), _work(dispatch, old, p, task, artifact) if artifact else None)
                reused.append(id_)
        if not reused:
            for old in sorted(old_runs, key=lambda r: (r["at"], r["runId"]), reverse=True):
                writer = next((x for x in old["artifacts"] if x["step"] == "write"), None)
                if not writer:
                    continue
                items = _items(_body(ctx, me, writer))
                if not items:
                    notes.append(f"{old['storyId']}: writer artifact retained as history; it has no recognized graph node list")
                    continue
                imported = _import(folder, db, dispatch, old, p, task, writer, items)
                break
    finally:
        db.close()
    knowgraph.sync(folder).close()
    refs = [{"storyId": old["storyId"], **ref} for old in old_runs for ref in old["artifacts"]]
    # Keep excerpts short for the planning prompt; the exact artifact revisions remain in Yojana.
    useful = sorted(refs, key=lambda ref: (ref["step"] != "write", ref["step"] != "resolve"))[:12]
    excerpts = [ref | {"excerpt": _body(ctx, me, ref)[:500]} for ref in useful]
    return {"score": 100, "failures": 0, "checked": len(old_runs), "failed": [], "sources": refs, "sourceExcerpts": excerpts,
            "preservedNodeIds": reused, "importedNodeIds": imported, "notes": notes, "legacyRuns": [old["runId"] for old in old_runs],
            "summary": f"Mapped {len(old_runs)} old runs: {len(reused)} existing nodes preserved, {len(imported)} nodes imported, {len(refs)} Yojana artifact revisions linked."}
