"""Does each layer expand the one above it (spec `plot-expansion-by-structure`, decisions X2, X3)? Deterministic: no model call. Read from the graph a stage builds:
a sequence PLACES a milestone with a REALIZES link; the chapters of the sequence must realize it, and the events of those chapters. An outline entry (`beat`) of a sequence is
developed by a chapter (`outline`), an outline entry of a chapter by an event. Each gap names the layer that dropped it, so the repair goes to its lead."""
from __future__ import annotations

import networkx as nx


def _t(g: nx.MultiDiGraph, i: str) -> str:
    return g.nodes[i]["title"]


def gaps(g: nx.MultiDiGraph) -> list[dict]:
    out: list[dict] = []
    edges = [(s, d, a["rel"]) for s, d, a in g.edges(data=True)]
    realizes: dict[str, set[str]] = {}  # node -> the milestones it realizes
    for s, d, r in edges:
        if r == "REALIZES" and g.nodes[d]["kind"] == "milestone":
            realizes.setdefault(s, set()).add(d)
    chapters_of: dict[str, set[str]] = {}  # sequence -> chapters
    events_of: dict[str, set[str]] = {}  # chapter -> events
    developed: dict[str, set[str]] = {}  # outline entry -> the chapters / events that develop it
    for s, d, r in edges:
        if r == "SEQUENCE" and g.nodes[s]["kind"] == "chapter":
            chapters_of.setdefault(d, set()).add(s)
        elif r == "BELONGS_TO" and g.nodes[s]["kind"] == "event" and g.nodes[d]["kind"] == "chapter":
            events_of.setdefault(d, set()).add(s)
        elif r == "OUTLINE" and g.nodes[d]["kind"] == "beat":
            developed.setdefault(d, set()).add(s)
    owner = {d: s for s, d, r in edges if r == "OWNS" and g.nodes[d]["kind"] == "beat"}
    for beat, parent in owner.items():
        if not developed.get(beat):
            layer = "Chapters" if g.nodes[parent]["kind"] == "sequence" else "Events"
            out.append({"check": "outline not developed", "node": beat, "of": parent, "layer": layer,
                        "message": f"{_t(g, beat)} (an outline entry of {_t(g, parent)}) is not developed by any {'chapter' if layer == 'Chapters' else 'event'}"})
    for seq, ms in realizes.items():
        if g.nodes[seq]["kind"] != "sequence":
            continue
        for m in sorted(ms):
            chs = chapters_of.get(seq, set())
            hit = [c for c in chs if m in realizes.get(c, set())]
            if not hit:
                out.append({"check": "placed milestone not realized by a chapter", "node": m, "of": seq, "layer": "Chapters",
                            "message": f"{_t(g, m)} is placed in {_t(g, seq)} but no chapter of it realizes it"})
                continue
            for c in hit:
                if not any(m in realizes.get(e, set()) for e in events_of.get(c, set())):
                    out.append({"check": "realized milestone not realized by an event", "node": m, "of": c, "layer": "Events",
                                "message": f"{_t(g, m)} is realized by chapter {_t(g, c)} but no event of it realizes it"})
    for c in (n for n, a in g.nodes(data=True) if a["kind"] == "chapter"):
        for m in sorted(realizes.get(c, set())):
            seqs = [d for s, d, r in edges if s == c and r == "SEQUENCE"]
            if seqs and not any(m in realizes.get(q, set()) for q in seqs):
                out.append({"check": "chapter realizes a milestone its sequence did not place", "node": m, "of": c, "layer": "Plot structure",
                            "message": f"chapter {_t(g, c)} realizes {_t(g, m)} but its sequence does not place it"})
    return out
