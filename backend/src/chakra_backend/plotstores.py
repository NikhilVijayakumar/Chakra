"""The knowledge stores of one plot project, by story dimension, with one global version line (specs `plot-project-story-stores`, `plot-analytics-tab`).

Stores: plot (the story: chapters and events), character, crime, setting, relationship, technology, psychological, emotion, pacing. They are graph nodes (`knowgraph.put`) in the project's own
folder `<studio root>/plotstores/<project id>/`. Pass 1 is code only: a stage's output is parsed (`### Name` blocks with `label: value` lines, and bullet lines under a section), each entry becomes
a node in the store its section belongs to, and names it mentions become links. Every change (a stage's implementation, a QA round, an audit round, a model correction) is one new GLOBAL version of all
the stores: `versions.json` keeps, per version, its stage, phase and author, the hash of every node, and the quality record (the counts of `checks`). Old node texts are kept under `history/`.

`checks` uses networkx on the nodes and links. Ratings (emotion, pacing, suspense) are kept apart per rater and version; the combined value, the spread and the drops are worked out by code from the
project's settings (`plotsettings`). Nothing here calls a model.
"""
from __future__ import annotations

import json
import re
import time
from hashlib import sha256
from pathlib import Path

import networkx as nx

from . import knowfiles, knowgraph, plotsettings, records, studio
from .errors import ChakraError

STORES = ("plot", "character", "crime", "setting", "relationship", "technology", "psychological", "emotion", "pacing")
DIMENSIONS = ("emotion", "pacing", "suspense")
PHASES = ("implementation", "qa", "audit", "model", "edit")
# section heading (lower case, contains) -> (store, kind)
ROUTES = (("relationship", "relationship", "relationship"), ("cast", "character", "character"), ("character", "character", "character"), ("place", "setting", "place"), ("location", "setting", "place"),
          ("geograph", "setting", "place"), ("setting", "setting", "place"), ("crime", "crime", "crime"), ("evidence", "crime", "clue"), ("clue", "crime", "clue"), ("investigat", "crime", "step"),
          ("technolog", "technology", "term"), ("technical", "technology", "term"), ("terms", "technology", "term"), ("psycholog", "psychological", "mind"), ("manipulat", "psychological", "mind"),
          ("chapter", "plot", "chapter"), ("event", "plot", "event"), ("sequence", "plot", "sequence"), ("beat", "plot", "beat"),
          ("romance", "relationship", "relationship"), ("chemistry", "relationship", "relationship"), ("intimate", "relationship", "relationship"), ("heat level", "emotion", "emotion"),
          ("set piece", "plot", "sequence"), ("fight", "plot", "beat"), ("weapon", "technology", "term"))  # romance and action headings
HEAD = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
FIELD = re.compile(r"^\s*(?:[-*]\s+)?([A-Za-z][A-Za-z ]{0,30}?):\s*(.*)$")


def _slug(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(x).lower()).strip("-")


def folder_of(ctx, project_id: str) -> Path:
    f = studio.studio_root(ctx) / "plotstores" / _slug(project_id)
    (f / "history").mkdir(parents=True, exist_ok=True)
    return f


def _route(path: list[str]) -> tuple[str, str] | None:
    for head in reversed(path):
        low = head.lower()
        for key, store, kind in ROUTES:
            if key in low:
                return store, kind
    return None


def parse(text: str) -> list[dict]:
    """Entries of a stage output: `{path, name, fields, items}`. A `###` (or deeper) heading is an entry; its `label: value` lines are the fields. Bullet lines under a section with no entry heading
    are entries of their own (the text before the first `|` or `:` is the name). A field line that opens a list (`relationships:`) collects the bullet lines under it as items."""
    entries: list[dict] = []
    path: list[tuple[int, str]] = []
    cur: dict | None = None
    open_list = ""
    for line in text.splitlines():
        h = HEAD.match(line)
        if h:
            level, title = len(h[1]), h[2].strip()
            path = [(d, t) for d, t in path if d < level]
            path.append((level, title))
            cur = None
            open_list = ""
            if level >= 3:
                cur = {"path": [t for _, t in path[:-1]], "name": title, "fields": {}, "items": {}, "level": level}
                entries.append(cur)
            continue
        if not line.strip():
            continue
        f = FIELD.match(line)
        bullet = line.lstrip().startswith(("- ", "* "))
        if cur is not None:
            if f and (not bullet or not open_list):
                label = f[1].strip().lower()
                if f[2].strip():
                    cur["fields"][label] = f[2].strip()
                    open_list = ""
                else:
                    open_list = label
                    cur["items"].setdefault(label, [])
            elif open_list and bullet:
                cur["items"][open_list].append(line.lstrip(" -*").strip())
            continue
        if line.lstrip().startswith(("- ", "* ")) and path:  # a bullet under a section is an entry of its own
            body = line.lstrip(" -*").strip()
            name = re.split(r"\s*[|:]\s*", body, 1)[0][:80] or body[:80]
            fields = {m[1].strip().lower(): m[2].strip() for part in body.split("|")[1:] if (m := FIELD.match(part.strip()))}
            entries.append({"path": [t for _, t in path], "name": name, "fields": fields, "items": {}, "line": body})
    return entries


def _mentions(text: str, names: dict[str, str]) -> list[str]:
    low = text.lower()
    return [nid for n, nid in names.items() if len(n) > 2 and re.search(r"\b" + re.escape(n) + r"\b", low)]


def _fallback(stage: str, text: str, n: int) -> tuple[str, dict]:
    """A stage output no entry could be read from: kept whole as one node of the store the stage belongs to, so nothing is lost and the pack is never empty."""
    route = _route([stage]) or ("plot", "output")
    nid = f"{route[0]}.{_slug(stage)}-whole" + (f"-{n}" if n > 1 else "")
    return nid, {"store": route[0], "kind": "output", "title": f"{stage} (whole output)"[:160], "body": text.strip()[:20000], "fields": {}, "items": {}, "links": [], "stage": stage, "unresolved": [], "fallback": True}


def build_nodes(documents: list[dict], warnings: list[str] | None = None) -> dict[str, dict]:
    """`documents`: `[{stage, text}]`. Returns node id -> `{store, kind, title, body, fields, links, stage, unresolved}`; a name an entry mentions becomes a link when a node of that name exists."""
    nodes: dict[str, dict] = {}
    for dn, doc in enumerate(documents, 1):
        before = len(nodes)
        for e in parse(doc["text"]):
            route = _route(e["path"]) or _route([e["name"]])
            if not route:
                continue
            store, kind = route
            nid = f"{store}.{_slug(e['name'].split(' - ')[0] if kind in ('place', 'event') else e['name'])}"
            body = "\n".join([*(f"{k}: {v}" for k, v in e["fields"].items()), *((f"{k}:\n" if k != "text" else "") + "\n".join(f"- {i}" for i in v) for k, v in e["items"].items())]) or e.get("line", "")
            nodes[nid] = {"store": store, "kind": kind, "title": e["name"][:160], "body": body, "fields": e["fields"], "items": e["items"], "links": [], "stage": doc["stage"], "unresolved": []}
            # derived stores: what a character feels, what a psychological craft says, and how an event moves tension
            for lab in ("emotion", "feels", "mood"):
                if e["fields"].get(lab) or (lab == "emotion" and e["items"].get("arc")):
                    nodes[f"emotion.{_slug(e['name'])}"] = {"store": "emotion", "kind": "emotion", "title": f"Emotion of {e['name']}"[:160], "body": e["fields"].get(lab, "") or "\n".join(e["items"].get("arc", [])),
                                                            "fields": {}, "items": {}, "links": [f"about>{nid}"], "stage": doc["stage"], "unresolved": []}
                    break
            if kind == "event":
                nodes[f"pacing.{_slug(e['name'].split(' - ')[0])}"] = {"store": "pacing", "kind": "pacing", "title": f"Pace of {e['name']}"[:160],
                                                                        "body": "\n".join(f"{k}: {e['fields'][k]}" for k in ("order", "chapter", "reveal", "clue", "hook", "effect", "cause") if e["fields"].get(k)) or "no structure fields",
                                                                        "fields": {k: e["fields"].get(k, "") for k in ("order", "reveal", "clue", "hook")}, "items": {}, "links": [f"about>{nid}"], "stage": doc["stage"], "unresolved": []}
        if len(nodes) == before and doc["text"].strip():  # nothing could be read from it: keep it whole and say so
            nid, node = _fallback(doc["stage"], doc["text"], dn)
            nodes[nid] = node
            if warnings is not None:
                warnings.append(f"{doc['stage']}: no entry could be read, stored whole as {nid}")
    names = {n["title"].lower(): nid for nid, n in nodes.items() if n["store"] in ("character", "setting", "crime", "technology")}
    names |= {nid.split(".", 1)[1].replace("-", " "): nid for nid, n in nodes.items() if n["store"] in ("character", "setting", "crime", "technology")}
    event_ids = {nid.split(".", 1)[1]: nid for nid, n in nodes.items() if n["kind"] == "event"}
    for nid, n in nodes.items():
        if n["store"] in ("emotion", "pacing"):
            continue
        text = " ".join([n["fields"].get("participants", ""), n["fields"].get("operator", ""), n["fields"].get("setting", ""), n["fields"].get("evidence", ""), n["fields"].get("clues", ""),
                         n["fields"].get("terms", ""), n["fields"].get("technology", ""), n["fields"].get("with", ""), n["body"] if n["kind"] == "relationship" else ""])
        n["links"] = [f"mentions>{t}" for t in _mentions(text, names) if t != nid]
        for lab in ("cause", "causes", "origin", "after"):
            for ref in re.findall(r"\be\d+\b", n["fields"].get(lab, "").lower()):
                if ref in event_ids and event_ids[ref] == nid:
                    continue
                n["links"].append(f"caused_by>{event_ids.get(ref, 'plot.' + ref)}")  # a cause that is not there stays a link to nothing: a dead link the checks list
                if ref not in event_ids:
                    n["unresolved"].append(ref)
    return nodes


def _hash(n: dict) -> str:
    return sha256(json.dumps([n["title"], n["body"], sorted(n["links"]), n.get("by", "")], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _read_versions(folder: Path) -> list[dict]:
    f = folder / "versions.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []


def graph_of(folder: Path) -> nx.DiGraph:
    g = nx.DiGraph()
    db = knowgraph.sync(folder)
    for r in db.execute("SELECT id, kind, title, tags FROM node"):
        g.add_node(r["id"], kind=r["kind"], title=r["title"])
    for r in db.execute("SELECT src, rel, dst FROM link"):
        g.add_edge(r["src"], r["dst"], rel=r["rel"])
    return g


def checks(folder: Path) -> dict:
    """The counts of the deterministic checks, with the node ids they concern (networkx on the stores' nodes and links)."""
    db = knowgraph.sync(folder)
    g = graph_of(folder)
    nodes = {r["id"]: dict(r) for r in db.execute("SELECT id, kind, title, summary FROM node")}
    body = {r["id"]: r["body"] for r in db.execute("SELECT id, body FROM fts")}
    used = {d for _, d, a in g.edges(data=True) if a.get("rel") == "mentions"}
    events = sorted([i for i, n in nodes.items() if n["kind"] == "event"])
    orphans = [i for i, n in nodes.items() if n["kind"] == "character" and i not in used]
    unused = [i for i, n in nodes.items() if n["kind"] in ("clue", "term") and i not in used]
    dead = [{"from": s, "to": d} for s, d in g.edges if d not in nodes]
    order = {}
    for i in events:
        m = re.search(r"order:\s*(\d+)", body.get(i, ""))
        if m:
            order[i] = int(m[1])
    conflicts = [{"effect": s, "cause": d} for s, d, a in g.edges(data=True) if a.get("rel") == "caused_by" and s in order and d in order and order[d] >= order[s]]
    cycles = [c for c in nx.simple_cycles(nx.DiGraph([(s, d) for s, d, a in g.edges(data=True) if a.get("rel") == "caused_by"]))][:10]
    no_hook = [i for i, n in nodes.items() if n["kind"] == "chapter" and not re.search(r"(?m)^(hook|ends?|closing|turn)\w*:\s*\S", body.get(i, ""), re.I)]
    deg = dict(g.degree())
    degree = sorted(((i, deg[i]) for i in g.nodes if i in nodes and nodes[i]["kind"] in ("character", "place", "term")), key=lambda x: -x[1])[:5]
    return {"counts": {"orphans": len(orphans), "unusedClues": len(unused), "timelineConflicts": len(conflicts) + len(cycles), "deadLinks": len(dead), "chaptersWithoutHook": len(no_hook)},
            "orphans": orphans, "unusedClues": unused, "timelineConflicts": conflicts, "causeCycles": cycles, "deadLinks": dead, "chaptersWithoutHook": no_hook,
            "dependsMostOn": [{"id": i, "connections": d} for i, d in degree], "nodes": len(nodes), "links": g.number_of_edges()}


def build(ctx, req: dict) -> dict:
    """`{projectId, stage, phase, documents: [{stage, text}], into?}`: parse, write the nodes, and add one global version (always a new one, even when nothing changed: it marks the step)."""
    by, _ = knowfiles._author(req)
    project = records.text(req, "projectId", required=True)
    phase = str(req.get("phase") or "implementation")
    if phase.split("-")[0] not in PHASES:
        raise ChakraError("validation_failed", f"phase must start with one of {', '.join(PHASES)}")
    stage = records.text(req, "stage", required=True)
    folder = Path(req["into"]) if req.get("into") else folder_of(ctx, project)
    (folder / "history").mkdir(parents=True, exist_ok=True)
    docs = req.get("documents") or []
    if not docs:
        raise ChakraError("validation_failed", "give at least one document {stage, text}")
    warnings: list[str] = []
    nodes = build_nodes([{"stage": d.get("stage") or stage, "text": d["text"]} for d in docs], warnings)
    versions = _read_versions(folder)
    last = versions[-1]["manifest"] if versions else {}
    manifest, changed = dict(last), {"added": 0, "changed": 0, "same": 0}
    for nid, n in nodes.items():
        n["by"] = by
        h = _hash({**n, "by": ""})
        manifest[nid] = h
        changed["same" if last.get(nid) == h else "changed" if nid in last else "added"] += 1
        (folder / "history" / nid).mkdir(parents=True, exist_ok=True)
        knowgraph.put(folder, nid, n["title"], n["kind"], 3, f"store.{n['store']}", " ".join(n["body"].split())[:240] or n["title"], n["body"], n["links"], tags=n["store"], sources=f"stage:{n['stage']}", by=by, via="script",
                      tracking={"version": len(versions) + 1, "stage": n["stage"], "unresolved": n["unresolved"], "model": False})
        (folder / "history" / nid / f"{h}.md").write_text(f"{n['title']}\n{n['body']}\nlinks: {'; '.join(n['links'])}\n", encoding="utf-8")
    for store in STORES:  # the index node of each store
        knowgraph.put(folder, f"store.{store}", store.title(), "index", 2, "", f"The {store} store of this project.", "", [], by=by, via="script")
    q = checks(folder)
    version = {"n": len(versions) + 1, "stage": stage, "phase": phase, "by": by, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "settings": (plotsettings.get(ctx, project) or {}).get("version", 0) if not req.get("into") else 0,
               "manifest": manifest, "quality": q["counts"], "changes": changed, "warnings": warnings}
    versions.append(version)
    (folder / "versions.json").write_text(json.dumps(versions, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"folder": str(folder), "version": version["n"], "changes": changed, "quality": q["counts"], "nodes": len(nodes), "warnings": warnings}


def compare(folder: Path, a: int, b: int) -> dict:
    vs = {v["n"]: v for v in _read_versions(folder)}
    if a not in vs or b not in vs:
        raise ChakraError("not_found", "no such version")
    ma, mb = vs[a]["manifest"], vs[b]["manifest"]
    return {"from": a, "to": b, "added": sorted(set(mb) - set(ma)), "removed": sorted(set(ma) - set(mb)), "changed": sorted(i for i in set(ma) & set(mb) if ma[i] != mb[i]),
            "stages": [{"n": v["n"], "stage": v["stage"], "phase": v["phase"]} for n, v in sorted(vs.items()) if a < n <= b]}


# ---- ratings
def rate(folder: Path, settings: dict, rater: str, version: int, scope: str, dimension: str, value: float, reason: str) -> dict:
    lo, hi = settings["scale"]
    if dimension not in DIMENSIONS:
        raise ChakraError("validation_failed", f"dimension must be one of {', '.join(DIMENSIONS)}")
    if not lo <= value <= hi or int(value) != value:
        raise ChakraError("validation_failed", f"a rating is a whole number from {lo} to {hi}")
    if not reason.strip():
        raise ChakraError("validation_failed", "a rating needs a one-line reason")
    row = {"rater": rater, "version": version, "scope": scope, "dimension": dimension, "value": int(value), "reason": reason.strip()[:300], "settings": settings["version"], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    with (folder / "ratings.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def _ratings(folder: Path) -> list[dict]:
    f = folder / "ratings.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.is_file() else []


def combined(rows: list[dict], settings: dict) -> dict:
    """Per version, scope and dimension: the mean over the raters (the last rating of each rater counts), the spread, who rated, and whether there are enough raters."""
    last: dict[tuple, dict] = {}
    for r in rows:
        last[(r["version"], r["scope"], r["dimension"], r["rater"])] = r
    groups: dict[tuple, list[dict]] = {}
    for (v, s, d, _), r in last.items():
        groups.setdefault((v, s, d), []).append(r)
    t = settings["thresholds"]
    out = []
    for (v, s, d), rs in sorted(groups.items()):
        vals = [r["value"] for r in rs]
        senior = any(r["rater"] in settings["raters"]["always"] for r in rs)
        out.append({"version": v, "scope": s, "dimension": d, "mean": round(sum(vals) / len(vals), 2), "spread": max(vals) - min(vals), "raters": [r["rater"] for r in rs],
                    "enough": len(vals) >= t["minRaters"] and senior, "disagree": (max(vals) - min(vals)) >= t["ratersDisagree"]})
    return {"values": out}


def drops(versions: list[dict], values: list[dict], settings: dict) -> list[dict]:
    """The versions where a count rose or a combined rating fell by more than the thresholds, against the previous version in the same stage and, for a stage's first version, the last of the stage before."""
    t = settings["thresholds"]
    flags = []
    for i, v in enumerate(versions):
        if i == 0:
            continue
        prev = versions[i - 1]
        for k, now in v["quality"].items():
            was = prev["quality"].get(k, 0)
            if now - was >= t["countDrop"]:
                flags.append({"version": v["n"], "stage": v["stage"], "phase": v["phase"], "what": k, "from": was, "to": now, "major": now - was >= t["majorCountDrop"]})
    by = {(x["version"], x["scope"], x["dimension"]): x for x in values if x["enough"]}
    for (n, scope, dim), x in by.items():
        before = [y for (m, sc, d), y in by.items() if sc == scope and d == dim and m < n]
        if before:
            was = max(before, key=lambda y: y["version"])["mean"]
            if was - x["mean"] >= t["ratingDrop"]:
                v = next((v for v in versions if v["n"] == n), {})
                flags.append({"version": n, "stage": v.get("stage", ""), "phase": v.get("phase", ""), "what": f"{dim} rating ({scope})", "from": was, "to": x["mean"], "major": was - x["mean"] >= t["majorRatingDrop"]})
    return flags


def analytics(ctx, req: dict) -> dict:
    """`{projectId}`: everything the Analytics tab shows: the version line with its quality record, the combined ratings, the flagged drops and the latest checks."""
    project = records.text(req, "projectId", required=True)
    folder = Path(req["into"]) if req.get("into") else folder_of(ctx, project)
    try:
        settings = plotsettings.get(ctx, project) or plotsettings.DEFAULTS
    except Exception:  # a folder run for a trial has no project
        settings = plotsettings.DEFAULTS
    versions = _read_versions(folder)
    vals = combined(_ratings(folder), settings)["values"]
    return {"settings": settings, "versions": [{k: v.get(k) for k in ("n", "stage", "phase", "by", "at", "quality", "changes", "settings", "warnings")} for v in versions], "ratings": vals,
            "drops": drops(versions, vals, settings), "checks": checks(folder) if versions else None} | (extras(folder, versions, vals) if versions else {})


def compare_cmd(ctx, req: dict) -> dict:
    project = records.text(req, "projectId", required=True)
    return compare(Path(req["into"]) if req.get("into") else folder_of(ctx, project), int(req["a"]), int(req["b"]))


def rate_cmd(ctx, req: dict) -> dict:
    project = records.text(req, "projectId", required=True)
    settings = plotsettings.get(ctx, project) or plotsettings.DEFAULTS
    return rate(Path(req["into"]) if req.get("into") else folder_of(ctx, project), settings, records.text(req, "rater", required=True), int(req["version"]), str(req.get("scope") or "whole"),
                records.text(req, "dimension", required=True), float(req["value"]), str(req.get("reason") or ""))


COMMANDS = {("studio", "plot-store-build"): build, ("studio", "plot-store-analytics"): analytics, ("studio", "plot-store-compare"): compare_cmd, ("studio", "plot-store-rate"): rate_cmd}


# ---- reading, for the screens
def _links_of(text: str) -> list[tuple[str, str]]:
    last = next((ln for ln in reversed(text.splitlines()) if ln.startswith("links:")), "")
    return [tuple(x.strip().split(">", 1)) for x in last[6:].split(";") if ">" in x]  # type: ignore[misc]


def nodes_cmd(ctx, req: dict) -> dict:
    """`{projectId, store?}`: the nodes of the project's stores with their text and links in and out."""
    project = records.text(req, "projectId", required=True)
    folder = Path(req["into"]) if req.get("into") else folder_of(ctx, project)
    db = knowgraph.sync(folder)
    store = str(req.get("store") or "")
    rows = [dict(r) for r in db.execute("SELECT id, title, kind, summary, tags, sources, updated, by FROM node WHERE kind != 'index'" + (" AND tags = ?" if store else "") + " ORDER BY id", (store,) if store else ())]
    body = {r["id"]: r["body"] for r in db.execute("SELECT id, body FROM fts")}
    out_, in_ = {}, {}
    for r in db.execute("SELECT src, rel, dst FROM link"):
        out_.setdefault(r["src"], []).append({"rel": r["rel"], "id": r["dst"]})
        in_.setdefault(r["dst"], []).append({"rel": r["rel"], "id": r["src"]})
    return {"stores": list(STORES), "nodes": [{**r, "store": r["tags"], "stage": str(r["sources"]).removeprefix("stage:"), "body": body.get(r["id"], ""), "out": out_.get(r["id"], []), "in": in_.get(r["id"], [])} for r in rows]}


def graph(folder: Path, version: int | None = None, against: int | None = None) -> dict:
    """The nodes and links at a version, from its manifest and the kept texts. With `against`, each node says whether it was added or changed since that version; ids that were there and are gone are listed."""
    versions = {v["n"]: v for v in _read_versions(folder)}
    if not versions:
        return {"version": 0, "stores": list(STORES), "nodes": [], "edges": [], "removed": [], "versions": []}
    n = version if version in versions else max(versions)
    base = versions[against]["manifest"] if against in versions else None
    manifest = versions[n]["manifest"]
    nodes, edges = [], []
    for nid, h in manifest.items():
        f = folder / "history" / nid / f"{h}.md"
        text = f.read_text(encoding="utf-8") if f.is_file() else ""
        status = "same" if base is None else "added" if nid not in base else "changed" if base[nid] != h else "same"
        nodes.append({"id": nid, "store": nid.split(".", 1)[0], "title": (text.splitlines() or [nid])[0][:80], "status": status})
        edges += [{"from": nid, "to": d, "rel": r, "dead": d not in manifest} for r, d in _links_of(text)]
    return {"version": n, "against": against if base is not None else None, "stores": list(STORES), "nodes": nodes, "edges": edges, "removed": sorted(set(base or {}) - set(manifest)),
            "versions": [{"n": v["n"], "stage": v["stage"], "phase": v["phase"]} for v in versions.values()]}


def graph_cmd(ctx, req: dict) -> dict:
    project = records.text(req, "projectId", required=True)
    return graph(Path(req["into"]) if req.get("into") else folder_of(ctx, project), int(req["version"]) if req.get("version") else None, int(req["against"]) if req.get("against") else None)


def extras(folder: Path, versions: list[dict], values: list[dict]) -> dict:
    """More for the Analytics tab: nodes per store at each version (and how many changed), the change per stage, and the latest rating of every rater."""
    per_store, prev = [], {}
    for v in versions:
        m = v["manifest"]
        per_store.append({"n": v["n"], "stores": {s: sum(1 for i in m if i.startswith(s + ".")) for s in STORES},
                          "changed": {s: sum(1 for i, h in m.items() if i.startswith(s + ".") and prev.get(i) != h) for s in STORES}})
        prev = m
    stages: dict[str, dict] = {}
    for v in versions:
        s = stages.setdefault(v["stage"], {"stage": v["stage"], "first": v["n"], "quality0": sum(v["quality"].values()), "ratings0": None})
        s.update({"last": v["n"], "quality1": sum(v["quality"].values())})
    for s in stages.values():
        got = {d: [x["mean"] for x in values if x["scope"] == "whole" and x["dimension"] == d and s["first"] <= x["version"] <= s["last"] and x["enough"]] for d in DIMENSIONS}
        s["ratings"] = {d: round(xs[-1] - xs[0], 2) for d, xs in got.items() if len(xs) > 1}
        s["problemsChange"] = s["quality1"] - s["quality0"]
        s.pop("ratings0")
    last: dict[tuple, dict] = {}
    for r in _ratings(folder):
        last[(r["version"], r["scope"], r["dimension"], r["rater"])] = r
    return {"perStore": per_store, "stageChange": sorted(stages.values(), key=lambda s: (-s["problemsChange"], s["stage"])), "rawRatings": list(last.values())}


COMMANDS |= {("studio", "plot-store-nodes"): nodes_cmd, ("studio", "plot-store-graph"): graph_cmd}
