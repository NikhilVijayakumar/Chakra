"""Domain views and story intent over the v2 graph (spec `plot-v2-templates-and-domains`). Nothing here is stored: each view is a filter or a derivation over one version of `plotgraph`.

Eleven domains: plot, character, setting, crime, relationship, technology, psychology, emotion, pacing (stores of the graph) and timeline and suspense (derived). A domain a genre does not use is
reported as not applicable, not as missing. Intent (themes, subgenres, protagonists, villains) is judged against what the stage the project has reached should already hold.
"""
from __future__ import annotations

import re
from pathlib import Path

import networkx as nx

from . import plotgraph, plottemplates, records

STORE_DOMAINS = {"plot": "plot", "character": "character", "setting": "setting", "crime": "crime", "relationship": "relationship", "technology": "technology", "psychology": "psychological",
                 "emotion": "emotion", "pacing": "pacing"}
STORE_DOMAINS_INV = {v: k for k, v in STORE_DOMAINS.items()}
DERIVED = ("timeline", "suspense")
DOMAINS = (*STORE_DOMAINS, *DERIVED)
STAGE_ORDER = ("Core idea", "Bible", "Plot structure", "Chapters", "Events")
# what a theme, subgenre, protagonist or villain should be linked to by the end of each stage: node kinds
EXPECT = {"Core idea": (), "Bible": ("character",), "Plot structure": ("character", "sequence", "beat"), "Chapters": ("character", "sequence", "beat", "chapter"),
          "Events": ("character", "sequence", "beat", "chapter", "event")}
SERVING = {"DEVELOPS", "EMBODIES", "SETS_UP", "PAYS_OFF", "PARTICIPATES_IN", "MENTIONS", "BELONGS_TO", "CARRIES"}


def domain(g: nx.MultiDiGraph, name: str, not_applicable: tuple[str, ...] = ()) -> dict:
    """The nodes of one domain and the edges among them, plus the edges to the canonical events they share (an event keeps one id in every domain)."""
    if name in not_applicable:
        return {"domain": name, "applicable": False, "nodes": [], "edges": []}
    if name in DERIVED:
        return {"domain": name, "applicable": True, "derived": True, **(timeline(g) if name == "timeline" else suspense(g))}
    store = STORE_DOMAINS[name]
    ids = {i for i, a in g.nodes(data=True) if a["store"] == store}
    events = {i for i, a in g.nodes(data=True) if a["kind"] == "event"}
    edges = [{"id": k, "from": s, "to": d, "rel": a["rel"]} for s, d, k, a in g.edges(keys=True, data=True) if (s in ids and (d in ids or d in events)) or (d in ids and s in events)]
    shown = ids | {x for e in edges for x in (e["from"], e["to"]) if x in events}
    return {"domain": name, "applicable": True, "nodes": [{"id": i, "kind": g.nodes[i]["kind"], "title": g.nodes[i]["title"], "store": g.nodes[i]["store"]} for i in sorted(shown)], "edges": edges,
            "empty": not ids}


def _num(v: str) -> int | None:
    m = re.fullmatch(r"\s*(\d+)\s*", v or "")
    return int(m[1]) if m else None


def timeline(g: nx.MultiDiGraph) -> dict:
    """Three orders kept apart: story-world order (`order`), narrative presentation (`presented`) and discovery (`discovered`). A time that is not given stays unknown; none is made up."""
    rows = []
    for i, a in g.nodes(data=True):
        if a["kind"] != "event":
            continue
        f = a["fields"]
        rows.append({"id": i, "title": a["title"], "story": _num(f.get("order")), "presented": _num(f.get("presented")), "discovered": _num(f.get("discovered")),
                     "storyTime": f.get("story time", "").strip() or "unknown", "status": f.get("status", "").strip().lower() or "unset"})
    key = lambda k: sorted((r for r in rows if r[k] is not None), key=lambda r: (r[k], r["id"]))  # noqa: E731
    return {"orders": {"story": [r["id"] for r in key("story")], "presented": [r["id"] for r in key("presented")], "discovered": [r["id"] for r in key("discovered")]}, "events": rows,
            "unplaced": [r["id"] for r in rows if r["story"] is None]}


def suspense(g: nx.MultiDiGraph) -> dict:
    """A question opens at an event whose `clue` names it and closes at a later event (by story order) whose `reveal` repeats it. Matching is by words, so the view says how it matched."""
    ev = sorted(((_num(a["fields"].get("order")), i, a) for i, a in g.nodes(data=True) if a["kind"] == "event"), key=lambda x: (x[0] is None, x[0] or 0, x[1]))
    slug = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    out = []
    for n, (o, i, a) in enumerate(ev):
        clue = a["fields"].get("clue", "").strip()
        if not clue:
            continue
        close = next((j for _, j, b in ev[n + 1:] if slug(clue) and slug(clue) in slug(b["fields"].get("reveal", ""))), "")
        out.append({"question": clue, "opens": i, "closes": close, "open": not close})
    return {"questions": out, "open": sum(q["open"] for q in out), "method": "a reveal that repeats the clue's words, at a later event"}


def _implied(g: nx.MultiDiGraph, i: str, a: dict) -> set[str]:
    """What the graph implies but no single edge says. An intent entry: the characters who take part in the events that carry it, the viewpoint of the chapters that carry it. A character: the chapters their events are in
    and the sequences of those chapters. A character is never implied for a weight of zero."""
    out: set[str] = set()
    if a["kind"] in ("theme", "subgenre", "genre"):
        for s, _, e in g.in_edges(i, data=True):
            if e["rel"] != "CARRIES" or int(e.get("qualifiers", {}).get("weight", 0)) <= 0:
                continue
            if g.nodes[s]["kind"] == "event":
                out |= {c for c, _, x in g.in_edges(s, data=True) if x["rel"] == "PARTICIPATES_IN" and g.nodes[c]["kind"] == "character"}
            elif g.nodes[s]["kind"] == "chapter":
                out |= {c for _, c, x in g.out_edges(s, data=True) if x["rel"] == "VIEWPOINT"}
    elif a["kind"] == "character":
        for _, ev, e in g.out_edges(i, data=True):
            if e["rel"] == "PARTICIPATES_IN" and g.nodes[ev]["kind"] == "event":
                for _, ch, x in g.out_edges(ev, data=True):
                    if x["rel"] == "BELONGS_TO" and g.nodes[ch]["kind"] == "chapter":
                        out.add(ch)
                        out |= {sq for _, sq, y in g.out_edges(ch, data=True) if y["rel"] == "SEQUENCE"}
    return out


def intent(g: nx.MultiDiGraph, stage: str) -> dict:
    """Each theme, subgenre, protagonist and villain: what is linked to it, what the stage `stage` should already show, and where it is weak (and which stage fixes it)."""
    want = EXPECT.get(stage, EXPECT["Events"])
    items = []
    for i, a in g.nodes(data=True):
        role = a["fields"].get("role", "").strip().lower()
        if a["kind"] in ("theme", "subgenre", "genre") or (a["kind"] == "character" and role in ("protagonist", "villain")):
            near = {n for n in [*g.predecessors(i), *g.successors(i)] if any(e["rel"] in SERVING for e in [*(g.get_edge_data(n, i) or {}).values(), *(g.get_edge_data(i, n) or {}).values()])}
            near |= _implied(g, i, a)  # the people, chapters and sequences the events it is carried by (or it takes part in) imply
            links: dict[str, int] = {}
            for n in near:
                k = g.nodes[n]["kind"]
                links[k] = links.get(k, 0) + 1
            missing = [k for k in ("character", "sequence", "chapter", "event") if k in want and not (links.get(k) or (k == "sequence" and links.get("beat")))]
            kind = role if role in ("protagonist", "villain") else a["kind"]
            if kind in ("protagonist", "villain") and "character" in missing:
                missing.remove("character")  # a character is its own person
            first = next((s for s in STAGE_ORDER if any(m in EXPECT[s] for m in missing)), "")
            items.append({"id": i, "title": a["title"], "kind": kind, "links": links, "missing": missing, "status": "weak" if missing else ("set up" if not want else "developing"),
                          "fixIn": first if missing else ""})
    return {"stage": stage, "items": sorted(items, key=lambda x: (x["kind"], x["id"])), "weak": sum(x["status"] == "weak" for x in items)}


# ---- commands
def _load(ctx, req: dict):
    project = records.text(req, "projectId", required=True)
    folder = Path(req["into"]) if req.get("into") else plotgraph.folder_of(ctx, project)
    g, n = plotgraph.load(folder, int(req["version"]) if req.get("version") else None)
    return g, n, ()  # every domain applies to the Psychological thriller


def domain_cmd(ctx, req: dict) -> dict:
    g, n, na = _load(ctx, req)
    name = records.text(req, "domain", required=True)
    if name not in DOMAINS:
        raise plotgraph.ChakraError("validation_failed", f"domain must be one of {', '.join(DOMAINS)}")
    return {"version": n} | domain(g, name, na)


def intent_cmd(ctx, req: dict) -> dict:
    g, n, _ = _load(ctx, req)
    return {"version": n} | intent(g, str(req.get("stage") or "Events"))


def domains_cmd(ctx, req: dict) -> dict:
    g, n, na = _load(ctx, req)
    return {"version": n, "domains": [{"domain": d, "applicable": d not in na, "nodes": 0 if d in DERIVED else sum(1 for _, a in g.nodes(data=True) if a["store"] == STORE_DOMAINS[d]),
                                       "derived": d in DERIVED} for d in DOMAINS]}


COMMANDS = {("studio", "plot2-domain"): domain_cmd, ("studio", "plot2-domains"): domains_cmd, ("studio", "plot2-intent"): intent_cmd}
