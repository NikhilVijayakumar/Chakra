"""The v2 knowledge graph of one plot project (spec `plot-v2-graph-foundation`). It sits beside the legacy `plotstores`, which it never touches: a v2 project
has its own folder `<studio root>/plotgraph/<project>/` with one SQLite file, so a legacy project keeps working as it is.

What is different from the legacy stores:
- a node has an id that never changes (`CHAR-001`); a changed name is added as an alias, not a second node;
- a node an accepted output no longer holds is marked removed in the new version (a tombstone) and stays in history;
- a version is a snapshot (node id -> content hash, edge ids, removed ids). A build makes a candidate; only `accept` moves the accepted pointer, in one
  transaction, after the checks found no failure. A build that changes nothing makes no version. A source that cannot be read keeps the last accepted version;
- the graph is a multigraph (several relations between one pair) and each analysis uses a projection filtered to the relations it needs;
- every node and edge has ledger rows: which artifact revision, section and hash it came from, and by what kind of evidence.

Nothing here calls a model. The section parser is the legacy one (`plotstores.parse`) until the template parser of `plot-v2-templates-and-domains` replaces it.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from hashlib import sha256
from pathlib import Path

import networkx as nx

from . import knowfiles, plotstores, plottemplates, records, studio
from .errors import ChakraError

# id prefix of each node kind; a kind not listed gets OBJ
PREFIX = {"character": "CHAR", "place": "PLACE", "event": "EVT", "chapter": "CH", "clue": "CLUE", "term": "TERM", "relationship": "REL", "mind": "PSY", "emotion": "EMO",
          "pacing": "PACE", "theme": "THEME", "subgenre": "SUB", "premise": "PREM", "stakes": "STK", "sequence": "SEQ", "beat": "BEAT", "step": "STEP", "crime": "CRIME", "genre": "GEN", "output": "OUT"}
# relation -> what it means; the vocabulary is data, a template bundle may add to it (change 3)
RELATIONS = {"MENTIONS": "names or uses", "ABOUT": "describes", "CAUSES": "is the cause of", "PRECEDES": "comes before in story time", "SETS_UP": "plants for a later payoff",
             "PAYS_OFF": "resolves what was planted", "REVEALS": "makes known", "BELONGS_TO": "is part of", "PARTICIPATES_IN": "takes part in", "LOCATED_AT": "happens at", "DEVELOPS": "carries forward", "EMBODIES": "is a person of",
             "USES": "makes use of", "EVIDENCES": "is evidence of", "LEARNS": "finds out", "INVOLVES": "involves", "CHANGES": "changes the state of", "ARC_IN": "has an arc stage in",
             "CARRIES": "shows (emphasis 0-3 in the edge qualifier `weight`)", "KNOWS": "knows (a fact, a secret, a person)",
             "OWNS": "has as a part of its own (a child entry: a milestone, a fact, a setup)", "SUPPORTS": "supports", "CHALLENGES": "challenges", "REALIZES": "realizes", "INFLUENCES": "influences",
             "CONTAINS": "is a place that holds", "DURING": "happens within the time of", "OVERLAPS": "overlaps in time", "SIMULTANEOUS_WITH": "happens at the same time as"}
# a field label -> (relation, the node holding the field is the source of the edge, store the named things are looked up in)
LABELS = {"cause": ("CAUSES", False, "plot"), "causes": ("CAUSES", False, "plot"), "origin": ("CAUSES", False, "plot"), "after": ("CAUSES", False, "plot"),
          "sets up": ("SETS_UP", True, "plot"), "pays off": ("PAYS_OFF", True, "plot"), "reveals": ("REVEALS", True, ""), "before": ("PRECEDES", True, "plot"),
          "chapter": ("BELONGS_TO", True, "plot"), "participants": ("PARTICIPATES_IN", False, "character"), "setting": ("LOCATED_AT", True, "setting"),
          "location": ("LOCATED_AT", True, "setting"), "develops": ("DEVELOPS", True, "intent"), "embodies": ("EMBODIES", True, "intent"), "events": ("BELONGS_TO", False, "plot"), "parent": ("CONTAINS", False, "setting")}
# labels of the layered bundle (spec `plot-v2-layered-knowledge`): read only from an entry that a stage template produced, so free text in a legacy output is never turned into links
LAYERED_LABELS = {"uses": ("USES", True, "technology"), "evidences": ("EVIDENCES", True, "crime"), "learns": ("LEARNS", True, "crime"), "interacts": ("INVOLVES", True, "relationship"),
                  "changes": ("CHANGES", True, ""), "arc": ("ARC_IN", False, "character"), "knows": ("KNOWS", True, "")}
WEIGHTED = ("carries", "CARRIES", "intent")  # `carries: Trust 2; Identity 3` -> one edge per name, the value as the qualifier `weight`
WEIGHT = re.compile(r"^(.+?)\s*[:=]?\s*([0-3])$")
NO_REF = ("start", "none", "unknown", "n/a", "na", "tbd", "-")
RENAMED = ("formerly", "previously", "aka", "also known as", "renamed from")
SCHEMA = """
CREATE TABLE IF NOT EXISTS node (id TEXT PRIMARY KEY, store TEXT NOT NULL, kind TEXT NOT NULL, locked INTEGER NOT NULL DEFAULT 0, derived_of TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS alias (store TEXT NOT NULL, key TEXT NOT NULL, node_id TEXT NOT NULL, title TEXT NOT NULL, PRIMARY KEY (store, key));
CREATE TABLE IF NOT EXISTS node_rev (node_id TEXT NOT NULL, hash TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, fields TEXT NOT NULL, stage TEXT NOT NULL, unresolved TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (node_id, hash));
CREATE TABLE IF NOT EXISTS edge (id TEXT PRIMARY KEY, src TEXT NOT NULL, rel TEXT NOT NULL, dst TEXT NOT NULL, qualifiers TEXT NOT NULL DEFAULT '{}', eff_from TEXT NOT NULL DEFAULT '', eff_to TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS version (n INTEGER PRIMARY KEY, state TEXT NOT NULL, stage TEXT NOT NULL, phase TEXT NOT NULL, author TEXT NOT NULL, at TEXT NOT NULL, manifest TEXT NOT NULL,
    quality TEXT NOT NULL DEFAULT '{}', changes TEXT NOT NULL DEFAULT '{}', warnings TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS pointer (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS link_model (edge_id TEXT PRIMARY KEY, src TEXT NOT NULL, rel TEXT NOT NULL, dst TEXT NOT NULL, reason TEXT NOT NULL, model TEXT NOT NULL, src_hash TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS score_model (node_id TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL, reason TEXT NOT NULL, model TEXT NOT NULL, src_hash TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (node_id, name));
CREATE TABLE IF NOT EXISTS failure (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, stage TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, version INTEGER NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL, path TEXT NOT NULL DEFAULT '',
    artifact TEXT NOT NULL, revision TEXT NOT NULL, artifact_hash TEXT NOT NULL, section_id TEXT NOT NULL, start_off INTEGER NOT NULL, end_off INTEGER NOT NULL, section_hash TEXT NOT NULL,
    evidence TEXT NOT NULL, inputs TEXT NOT NULL DEFAULT '[]', producer TEXT NOT NULL, at TEXT NOT NULL, stale INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ledger_target ON ledger (target_type, target_id);
CREATE INDEX IF NOT EXISTS ledger_artifact ON ledger (artifact, section_id);
"""
EVIDENCE = ("direct_extraction", "deterministic_derivation", "model_interpretation", "creative_proposal", "owner_provided")


def folder_of(ctx, project: str) -> Path:
    f = studio.studio_root(ctx) / "plotgraph" / plotstores._slug(project)
    (f / "nodes").mkdir(parents=True, exist_ok=True)
    return f


def open_db(folder: Path) -> sqlite3.Connection:
    db = sqlite3.connect(folder / "graph.sqlite", timeout=15)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    _reconcile(folder, db)
    return db


def _ptr(db, key: str, default: str = "") -> str:
    r = db.execute("SELECT value FROM pointer WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def _reconcile(folder: Path, db: sqlite3.Connection) -> None:
    """After a crash: a candidate left by an interrupted build is harmless (it is only a row and never the pointer); the Markdown mirror is rewritten when it is not the accepted version's."""
    accepted = int(_ptr(db, "accepted", "0"))
    if accepted and _mirror_version(folder) != accepted:
        _write_mirror(folder, db, accepted)


def _slug(x: str) -> str:
    return plotstores._slug(x)


def _key(kind: str, name: str) -> str:
    return _slug(name.split(" - ")[0] if kind in ("place", "event") else name)


def _next_id(db, kind: str, taken: dict[str, int]) -> str:
    p = PREFIX.get(kind, "OBJ")
    if p not in taken:
        rows = db.execute("SELECT id FROM node WHERE id LIKE ?", (p + "-%",)).fetchall()
        taken[p] = max([int(r[0].rsplit("-", 1)[1]) for r in rows if r[0].rsplit("-", 1)[1].isdigit()] or [0])
    taken[p] += 1
    return f"{p}-{taken[p]:03d}"


def _hash(*parts) -> str:
    return sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ---- reading a source
def _sections(text: str) -> dict[str, tuple[int, int, str]]:
    """Heading line text -> (start, end, level-path id) of its section in `text`, so a node can name the exact range it came from."""
    heads = [(m.start(), len(m[1]), m[2].strip()) for m in re.finditer(r"(?m)^(#{1,6})\s+(.+?)\s*$", text)]
    out: dict[str, tuple[int, int, str]] = {}
    for i, (pos, level, title) in enumerate(heads):
        end = next((p for p, lv, _ in heads[i + 1:] if lv <= level), len(text))
        out.setdefault(title, (pos, end, _slug(title)))
    return out


def _merged(entries: list[dict]) -> list[dict]:
    """The same entry written by several steps (one chapter by its plan, hook and detail) is one entry: its fields are put together, a later step's value wins, and it names the file of the last step."""
    out: dict = {}
    for e in entries:
        key = (e["stage"], e["section"], e["name"].lower()) if e.get("section") else id(e)
        if key in out:
            m = out[key]
            m["fields"] = {**m["fields"], **{k: v for k, v in e["fields"].items() if str(v).strip()}}
            m["items"] = {**m["items"], **e["items"]}
            m.update({k: e[k] for k in ("artifact", "artifact_hash", "span", "section_hash")})
        else:
            out[key] = dict(e)
    return list(out.values())


def read_entries(documents: list[dict]) -> tuple[list[dict], list[str]]:
    """Entries of every document with the range each came from. A document that yields none is a failure, not a node."""
    entries, failures = [], []
    for d in documents:
        text = d["text"]
        spans = _sections(text)
        got = 0
        if d.get("contract"):  # read by the stage's template: its problems are named exactly and block the build (`problems`)
            parsed = plottemplates.parse_stage(text, d["contract"]["template"], d["contract"]["refSyntax"], d.get("step", ""))
            for e in parsed["entries"]:
                span = spans.get(e["heading"]) or (0, len(text), _slug(e["name"]))
                sec = next((s for s in d["contract"]["template"]["sections"] if s["id"] == e.get("section")), None)
                refs = [{"label": fn, "ref": f["ref"], "list": f["type"] == "reflist"} for fn, f in ((sec or {}).get("fields") or {}).items() if f["type"] in ("ref", "reflist")]  # what the template says is a reference
                entries.append({**e, "refFields": refs, "stage": d["stage"], "artifact": d.get("artifact") or d["stage"], "revision": str(d.get("revision") or d["contract"].get("revision", "")),
                                "owner": bool(d.get("owner")), "artifact_hash": _hash(text), "span": span, "section_hash": _hash(text[span[0]:span[1]])})
            continue
        for e in plotstores.parse(text):
            route = plotstores._route(e["path"]) or plotstores._route([e["name"]])
            if not route:
                continue
            span = spans.get(e["name"]) or (0, len(text), _slug(e["name"]))
            entries.append({**e, "store": route[0], "kind": route[1], "stage": d["stage"], "artifact": d.get("artifact") or d["stage"], "revision": str(d.get("revision") or ""),
                            "owner": bool(d.get("owner")), "artifact_hash": _hash(text), "span": span, "section_hash": _hash(text[span[0]:span[1]])})
            got += 1
        if not got and text.strip():
            failures.append(f"{d['stage']}: no entry could be read")
    by_stage: dict[str, list[dict]] = {}
    for e in problems(documents):
        by_stage.setdefault(next((d["stage"] for d in documents if d.get("taskId") == e["taskId"]), documents[0]["stage"] if documents else ""), []).append(e)
    failures += [f"{stage}: " + plottemplates.correction_request(errs) for stage, errs in by_stage.items()]
    return _merged(entries), failures


def problems(documents: list[dict]) -> list[dict]:
    """What is wrong with a stage's documents against its template, one dict for each: `{taskId, section, entity, field, message}`. A stage written in several steps (a chapter has a plan, a hook and a
    detail) is several documents about the same entries: each document is checked for the fields of its own step, then the entries are put together and a required field that no document has is reported
    against the document of the step that writes it. A count that is wrong for the stage as a whole has no `taskId`."""
    out, seen, entities, by_step = [], {}, {}, {}
    for d in documents:
        c = d.get("contract")
        if not c:
            continue
        parsed = plottemplates.parse_stage(d["text"], c["template"], c["refSyntax"], d.get("step", ""))
        seen.setdefault(d["stage"], c["template"])
        by_step[(d["stage"], d.get("step", ""))] = d
        for e in parsed["entries"]:
            slot = entities.setdefault((d["stage"], e["section"], e["name"].lower()), {"name": e["name"], "fields": {}, "docs": []})
            slot["fields"].update({k: v for k, v in e["fields"].items() if str(v).strip()})
            slot["docs"].append(d)
        out += [{**e, "taskId": d.get("taskId", "")} for e in parsed["errors"] if e["entity"] or e["field"] or not e["section"] or " entries; found " not in e["message"]]
        if not parsed["entries"] and not parsed["errors"] and d["text"].strip():
            out.append({"section": "", "entity": "", "field": "", "value": "", "message": "no section of the template could be read", "taskId": d.get("taskId", "")})
    said = {(e["taskId"], e["section"], e["entity"].lower(), e["field"]) for e in out}
    for (stage, sec_id, _), slot in entities.items():
        sec = next(s for s in seen[stage]["sections"] if s["id"] == sec_id)
        for fname, f in sec["fields"].items():
            if f["state"] != "required" or f.get("by") or not f.get("step") or plottemplates._present(slot["fields"], fname):
                continue
            owner = by_step.get((stage, f["step"])) or slot["docs"][-1]
            if (owner.get("taskId", ""), sec_id, slot["name"].lower(), fname) not in said:
                out.append({"section": sec_id, "entity": slot["name"], "field": fname, "value": "", "message": f"{fname} is required (the {f['step']} step writes it)", "taskId": owner.get("taskId", "")})
    for stage, template in seen.items():
        for sec in (s for s in template["sections"] if not s.get("parent")):
            lo, _, hi = str(sec.get("cardinality", "0..n")).partition("..")
            n = len({k[2] for k in entities if k[0] == stage and k[1] == sec["id"]})
            if n < int(lo) or (hi != "n" and n > int(hi)):
                out.append({"section": sec["id"], "entity": "", "field": "", "value": str(n), "message": f"{sec['id']} needs {sec.get('cardinality')} entries; found {n}", "taskId": ""})
    return out


# ---- the build
def _late(ctx, db, project: str, manifest: dict, have: set[str]) -> list[dict]:
    """A reference an earlier stage left open (a character the Bible has not written yet) is looked for again after every build: found, it becomes an edge and leaves the node's unresolved list.
    The field's relation and kind come from the template of the node's own (store, kind); only reference fields are looked at."""
    from . import plottemplates

    secs: dict[tuple[str, str], dict] = {}
    try:
        rows = plottemplates._plot_rows(ctx, project)  # the versions the project pinned
    except sqlite3.OperationalError:  # a context with no project documents (a script): the newest
        rows = plottemplates._plot_rows(ctx, None)
    for r in rows:
        for sec in r["data"]["sections"]:
            secs.setdefault((sec["store"], sec["kind"]), sec)
    out: list[dict] = []
    for nid, h in list(manifest["nodes"].items()):
        rev = db.execute("SELECT title, body, fields, stage, unresolved FROM node_rev WHERE node_id=? AND hash=?", (nid, h)).fetchone()
        open_ = json.loads(rev["unresolved"]) if rev else []
        if not open_:
            continue
        k = db.execute("SELECT store, kind FROM node WHERE id=?", (nid,)).fetchone()
        sec = secs.get((k["store"], k["kind"])) if k else None
        left = []
        for item in open_:
            label, _, ref = item.partition(": ")
            spec = next((f for n, f in (sec or {}).get("fields", {}).items() if n.lower() == label.lower()), None)
            hit = _find_late(db, ref, spec["ref"]) if spec and spec.get("type") in ("ref", "reflist") else None
            if not hit or hit == nid:
                left.append(item)
                continue
            rel, me_is_src = (LABELS.get(label.lower()) or LAYERED_LABELS.get(label.lower()) or (re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_").upper(), True))[:2]
            src, dst = (nid, hit) if me_is_src else (hit, nid)
            eid = _hash(src, rel, dst, {})
            if eid not in have:
                out.append({"id": eid, "src": src, "rel": rel, "dst": dst, "qualifiers": {}})
                have.add(eid)
        if len(left) != len(open_):
            fields = json.loads(rev["fields"])
            nh = _hash(rev["title"], rev["body"], fields, rev["stage"], sorted(left))
            db.execute("INSERT OR IGNORE INTO node_rev (node_id, hash, title, body, fields, stage, unresolved) VALUES (?,?,?,?,?,?,?)", (nid, nh, rev["title"], rev["body"], rev["fields"], rev["stage"], json.dumps(sorted(left))))
            manifest["nodes"][nid] = nh
    return out


def _find_late(db, text: str, want: str) -> str | None:
    key = _slug(text if "#" in text else text.split(" - ")[0])
    rows = db.execute("SELECT node_id FROM alias WHERE key=? OR key LIKE ?", (key, key + "-%")).fetchall()
    fits = [r[0] for r in rows if (lambda kd: not want or want == "entity" or want in (kd[0], kd[1]))(tuple(db.execute("SELECT store, kind FROM node WHERE id=?", (r[0],)).fetchone() or ("", "")))]
    return fits[0] if len(set(fits)) == 1 or (fits and "#" not in text) else None


GENRE = "Psychological Thriller"  # the one genre of the one workflow; written by the app, never by a model (owner, 2026-12-24)


def _ensure_genre(db, manifest: dict, taken: dict[str, int]) -> None:
    """The genre is the first node of every project's graph, put there by the app: later stages weight it in `carries` and the genre analysis reads it."""
    if any(db.execute("SELECT 1 FROM node WHERE id=? AND kind='genre'", (nid,)).fetchone() for nid in manifest["nodes"]):
        return
    row = db.execute("SELECT id FROM node WHERE kind='genre' LIMIT 1").fetchone()
    nid = row[0] if row else _next_id(db, "genre", taken)
    if not row:
        db.execute("INSERT INTO node (id, store, kind, locked, derived_of, created) VALUES (?,?,?,?,?,?)", (nid, "intent", "genre", 0, "", int(time.time())))
    fields = {"statement": f"The primary genre of the project is {GENRE}."}
    body = "\n".join(f"{k}: {v}" for k, v in fields.items())
    h = _hash(GENRE, body, fields, "Project", [])
    db.execute("INSERT OR IGNORE INTO node_rev (node_id, hash, title, body, fields, stage, unresolved) VALUES (?,?,?,?,?,?,?)", (nid, h, GENRE, body, json.dumps(fields), "Project", "[]"))
    db.execute("INSERT OR IGNORE INTO alias (store, key, node_id, title) VALUES (?,?,?,?)", ("intent", _slug(GENRE), nid, GENRE))
    manifest["nodes"][nid] = h
    if nid in manifest["removed"]:
        manifest["removed"].remove(nid)


def build(ctx, req: dict) -> dict:
    """`{projectId, stage, phase, documents: [{stage, text, artifact?, revision?, owner?}], accept?, into?}`. Returns the new candidate (or accepted) version, or says nothing changed or the build was blocked."""
    by, _ = knowfiles._author(req)
    project = records.text(req, "projectId", required=True)
    stage = records.text(req, "stage", required=True)
    phase = str(req.get("phase") or "implementation")
    docs = [{"stage": d.get("stage") or stage, **d} for d in (req.get("documents") or [])]
    if not docs:
        raise ChakraError("validation_failed", "give at least one document {stage, text}")
    folder = Path(req["into"]) if req.get("into") else folder_of(ctx, project)
    (folder / "nodes").mkdir(parents=True, exist_ok=True)
    db = open_db(folder)
    entries, failures = read_entries(docs)
    if failures:  # keep the last accepted version, say why, and publish nothing
        with db:
            db.executemany("INSERT INTO failure (at, stage, reason) VALUES (?,?,?)", [(_now(), stage, f) for f in failures])
        return {"folder": str(folder), "blocked": True, "failures": failures, "version": int(_ptr(db, "accepted", "0")) or None}
    head = db.execute("SELECT n, manifest FROM version WHERE state IN ('candidate','accepted') ORDER BY n DESC LIMIT 1").fetchone()
    base = json.loads(head["manifest"]) if head else {"nodes": {}, "edges": [], "removed": []}
    taken: dict[str, int] = {}
    warnings: list[str] = []
    with db:  # one transaction: all of the candidate, or none
        manifest = {"nodes": dict(base["nodes"]), "edges": [], "removed": list(base["removed"])}
        _ensure_genre(db, manifest, taken)  # first, so a `carries` line can name it
        nodes, ids = _nodes(db, entries, taken)
        edges, unresolved = _edges(db, entries, ids)
        written = set(ids.values())
        for nid, n in nodes.items():
            h = _hash(n["title"], n["body"], n["fields"], n["stage"], sorted(unresolved.get(nid, [])))
            db.execute("INSERT OR IGNORE INTO node_rev (node_id, hash, title, body, fields, stage, unresolved) VALUES (?,?,?,?,?,?,?)",
                       (nid, h, n["title"], n["body"], json.dumps(n["fields"], ensure_ascii=False), n["stage"], json.dumps(sorted(unresolved.get(nid, [])))))
            manifest["nodes"][nid] = h
            if nid in manifest["removed"]:
                manifest["removed"].remove(nid)
        gone = [nid for nid, h in base["nodes"].items() if nid not in written and _stage_of(db, nid, h) == stage and nid not in base["removed"]]
        for nid in gone:  # an output that no longer holds an entity: a tombstone, with its history kept
            manifest["removed"].append(nid)
            manifest["nodes"].pop(nid, None)
        edges += _late(ctx, db, project, manifest, {e["id"] for e in edges})  # what an earlier stage could not name yet, named now that this stage exists
        keep = [e for e in base["edges"] if not _edge_of(db, e, set(written) | set(gone)) ]
        for e in edges:
            db.execute("INSERT OR IGNORE INTO edge (id, src, rel, dst, qualifiers, eff_from, eff_to) VALUES (?,?,?,?,?,?,?)", (e["id"], e["src"], e["rel"], e["dst"], json.dumps(e["qualifiers"]), e["qualifiers"].get("valid from", ""), e["qualifiers"].get("valid until", "")))
        kept = {r["edge_id"] for r in db.execute("SELECT edge_id, src, dst, src_hash FROM link_model") if manifest["nodes"].get(r["src"]) == r["src_hash"] and r["dst"] in manifest["nodes"]}  # a model's link stays while the text it was made from is unchanged
        manifest["edges"] = sorted({*keep, *kept, *(e["id"] for e in edges)})
        manifest["edges"] = [e for e in manifest["edges"] if _live_edge(db, e, manifest)]
        manifest["removed"] = sorted(set(manifest["removed"]))
        if head and manifest == base:  # nothing changed: no version
            return {"folder": str(folder), "changed": False, "version": head["n"]}
        n = (db.execute("SELECT MAX(n) FROM version").fetchone()[0] or 0) + 1
        before = base["nodes"]
        changes = {"added": sum(1 for i in manifest["nodes"] if i not in before), "changed": sum(1 for i, h in manifest["nodes"].items() if i in before and before[i] != h),
                   "removed": len(gone), "edges": len(manifest["edges"])}
        g = _graph(db, manifest)
        q = _checks(g)
        db.execute("INSERT INTO version (n, state, stage, phase, author, at, manifest, quality, changes, warnings) VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (n, "candidate", stage, phase, by, _now(), json.dumps(manifest), json.dumps(q["counts"]), json.dumps(changes), json.dumps(warnings)))
        _ledger(db, n, entries, ids, edges, by)
    out = {"folder": str(folder), "version": n, "state": "candidate", "changes": changes, "quality": q["counts"], "warnings": warnings}
    if req.get("accept"):
        out |= accept(ctx, {"projectId": project, "version": n, "into": str(folder)})
    return out


def add_model_links(folder: Path, links: list[dict], stage: str, by: str, scores: list[dict] = ()) -> dict:
    """Publish links a model proposed and `plotenrich` checked as one new candidate version: `{src, rel, dst, reason, model, weight?}`. They are stored with the model, its reason and the hash of the text they were
    made from (`link_model`), so a rebuild keeps them only while that text is unchanged, and the ledger says `model_interpretation`. Nothing else in the graph changes."""
    db = open_db(folder)
    head = db.execute("SELECT n, manifest FROM version WHERE state IN ('candidate','accepted') ORDER BY n DESC LIMIT 1").fetchone()
    if not head:
        raise ChakraError("not_found", "there is no graph to add links to yet")
    base = json.loads(head["manifest"])
    edges, new = set(base["edges"]), []
    with db:
        for l in links:
            q = {"source": "model", "reason": l["reason"], **({"weight": l["weight"]} if l.get("weight") is not None else {})}
            eid = _hash(l["src"], l["rel"], l["dst"], q)
            if eid in edges or l["src"] not in base["nodes"] or l["dst"] not in base["nodes"]:
                continue
            db.execute("INSERT OR IGNORE INTO edge (id, src, rel, dst, qualifiers, eff_from, eff_to) VALUES (?,?,?,?,?,?,?)", (eid, l["src"], l["rel"], l["dst"], json.dumps(q), "", ""))
            db.execute("INSERT OR REPLACE INTO link_model (edge_id, src, rel, dst, reason, model, src_hash, at) VALUES (?,?,?,?,?,?,?,?)", (eid, l["src"], l["rel"], l["dst"], l["reason"], l.get("model", ""), base["nodes"][l["src"]], _now()))
            edges.add(eid)
            new.append((eid, l))
        scored = 0
        for s in scores:
            if s["id"] not in base["nodes"]:
                continue
            scored += db.execute("INSERT INTO score_model (node_id, name, value, reason, model, src_hash, at) VALUES (?,?,?,?,?,?,?) ON CONFLICT (node_id, name) DO UPDATE SET value=excluded.value, reason=excluded.reason, "
                                 "model=excluded.model, src_hash=excluded.src_hash, at=excluded.at WHERE value<>excluded.value OR src_hash<>excluded.src_hash", (s["id"], s["name"], str(s["value"]), s["reason"], s.get("model", ""), base["nodes"][s["id"]], _now())).rowcount
        if not new and not scored:
            return {"changed": False, "version": head["n"], "added": 0}
        manifest = {**base, "edges": sorted(edges)}
        n = (db.execute("SELECT MAX(n) FROM version").fetchone()[0] or 0) + 1
        changes = {"added": 0, "changed": 0, "removed": 0, "edges": len(manifest["edges"]), "links": len(new)}
        q = _checks(_graph(db, manifest))
        db.execute("INSERT INTO version (n, state, stage, phase, author, at, manifest, quality, changes, warnings) VALUES (?,?,?,?,?,?,?,?,?,?)", (n, "candidate", stage, "enrichment", by, _now(), json.dumps(manifest), json.dumps(q["counts"]), json.dumps(changes), "[]"))
        for eid, l in new:
            src = db.execute("SELECT * FROM ledger WHERE target_type='node' AND target_id=? ORDER BY id DESC LIMIT 1", (l["src"],)).fetchone()
            if src:
                db.execute("INSERT INTO ledger (version, target_type, target_id, path, artifact, revision, artifact_hash, section_id, start_off, end_off, section_hash, evidence, inputs, producer, at, stale) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (n, "edge", eid, l["rel"], src["artifact"], src["revision"], src["artifact_hash"], src["section_id"], src["start_off"], src["end_off"], src["section_hash"], "model_interpretation", json.dumps([l["reason"]], ensure_ascii=False), l.get("model") or "model", _now(), 0))
    return {"changed": True, "version": n, "added": len(new), "changes": changes, "quality": q["counts"]}


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _stage_of(db, nid: str, h: str) -> str:
    r = db.execute("SELECT stage FROM node_rev WHERE node_id=? AND hash=?", (nid, h)).fetchone()
    return r[0] if r else ""


def _edge_of(db, eid: str, touched: set[str]) -> bool:
    """True when the edge starts at a node this build rewrote or removed: the build writes that node's edges afresh."""
    r = db.execute("SELECT src FROM edge WHERE id=?", (eid,)).fetchone()
    return bool(r) and r[0] in touched


def _live_edge(db, eid: str, manifest: dict) -> bool:
    r = db.execute("SELECT src, dst FROM edge WHERE id=?", (eid,)).fetchone()
    return bool(r) and r[0] in manifest["nodes"] and r[1] in manifest["nodes"]


def _match(db, store: str, kind: str, name: str, fields: dict) -> str | None:
    """The id an entry already has: a given `id:` field, else its name, else a name it says it replaces (`formerly:`)."""
    given = (fields.get("id") or "").strip().upper()
    if given and db.execute("SELECT 1 FROM node WHERE id=?", (given,)).fetchone():
        return given
    keys = [_key(kind, name)]
    for lab in RENAMED:
        keys += [_key(kind, x) for x in re.split(r"[;,]", fields.get(lab, "")) if x.strip()]
    for k in keys:
        r = db.execute("SELECT node_id FROM alias WHERE store=? AND key=?", (store, k)).fetchone()
        if r:
            return r[0]
    return None


def _nodes(db, entries: list[dict], taken: dict[str, int]) -> tuple[dict[str, dict], dict[tuple, str]]:
    """Give every entry its id (kept when it is a known entity, new otherwise); returns the node contents and (store, name key) -> id."""
    nodes: dict[str, dict] = {}
    ids: dict[tuple, str] = {}
    parents: dict[tuple, str] = {}  # (section, parent name) -> node id: the children written under it take their id from it
    for e in entries:
        if e.get("link"):
            continue  # a link is an edge (made in `_edges`), not a node
        store, kind, name = e["store"], e["kind"], e["name"]
        pid = parents.get((e["parentSection"], e["parent"].lower())) if e.get("parent") else None
        if pid:  # a child: its id is its parent's id and its own identifier, so it keeps its id for as long as the parent does
            nid = f"{pid}.{e['childId'].upper()}"
            if not db.execute("SELECT 1 FROM node WHERE id=?", (nid,)).fetchone():
                db.execute("INSERT INTO node (id, store, kind, locked, created) VALUES (?,?,?,?,?)", (nid, store, kind, int(e["owner"]), int(time.time())))
        else:
            nid = _match(db, store, kind, name, e["fields"])
            if nid is None:
                nid = _next_id(db, kind, taken)
                db.execute("INSERT INTO node (id, store, kind, locked, created) VALUES (?,?,?,?,?)", (nid, store, kind, int(e["owner"]), int(time.time())))
        if e.get("section") and not e.get("parent"):
            parents[(e["section"], name.lower())] = nid
        body = "\n".join([*(f"{k}: {v}" for k, v in e["fields"].items()), *((f"{k}:\n" if k != "text" else "") + "\n".join(f"- {i}" for i in v) for k, v in e["items"].items())]) or e.get("line", "")
        locked = db.execute("SELECT locked FROM node WHERE id=?", (nid,)).fetchone()[0]
        if locked and not e["owner"] and nid in _current(db):  # the owner's text stays as supplied: later output adds a derived field, it does not replace
            old = _current(db)[nid]
            nodes[nid] = {**old, "fields": {**old["fields"], "derived": body[:2000]}}
        else:
            nodes[nid] = {"store": store, "kind": kind, "title": name[:160], "body": body, "fields": {**e["fields"], **{f"list:{k}": v for k, v in e["items"].items()}}, "stage": e["stage"]}
        for k in {_key(kind, name), *(_key(kind, x) for lab in RENAMED for x in re.split(r"[;,]", e["fields"].get(lab, "")) if x.strip())}:
            db.execute("INSERT OR REPLACE INTO alias (store, key, node_id, title) VALUES (?,?,?,?)", (store, k, nid, name))
        ids[(store, _key(kind, name))] = nid
        if pid:  # a child has no derived emotion or pace of its own
            nodes[nid]["fields"] = {**nodes[nid]["fields"], "parent": pid, "childId": e["childId"]}
            continue
        for lab in ("emotion", "feels", "mood"):  # derived nodes, as in the legacy stores
            if e["fields"].get(lab) or (lab == "emotion" and (e["items"].get("arc") or e["fields"].get("emotion level"))):
                dk = _slug("emotion of " + name)
                did = _derived(db, "emotion", "emotion", dk, f"Emotion of {name}"[:160], nid, taken)
                declared = {k: e["fields"][k] for k in ("emotion level",) if e["fields"].get(k)}  # a declared value (1-5), kept apart from any later rating
                nodes[did] = {"store": "emotion", "kind": "emotion", "title": f"Emotion of {name}"[:160], "body": e["fields"].get(lab, "") or "\n".join(e["items"].get("arc", [])) or f"level {declared.get('emotion level', '')}", "fields": declared, "stage": e["stage"]}
                ids[("emotion", dk)] = did
                break
        if kind in ("event", "chapter") and e["fields"].get("intensity") and e.get("section"):  # a declared pace (1-5) and tension (1-5) on a chapter or event of a template
            dk = _slug("pace of " + name.split(" - ")[0])
            did = _derived(db, "pacing", "pacing", dk, f"Pace of {name}"[:160], nid, taken)
            declared = {k: e["fields"][k] for k in ("intensity", "tension") if e["fields"].get(k)}
            nodes[did] = {"store": "pacing", "kind": "pacing", "title": f"Pace of {name}"[:160], "fields": declared, "stage": e["stage"], "body": "\n".join(f"{k}: {v}" for k, v in declared.items())}
            ids[("pacing", dk)] = did
        elif kind == "event":
            dk = _slug("pace of " + name.split(" - ")[0])
            did = _derived(db, "pacing", "pacing", dk, f"Pace of {name}"[:160], nid, taken)
            nodes[did] = {"store": "pacing", "kind": "pacing", "title": f"Pace of {name}"[:160], "fields": {k: e["fields"].get(k, "") for k in ("order", "reveal", "clue", "hook")}, "stage": e["stage"],
                          "body": "\n".join(f"{k}: {e['fields'][k]}" for k in ("order", "chapter", "reveal", "clue", "hook", "effect", "cause") if e["fields"].get(k)) or "no structure fields"}
            ids[("pacing", dk)] = did
    return nodes, ids


def _derived(db, store: str, kind: str, key: str, title: str, parent: str, taken: dict[str, int]) -> str:
    r = db.execute("SELECT node_id FROM alias WHERE store=? AND key=?", (store, key)).fetchone()
    if r:
        return r[0]
    nid = _next_id(db, kind, taken)
    db.execute("INSERT INTO node (id, store, kind, derived_of, created) VALUES (?,?,?,?,?)", (nid, store, kind, parent, int(time.time())))
    db.execute("INSERT INTO alias (store, key, node_id, title) VALUES (?,?,?,?)", (store, key, nid, title))
    return nid


def _current(db) -> dict[str, dict]:
    head = db.execute("SELECT manifest FROM version WHERE state IN ('candidate','accepted') ORDER BY n DESC LIMIT 1").fetchone()
    if not head:
        return {}
    out = {}
    for nid, h in json.loads(head[0])["nodes"].items():
        r = db.execute("SELECT * FROM node_rev WHERE node_id=? AND hash=?", (nid, h)).fetchone()
        n = db.execute("SELECT store, kind FROM node WHERE id=?", (nid,)).fetchone()
        out[nid] = {"store": n["store"], "kind": n["kind"], "title": r["title"], "body": r["body"], "fields": json.loads(r["fields"]), "stage": r["stage"]}
    return out


def _edges(db, entries: list[dict], ids: dict[tuple, str]) -> tuple[list[dict], dict[str, list[str]]]:
    """Edges of the entries: named things become MENTIONS, and a labelled field (`cause:`, `sets up:`, `chapter:` ...) becomes its relation. A name that is not there is listed on the node, not made an edge."""
    names = {k[1]: nid for k, nid in ids.items() if k[0] in ("character", "setting", "crime", "technology") and "." not in nid}  # a child is reached by its reference, not by a mention
    edges: dict[str, dict] = {}
    unresolved: dict[str, list[str]] = {}

    def add(src: str, rel: str, dst: str, **q) -> None:
        if src != dst:
            eid = _hash(src, rel, dst, q)
            edges[eid] = {"id": eid, "src": src, "rel": rel, "dst": dst, "qualifiers": q}

    pid_of = {(e["section"], e["name"].lower()): ids[(e["store"], _key(e["kind"], e["name"]))] for e in entries if e.get("section") and not e.get("parent") and not e.get("link")}
    handled = {*LABELS, *LAYERED_LABELS, WEIGHTED[0]}  # the fields the tables know keep the relation they have; every other reference field the template declares is read from its type

    def kind_of(nid: str) -> tuple[str, str]:
        r = db.execute("SELECT store, kind FROM node WHERE id=?", (nid,)).fetchone()
        return (r[0], r[1]) if r else ("", "")

    def find(text: str, want: str) -> str | None:
        """The node a reference names: a name, or `Parent#Id` for a child; `want` is the kind the template declares (a store, or a child kind such as milestone)."""
        key = _slug(text if "#" in text else text.split(" - ")[0])  # a child reference is matched whole: `Ch1 - Open#B1` is not `Ch1`
        fits = lambda nid: not want or want == "entity" or want in kind_of(nid)  # noqa: E731  (`entity`: an entry of any store, such as whatever a state change changes)
        for hit in ([nid for (s, k), nid in ids.items() if k == key and fits(nid)], [nid for (s, k), nid in ids.items() if k.startswith(key + "-") and fits(nid)],
                    [r[0] for r in db.execute("SELECT node_id FROM alias WHERE key=?", (key,)).fetchall() if fits(r[0])]):
            if hit:
                if "#" in text and len(set(hit)) > 1:
                    return None  # `Anna#M2` names a milestone of the character and of the psychology entry: ambiguous, so it is listed as unresolved, never guessed
                return hit[0]
        return None

    def rel_of(label: str) -> str:
        return re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_").upper()

    for e in entries:
        if e.get("link"):  # one edge: the parent is the source, `to` the exact target, `type` the relation, every other field says why
            f = e["fields"]
            owner = pid_of.get((e["parentSection"], e["parent"].lower()))
            src = owner
            if f.get("from", "").strip():  # the link starts at a milestone the entry owns, not at the entry: `M3`, or `Anna#M3`
                raw = f["from"].strip()
                src = find(raw if "#" in raw else f"{e['parent']}#{raw}", next((r["ref"] for r in e.get("refFields") or [] if r["label"] == "from"), ""))
                if not src and owner:
                    unresolved.setdefault(owner, []).append(f"from: {raw}")
                    continue
            want = next((r["ref"] for r in e.get("refFields") or [] if r["label"] == "to"), "")
            dst = find(f.get("to", "").strip(), want) if f.get("to", "").strip() else None
            if src and dst:
                add(src, rel_of(f.get("type", "") or "refers to"), dst, **{k: v for k, v in f.items() if k not in ("to", "type", "from") and v.strip()}, link=e["childId"])
            elif src:
                unresolved.setdefault(src, []).append(f"to: {f.get('to', '')}")
            continue
        me = ids[(e["store"], _key(e["kind"], e["name"]))]
        f = e["fields"]
        if e.get("parent"):
            owner = pid_of.get((e["parentSection"], e["parent"].lower()))
            if owner:
                add(owner, "OWNS", me)
        for rf in e.get("refFields") or []:  # a reference field the template declares, whatever its label
            if rf["label"] in handled:
                continue
            value = f.get(rf["label"], "") or "; ".join(e["items"].get(rf["label"], []))
            for ref in ([x.strip() for x in value.split(";") if x.strip()] if rf["list"] else [value.strip()]):  # a name may hold a comma or "and": only `;` separates
                if not ref or ref.lower() in NO_REF:
                    continue
                hit = find(ref, rf["ref"])
                if hit:
                    add(me, rel_of(rf["label"]), hit)
                else:
                    unresolved.setdefault(me, []).append(f"{rf['label']}: {ref}")
        if e["store"] not in ("emotion", "pacing"):
            text = " ".join([f.get("participants", ""), f.get("operator", ""), f.get("setting", ""), f.get("evidence", ""), f.get("clues", ""), f.get("terms", ""), f.get("technology", ""), f.get("with", "")])
            low = text.lower()
            for name, nid in names.items():
                if len(name) > 2 and re.search(r"\b" + re.escape(name.replace("-", " ")) + r"\b", low):
                    add(me, "MENTIONS", nid)
        if e.get("section"):  # read by a template: its extra labels count
            label, rel, store = WEIGHTED
            for part in [x.strip() for x in re.split(r"[;,]", f.get(label, "")) if x.strip()]:
                m = WEIGHT.match(part)
                name, weight = (m[1], int(m[2])) if m else (part, None)
                hit = _alias_id(db, store, _slug(name)) or next((nid for (s_, k), nid in ids.items() if s_ == store and k == _slug(name)), None)
                if hit and weight is not None:
                    add(me, rel, hit, weight=weight)
                else:
                    unresolved.setdefault(me, []).append(f"{label}: {part}")
        for label, (rel, me_is_src, store) in {**LABELS, **(LAYERED_LABELS if e.get("section") else {})}.items():
            value = f.get(label, "")
            if e.get("section") and "refFields" in e and label not in {r["label"] for r in e["refFields"] or []}:
                continue  # a template-made entry: a field the template declares as text (the premise's `setting`) is text, never a list of names
            for ref in [x.strip() for x in re.split(r"[;,]|\band\b", value) if x.strip() and x.strip().lower() not in NO_REF]:  # "start" or "none" says there is nothing to refer to
                key = _slug(ref.split(" - ")[0])
                decl = next((r["ref"] for r in e.get("refFields") or [] if r["label"] == label), "") if e.get("section") else ""
                hit = find(ref, decl) if decl else (next((nid for (s, k), nid in ids.items() if (k == key or k.startswith(key + "-")) and (not store or s == store)), None) or _alias_id(db, store, key))  # `Ch1` finds `Ch1 - Open`; a field the template declares is looked up by its own kind (a fact's `before` is a fact, not a plot entry)
                if hit:
                    add(me, rel, hit) if me_is_src else add(hit, rel, me)
                else:
                    unresolved.setdefault(me, []).append(f"{label}: {ref}")
    for nid in ids.values():  # derived nodes describe their parent
        row = db.execute("SELECT derived_of FROM node WHERE id=?", (nid,)).fetchone()
        if row and row[0]:
            add(nid, "ABOUT", row[0])
    return list(edges.values()), unresolved


def _alias_id(db, store: str, key: str) -> str | None:
    r = db.execute("SELECT node_id FROM alias WHERE key=?" + (" AND store=?" if store else ""), (key, store) if store else (key,)).fetchone()
    if r:
        return r[0]
    more = db.execute("SELECT DISTINCT node_id FROM alias WHERE key LIKE ?" + (" AND store=?" if store else ""), (key + "-%", store) if store else (key + "-%",)).fetchall()  # `Ch1` finds a chapter stored as `Ch1 - Open`, only when it is the one match
    return more[0][0] if len(more) == 1 else None


def _ledger(db, n: int, entries: list[dict], ids: dict[tuple, str], edges: list[dict], by: str) -> None:
    rows = []
    entries = [e for e in entries if not e.get("link")]  # a link is an edge: its source is the parent entry, whose text it is written in
    for e in entries:
        nid = ids[(e["store"], _key(e["kind"], e["name"]))]
        ev = "owner_provided" if e["owner"] else "direct_extraction"
        rows.append((n, "node", nid, "", e["artifact"], e["revision"], e["artifact_hash"], e["span"][2], e["span"][0], e["span"][1], e["section_hash"], ev, "[]", by, _now(), 0))
    src = {ids[(e["store"], _key(e["kind"], e["name"]))]: e for e in entries}
    for ed in edges:
        e = src.get(ed["src"]) or src.get(ed["dst"])
        if e:
            rows.append((n, "edge", ed["id"], ed["rel"], e["artifact"], e["revision"], e["artifact_hash"], e["span"][2], e["span"][0], e["span"][1], e["section_hash"], "deterministic_derivation", "[]", "script", _now(), 0))
    db.executemany("INSERT INTO ledger (version, target_type, target_id, path, artifact, revision, artifact_hash, section_id, start_off, end_off, section_hash, evidence, inputs, producer, at, stale) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)


# ---- the graph and its projections
def _graph(db, manifest: dict) -> nx.MultiDiGraph:
    """Every relation between two nodes is kept (key = relation id); a removed node is not in the graph."""
    g = nx.MultiDiGraph()
    scores: dict[tuple, dict] = {}
    for r in db.execute("SELECT node_id, name, value, src_hash FROM score_model"):
        scores.setdefault((r["node_id"], r["src_hash"]), {})[r["name"]] = r["value"]
    for nid, h in manifest["nodes"].items():
        r = db.execute("SELECT title, body, fields, stage, unresolved FROM node_rev WHERE node_id=? AND hash=?", (nid, h)).fetchone()
        k = db.execute("SELECT store, kind FROM node WHERE id=?", (nid,)).fetchone()
        g.add_node(nid, title=r["title"], body=r["body"], fields={**scores.get((nid, h), {}), **json.loads(r["fields"])}, stage=r["stage"], store=k["store"], kind=k["kind"], unresolved=json.loads(r["unresolved"]))
    for eid in manifest["edges"]:
        r = db.execute("SELECT * FROM edge WHERE id=?", (eid,)).fetchone()
        if r and r["src"] in g and r["dst"] in g:
            g.add_edge(r["src"], r["dst"], key=eid, rel=r["rel"], qualifiers=json.loads(r["qualifiers"]), eff_from=r["eff_from"], eff_to=r["eff_to"])
    # levels a model declared after the build: the pace node the build would have made from a written `intensity`, and the level on an emotion node
    for nid, a in list(g.nodes(data=True)):
        said = scores.get((nid, manifest["nodes"].get(nid)))
        if not said:
            continue
        derived = {g.nodes[s]["store"]: s for s, _, e in g.in_edges(nid, data=True) if e["rel"] == "ABOUT"}
        if said.get("emotion level") and "emotion" in derived:
            g.nodes[derived["emotion"]]["fields"] = {"emotion level": said["emotion level"], **g.nodes[derived["emotion"]]["fields"]}
        if a["kind"] in ("event", "chapter") and said.get("intensity") and "pacing" not in derived:
            pace = {k: said[k] for k in ("intensity", "tension") if said.get(k)}
            g.add_node(f"PACE-{nid}", title=f"Pace of {a['title']}"[:160], body="\n".join(f"{k}: {v}" for k, v in pace.items()), fields=pace, stage=a["stage"], store="pacing", kind="pacing", unresolved=[])
            g.add_edge(f"PACE-{nid}", nid, key=f"PACE-{nid}", rel="ABOUT", qualifiers={}, eff_from="", eff_to="")
    return g


def project(g: nx.MultiDiGraph, *rels: str) -> nx.DiGraph:
    """The simple directed graph of the given relations only, for an algorithm that needs one (cycles, paths, order)."""
    p = nx.DiGraph()
    p.add_nodes_from(g.nodes(data=True))
    p.add_edges_from((s, d, {"rel": a["rel"]}) for s, d, a in g.edges(data=True) if a["rel"] in rels)
    return p


def _checks(g: nx.MultiDiGraph, folder: Path | None = None) -> dict:
    mentioned = {d for _, d, a in g.edges(data=True) if a["rel"] == "MENTIONS"} | {s for s, _, a in g.edges(data=True) if a["rel"] == "PARTICIPATES_IN"}
    orphans = [i for i, a in g.nodes(data=True) if a["kind"] == "character" and i not in mentioned]
    unused = [i for i, a in g.nodes(data=True) if a["kind"] in ("clue", "term") and i not in mentioned]
    dead = [{"node": i, "ref": r} for i, a in g.nodes(data=True) for r in a["unresolved"]]
    order = {}
    for i, a in g.nodes(data=True):
        m = re.search(r"order:\s*(\d+)", a["body"]) if a["kind"] == "event" else None
        if m:
            order[i] = int(m[1])
    causal = project(g, "CAUSES")
    conflicts = [{"cause": s, "effect": d} for s, d in causal.edges if s in order and d in order and order[s] >= order[d]]  # CAUSES runs cause -> effect
    cycles = list(nx.simple_cycles(causal))[:10]
    no_hook = [i for i, a in g.nodes(data=True) if a["kind"] == "chapter" and not re.search(r"(?m)^(hook|ends?|closing|turn)\w*:\s*\S", a["body"], re.I)]
    from . import plotexpand, plotplace, plottime

    gaps = plotexpand.gaps(g)
    when = plottime.problems(g)
    where = plotplace.problems(g)
    when = {"errors": when["errors"] + where["errors"], "warnings": when["warnings"] + where["warnings"]}  # time, place and state: one list, each row names its node
    from . import plotregistry

    names = plotregistry.unknown(g, folder)  # names no registry has, global or the project's own
    return {"counts": {"orphans": len(orphans), "unusedClues": len(unused), "timelineConflicts": len(conflicts) + len(cycles), "deadLinks": len(dead), "chaptersWithoutHook": len(no_hook), "expansionGaps": len(gaps),
                       "temporalErrors": len(when["errors"]), "temporalWarnings": len(when["warnings"]), "unknownNames": len(names)},
            "orphans": orphans, "unusedClues": unused, "deadLinks": dead, "timelineConflicts": conflicts, "causeCycles": cycles, "chaptersWithoutHook": no_hook, "expansionGaps": gaps, "temporal": when, "unknownNames": names}


# ---- accept, read, trace
def accept(ctx, req: dict) -> dict:
    """Move the accepted pointer to a candidate: its rows are already durable, so this is one small transaction; then the Markdown mirror is rewritten."""
    folder = Path(req["into"]) if req.get("into") else folder_of(ctx, records.text(req, "projectId", required=True))
    db = open_db(folder)
    v = db.execute("SELECT n, state FROM version WHERE n=?", (int(req["version"]),)).fetchone() if req.get("version") else db.execute("SELECT n, state FROM version WHERE state='candidate' ORDER BY n DESC LIMIT 1").fetchone()
    if not v:
        raise ChakraError("not_found", "no candidate version to accept")
    with db:
        db.execute("UPDATE version SET state='superseded' WHERE state='candidate' AND n<?", (v["n"],))
        db.execute("UPDATE version SET state='accepted' WHERE n=?", (v["n"],))
        db.execute("INSERT OR REPLACE INTO pointer (key, value) VALUES ('accepted', ?)", (str(v["n"]),))
    _write_mirror(folder, db, v["n"])
    return {"accepted": v["n"]}


def _mirror_version(folder: Path) -> int:
    f = folder / "nodes" / "VERSION"
    return int(f.read_text()) if f.is_file() and f.read_text().strip().isdigit() else 0


def _write_mirror(folder: Path, db, n: int) -> None:
    """The accepted version as readable Markdown files, one per live node. Each file is written aside and renamed in; the version marker goes last."""
    manifest = json.loads(db.execute("SELECT manifest FROM version WHERE n=?", (n,)).fetchone()[0])
    g = _graph(db, manifest)
    out = folder / "nodes"
    keep = set()
    for nid, a in g.nodes(data=True):
        links = "; ".join(f"{e['rel']}>{d}" for _, d, e in g.out_edges(nid, data=True))
        incoming = "; ".join(f"{s}>{e['rel']}" for s, _, e in g.in_edges(nid, data=True))  # the other end of each edge, derived: a relation is stored once, by the entry that declares it
        tmp = out / f"{nid}.md.tmp"
        tmp.write_text(f"---\nid: {nid}\nstore: {a['store']}\nkind: {a['kind']}\ntitle: {a['title']}\nstage: {a['stage']}\nlinks: {links}\nincoming: {incoming}\n---\n{a['body']}\n", encoding="utf-8")
        os.replace(tmp, out / f"{nid}.md")
        keep.add(f"{nid}.md")
    for f in out.glob("*.md"):
        if f.name not in keep:
            f.unlink()  # a removed node leaves the live files; its history stays in the database
    tmp = out / "VERSION.tmp"
    tmp.write_text(str(n))
    os.replace(tmp, out / "VERSION")


def _version_row(db, version: int | None, accepted_only: bool = False) -> sqlite3.Row:
    n = version or int(_ptr(db, "accepted", "0")) or None
    r = db.execute("SELECT * FROM version WHERE n=?", (n,)).fetchone() if n else (None if accepted_only else db.execute("SELECT * FROM version ORDER BY n DESC LIMIT 1").fetchone())
    if not r:
        raise ChakraError("not_found", "no such version")
    return r


def load(folder: Path, version: int | None = None) -> tuple[nx.MultiDiGraph, int]:
    """The graph of one version (the accepted one by default) and its number."""
    db = open_db(folder)
    v = _version_row(db, version)
    return _graph(db, json.loads(v["manifest"])), v["n"]


def load_latest(folder: Path) -> tuple[nx.MultiDiGraph, int]:
    """The newest version, accepted or candidate: what a correction works on."""
    n = open_db(folder).execute("SELECT MAX(n) FROM version").fetchone()[0]
    return load(folder, n)


def graph(folder: Path, version: int | None = None, rels: list[str] | None = None) -> dict:
    db = open_db(folder)
    v = _version_row(db, version)
    m = json.loads(v["manifest"])
    g = _graph(db, m)
    es = [{"id": k, "from": s, "to": d, "rel": a["rel"], "qualifiers": a["qualifiers"]} for s, d, k, a in g.edges(keys=True, data=True) if not rels or a["rel"] in rels]
    return {"version": v["n"], "state": v["state"], "accepted": int(_ptr(db, "accepted", "0")) or None, "stores": sorted({a["store"] for _, a in g.nodes(data=True)}),
            "nodes": [{"id": i, "store": a["store"], "kind": a["kind"], "title": a["title"], "stage": a["stage"], "fields": a["fields"], "unresolved": a["unresolved"]} for i, a in g.nodes(data=True)], "edges": es, "removed": m["removed"],
            "relations": RELATIONS, "versions": [{"n": r["n"], "state": r["state"], "stage": r["stage"], "phase": r["phase"]} for r in db.execute("SELECT n, state, stage, phase FROM version ORDER BY n")]}


def checks(folder: Path, version: int | None = None) -> dict:
    db = open_db(folder)
    v = _version_row(db, version)
    m = json.loads(v["manifest"])
    return {"version": v["n"], **_checks(_graph(db, m), folder)}


def trace(folder: Path, target: str, target_type: str = "node") -> dict:
    """Graph to source: the ledger rows of a node or edge."""
    db = open_db(folder)
    rows = db.execute("SELECT * FROM ledger WHERE target_type=? AND target_id=? ORDER BY version DESC, id DESC", (target_type, target)).fetchall()
    return {"target": target, "entries": [dict(r) for r in rows]}


def sources(folder: Path, artifact: str, section: str = "") -> dict:
    """Source to graph: what was made from an artifact (or one section of it)."""
    db = open_db(folder)
    q, a = "SELECT target_type, target_id, version, stale FROM ledger WHERE artifact=?", [artifact]
    if section:
        q, a = q + " AND section_id=?", [*a, section]
    return {"artifact": artifact, "targets": [dict(r) for r in db.execute(q + " ORDER BY version DESC", a).fetchall()]}


def verify(folder: Path, hashes: dict[str, str]) -> dict:
    """Mark the ledger rows of an artifact whose text has changed since extraction as stale: `hashes` is artifact -> hash of its text now (`_hash(text)`)."""
    db = open_db(folder)
    stale = 0
    with db:
        for artifact, h in hashes.items():
            stale += db.execute("UPDATE ledger SET stale=1 WHERE artifact=? AND artifact_hash<>? AND stale=0", (artifact, h)).rowcount
    return {"stale": stale}


def migrate_report(legacy: Path, folder: Path) -> dict:
    """A dry run: what a legacy project's stores would become here. Nothing is written."""
    vs = plotstores._read_versions(legacy)
    if not vs:
        return {"legacy": str(legacy), "nodes": 0, "plan": []}
    last = vs[-1]["manifest"]
    taken: dict[str, int] = {}
    plan = []
    for lid in sorted(last):
        store, slug = lid.split(".", 1)
        kind = next((k for _, s, k in plotstores.ROUTES if s == store), "output")
        p = PREFIX.get(kind, "OBJ")
        taken[p] = taken.get(p, 0) + 1
        plan.append({"legacy": lid, "id": f"{p}-{taken[p]:03d}", "store": store, "kind": kind, "alias": slug})
    seen: dict[tuple[str, str], list[str]] = {}
    for x in plan:
        seen.setdefault((x["kind"], x["alias"]), []).append(x["legacy"])
    conflicts = [{"alias": k[1], "kind": k[0], "legacy": v} for k, v in seen.items() if len(v) > 1]
    unmapped = [x["legacy"] for x in plan if x["kind"] == "output"]
    return {"legacy": str(legacy), "target": str(folder), "nodes": len(plan), "versions": len(vs), "plan": plan, "conflicts": conflicts,
            "losses": {"history": f"{len(vs)} legacy versions stay in the legacy store; v2 starts at version 1", "unmapped": unmapped, "fields": "the legacy text is not split into template fields; the v2 build reads the stage artifacts again"},
            "digest": sha256(json.dumps([(x["legacy"], x["id"]) for x in plan]).encode("utf-8")).hexdigest()[:16],
            "note": "ids are proposed in legacy-id order; historical snapshots are not rewritten; the legacy project keeps working unchanged"}


# ---- commands
def _folder(ctx, req: dict) -> Path:
    return Path(req["into"]) if req.get("into") else folder_of(ctx, records.text(req, "projectId", required=True))


def graph_cmd(ctx, req: dict) -> dict:
    return graph(_folder(ctx, req), int(req["version"]) if req.get("version") else None, req.get("relations") or None)


def checks_cmd(ctx, req: dict) -> dict:
    return checks(_folder(ctx, req), int(req["version"]) if req.get("version") else None)


def trace_cmd(ctx, req: dict) -> dict:
    return trace(_folder(ctx, req), records.text(req, "target", required=True), str(req.get("targetType") or "node"))


def sources_cmd(ctx, req: dict) -> dict:
    return sources(_folder(ctx, req), records.text(req, "artifact", required=True), str(req.get("section") or ""))


def verify_cmd(ctx, req: dict) -> dict:
    return verify(_folder(ctx, req), {str(k): str(v) for k, v in (req.get("hashes") or {}).items()})


def _active(ctx, req: dict) -> list[str]:
    from . import studioprojects

    p = studioprojects._p(ctx, req, write=False)
    return [s["name"] for s in p.rows("Sprints") if s["status"] == "active"]


def migrate_cmd(ctx, req: dict) -> dict:
    """`{projectId}`: the dry run. Writes nothing. `blockedBy` lists an active sprint, which would refuse a real migration."""
    project = records.text(req, "projectId", required=True)
    return migrate_report(plotstores.folder_of(ctx, project), folder_of(ctx, project)) | {"blockedBy": _active(ctx, req)}


def migrate_apply(ctx, req: dict) -> dict:
    """`{projectId, digest}`: at a checkpoint, record the legacy-to-v2 id map in the project's v2 graph (a pointer, nothing else: no node is made and the v2 flag stays off). Refused during an active
    sprint, and unless `digest` is the one a dry run just gave, so what was read is what is written. The legacy store is not touched."""
    project = records.text(req, "projectId", required=True)
    if _active(ctx, req):
        raise ChakraError("conflict", f"a sprint is active ({', '.join(_active(ctx, req))}); migrate between sprints")
    rep = migrate_report(plotstores.folder_of(ctx, project), folder_of(ctx, project))
    if str(req.get("digest") or "") != rep.get("digest"):
        raise ChakraError("conflict", "run the dry run again: the legacy project changed, or the digest is not the dry run's")
    if rep["conflicts"]:
        raise ChakraError("conflict", f"{len(rep['conflicts'])} ids would collide; resolve them in the legacy store first")
    db = open_db(folder_of(ctx, project))
    with db:
        db.execute("INSERT OR REPLACE INTO pointer (key, value) VALUES ('legacy-map', ?)", (json.dumps({x["legacy"]: x["id"] for x in rep["plan"]}),))
    return {"mapped": rep["nodes"], "digest": rep["digest"], "note": "the id map is recorded; to go back, switch v2 off (the legacy store was never changed)"}


COMMANDS = {("studio", "plot2-build"): build, ("studio", "plot2-accept"): accept, ("studio", "plot2-graph"): graph_cmd, ("studio", "plot2-checks"): checks_cmd, ("studio", "plot2-trace"): trace_cmd,
            ("studio", "plot2-sources"): sources_cmd, ("studio", "plot2-verify"): verify_cmd, ("studio", "plot2-migrate-dry-run"): migrate_cmd, ("studio", "plot2-migrate"): migrate_apply}
