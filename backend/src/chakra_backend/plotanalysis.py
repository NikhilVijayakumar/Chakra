"""The v2 analysis engine (spec `plot-v2-analysis-engine`): plain code over one version of the `plotgraph` multigraph, no model.

An analyzer is a record (id, revision, domains, the node kinds and relations it reads, the stage from which its findings count) and a function `(graph, stage) -> findings`. A finding is
`{analyzer, code, severity, message, ids, field?}` with severity `error`, `warning` or `deferred`; a check whose stage has not come yet is `deferred`, never a failure. Metrics are kept apart, labelled,
and never block. Results are cached per analyzer by a hash of exactly what it read; a changed analyzer revision is a different key, so a rule change cannot pass for a story change.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Callable

import networkx as nx

from . import plotdomains, plotgraph, plotplace, plottemplates, plottime, records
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
    belongs = [(x, y) for x, y, a in g.edges(data=True) if a["rel"] == "BELONGS_TO"]
    placed = {x for x, y in belongs if y in chapters} | {y for x, y in belongs if x in chapters}  # an event in a chapter, whichever way the link was written
    filled = {y for x, y in belongs if y in chapters} | {x for x, y in belongs if x in chapters}
    out = [_f("event-in-no-chapter", "warning", f"{a['title']} is in no chapter", [i]) for i, a in _events(g) if i not in placed]
    out += [_f("empty-chapter", "warning", f"{g.nodes[c]['title']} holds no event", [c]) for c in chapters if c not in filled]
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


# ---- layered knowledge (spec `plot-v2-layered-knowledge`): every rule reads declared fields and links only, never a model. A rule whose input the project does not declare returns nothing:
# a project on the default bundle has no emotion, pace or emphasis fields, and "not declared" is the template's business (it refuses an output that leaves a required field out), not a finding.
JUMP = 3    # emotion levels apart between neighbours that is flagged
FLAT = 4    # chapters in a row with the same intensity that is flagged
DRIFT = 3   # emphasis apart between an event and its chapter that is flagged
LAYERS = (("sequence", "Plot structure"), ("chapter", "Chapters"), ("event", "Events"))


def _declared(g) -> bool:
    return any(e["rel"] == "CARRIES" for _, _, e in g.edges(data=True)) or any("intensity" in a["fields"] or "emotion level" in a["fields"] for _, a in g.nodes(data=True))


def _ordered(g, *kinds: str) -> list[tuple[str, dict]]:
    rows = [(_num(a["fields"].get("order")), i, a) for i, a in g.nodes(data=True) if a["kind"] in kinds]
    return [(i, a) for o, i, a in sorted((r for r in rows if r[0] is not None), key=lambda r: (r[0], r[1]))]


def _level(a: dict, key: str) -> int | None:
    return _num(a["fields"].get(key))


def _carries(g, i: str) -> dict[str, int]:
    return {d: int(e.get("qualifiers", {}).get("weight", 0)) for _, d, e in g.out_edges(i, data=True) if e["rel"] == "CARRIES"}


def _intents(g) -> list[tuple[str, dict]]:
    return [(i, a) for i, a in g.nodes(data=True) if a["store"] == "intent" and a["kind"] in ("genre", "subgenre", "theme")]


def _chapter_of(g, ev: str) -> str | None:
    return next((d for _, d, e in g.out_edges(ev, data=True) if e["rel"] == "BELONGS_TO" and g.nodes[d]["kind"] == "chapter"), None)


@analyzer("emotion.jump", 1, ("emotion",), ("chapter", "event"), (), due="Chapters")
def _emotion_jump(g, stage):
    out = []
    for kind in ("chapter", "event"):
        seq = [(i, a, _level(a, "emotion level")) for i, a in _ordered(g, kind)]
        seq = [x for x in seq if x[2] is not None]
        for (i, a, x), (j, b, y) in zip(seq, seq[1:]):
            if abs(x - y) >= JUMP:
                out.append(_f("emotion-jump", "warning", f"emotion goes from {x} to {y} between {a['title']} and {b['title']}", [i, j]))
    return out


@analyzer("pacing.variation", 1, ("pacing",), ("chapter",), (), due="Chapters")
def _pacing_variation(g, stage):
    seq = [(i, _level(a, "intensity")) for i, a in _ordered(g, "chapter")]
    seq = [x for x in seq if x[1] is not None]
    out, run = [], []
    for i, v in seq + [("", None)]:
        if run and v == run[-1][1]:
            run.append((i, v))
            continue
        if len(run) >= FLAT:
            out.append(_f("flat-pace", "warning", f"{len(run)} chapters in a row have the same intensity ({run[0][1]})", [r[0] for r in run]))
        run = [(i, v)] if v is not None else []
    if len(seq) >= 5 and max(v for _, v in seq) - min(v for _, v in seq) <= 1:
        out.append(_f("no-rhythm", "warning", "the intensity hardly changes across the chapters", [i for i, _ in seq]))
    return out


@analyzer("suspense.tension-at-reveal", 1, ("suspense", "pacing"), ("chapter", "event"), ("BELONGS_TO",), due="Chapters")
def _tension_reveal(g, stage):
    out = []
    for i, a in _events(g):
        ch = _chapter_of(g, i)
        t = _level(g.nodes[ch], "tension") if ch else None
        if a["fields"].get("reveal", "").strip() and t is not None and t <= 2:
            out.append(_f("reveal-at-low-tension", "warning", f"{a['title']} reveals something in a chapter whose tension is {t}", [i, ch]))
    return out


@analyzer("intent.layer-coverage", 1, ("intent",), (), ("CARRIES", "DEVELOPS"), due="Plot structure")
def _layer_coverage(g, stage):
    if not _declared(g):
        return []
    out = []
    for kind, due in LAYERS:
        items = [i for i, a in g.nodes(data=True) if a["kind"] == kind or (kind == "sequence" and a["kind"] == "beat")]
        if not items:
            continue
        late = STAGES.index(stage) < STAGES.index(due)
        for n, a in _intents(g):
            if not any(_carries(g, i).get(n, 0) > 0 for i in items):
                out.append(_f("intent-missing-at-layer", "deferred" if late else "warning", f"{a['title']} is not carried by any {kind}", [n], layer=kind))
    return out


@analyzer("intent.balance", 1, ("intent",), ("chapter",), ("CARRIES",), due="Chapters")
def _intent_balance(g, stage):
    chapters = [i for i, _ in _ordered(g, "chapter")]
    if len(chapters) < 4 or not _declared(g):
        return []
    out = []
    for n, a in _intents(g):
        w = [_carries(g, c).get(n, 0) for c in chapters]
        if not any(w):
            continue
        if a["kind"] == "genre":
            run = best = 0
            for x in w:
                run = run + 1 if x == 0 else 0
                best = max(best, run)
            if best >= 3:
                out.append(_f("genre-absent-run", "warning", f"{a['title']} does not show for {best} chapters in a row", [n]))
        elif len(chapters) >= 6:
            third = len(chapters) // 3
            parts = [sum(w[:third]), sum(w[third:2 * third]), sum(w[2 * third:])]
            if sorted(parts)[:2] == [0, 0]:
                out.append(_f("intent-one-part", "warning", f"{a['title']} shows only in the {('first', 'middle', 'last')[parts.index(max(parts))]} third of the story", [n]))
    return out


@analyzer("intent.drift", 1, ("intent",), ("chapter", "event"), ("CARRIES", "BELONGS_TO"), due="Events")
def _intent_drift(g, stage):
    out = []
    for i, a in _events(g):
        ch = _chapter_of(g, i)
        if not ch:
            continue
        mine, up = _carries(g, i), _carries(g, ch)
        for n in {*mine, *up}:
            if abs(mine.get(n, 0) - up.get(n, 0)) >= DRIFT:
                out.append(_f("emphasis-drift", "warning", f"{a['title']} shows {g.nodes[n]['title']} at {mine.get(n, 0)} but its chapter at {up.get(n, 0)}", [i, ch, n]))
    return out


@analyzer("character.arc-coverage", 1, ("character",), ("character", "sequence", "beat"), ("ARC_IN",), due="Plot structure")
def _arc_coverage(g, stage):
    if not any(e["rel"] == "ARC_IN" for _, _, e in g.edges(data=True)):
        return []
    out = []
    for i, a in g.nodes(data=True):
        if a["kind"] == "character" and a["fields"].get("role", "").lower() in ("protagonist", "villain"):
            n = sum(1 for _, d, e in g.out_edges(i, data=True) if e["rel"] == "ARC_IN")
            if n < 3:
                out.append(_f("thin-arc", "warning", f"{a['title']} has an arc stage in only {n} sequence(s)", [i]))
    return out


@analyzer("psychology.cause-of-change", 1, ("psychology",), ("event",), ("CHANGES", "CAUSES"), due="Events")
def _cause_of_change(g, stage):
    caused = {d for _, d, e in g.edges(data=True) if e["rel"] == "CAUSES"}
    first = min((o for _, a in _events(g) if (o := _num(a["fields"].get("order"))) is not None), default=None)
    return [_f("change-without-cause", "warning", f"{a['title']} changes a belief or state but nothing causes it", [i, d]) for i, a in _events(g)
            for _, d, e in g.out_edges(i, data=True) if e["rel"] == "CHANGES" and g.nodes[d]["store"] == "psychological" and i not in caused and _num(a["fields"].get("order")) != first]


def _unused(code: str, store: str, rel: str, label: str, severity: str = "warning"):
    """A node of `store` that no event links to by `rel` is defined and never plays out."""
    def run(g, stage):
        if not any(e["rel"] == rel for _, _, e in g.edges(data=True)):  # the project does not use this link at all
            return []
        used = {d for _, d, e in g.edges(data=True) if e["rel"] == rel}
        return [_f(code, severity, f"{a['title']} is {label}", [i]) for i, a in g.nodes(data=True) if a["store"] == store and i not in used]
    return run


for _id, _dom, _store, _rel, _label in (("technology.unused", "technology", "technology", "USES", "never used by an event"), ("crime.fact-unused", "crime", "crime", "EVIDENCES", "never shown as evidence in an event"),
                                         ("relationship.unused", "relationship", "relationship", "INVOLVES", "never played out in an event")):
    analyzer(_id, 1, (_dom,), (), (_rel,), due="Events")(_unused(_id.split(".")[1], _store, _rel, _label))


@analyzer("setting.unused", 2, ("setting",), ("place",), ("LOCATED_AT", "PLACE", "CONTAINS"), due="Events")
def _place_unused(g, stage):
    """A place nobody is at and no event happens in. A place counts as used when an event is set there, a participant is placed there, or a place inside it is used; a world rule or an atmosphere is not a place."""
    if not any(e["rel"] in ("LOCATED_AT", "PLACE") for _, _, e in g.edges(data=True)):
        return []
    used = {d for _, d, e in g.edges(data=True) if e["rel"] in ("LOCATED_AT", "PLACE")}
    used |= {up for p in list(used) for up in plotplace.inside(g, p)}
    return [_f("unused", "warning", f"{a['title']} is the place of no event", [i]) for i, a in g.nodes(data=True) if a["store"] == "setting" and a["kind"] == "place" and i not in used]


@analyzer("layer.traces-up", 2, ("plot",), ("event", "chapter", "sequence", "beat"), ("BELONGS_TO", "OUTLINE"), due="Events")
def _traces_up(g, stage):
    """Each layer realises the one above. A sequence beat is realised by a chapter whose `outline` names it, a chapter beat by an event whose `outline` names it. A project with no outline links keeps the older rule:
    an event sits in a sequence or beat, and a sequence is realised by at least one event. Silent for a project with no structure."""
    parts = {i for i, a in g.nodes(data=True) if a["kind"] in ("sequence", "beat")}
    if not parts:
        return []
    out = []
    if any(e["rel"] == "OUTLINE" for _, _, e in g.edges(data=True)):
        taken = {d for _, d, e in g.edges(data=True) if e["rel"] == "OUTLINE"}
        for i, a in g.nodes(data=True):
            if a["kind"] != "beat":
                continue
            owner = next((s for s, _, e in g.in_edges(i, data=True) if e["rel"] == "OWNS"), None)
            layer = g.nodes[owner]["kind"] if owner else ""
            if layer in ("sequence", "chapter") and i not in taken:
                out.append(_f("sequence-unrealised", "warning", f"{a['title']} is realised by no {'chapter' if layer == 'sequence' else 'event'}", [i]))
        out += [_f("chapter-outside-structure", "warning", f"{a['title']} outlines no beat of the plot structure", [i]) for i, a in g.nodes(data=True)
                if a["kind"] == "chapter" and not any(e["rel"] == "OUTLINE" for _, _, e in g.out_edges(i, data=True))]
        return out
    inside = {s for s, d, e in g.edges(data=True) if e["rel"] == "BELONGS_TO" and d in parts}
    held = {d for s, d, e in g.edges(data=True) if e["rel"] == "BELONGS_TO" and d in parts}
    out = [_f("event-outside-structure", "warning", f"{a['title']} is in no sequence or beat of the plot structure", [i]) for i, a in _events(g) if i not in inside]
    out += [_f("sequence-unrealised", "warning", f"{g.nodes[p]['title']} is realised by no event", [p]) for p in sorted(parts) if p not in held]
    return out


# ---- content: what each stage must hold, and whether it reaches the story. Deterministic; counts and links, never a length to reach.
STOP = set("the a an of to and is was were in on at by for with as it its his her their that this who from but not no be been has have had he she they them him into than then so out up".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z']{4,}", (text or "").lower()) if w not in STOP}


def _beats_of(g, i: str) -> list[str]:
    return [d for _, d, e in g.out_edges(i, data=True) if e["rel"] == "OWNS" and g.nodes[d]["kind"] == "beat"]


@analyzer("layer.restates", 1, ("plot",), ("sequence", "chapter", "event", "beat"), ("OWNS", "OUTLINE", "BELONGS_TO"), due="Chapters")
def _restates(g, stage):
    """A summary that only repeats the line that planned it. A sequence `summary` against its `purpose` and beats, a chapter `detail` against its `purpose` and event beats, an event `detail` against the beat it realises.
    It is the one-line expansion: the next layer must add something (who, where, what changes), and a text made only of the earlier words adds nothing."""
    out = []
    for i, a in g.nodes(data=True):
        if a["kind"] not in ("sequence", "chapter", "event"):
            continue
        key = "summary" if a["kind"] == "sequence" else "detail"
        text = a["fields"].get(key, "")
        if not text.strip():
            continue
        if a["kind"] == "event":
            base = " ".join(g.nodes[d]["fields"].get("intent", "") for _, d, e in g.out_edges(i, data=True) if e["rel"] == "OUTLINE")
        else:
            base = a["fields"].get("purpose", "") + " " + " ".join(g.nodes[b]["fields"].get("intent", "") for b in _beats_of(g, i))
        mine, theirs = _words(text), _words(base) | _words(a["title"])
        if base.strip() and len(mine) and len(mine - theirs) / len(mine) < 0.2:
            out.append(_f("restates-its-plan", "warning", f"{a['title']}'s {key} says nothing the layer above did not already say", [i], field=key))
    return out


@analyzer("bible.never-used", 1, ("plot", "character", "setting", "psychology", "crime"), (), (), due="Events")
def _bible_never_used(g, stage):
    """A Bible entry nothing in the story uses: no sequence, chapter, event or participant points at it, and no event realises one of its milestones. Characters and places have their own checks."""
    plot_kinds = {"sequence", "chapter", "event", "beat", "participant", "transition"}
    used: set[str] = set()
    for s, d, e in g.edges(data=True):
        if g.nodes[s]["store"] == "plot" and g.nodes[s]["kind"] in plot_kinds:
            used.add(d)
    for i, a in g.nodes(data=True):  # a used milestone uses its owner
        if a["kind"] == "milestone" and i in used:
            used |= {s for s, _, e in g.in_edges(i, data=True) if e["rel"] == "OWNS"}
    owned = {d for _, d, e in g.edges(data=True) if e["rel"] == "OWNS"}
    out = []
    for i, a in g.nodes(data=True):
        if a["stage"] != "Bible" or i in owned or i in used or a["kind"] in ("character", "place", "milestone", "fact", "participant", "transition"):
            continue
        if a["store"] in ("plot", "intent", "emotion", "pacing"):
            continue
        mine = [m for _, m, e in g.out_edges(i, data=True) if e["rel"] == "OWNS" and g.nodes[m]["kind"] == "milestone"]
        out.append(_f("bible-entry-never-reaches-story", "warning", f"{a['title']} is in the Bible and no sequence, chapter or event uses it" + (f"; its {len(mine)} milestone(s) are realised by no event" if mine else "; it has no milestone either"),
                      [i], importance=a["fields"].get("importance", "").strip().lower(), milestones=len(mine), domains=_dom_of(g, i)))
    return out


@analyzer("bible.primary-depth", 1, ("character", "psychology", "crime"), (), ("OWNS",), due="Bible")
def _primary_depth(g, stage):
    """An entry marked primary that carries milestones elsewhere in the project has fewer than two: it has a start and no development."""
    parents = {s for s, d, e in g.edges(data=True) if e["rel"] == "OWNS" and g.nodes[d]["kind"] == "milestone"}
    kinds = {(g.nodes[p]["store"], g.nodes[p]["kind"]) for p in parents}
    out = []
    for i, a in g.nodes(data=True):
        if (a["store"], a["kind"]) not in kinds or a["fields"].get("importance", "").strip().lower() != "primary":
            continue
        n = sum(1 for _, d, e in g.out_edges(i, data=True) if e["rel"] == "OWNS" and g.nodes[d]["kind"] == "milestone")
        if n < 2:
            out.append(_f("primary-without-development", "warning", f"{a['title']} is primary and has {n} milestone(s): it has no development to follow", [i], domains=_dom_of(g, i)))
    return out


@analyzer("idea.crime-anchor", 1, ("crime",), ("premise", "crime"), (), due="Bible")
def _crime_anchor(g, stage):
    """The premise names a crime anchor and the Bible designs no crime."""
    prem = [(i, a) for i, a in g.nodes(data=True) if a["kind"] == "premise" and a["fields"].get("crime anchor", "").strip()]
    if prem and not any(a["store"] == "crime" and a["kind"] == "crime" for _, a in g.nodes(data=True)):
        return [_f("crime-anchor-without-crime", "warning", "the premise names a crime anchor and no crime is designed", [prem[0][0]])]
    return []


@analyzer("chapter.viewpoint-present", 1, ("plot", "character"), ("chapter", "event"), ("VIEWPOINT", "BELONGS_TO", "PARTICIPATES_IN"), due="Events")
def _viewpoint(g, stage):
    """A chapter told from a character who takes part in none of its events."""
    out = []
    for c, a in g.nodes(data=True):
        if a["kind"] != "chapter":
            continue
        vp = [d for _, d, e in g.out_edges(c, data=True) if e["rel"] == "VIEWPOINT"]
        evs = [s for s, _, e in g.in_edges(c, data=True) if e["rel"] == "BELONGS_TO" and g.nodes[s]["kind"] == "event"]
        here = {p for ev in evs for p, _, e in g.in_edges(ev, data=True) if e["rel"] == "PARTICIPATES_IN"}
        for v in vp:
            if evs and v not in here:
                out.append(_f("viewpoint-absent", "warning", f"{a['title']} is told from {g.nodes[v]['title']}, who takes part in none of its events", [c, v]))
    return out


@analyzer("chapter.setting-used", 1, ("plot", "setting"), ("chapter", "event"), ("LOCATED_AT", "BELONGS_TO", "CONTAINS"), due="Events")
def _chapter_setting(g, stage):
    """A chapter set in a place where none of its events happens (a place holding, or held by, the chapter's counts)."""
    out = []
    for c, a in g.nodes(data=True):
        if a["kind"] != "chapter":
            continue
        want = [d for _, d, e in g.out_edges(c, data=True) if e["rel"] == "LOCATED_AT"]
        evs = [s for s, _, e in g.in_edges(c, data=True) if e["rel"] == "BELONGS_TO" and g.nodes[s]["kind"] == "event"]
        got = {d for ev in evs for _, d, e in g.out_edges(ev, data=True) if e["rel"] == "LOCATED_AT"}
        if not (want and got):
            continue
        near = lambda p: {p, *plotplace.inside(g, p)} | {q for q in got for q2 in [q] if p in plotplace.inside(g, q2)}  # noqa: E731
        for p in want:
            if not (near(p) & got):
                out.append(_f("chapter-place-unused", "warning", f"{a['title']} is set in {g.nodes[p]['title']}, and none of its events happens there", [c, p]))
    return out


# ---- time, place and state (specs `plot-template-engine` E15 to E27): the same checks the explorer shows, as findings that are cached and carry a severity
@analyzer("time.contradiction", 1, ("timeline",), (), ("PRECEDES", "DURING", "OVERLAPS", "SIMULTANEOUS_WITH", "CAUSES"), due="Events")
def _time_contradiction(g, stage):
    """A stored time relation the times disprove, a loop in BEFORE, a cause after its effect. A confirmed contradiction (both times exact) is an error; the same with an approximate time is a warning."""
    pr = plottime.problems(g)
    return [_f("time-" + ("error" if sev == "errors" else "warning"), "error" if sev == "errors" else "warning", row["message"], [row["node"], *([row["other"]] if row.get("other") else [])])
            for sev in ("errors", "warnings") for row in pr[sev]]


@analyzer("time.untimed", 1, ("timeline",), ("event",), (), due="Events")
def _untimed(g, stage):
    """An event the app cannot place in the story's own time: no day, or a time it cannot read. It is placed by a relation or it is not placed."""
    ts = plottime.timed(g)
    placed = lambda i: (i in ts and ts[i]["start"] is not None) or any(e["rel"] in plottime.STORED for _, _, e in [*g.in_edges(i, data=True), *g.out_edges(i, data=True)])  # noqa: E731
    return [_f("no-story-time", "warning", f"{a['title']} has no story time", [i]) for i, a in _events(g) if not placed(i)]


@analyzer("place.contradiction", 1, ("setting", "character", "timeline"), (), ("LOCATED_AT", "PLACE", "CONTAINS", "CHARACTER"), due="Events")
def _place_contradiction(g, stage):
    """A place that holds itself, a person in two separate places at once, a place link that ends before it starts, a state change whose previous value is not the state the entity was in."""
    pr = plotplace.problems(g)
    return [_f("place-" + ("error" if sev == "errors" else "warning"), "error" if sev == "errors" else "warning", row["message"], [x for x in (row.get("node"), row.get("other")) if x])
            for sev in ("errors", "warnings") for row in pr[sev]]


def _realised_by(g) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for s, d, e in g.edges(data=True):
        if e["rel"] == "REALIZES" and g.nodes[s]["kind"] == "event":
            out.setdefault(d, []).append(s)
    return out


@analyzer("crime.fact-discovery", 1, ("crime", "timeline"), (), ("REALIZES", "FACTS"), due="Events")
def _fact_discovery(g, stage):
    """A milestone that cites a crime fact is realised by an event; that event cannot show the fact before the fact happens. Both exact is an error, otherwise a warning (a foreshadowing may be meant)."""
    ts, real, out = plottime.timed(g), _realised_by(g), []
    for m, evs in real.items():
        for _, f, e in g.out_edges(m, data=True):
            if e["rel"] != "FACTS" or f not in ts or ts[f]["start"] is None:
                continue
            timed_ = [ev for ev in evs if ev in ts and ts[ev]["start"] is not None]
            if timed_ and all(ts[ev]["end"] < ts[f]["start"] for ev in timed_):  # a milestone over a whole night is realised by several events: it is shown once one of them reaches the fact
                both = ts[f]["precision"] == "exact" and all(ts[ev]["precision"] == "exact" for ev in timed_)
                out.append(_f("fact-shown-before-it-happens", "error" if both else "warning", f"{g.nodes[m]['title']} cites {g.nodes[f]['title']}, but every event that realises it ({', '.join(g.nodes[ev]['title'] for ev in timed_)}) is before that fact happens", [*timed_, m, f]))
    return out


@analyzer("crime.fact-uncovered", 1, ("crime",), ("fact",), ("REALIZES", "FACTS"), due="Events")
def _fact_uncovered(g, stage):
    """A canonical crime fact no event ever shows: no milestone that cites it is realised by an event."""
    real = _realised_by(g)
    cited = {f for m, evs in real.items() for _, f, e in g.out_edges(m, data=True) if e["rel"] == "FACTS"}
    facts = [(i, a) for i, a in g.nodes(data=True) if a["store"] == "crime" and a["kind"] == "fact"]
    if not any(e["rel"] == "FACTS" for _, _, e in g.edges(data=True)):
        return []
    return [_f("fact-never-shown", "warning", f"{a['title']} is never shown by any event", [i]) for i, a in facts if i not in cited]


def _dom_of(g, i: str) -> list[str]:
    """The domain of the view a node's finding belongs to: where its store lives."""
    return [{"character": "character", "relationship": "relationship", "psychological": "psychology", "setting": "setting", "crime": "crime"}.get(g.nodes[i]["store"], "plot")]


def _owner_of(g, i: str) -> str | None:
    return next((x for x, _, e in g.in_edges(i, data=True) if e["rel"] == "OWNS"), None)


def _placed_by(g, i: str) -> list[str]:
    """The sequences and chapters that carry a milestone (the plot planned it) as against the events that realise it."""
    return [s for s, _, e in g.in_edges(i, data=True) if e["rel"] == "REALIZES" and g.nodes[s]["kind"] in ("sequence", "chapter")]


@analyzer("milestone.unrealised", 2, ("character", "psychology", "relationship", "setting", "crime"), ("milestone",), ("REALIZES",), due="Events")
def _milestone_unrealised(g, stage):
    """A development a Bible entry plans (a character, relationship, psychology, atmosphere, manipulation, obsession, perception, crime or investigation milestone) that no event realises. Each finding says whether the plot
    ever placed it, and how important its owner is: a milestone the plot placed and no event carries out is a broken chain, one the plot never placed is a plan the story dropped."""
    if not any(e["rel"] == "REALIZES" for _, _, e in g.edges(data=True)):
        return []
    done = set(_realised_by(g))
    out = []
    for i, a in g.nodes(data=True):
        if a["kind"] != "milestone" or i in done:
            continue
        own = _owner_of(g, i)
        imp = (g.nodes[own]["fields"].get("importance", "") if own else "").strip().lower()
        by = _placed_by(g, i)
        out.append(_f("milestone-never-realised", "warning", f"{a['title']} is planned and no event realises it" + (f" (the plot placed it in {', '.join(g.nodes[x]['title'] for x in by)})" if by else " (the plot never placed it either)"),
                      [i, *by], importance=imp, placed=bool(by), domains=_dom_of(g, i)))
    return out


@analyzer("suspense.reveal-hook-tension", 1, ("suspense", "pacing"), ("chapter",), (), due="Chapters")
def _reveal_hook_tension(g, stage):
    """A chapter that ends on a revelation, at a suspense level of 2 or less: the turn lands with no tension behind it."""
    out = []
    for i, a in g.nodes(data=True):
        if a["kind"] == "chapter" and "reveal" in a["fields"].get("hook type", "").lower() and (t := _level(a, "suspense level")) is not None and t <= 2:
            out.append(_f("reveal-at-low-tension", "warning", f"{a['title']} ends on a revelation at suspense level {t}", [i]))
    return out


@analyzer("enrich.model-links", 1, ("plot",), (), (), due="Chapters")
def _model_links(g, stage):
    """Links only a model proposed (the text does not state them): they count in every analysis, and QA is told to read them. One finding, not one per link."""
    mine = [(s, d, e) for s, d, e in g.edges(data=True) if e.get("qualifiers", {}).get("source") == "model" and e["rel"] != "CARRIES"]  # an emphasis weight is always a reader's judgement
    if not mine:
        return []
    return [_f("model-only-links", "warning", f"{len(mine)} link(s) come from a model and are not stated in the text: " + "; ".join(f"{g.nodes[s]['title']} {e['rel']} {g.nodes[d]['title']}" for s, d, e in mine[:6]) + (" ..." if len(mine) > 6 else ""),
               sorted({s for s, _, _ in mine}))]


# ---- run: cache, full checkpoints, metrics
def _inputs(g: nx.MultiDiGraph, a: Analyzer, stage: str) -> str:
    """A hash of exactly what the analyzer reads, so an unrelated change reuses its result."""
    nodes = sorted((i, d["title"], json.dumps(d["fields"], sort_keys=True), d["body"], json.dumps(d["unresolved"])) for i, d in g.nodes(data=True) if not a.kinds or d["kind"] in a.kinds)
    edges = sorted((s, d, e["rel"], json.dumps(e.get("qualifiers", {}), sort_keys=True)) for s, d, e in g.edges(data=True) if not a.rels or e["rel"] in a.rels) if a.rels else []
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


# ---- stage profile: what the stage's own template asks for against what the graph holds
def _section_nodes(g: nx.MultiDiGraph, secs: list[dict], sec: dict) -> list[tuple[str, dict]]:
    """The nodes a template section wrote. A link section writes edges, not nodes. A child section is told from its siblings by the kind of the entry that owns it (a milestone of a psychology entry, of an obsession entry)."""
    if sec.get("link"):
        return []
    rows = [(i, a) for i, a in g.nodes(data=True) if a["store"] == sec["store"] and a["kind"] == sec["kind"]]
    if sec.get("parent"):
        par = next((p for p in secs if p["id"] == sec["parent"]), None)
        if par:
            own = lambda i: next((s for s, _, e in g.in_edges(i, data=True) if e["rel"] == "OWNS"), None)  # noqa: E731
            return [(i, a) for i, a in rows if (o := own(i)) and g.nodes[o]["store"] == par["store"] and g.nodes[o]["kind"] == par["kind"]]
    return [(i, a) for i, a in rows if not any(e["rel"] == "OWNS" for _, _, e in g.in_edges(i, data=True))]


def profile(ctx, project: str, g: nx.MultiDiGraph) -> dict:
    """Per stage and per section of its template: entries found against the cardinality, required fields filled, and for an enum field with many values how many of them the story uses (the Hero's Journey stages).
    Counts only: nothing here is a length or a score."""
    stages = []
    for stage in STAGES:
        try:
            c = plottemplates.contract_for(ctx, project, stage) if ctx is not None else None
        except sqlite3.OperationalError:  # a context with no project documents (a script): the newest saved versions
            c = plottemplates.contract_for(ctx, None, stage)
        secs = ((c or {}).get("template") or {}).get("sections") or []
        if not secs:
            continue
        rows, gaps = [], []
        for sec in secs:
            nodes = _section_nodes(g, secs, sec)
            twins = [t for t in secs if t is not sec and not t.get("link") and not t.get("parent") and t["store"] == sec["store"] and t["kind"] == sec["kind"]]
            if twins:  # two sections write the same kind (a protagonist and a villain are both characters): each takes the entries whose `role` is its own name
                nodes = [(i, a) for i, a in nodes if a["fields"].get("role", "").strip().lower() == sec["id"]]
            lo, _, hi = str(sec.get("cardinality", "0..n")).partition("..")
            low, high = int(lo or 0), (None if hi in ("n", "") else int(hi))
            ok = len(nodes) >= low and (high is None or len(nodes) <= high)
            req = [n for n, f in sec["fields"].items() if f.get("state") == "required" and not f.get("included") and not f.get("by")]
            empty = [(i, n) for i, a in nodes if a["stage"] == stage for n in req if not str(a["fields"].get(n, "")).strip() and n not in a["fields"]]  # a later stage that enriched the entry wrote its own fields: only this stage's own entries are held to this stage's template
            enums = []
            for n, f in sec["fields"].items():
                if f.get("type") == "enum" and len(f.get("values") or []) >= 5 and nodes and not sec.get("parent"):
                    used = {str(a["fields"].get(n, "")).strip().lower() for _, a in nodes}
                    miss = [v for v in f["values"] if v.lower() not in used]
                    enums.append({"field": n, "used": len(f["values"]) - len(miss), "of": len(f["values"]), "missing": miss})
            rows.append({"section": sec["id"], "found": len(nodes), "cardinality": sec.get("cardinality"), "ok": ok, "requiredEmpty": len(empty), "enums": enums})
            if not ok:
                gaps.append(_f("section-count", "warning", f"{stage}: section {sec['id']} has {len(nodes)} entries and the template asks for {sec.get('cardinality')}", [], stage=stage))
            if empty:
                gaps.append(_f("required-empty", "warning", f"{stage}: {len(empty)} required field(s) of {sec['id']} are empty ({', '.join(sorted({n for _, n in empty})[:4])})", [i for i, _ in empty][:6], stage=stage))
            for en in enums:
                if en["missing"] and en["of"] >= 10 and sec["fields"][en["field"]].get("state") == "required" and "order" in sec["fields"]:  # a required choice of ten or more values on an ordered section is a structure (the Hero's Journey): every value is covered, or skipped with a reason
                    gaps.append(_f("enum-coverage", "warning", f"{stage}: {sec['id']} uses {en['used']} of {en['of']} {en['field']} values; none for {', '.join(en['missing'][:6])}", [], stage=stage))
        stages.append({"stage": stage, "sections": rows, "findings": gaps})
    return {"label": "counts against the template, not quality", "stages": stages}


# ---- the views (the story engineering UI): each analyzer's domains say which views its findings belong to; one pass over all of them against the plot
VIEWS = (("graph", "Knowledge graph", "Entities, milestones and dependencies.", ("plot", "intent")), ("timeline", "Story timeline", "Canonical chronology and narrative presentation.", ("timeline",)),
         ("spatial", "Spatial graph", "Locations, hierarchy and character associations.", ("setting",)), ("character", "Character timeline", "Activities, relationships and development.", ("character", "relationship")),
         ("psychology", "Psychological timeline", "Beliefs, perceptions and state changes.", ("psychology",)), ("crime", "Crime timeline", "Incidents, evidence and discoveries.", ("crime",)),
         ("knowledge", "Knowledge timeline", "Who knows what, and when.", ("suspense",)), ("narrative", "Narrative analytics", "Emotion, pacing, suspense and effectiveness.", ("emotion", "pacing", "suspense", "intent")))


def views(findings: list[dict]) -> list[dict]:
    out = []
    for vid, title, about, doms in VIEWS:
        mine = [f for f in findings if set(f.get("domains", [])) & set(doms) or (vid == "graph" and f["analyzer"] == "stage.profile")]
        out.append({"id": vid, "title": title, "about": about, "domains": list(doms), "analyzers": sorted({f["analyzer"] for f in mine}), "error": sum(f["severity"] == "error" for f in mine),
                    "warning": sum(f["severity"] == "warning" for f in mine), "deferred": sum(f["severity"] == "deferred" for f in mine), "findings": mine})
    return out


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
    try:
        res["profile"] = profile(ctx if not req.get("into") else None, str(req.get("projectId") or ""), g)
    except Exception:  # a trial folder with no project has no template to hold the graph against
        res["profile"] = {"label": "counts against the template, not quality", "stages": []}
    late = lambda st: STAGES.index(stage) < STAGES.index(st)  # noqa: E731
    for st in res["profile"]["stages"]:
        for f in st["findings"]:
            res["findings"].append({"analyzer": "stage.profile", "revision": 1, "domains": ["plot"], **f, **({"severity": "deferred", "dueStage": st["stage"]} if late(st["stage"]) else {})})
    res["counts"] = {k: sum(f["severity"] == k for f in res["findings"]) for k in ("error", "warning", "deferred")}
    res["views"] = views(res["findings"])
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


def layers(g: nx.MultiDiGraph) -> dict:
    """Per sequence, chapter and event, in story order: the declared emotion, intensity and tension and how much it carries of each genre, subgenre and theme. Declared values only: nothing here is a rating
    and nothing is guessed. `declared` says whether the project writes any of them at all, so a screen can tell "not declared" from "zero"."""
    intents = [{"id": i, "title": a["title"], "kind": a["kind"]} for i, a in _intents(g)]
    rows = []
    for kind, layer in (("sequence", "Plot structure"), ("beat", "Plot structure"), ("chapter", "Chapters"), ("event", "Events")):
        for i, a in _ordered(g, kind):
            f = a["fields"]
            rows.append({"id": i, "layer": layer, "kind": kind, "title": a["title"], "order": _num(f.get("order")), "emotion": f.get("emotion", ""), "emotionLevel": _level(a, "emotion level"),
                         "intensity": _level(a, "intensity"), "tension": _level(a, "tension"), "carries": _carries(g, i), "chapter": _chapter_of(g, i) if kind == "event" else None})
    return {"declared": _declared(g), "intents": intents, "items": rows}


PAIRS = (("emotion", "emotionLevel"), ("pacing", "intensity"), ("suspense", "tension"))  # the rating dimension that judges each declared value
GAP = 2  # a declared value this far from the raters' mean is shown as a gap


def assessed(items: list[dict], rows: list[dict], settings: dict) -> list[dict]:
    """Add what raters said (scope = the item's id, the newest version rated) beside what the lead declared, and a gap where they are `GAP` or more apart. Kept apart: neither replaces the other."""
    from . import plotstores

    vals = [v for v in plotstores.combined(rows, settings)["values"] if v["enough"]]
    for it in items:
        mine = {}
        for dim, key in PAIRS:
            got = [v for v in vals if v["scope"] == it["id"] and v["dimension"] == dim]
            if got:
                top = max(got, key=lambda v: v["version"])
                mine[dim] = {"mean": top["mean"], "raters": top["raters"], "version": top["version"], "disagree": top["disagree"], "declared": it.get(key),
                             "gap": (abs(top["mean"] - it[key]) if it.get(key) is not None else None)}
        it["assessed"] = mine
        it["gaps"] = [d for d, x in mine.items() if x["gap"] is not None and x["gap"] >= GAP]
    return items


def layers_cmd(ctx, req: dict) -> dict:
    from . import plotsettings, plotstores

    folder = plotgraph._folder(ctx, req)
    g, n = plotgraph.load(folder, int(req["version"]) if req.get("version") else None)
    out = {"version": n} | layers(g)
    try:
        settings = plotsettings.get(ctx, records.text(req, "projectId", required=True)) or plotsettings.DEFAULTS
    except Exception:  # a folder run for a trial has no project
        settings = plotsettings.DEFAULTS
    assessed(out["items"], plotstores._ratings(folder), settings)
    return out | {"gaps": sum(len(i["gaps"]) for i in out["items"])}


def registry_cmd(ctx, req: dict) -> dict:
    return {"analyzers": [{"id": a.id, "revision": a.revision, "domains": list(a.domains), "dueStage": a.due, "reads": {"kinds": list(a.kinds), "relations": list(a.rels)}} for a in REGISTRY.values()]}


COMMANDS = {("studio", "plot2-analyse"): analyse, ("studio", "plot2-findings"): findings_cmd, ("studio", "plot2-weakness"): weakness_cmd, ("studio", "plot2-analyzers"): registry_cmd, ("studio", "plot2-layers"): layers_cmd}
