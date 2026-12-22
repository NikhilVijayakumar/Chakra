"""The v2 analysis engine (spec `plot-v2-analysis-engine`): plain code over one version of the `plotgraph` multigraph, no model.

An analyzer is a record (id, revision, domains, the node kinds and relations it reads, the stage from which its findings count) and a function `(graph, stage) -> findings`. A finding is
`{analyzer, code, severity, message, ids, field?}` with severity `error`, `warning` or `deferred`; a check whose stage has not come yet is `deferred`, never a failure. Metrics are kept apart, labelled,
and never block. Results are cached per analyzer by a hash of exactly what it read; a changed analyzer revision is a different key, so a rule change cannot pass for a story change.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Callable

import networkx as nx

from . import plotdomains, plotgraph, plottemplates, records
from .errors import ChakraError

STAGES = plotdomains.STAGE_ORDER
SCHEMA = """
CREATE TABLE IF NOT EXISTS analysis_cache (analyzer TEXT NOT NULL, revision INTEGER NOT NULL, input_hash TEXT NOT NULL, result TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (analyzer, revision, input_hash));
CREATE TABLE IF NOT EXISTS analysis_run (version INTEGER NOT NULL, stage TEXT NOT NULL, full INTEGER NOT NULL, at TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY (version, stage));
"""


@dataclass(frozen=True)
class Analyzer:
    id: str
    revision: int
    domains: tuple[str, ...]
    kinds: tuple[str, ...]   # node kinds it reads; () = every node
    rels: tuple[str, ...]    # relations it reads
    fn: Callable[[nx.MultiDiGraph, str], list[dict]]
    due: str = "Core idea"   # the first stage whose findings count; before it they are deferred


REGISTRY: dict[str, Analyzer] = {}


def analyzer(id_: str, revision: int, domains: tuple[str, ...], kinds: tuple[str, ...] = (), rels: tuple[str, ...] = (), due: str = "Core idea"):
    def wrap(fn):
        REGISTRY[id_] = Analyzer(id_, revision, domains, kinds, rels, fn, due)
        return fn
    return wrap


def _f(code: str, severity: str, message: str, ids: list[str], **extra) -> dict:
    return {"code": code, "severity": severity, "message": message, "ids": ids, **extra}


def _num(v: str) -> int | None:
    m = re.fullmatch(r"\s*(\d+)\s*", v or "")
    return int(m[1]) if m else None


def _events(g) -> list[tuple[str, dict]]:
    return [(i, a) for i, a in g.nodes(data=True) if a["kind"] == "event"]


# ---- plot
@analyzer("plot.causal-cycle", 1, ("plot",), ("event",), ("CAUSES",))
def _cycle(g, stage):
    out = []
    for cyc in list(nx.simple_cycles(plotgraph.project(g, "CAUSES")))[:20]:
        eids = [k for s, d in zip(cyc, cyc[1:] + cyc[:1]) for k, a in (g.get_edge_data(s, d) or {}).items() if a["rel"] == "CAUSES"]
        out.append(_f("cause-cycle", "error", "events cause each other in a loop", cyc, edges=eids))
    return out


@analyzer("plot.event-cause", 1, ("plot",), ("event",), ("CAUSES",), due="Events")
def _event_cause(g, stage):
    caused = {d for _, d, a in g.edges(data=True) if a["rel"] == "CAUSES"}
    first = min((o for _, a in _events(g) if (o := _num(a["fields"].get("order"))) is not None), default=None)
    return [_f("no-cause", "warning", f"{a['title']} has no cause and is not the first event", [i]) for i, a in _events(g)
            if i not in caused and _num(a["fields"].get("order")) != first and "start" not in a["fields"].get("cause", "").lower()]


@analyzer("plot.setup-payoff", 1, ("plot",), (), ("SETS_UP", "PAYS_OFF"), due="Events")
def _setup_payoff(g, stage):
    paid = {d for _, d, a in g.edges(data=True) if a["rel"] == "PAYS_OFF"}
    return [_f("unpaid-setup", "warning", "something is planted that is never paid off", [d, s]) for s, d, a in g.edges(data=True) if a["rel"] == "SETS_UP" and d not in paid and s not in paid]


@analyzer("plot.chapter-hook", 1, ("plot",), ("chapter",), (), due="Chapters")
def _hook(g, stage):
    return [_f("no-hook", "warning", f"{a['title']} has no hook or turn", [i], field="hook") for i, a in g.nodes(data=True)
            if a["kind"] == "chapter" and not (a["fields"].get("hook", "").strip() or a["fields"].get("turn", "").strip() or re.search(r"(?m)^(hook|ends?|closing|turn)\w*:\s*\S", a["body"], re.I))]


# ---- timeline: story order only; a flashback (presentation order) is never a finding here
@analyzer("timeline.cause-order", 1, ("timeline", "plot"), ("event",), ("CAUSES",), due="Events")
def _cause_order(g, stage):
    order = {i: _num(a["fields"].get("order")) for i, a in _events(g)}
    return [_f("effect-before-cause", "error", f"{g.nodes[d]['title']} is placed at or before its cause {g.nodes[s]['title']} in story order", [s, d])
            for s, d, a in g.edges(data=True) if a["rel"] == "CAUSES" and (os_ := order.get(s)) is not None and (od := order.get(d)) is not None and os_ >= od]


@analyzer("timeline.unplaced", 1, ("timeline",), ("event",), (), due="Events")
def _unplaced(g, stage):
    return [_f("no-order", "warning", f"{a['title']} has no story order", [i], field="order") for i, a in _events(g) if _num(a["fields"].get("order")) is None]


# ---- character
@analyzer("character.unknown-ref", 1, ("character", "plot"), (), (), due="Bible")
def _unknown(g, stage):
    out = []
    for i, a in g.nodes(data=True):
        for ref in a["unresolved"]:
            late = a["kind"] in ("event",) and stage not in ("Events",) or (a["kind"] == "chapter" and stage in ("Core idea", "Bible", "Plot structure"))
            out.append(_f("unknown-reference", "deferred" if late else "error", f"{a['title']} refers to '{ref}', which does not exist", [i], ref=ref))
    return out


@analyzer("character.no-events", 1, ("character",), ("character", "event"), ("PARTICIPATES_IN",), due="Events")
def _no_events(g, stage):
    in_event = {s for s, _, a in g.edges(data=True) if a["rel"] == "PARTICIPATES_IN"} | {d for _, d, a in g.edges(data=True) if a["rel"] == "PARTICIPATES_IN"}
    return [_f("character-never-acts", "warning", f"{a['title']} is in no event", [i]) for i, a in g.nodes(data=True)
            if a["kind"] == "character" and a["fields"].get("role", "").lower() in ("protagonist", "villain", "") and i not in in_event]


@analyzer("character.intent-roles", 1, ("character",), ("character",), (), due="Core idea")
def _roles(g, stage):
    roles = [a["fields"].get("role", "").lower() for _, a in g.nodes(data=True) if a["kind"] == "character"]
    return [_f("no-" + r, "error", f"no {r} is marked on any character", []) for r in ("protagonist", "villain") if roles and r not in roles]


# ---- crime baseline
@analyzer("crime.clue-reveal", 1, ("crime", "suspense"), ("event",), (), due="Events")
def _clue_reveal(g, stage):
    ev = [(_num(a["fields"].get("order")), i, a) for i, a in _events(g)]
    slug = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    out = []
    for o, i, a in ev:
        clue = slug(a["fields"].get("clue", ""))
        for o2, j, b in ev:
            if clue and clue in slug(b["fields"].get("reveal", "")) and o is not None and o2 is not None and o2 < o:
                out.append(_f("reveal-before-clue", "error", f"{b['title']} reveals what {a['title']} only plants", [j, i]))
    return out


@analyzer("crime.evidence-chain", 1, ("crime", "suspense"), ("event",), (), due="Events")
def _evidence_chain(g, stage):
    """A reveal needs a clue planted earlier, and a clue should be revealed (or at least used) later. Matching is by words, so a clue is `unrevealed` only when no reveal shares its words."""
    slug = lambda s: set(re.sub(r"[^a-z0-9]+", " ", s.lower()).split()) - {"the", "a", "an", "of", "to", "and", "is", "was"}  # noqa: E731
    ev = sorted(((_num(a["fields"].get("order")), i, a) for i, a in _events(g) if _num(a["fields"].get("order")) is not None), key=lambda x: x[0])
    out = []
    for n, (o, i, a) in enumerate(ev):
        if a["fields"].get("reveal", "").strip() and not any(b["fields"].get("clue", "").strip() for _, _, b in ev[:n]):
            out.append(_f("reveal-without-clue", "error", f"{a['title']} reveals something, but no clue is planted before it", [i]))
        clue = slug(a["fields"].get("clue", ""))
        if clue and not any(len(clue & slug(b["fields"].get("reveal", ""))) >= (1 if len(clue) <= 3 else 2) for _, _, b in ev[n + 1:]):
            out.append(_f("clue-unrevealed", "warning", f"the clue in {a['title']} is never revealed or used later", [i]))
    return out


@analyzer("timeline.discovery-order", 1, ("timeline", "suspense"), ("event",), (), due="Events")
def _discovery_order(g, stage):
    """The reader cannot discover an event before it is presented, and cannot learn a conclusion before the evidence for it."""
    out = []
    for i, a in _events(g):
        pr, di = _num(a["fields"].get("presented", "")), _num(a["fields"].get("discovered", ""))
        if pr is not None and di is not None and di < pr:
            out.append(_f("discovered-before-presented", "error", f"{a['title']} is discovered (step {di}) before it is presented (step {pr})", [i]))
    clues = [(_num(a["fields"].get("discovered", "")), i) for i, a in _events(g) if a["fields"].get("clue", "").strip() and _num(a["fields"].get("discovered", "")) is not None]
    for i, a in _events(g):
        di = _num(a["fields"].get("discovered", ""))
        if a["fields"].get("reveal", "").strip() and di is not None and clues and all(c > di for c, _ in clues):
            out.append(_f("reveal-learned-before-clues", "error", f"the reader learns the reveal of {a['title']} before any clue is discovered", [i, *[j for _, j in clues][:3]]))
    return out


# ---- remaining domains: reference and coverage baselines
def _coverage(domain: str, store: str, due: str, label: str):
    @analyzer(f"{domain}.coverage", 1, (domain,), (), (), due=due)
    def run(g, stage):
        ids = [i for i, a in g.nodes(data=True) if a["store"] == store]
        if ids:
            return []
        return [_f("domain-empty", "deferred" if STAGES.index(stage) < STAGES.index(due) else "warning", f"nothing is recorded yet for {label}", [])]
    return run


for _d, _s, _due, _l in (("setting", "setting", "Bible", "settings"), ("relationship", "relationship", "Bible", "relationships"), ("technology", "technology", "Bible", "technology"),
                         ("psychology", "psychological", "Bible", "psychology"), ("emotion", "emotion", "Chapters", "emotion"), ("pacing", "pacing", "Chapters", "pacing")):
    _coverage(_d, _s, _due, _l)


@analyzer("suspense.open-questions", 1, ("suspense",), ("event",), (), due="Events")
def _open_q(g, stage):
    return [_f("question-never-answered", "warning", f"'{q['question']}' is raised and never answered", [q["opens"]]) for q in plotdomains.suspense(g)["questions"] if q["open"]]


# ---- cross-domain
@analyzer("cross.chapter-coverage", 1, ("plot",), ("event", "chapter"), ("BELONGS_TO",), due="Events")
def _chapter_cover(g, stage):
    chapters = {i for i, a in g.nodes(data=True) if a["kind"] == "chapter"}
    placed = {s for s, d, a in g.edges(data=True) if a["rel"] == "BELONGS_TO" and d in chapters} | {d for s, d, a in g.edges(data=True) if a["rel"] == "BELONGS_TO" and s in chapters}
    out = [_f("event-in-no-chapter", "warning", f"{a['title']} is in no chapter", [i]) for i, a in _events(g) if i not in placed]
    out += [_f("empty-chapter", "warning", f"{g.nodes[c]['title']} holds no event", [c]) for c in chapters if c not in placed]
    return out


@analyzer("cross.participant-place", 1, ("character", "setting", "timeline"), ("event",), ("PARTICIPATES_IN", "LOCATED_AT"), due="Events")
def _participant_place(g, stage):
    """A character cannot be in two places at one story-order step."""
    seen: dict[tuple[str, int], set[str]] = {}
    out = []
    for i, a in _events(g):
        o = _num(a["fields"].get("order"))
        place = next((d for _, d, e in g.out_edges(i, data=True) if e["rel"] == "LOCATED_AT"), None)
        if o is None or not place:
            continue
        for c in (s for s, _, e in g.in_edges(i, data=True) if e["rel"] == "PARTICIPATES_IN"):
            prev = seen.setdefault((c, o), set())
            if prev and place not in prev:
                out.append(_f("two-places-at-once", "error", f"{g.nodes[c]['title']} is in two places at story step {o}", [c, i]))
            prev.add(place)
    return out


# ---- run: cache, full checkpoints, metrics
def _inputs(g: nx.MultiDiGraph, a: Analyzer, stage: str) -> str:
    """A hash of exactly what the analyzer reads, so an unrelated change reuses its result."""
    nodes = sorted((i, d["title"], json.dumps(d["fields"], sort_keys=True), d["body"], json.dumps(d["unresolved"])) for i, d in g.nodes(data=True) if not a.kinds or d["kind"] in a.kinds)
    edges = sorted((s, d, e["rel"]) for s, d, e in g.edges(data=True) if not a.rels or e["rel"] in a.rels) if a.rels else []
    return sha256(json.dumps([nodes, edges, stage if a.due else ""], ensure_ascii=False).encode("utf-8")).hexdigest()[:20]


def metrics(g: nx.MultiDiGraph) -> dict:
    """Labelled as metrics: they describe the graph, they are not quality and never block."""
    simple = nx.DiGraph(g)
    deg = sorted(nx.degree_centrality(simple).items(), key=lambda x: -x[1])[:5] if len(simple) > 1 else []
    return {"label": "metrics, not quality", "nodes": g.number_of_nodes(), "edges": g.number_of_edges(), "orphans": [i for i in g if g.degree(i) == 0], "mostConnected": [{"id": i, "score": round(s, 3)} for i, s in deg]}


def run_all(g: nx.MultiDiGraph, stage: str, db, full: bool = False, domains: tuple[str, ...] = ()) -> dict:
    stage = stage if stage in STAGES else "Events"
    findings, ran, hit = [], 0, 0
    for a in REGISTRY.values():
        if domains and not set(domains) & set(a.domains):
            continue
        key = _inputs(g, a, stage)
        row = None if full else db.execute("SELECT result FROM analysis_cache WHERE analyzer=? AND revision=? AND input_hash=?", (a.id, a.revision, key)).fetchone()
        if row:
            got, hit = json.loads(row["result"]), hit + 1
        else:
            got = a.fn(g, stage)
            db.execute("INSERT OR REPLACE INTO analysis_cache VALUES (?,?,?,?,?)", (a.id, a.revision, key, json.dumps(got, ensure_ascii=False), time.strftime("%Y-%m-%d %H:%M:%S")))
            ran += 1
        late = STAGES.index(stage) < STAGES.index(a.due)
        for f in got:
            findings.append({"analyzer": a.id, "revision": a.revision, "domains": list(a.domains), **f, **({"severity": "deferred", "dueStage": a.due} if late and f["severity"] != "deferred" else {})})
    db.commit()
    order = {"error": 0, "warning": 1, "deferred": 2}
    findings.sort(key=lambda f: (order.get(f["severity"], 3), f["analyzer"], f["ids"]))
    counts = {s: sum(f["severity"] == s for f in findings) for s in order}
    return {"stage": stage, "full": full, "analyzers": len(REGISTRY), "ran": ran, "cached": hit, "counts": counts, "findings": findings, "rulesets": {a.id: a.revision for a in REGISTRY.values()}}


# ---- weakness report
def _section_for(ctx, project: str, kind: str, stage: str) -> str:
    c = plottemplates.contract_for(ctx, project, stage) if ctx is not None and project else None
    return next((s["id"] for s in (c or {}).get("template", {}).get("sections", []) if s["kind"] == kind or (kind == "sequence" and s["kind"] in ("sequence", "beat"))), "")


def weakness(g: nx.MultiDiGraph, stage: str, ctx=None, project: str = "") -> dict:
    """Per theme, subgenre, protagonist and villain: what is set up, developed and paid off so far, what is missing for this stage, and where it can be fixed. A weakness the current stage cannot serve
    yet is `deferred`."""
    stage = stage if stage in STAGES else "Events"
    rep = plotdomains.intent(g, stage)
    out = []
    for it in rep["items"]:
        i = it["id"]
        near = {n for n in [*g.predecessors(i), *g.successors(i)]}
        rels: dict[str, int] = {}
        for n in near:
            for e in [*(g.get_edge_data(n, i) or {}).values(), *(g.get_edge_data(i, n) or {}).values()]:
                rels[e["rel"]] = rels.get(e["rel"], 0) + 1
        paid = any(e["rel"] == "PAYS_OFF" for n in near for _, _, e in g.edges(n, data=True)) or any(e["rel"] == "PAYS_OFF" for n in near for _, _, e in g.in_edges(n, data=True))
        where = [{"stage": it["fixIn"], "section": _section_for(ctx, project, m, it["fixIn"]), "missing": m} for m in it["missing"]] if it["missing"] else []
        out.append({**it, "relations": rels, "setUp": bool(rels), "developed": bool(rels.get("DEVELOPS") or any(k in it["links"] for k in ("sequence", "beat", "chapter", "event"))), "paidOff": paid,
                    "severity": "none" if not it["missing"] else ("deferred" if it["fixIn"] and STAGES.index(it["fixIn"]) > STAGES.index(stage) else "warning"), "fix": where, "evidence": sorted(near)})
    return {"stage": stage, "items": out, "weak": sum(x["severity"] == "warning" for x in out), "deferred": sum(x["severity"] == "deferred" for x in out)}


# ---- commands
def _db(folder: Path):
    db = plotgraph.open_db(folder)
    db.executescript(SCHEMA)
    return db


def analyse(ctx, req: dict) -> dict:
    """`{projectId, stage?, version?, full?, domains?}`: run the analyzers on one version, reusing cached results. The result is kept for the version and stage."""
    folder = plotgraph._folder(ctx, req)
    db = _db(folder)
    g, n = plotgraph.load(folder, int(req["version"]) if req.get("version") else None)
    stage = str(req.get("stage") or "Events")
    res = run_all(g, stage, db, bool(req.get("full")), tuple(req.get("domains") or ()))
    res |= {"version": n, "metrics": metrics(g), "weakness": weakness(g, stage, ctx if not req.get("into") else None, str(req.get("projectId") or ""))}
    db.execute("INSERT OR REPLACE INTO analysis_run VALUES (?,?,?,?,?)", (n, res["stage"], int(res["full"]), time.strftime("%Y-%m-%d %H:%M:%S"), json.dumps(res, ensure_ascii=False)))
    db.commit()
    return res


def findings_cmd(ctx, req: dict) -> dict:
    """`{projectId, version?, stage?}`: the last saved run of a version, without running anything."""
    db = _db(plotgraph._folder(ctx, req))
    v = int(req["version"]) if req.get("version") else None
    row = db.execute("SELECT result FROM analysis_run " + ("WHERE version=? " if v else "") + ("AND stage=? " if v and req.get("stage") else "") + "ORDER BY version DESC, at DESC LIMIT 1",
                     tuple(x for x in (v, req.get("stage") if v and req.get("stage") else None) if x is not None)).fetchone()
    if not row:
        raise ChakraError("not_found", "no analysis has been run yet")
    return json.loads(row["result"])


def weakness_cmd(ctx, req: dict) -> dict:
    folder = plotgraph._folder(ctx, req)
    g, n = plotgraph.load(folder, int(req["version"]) if req.get("version") else None)
    return {"version": n} | weakness(g, str(req.get("stage") or "Events"), ctx if not req.get("into") else None, records.text(req, "projectId", required=True))


def registry_cmd(ctx, req: dict) -> dict:
    return {"analyzers": [{"id": a.id, "revision": a.revision, "domains": list(a.domains), "dueStage": a.due, "reads": {"kinds": list(a.kinds), "relations": list(a.rels)}} for a in REGISTRY.values()]}


COMMANDS = {("studio", "plot2-analyse"): analyse, ("studio", "plot2-findings"): findings_cmd, ("studio", "plot2-weakness"): weakness_cmd, ("studio", "plot2-analyzers"): registry_cmd}
