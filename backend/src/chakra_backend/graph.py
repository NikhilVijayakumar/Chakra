"""A graph of what we already know: tasks, outputs, stories, employees, workflow steps and how they depend on each other.

The graph is *derived*: `graph` rows of `policy` say which table rows become which nodes and edges (so a new graph is a data change), `rebuild` fills `graph_node` and
`graph_edge` for one scope (a project id, or `company`) and nothing in the source tables is touched. Queries load a scope's edges and walk them with the standard library
(`graphlib` for order and cycles). Node ids are `kind:project/value`, or `kind:value` for global things such as employees.
Authored knowledge (reviewed relationships, canon, content entities) is a later change; see planning/openspec/changes/chakra-graph.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from collections import defaultdict, deque
from graphlib import CycleError, TopologicalSorter

from . import briefs, handover, policy, projects, studio
from .errors import ChakraError

DONE = ("done", "approved", "released")


class _Row(dict):
    def __missing__(self, key):
        return ""


def _fill(template: str, row: dict) -> str:
    return template.format_map(_Row({k: ("" if v is None else str(v)) for k, v in row.items()}))


def _db(ctx):
    return studio.studio_db(ctx)


def _split(value: str) -> list[str]:
    return [x.strip() for x in re.split(r"[;,]", value) if x.strip()]


def _node_id(kind: str, value: str, project: str, glob: bool) -> str:
    return f"{kind}:{value}" if glob or not project else f"{kind}:{project}/{value}"


# ---- build
def _rows_of(ctx, db, spec: dict, scope: str):
    src = spec["source"]
    if "tab" in src:
        for t in projects._rows(ctx, scope, src["tab"]):
            yield {**t, "project": scope}
    elif "artifacts" in src:
        for r in db.execute("SELECT path, MAX(version) AS version, MAX(at) AS at FROM artifact_versions WHERE project_id=? GROUP BY path", (scope,)):
            yield {"path": r["path"], "version": r["version"], "at": r["at"], "project": scope}
    elif "content" in src:
        for r in studio._rows(ctx, src["content"]):
            if "each" in src:
                for child in json.loads(r.get(src["each"]) or "[]"):
                    yield {**{f"parent_{k}": v for k, v in r.items()}, **child}
            else:
                yield dict(r)


def rebuild(ctx, req: dict) -> dict:
    """`{scope}` (a project id or `company`): drop the scope's derived rows and build them again from the `graph` rows."""
    sctx = handover._ctxs(ctx)[0]
    db = _db(ctx)
    scope = str(req.get("scope") or req.get("projectId") or "")
    if not scope:
        raise ChakraError("validation_failed", "give a scope: a project id or `company`")
    company = scope == "company"
    db.execute("DELETE FROM graph_edge WHERE scope=?", (scope,))
    db.execute("DELETE FROM graph_node WHERE scope=?", (scope,))
    nodes, edges = {}, set()
    for b in policy.rows(db, "graph", ""):
        spec = b["data"]
        if (spec.get("scope") == "company") != company:
            continue
        project = "" if company else scope
        for row in _rows_of(sctx, db, spec, scope):
            n = spec["node"]
            value = _fill(n["id"], row)
            if not value:
                continue
            nid = _node_id(n["kind"], value, project, company)
            nodes[nid] = (n["kind"], _fill(n["label"], row)[:200], _fill(n["state"], row), str(row.get("at", "")))
            for e in spec.get("edges", []):
                glob = bool(e.get("global")) or company
                field = (re.search(r"\{(\w+)\}", e["to"]) or [None, ""])[1]
                if "field" in e:
                    field = e["field"]
                raw = row.get(field, "")
                items = raw if isinstance(raw, list) else _split(str(raw)) if e.get("list") else [str(raw)] if raw not in ("", None) else []
                for item in items:
                    value = _fill(e["to"], {**row, field: item})
                    if value:
                        edges.add((nid, _node_id(e["kind"], value, project, glob), e["rel"]))
    known = {r[0] for r in db.execute("SELECT id FROM graph_node")} | set(nodes)
    for _, dst, _ in edges:  # a reference to something that is not there is kept as a node that says so
        if dst not in known:
            nodes[dst] = (dst.split(":", 1)[0], dst.split(":", 1)[1], "missing", "")
            known.add(dst)
    db.executemany("INSERT OR REPLACE INTO graph_node (id, scope, kind, label, state, at) VALUES (?,?,?,?,?,?)", [(i, scope, *v) for i, v in nodes.items()])
    db.executemany("INSERT OR IGNORE INTO graph_edge (scope, src, dst, rel) VALUES (?,?,?,?)", [(scope, s, d, r) for s, d, r in edges])
    db.commit()
    return {"scope": scope, "nodes": len(nodes), "edges": len(edges)}


# ---- load and walk
class G:
    """A project's graph with the company's (employees, workflow steps) joined in, loaded once."""

    def __init__(self, ctx, project: str, company: bool = True):
        db = _db(ctx)
        scopes = (project, "company") if project and company else (project,) if project else ("company",)
        q = ",".join("?" * len(scopes))
        self.node = {r["id"]: dict(r) for r in db.execute(f"SELECT * FROM graph_node WHERE scope IN ({q})", scopes)}
        self.out: dict[str, list] = defaultdict(list)
        self.into: dict[str, list] = defaultdict(list)
        for r in db.execute(f"SELECT src, dst, rel FROM graph_edge WHERE scope IN ({q})", scopes):
            self.out[r["src"]].append((r["dst"], r["rel"]))
            self.into[r["dst"]].append((r["src"], r["rel"]))

    def walk(self, start: str, rels, reverse: bool = False, depth: int = 99) -> dict[str, int]:
        """Everything reachable from `start` over `rels`, with its distance."""
        adj, seen, queue = (self.into if reverse else self.out), {start: 0}, deque([start])
        while queue:
            cur = queue.popleft()
            if seen[cur] >= depth:
                continue
            for nxt, rel in adj.get(cur, []):
                if (not rels or rel in rels) and nxt not in seen:
                    seen[nxt] = seen[cur] + 1
                    queue.append(nxt)
        seen.pop(start)
        return seen

    def order(self, kind: str):
        """Topological order of the `depends_on` graph of one node kind (raises CycleError)."""
        ids = [i for i, n in self.node.items() if n["kind"] == kind]
        ts = TopologicalSorter({i: [d for d, r in self.out.get(i, []) if r == "depends_on" and d in self.node] for i in ids})
        return list(ts.static_order())


def _need(g: G, nid: str) -> str:
    if nid not in g.node:
        raise ChakraError("not_found", f"no node '{nid}': rebuild the graph first")
    return nid


def _g(ctx, req: dict, company: bool = True) -> G:
    """The graph of a project, built from its tables now (it is cheap, so it is never stale); the company part is built once, when missing."""
    project = str(req.get("projectId") or "")
    if (company or not project) and not _db(ctx).execute("SELECT 1 FROM graph_node WHERE scope='company' LIMIT 1").fetchone():
        rebuild(ctx, {"scope": "company"})
    if project:
        rebuild(ctx, {"scope": project})
    return G(ctx, project, company)


def _line(n: dict) -> dict:
    return {"id": n["id"], "kind": n["kind"], "label": n["label"], "state": n["state"]}


# ---- operations
def show(ctx, req: dict) -> dict:
    """`{projectId, view}`: the nodes and edges of a `view` row (kinds and relations to show)."""
    g = _g(ctx, req)
    db = _db(ctx)
    view = next((v for v in policy.rows(db, "view", "") if v["name"] == req.get("view")), None)
    if not view:
        raise ChakraError("not_found", f"no view '{req.get('view')}'")
    kinds, rels = set(view["data"]["kinds"]), set(view["data"]["rels"])
    keep = {i for i, n in g.node.items() if n["kind"] in kinds}
    if view["data"].get("open_only"):  # what is not finished, with the unfinished work's own dependencies for context
        open_ = {i for i in keep if g.node[i]["state"] not in DONE}
        keep = open_ | {d for i in open_ for d, r in g.out.get(i, []) if r == "depends_on" and d in keep}
    if req.get("node"):  # drill down: only what is near one node
        near = {_need(g, req["node"])} | set(g.walk(req["node"], rels, depth=2)) | set(g.walk(req["node"], rels, True, 2))
        keep &= near
    edges = [{"from": s, "to": d, "rel": r} for s, lst in g.out.items() for d, r in lst if s in keep and d in keep and r in rels]
    used = {e["from"] for e in edges} | {e["to"] for e in edges}
    limit = int(req.get("limit") or 400)
    nodes = [_line(g.node[i]) for i in sorted(keep) if i in used or len(keep) <= limit][:limit]
    return {"view": view["name"], "layout": view["data"].get("layout", "layers"), "nodes": nodes, "edges": [e for e in edges if e["from"] in {n["id"] for n in nodes} and e["to"] in {n["id"] for n in nodes}],
            "views": [v["name"] for v in policy.rows(db, "view", "")]}


def groups(ctx, req: dict) -> dict:
    """`{kind, rel}`: the nodes of a company-wide kind that others point at over `rel`, with how many do (divisions and their members), biggest first."""
    _g(ctx, {})
    rows = _db(ctx).execute("SELECT n.id, n.label, n.state, COUNT(*) AS n FROM graph_edge e JOIN graph_node n ON n.id=e.dst WHERE e.scope='company' AND e.rel=? AND n.kind=? GROUP BY n.id ORDER BY n DESC, n.label",
                            (str(req.get("rel") or ""), str(req.get("kind") or ""))).fetchall()
    return {"groups": [{"id": r["id"], "label": r["label"], "state": r["state"], "count": r["n"]} for r in rows]}


def query(ctx, req: dict) -> dict:
    """`{projectId, node, query, depth?, to?, text?}`: upstream, downstream, neighbours, path, why_blocked or search."""
    g = _g(ctx, req)
    q, depth = str(req.get("query") or ""), int(req.get("depth") or 99)
    if q == "search":
        text = str(req.get("text") or "").lower()
        return {"nodes": [_line(n) for n in g.node.values() if text and text in n["label"].lower()][:50]}
    node = _need(g, str(req.get("node") or ""))
    if q in ("upstream", "downstream"):
        found = g.walk(node, ("depends_on",), reverse=(q == "downstream"), depth=depth)
        return {"nodes": [{**_line(g.node[i]), "distance": d} for i, d in sorted(found.items(), key=lambda x: x[1]) if i in g.node]}
    if q == "neighbours":
        near = {**g.walk(node, None, False, depth), **g.walk(node, None, True, depth)}
        return {"nodes": [{**_line(g.node[i]), "distance": d} for i, d in sorted(near.items(), key=lambda x: x[1]) if i in g.node]}
    if q == "path":
        return {"path": _path(g, node, _need(g, str(req.get("to") or "")))}
    if q == "why_blocked":
        return {"chain": why_blocked(g, node)}
    raise ChakraError("validation_failed", "query is upstream, downstream, neighbours, path, why_blocked or search")


def _path(g: G, a: str, b: str) -> list[str]:
    prev, queue = {a: None}, deque([a])
    while queue:
        cur = queue.popleft()
        if cur == b:
            out = []
            while cur:
                out.append(cur)
                cur = prev[cur]
            return out[::-1]
        for nxt, _ in [*g.out.get(cur, []), *g.into.get(cur, [])]:
            if nxt not in prev:
                prev[nxt] = cur
                queue.append(nxt)
    return []


def why_blocked(g: G, node: str) -> list[dict]:
    """From a task, the unfinished tasks it waits for, nearest first, with the reason each one is stuck."""
    chain = []
    for i, d in sorted(g.walk(node, ("depends_on",)).items(), key=lambda x: x[1]):
        n = g.node.get(i)
        if n and n["state"] not in DONE:
            ready = all(g.node.get(x, {}).get("state") in DONE for x, r in g.out.get(i, []) if r == "depends_on")
            why = "blocked" if n["state"] == "blocked" else "waiting for a person" if n["state"] == "waiting_on_human" else "missing" if n["state"] == "missing" else "ready to run" if ready else "waiting for its own dependencies"
            chain.append({**_line(n), "distance": d, "why": why})
    return chain


def critical_path(g: G, weights: dict[str, float]) -> dict:
    """The longest chain of `depends_on` among tasks; a task weighs its recorded seconds (1 when it has none)."""
    order = g.order("task")
    best: dict[str, tuple[float, list]] = {}
    for t in order:
        deps = [d for d, r in g.out.get(t, []) if r == "depends_on" and d in best]
        base = max(deps, key=lambda d: best[d][0], default=None)
        w = weights.get(t, 1.0) or 1.0
        best[t] = ((best[base][0] if base else 0) + w, [*(best[base][1] if base else []), t])
    if not best:
        return {"length": 0, "path": []}
    end = max(best, key=lambda t: best[t][0])
    return {"length": len(best[end][1]), "weight": round(best[end][0], 1), "path": best[end][1]}


def _epoch(v) -> float:
    """Work-log times are epoch seconds, artifact times are ISO with an offset."""
    try:
        return float(v)
    except (TypeError, ValueError):
        try:
            return datetime.strptime(str(v), "%Y-%m-%dT%H:%M:%S%z").timestamp()
        except ValueError:
            return 0.0


def _latest(db, project: str) -> dict[str, tuple[int, str, int]]:
    """path -> (version, at, size) of the newest version of each artifact."""
    out = {}
    for r in db.execute("SELECT path, version, at, LENGTH(body) AS n FROM artifact_versions WHERE project_id=? ORDER BY version", (project,)):
        out[r["path"]] = (r["version"], r["at"], r["n"])
    return out


def _story_impact(ctx, req, project, reviews):
    from . import appfeatures, dhi, dhiproduct, story

    if not req.get("appId") or studio.app_slug(ctx, req["appId"]) != "dhi":
        return []
    actor = dhi.actor_of(ctx, req, human=True)
    app = appfeatures.resolve_app(ctx, {"appName": dhi.APP_NAME})
    appfeatures.require_user_access(ctx, app, actor)
    visible = dhi.allowed(ctx, actor)
    s = studio.studio_ctx(ctx)

    def company_scope(project_id):
        approval = dhiproduct.approved_project(s, project_id)
        return set(json.loads(approval["request"])["scope"]) if approval else None

    scope = company_scope(project)
    if scope is None or not scope <= visible:
        return []
    producer = next((r for r in studio._rows(s, "studio_projects") if r["id"] == project), None)
    if producer is None:
        return []
    app = studio._get(s, "divisions", producer["division_id"], "division")["app"]
    frozen = {entry["id"]: entry for entry in story._stories(s, app) if entry["projectId"] == project}
    if not frozen:
        return []
    decisions = {}
    for review in reviews:
        version = str(review.get("version") or "")
        if review.get("artifact_path") and version.isdigit():
            decisions[(review["artifact_path"], int(version))] = review["verdict"]
    updated = {}
    for story_id, entry in frozen.items():
        for ref in entry.get("sources", []):
            if not ref["approved"]:
                continue
            path, version = ref["path"], ref["version"]
            later = [v for (p, v), verdict in decisions.items() if p == path and v > version and verdict == "approved"]
            if later:
                updated.setdefault(story_id, []).append({"path": path, "usedVersion": version, "approvedVersion": max(later)})
    if not updated:
        return []
    projects_by_id = {r["id"]: r for r in studio._rows(s, "studio_projects")}
    affected = []
    for record in s.db.execute("SELECT path,body FROM docs WHERE path LIKE 'projects/%/story.json' AND is_deleted=0"):
        downstream = record["path"].split("/")[1]
        item = projects_by_id.get(downstream)
        if item is None:
            continue
        linked = json.loads(record["body"])["storyId"]
        if linked not in updated or studio._get(s, "divisions", item["division_id"], "division")["app"] != app:
            continue
        downstream_scope = company_scope(downstream)
        if downstream_scope is not None and downstream_scope <= visible:
            affected.append({"projectId": downstream, "name": item["name"], "storyId": linked, "inputs": updated[linked]})
    return sorted(affected, key=lambda r: r["name"].casefold())


def _version_impact(g, tasks, references, reviews, available):
    approved = defaultdict(set)
    rejected = set()
    for review in reviews:
        path = review.get("artifact_path")
        version = str(review.get("version") or "")
        if path and version.isdigit() and (path in available and int(version) <= available[path][0]):
            key = (path, int(version))
            if review["verdict"] == "approved":
                approved[path].add(key[1])
                rejected.discard(key)
            else:
                rejected.add(key)
    approved = {path: {version for version in versions if (path, version) not in rejected} for path, versions in approved.items()}
    direct = {}
    for task, inputs in references.items():
        if task not in tasks:
            continue
        for ref in inputs:
            versions = approved.get(ref["path"], set())
            consumed = ref["version"]
            if consumed in versions and max(versions) > consumed:
                entry = {"path": ref["path"], "usedVersion": consumed, "approvedVersion": max(versions),
                         "truncated": bool(ref.get("truncated"))}
                if entry not in direct.setdefault(task, []):
                    direct[task].append(entry)
    downstream = {target for task in direct for target in g.walk(task, ("depends_on",), reverse=True) if target in tasks} - direct.keys()
    affected = [{"id": task, "label": tasks[task]["label"], "state": tasks[task]["state"], "direct": task in direct,
                 "inputs": direct.get(task, [])} for task in sorted(set(direct) | downstream)]
    return {"open": [item for item in affected if item["state"] not in DONE],
            "completed": [item for item in affected if item["state"] in DONE],
            "missing": sum(1 for task in tasks if task not in references and any(rel == "depends_on" for _, rel in g.out.get(task, [])))}


def analyze(ctx, req: dict) -> dict:
    """`{projectId}`: what the graph shows about a real project, from its own data, and what it would cost to give a task its context today."""
    project = str(req.get("projectId") or "")
    if not project:
        raise ChakraError("validation_failed", "give a projectId")
    rebuild(ctx, {"scope": "company"})
    rebuild(ctx, {"scope": project})
    g, db = G(ctx, project), _db(ctx)
    sctx = handover._ctxs(ctx)[0]
    tasks = {i: n for i, n in g.node.items() if n["kind"] == "task"}
    secs = defaultdict(float)
    last_run: dict[str, float] = {}
    references = {}
    for w in projects._rows(sctx, project, "WorkLog"):
        secs[f"task:{project}/{w['task_id']}"] += float(w.get("duration_s") or 0)
        k = f"task:{project}/{w['task_id']}"
        last_run[k] = max(last_run.get(k, 0.0), _epoch(w.get("at")))
        if w.get("outcome") == "success":
            if w.get("artifact_inputs"):
                references[k] = json.loads(w["artifact_inputs"])
            else:
                references.pop(k, None)
    latest = _latest(db, project)
    by_state: dict[str, int] = defaultdict(int)
    for n in tasks.values():
        by_state[n["state"] or "none"] += 1
    rel_counts = {r["rel"]: r["n"] for r in db.execute("SELECT rel, COUNT(*) AS n FROM graph_edge WHERE scope=? GROUP BY rel", (project,))}
    try:
        cycle = False
        crit = critical_path(g, secs)
    except CycleError:
        cycle, crit = True, {"length": 0, "path": []}
    dangling = [i for i, n in g.node.items() if n["state"] == "missing" and n.get("scope") == project]
    # impact of unfinished work: how many tasks wait, directly or not, behind each blocked or person-waiting task
    stuck = []
    for i, n in tasks.items():
        if n["state"] in ("blocked", "waiting_on_human"):
            behind = [d for d in g.walk(i, ("depends_on",), reverse=True) if d in tasks and tasks[d]["state"] not in DONE]
            stuck.append({"id": i, "label": n["label"], "state": n["state"], "holdsUp": len(behind)})
    # a dependent is stale when an output it was built from was saved again after it last ran
    stale = []
    for i, n in tasks.items():
        ran = last_run.get(i, 0.0)
        for d, r in g.out.get(i, []):
            if r != "depends_on" or d not in tasks:
                continue
            for o, rel in g.out.get(d, []):
                path = o.split("/", 1)[1] if rel == "produces" and "/" in o else ""
                if path in latest and ran and _epoch(latest[path][1]) > ran:
                    stale.append({"task": i, "label": n["label"], "dependsOn": d, "output": path, "savedAfterRun": latest[path][1], "ranAt": datetime.fromtimestamp(ran).isoformat(timespec="seconds")})
    # context: what a task's dependencies are worth in text, against the model's room
    room = (briefs.CONTEXT_TOKENS - briefs.ANSWER_TOKENS) * briefs.CHARS_PER_TOKEN
    ctxrows, cut = [], 0
    for i in tasks:
        direct = [d for d, r in g.out.get(i, []) if r == "depends_on" and d in tasks]
        chars = sum(latest.get(o.split("/", 1)[1], (0, "", 0))[2] for d in direct for o, rel in g.out.get(d, []) if rel == "produces" and "/" in o)
        anc = [a for a in g.walk(i, ("depends_on",)) if a in tasks]
        mapc = sum(len(tasks[a]["label"]) + len(tasks[a]["state"]) + 12 for a in anc)  # one line per ancestor: label, state
        if direct:
            ctxrows.append({"task": i, "label": tasks[i]["label"], "directChars": chars, "ancestors": len(anc), "mapChars": mapc, "cutToday": chars > room})
            cut += chars > room
    fan = sorted(({"id": i, "label": n["label"], "dependents": len([x for x in g.walk(i, ("depends_on",), True) if x in tasks])} for i, n in tasks.items()), key=lambda x: -x["dependents"])[:5]
    with_ctx = ctxrows
    reviews = projects._rows(sctx, project, "Reviews")
    version_impact = _version_impact(g, tasks, references, reviews, latest)
    version_impact["handoffs"] = _story_impact(ctx, req, project, reviews)[:25]
    for group in ("open", "completed"):
        version_impact[group + "Count"] = len(version_impact[group])
        version_impact[group] = version_impact[group][:25]
    return {"project": project, "nodes": db.execute("SELECT COUNT(*) FROM graph_node WHERE scope=?", (project,)).fetchone()[0], "edges": sum(rel_counts.values()), "relations": dict(rel_counts), "tasks": len(tasks), "taskStates": dict(by_state),
            "cycle": cycle, "dangling": [{"id": d} for d in dangling][:20], "danglingCount": len(dangling), "criticalPath": crit | {"labels": [tasks[t]["label"] for t in crit["path"] if t in tasks][:12]},
            "stuck": sorted(stuck, key=lambda x: -x["holdsUp"])[:10], "stale": stale[:20], "staleCount": len(stale), "mostDepended": fan, "versionImpact": version_impact,
            "context": {"roomChars": room, "tasksWithDependencies": len(ctxrows), "tasksCutToday": cut,
                        "avgDirectChars": round(sum(r["directChars"] for r in ctxrows) / len(ctxrows)) if ctxrows else 0, "maxDirectChars": max((r["directChars"] for r in ctxrows), default=0),
                        "avgAncestors": round(sum(r["ancestors"] for r in with_ctx) / len(with_ctx), 1) if with_ctx else 0, "maxAncestors": max((r["ancestors"] for r in ctxrows), default=0),
                        "avgMapChars": round(sum(r["mapChars"] for r in ctxrows) / len(ctxrows)) if ctxrows else 0, "largest": sorted(ctxrows, key=lambda r: -r["directChars"])[:5]}}


COMMANDS = {("graph", "groups"): groups, ("graph", "rebuild"): rebuild, ("graph", "show"): show, ("graph", "query"): query, ("graph", "analyze"): analyze}
