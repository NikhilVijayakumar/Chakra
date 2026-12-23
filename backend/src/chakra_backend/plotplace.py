"""Places, presence and state in the plot graph (OpenSpec plot-template-engine E20 to E23, tasks 6.4 to 6.7). All of it is derived from what the entries say; nothing here calls a model.

The shapes it reads (set by the templates, `Include: temporal` for the times):
- a place has a `parent` place: the edge `CONTAINS` runs parent -> child;
- a character's link child `place connection` is an edge character -> place, named by its `type` (LIVES_AT, WORKS_AT...), with the qualifiers `valid from` and `valid until`, each a story
  time (`Day 3 14:00`) or an event name;
- an event owns `participant` children (field `character`, `mode`, `place`) and `state change` children (field `entity`, `state type`, `new value`, optional `previous value`).
"""
from __future__ import annotations

import re

import networkx as nx

from . import plottime

MOMENT = re.compile(r"^\s*Day\s+(-?\d+)(?:\s+(\d{1,2}):(\d{2}))?\s*$", re.I)


def _by_title(g: nx.MultiDiGraph, name: str) -> str | None:
    n = (name or "").strip().lower()
    return next((i for i, a in g.nodes(data=True) if a["title"].strip().lower() == n or i.lower() == n), None)


def moment(g: nx.MultiDiGraph, text: str, end: bool = False) -> int | None:
    """A story minute from `Day 3 14:00`, or from an event name (its start, or its end when `end`)."""
    m = MOMENT.match(text or "")
    if m:
        return (int(m[1]) - 1) * plottime.DAY + (int(m[2]) * 60 + int(m[3]) if m[2] else 0)
    nid = _by_title(g, text)
    t = plottime.time_of(g.nodes[nid]) if nid else None
    return (t["end"] if end else t["start"]) if t and t["start"] is not None else None


def _field(a: dict, name: str) -> str:
    return next((v for k, v in (a.get("fields") or {}).items() if k.lower() == name), "").strip()


def _out(g, nid: str, rel: str) -> list[str]:
    return [d for _, d, e in g.out_edges(nid, data=True) if e["rel"] == rel]


def _owner(g, nid: str) -> str | None:
    return next((s for s, _, e in g.in_edges(nid, data=True) if e["rel"] == "OWNS"), None)


def hierarchy(g: nx.MultiDiGraph) -> nx.DiGraph:
    h = nx.DiGraph()
    h.add_edges_from((s, d) for s, d, e in g.edges(data=True) if e["rel"] == "CONTAINS")
    return h


def inside(g: nx.MultiDiGraph, place: str) -> list[str]:
    """The places that hold this one, nearest first."""
    h, out = hierarchy(g), []
    while place in h and (up := list(h.predecessors(place))) and up[0] not in out:
        out.append(up[0])
        place = up[0]
    return out


def associations(g: nx.MultiDiGraph, who: str) -> list[dict]:
    """The places a character is tied to by a link: the relation, the place and when it is valid."""
    out = []
    for _, d, e in g.out_edges(who, data=True):
        if g.nodes[d]["kind"] == "place" and e["rel"] not in ("CONTAINS", "LOCATED_AT"):
            q = e.get("qualifiers") or {}
            out.append({"relation": e["rel"], "place": d, "from": q.get("valid from", ""), "until": q.get("valid until", ""),
                        "start": moment(g, q.get("valid from", "")) if q.get("valid from") else None, "end": moment(g, q.get("valid until", ""), True) if q.get("valid until") else None})
    return out


def presence(g: nx.MultiDiGraph) -> list[dict]:
    """Every `participant` of every event: who, how (physical, remote, indirect), where and when."""
    out = []
    for n, a in g.nodes(data=True):
        if a["kind"] != "participant":
            continue
        ev = _owner(g, n)
        t = plottime.time_of(g.nodes[ev]) if ev else None
        who = (_out(g, n, "CHARACTER") or [None])[0]
        out.append({"node": n, "event": ev, "character": who, "mode": _field(a, "mode").lower(), "place": (_out(g, n, "PLACE") or [None])[0],
                    "start": t["start"] if t else None, "end": t["end"] if t else None, "exact": bool(t and t["precision"] == "exact")})
    return out


def where(g: nx.MultiDiGraph, who: str, minute: int) -> dict:
    """Where a character is at a story minute: the events they physically take part in then, and the places they are tied to then."""
    here = [p for p in presence(g) if p["character"] == who and p["start"] is not None and p["start"] <= minute <= p["end"]]
    tied = [x for x in associations(g, who) if (x["start"] is None or x["start"] <= minute) and (x["end"] is None or minute <= x["end"])]
    return {"present": [{"event": p["event"], "place": p["place"], "mode": p["mode"]} for p in here], "tied": tied}


def changes(g: nx.MultiDiGraph) -> list[dict]:
    """Every state change, in chronological order, with the previous value derived from the last change of the same entity and state type (E22)."""
    rows = []
    for n, a in g.nodes(data=True):
        if a["kind"] != "transition":
            continue
        ev = _owner(g, n)
        t = plottime.time_of(g.nodes[ev]) if ev else None
        ent = (_out(g, n, "ENTITY") or [None])[0]
        rows.append({"node": n, "event": ev, "entity": ent, "type": _field(a, "state type").lower(), "new": _field(a, "new value"), "said": _field(a, "previous value"),
                     "at": t["start"] if t and t["start"] is not None else None})
    rows.sort(key=lambda r: (r["at"] is None, r["at"] or 0, r["node"]))
    last: dict[tuple, str] = {}
    for r in rows:
        k = (r["entity"], r["type"])
        r["previous"] = last.get(k, "")
        last[k] = r["new"]
    return rows


def state_at(g: nx.MultiDiGraph, entity: str, minute: int) -> dict[str, str]:
    """The state of an entity at a story minute: the last change of each state type up to then."""
    out: dict[str, str] = {}
    for r in changes(g):
        if r["entity"] == entity and r["at"] is not None and r["at"] <= minute:
            out[r["type"]] = r["new"]
    return out


def timeline(g: nx.MultiDiGraph, nid: str) -> list[dict]:
    """Everything with a time that belongs to an entry or its children, in chronological order: its own milestones, the events it takes part in, the changes to it, what it is evidence in."""
    mine = {nid, *_out(g, nid, "OWNS")}
    found: dict[str, str] = {n: "its own" for n in mine}
    for n, a in g.nodes(data=True):
        if a["kind"] in ("participant", "transition"):
            ev = _owner(g, n)
            if ev and any(d in mine for d in _out(g, n, "CHARACTER") + _out(g, n, "ENTITY")):
                found.setdefault(ev, "takes part" if a["kind"] == "participant" else "changes")
    for s, d, e in g.edges(data=True):  # any other entry that names one of them, and has a time of its own
        if d in mine and s not in mine and e["rel"] not in ("OWNS", "MENTIONS", "CARRIES"):
            found.setdefault(s, e["rel"].lower().replace("_", " "))
    rows = []
    for n, why in found.items():
        t = plottime.time_of(g.nodes[n])
        if t and t["start"] is not None:
            rows.append({"node": n, "title": g.nodes[n]["title"], "why": why, "start": t["start"], "end": t["end"], "at": plottime.day_of(t["start"]), "precision": t["precision"]})
    return sorted(rows, key=lambda r: (r["start"], r["node"]))


def problems(g: nx.MultiDiGraph) -> dict:
    """The spatial and state checks (task 6.7): `errors` are confirmed contradictions, `warnings` what only looks wrong."""
    errors, warnings = [], []
    h = hierarchy(g)
    for c in list(nx.simple_cycles(h))[:5]:
        errors.append({"node": c[0], "message": "places hold one another in a circle: " + " > ".join(c + [c[0]])})
    seen = presence(g)
    for p in seen:
        if p["mode"] == "physical" and not p["place"]:
            warnings.append({"node": p["node"], "message": "a character takes part in person, but no place is named"})
    phys = [p for p in seen if p["mode"] == "physical" and p["character"] and p["place"] and p["start"] is not None]
    for i, a in enumerate(phys):
        for b in phys[i + 1:]:
            if a["character"] == b["character"] and a["place"] != b["place"] and a["start"] <= b["end"] and b["start"] <= a["end"] and a["event"] != b["event"]:
                row = {"node": a["node"], "other": b["node"], "message": f"{g.nodes[a['character']]['title']} is in person at {g.nodes[a['place']]['title']} ({g.nodes[a['event']]['title']}) and at {g.nodes[b['place']]['title']} ({g.nodes[b['event']]['title']}) at the same time"}
                nested = a["place"] in inside(g, b["place"]) or b["place"] in inside(g, a["place"])  # a room in a house is the house
                if not nested:
                    (errors if a["exact"] and b["exact"] else warnings).append(row)
    for who in {x for x, a in g.nodes(data=True) if a["kind"] == "character"}:
        for x in associations(g, who):
            if x["start"] is not None and x["end"] is not None and x["end"] < x["start"]:
                errors.append({"node": who, "message": f"{g.nodes[who]['title']} {x['relation'].lower().replace('_', ' ')} {g.nodes[x['place']]['title']} until a time before it starts"})
            for what in ("from", "until"):
                if x[what] and moment(g, x[what]) is None:
                    warnings.append({"node": who, "message": f"the time '{x[what]}' of {x['relation']} is neither `Day n HH:MM` nor the name of an event with a time"})
    for p in seen:  # age: a character cannot take part before they are born (their `age` is the age on Day 1)
        if not p["character"] or p["start"] is None:
            continue
        m = re.fullmatch(r"\s*(\d{1,3})\s*", _field(g.nodes[p["character"]], "age"))
        if m and p["start"] < -int(m[1]) * 365 * plottime.DAY:
            row = {"node": p["node"], "message": f"{g.nodes[p['character']]['title']} is {m[1]} on Day 1 but takes part in {g.nodes[p['event']]['title']} at {plottime.day_of(p['start'])}, before they were born"}
            (errors if p["exact"] else warnings).append(row)
    realized: dict[str, list[int]] = {}
    for s_, d_, e in g.edges(data=True):  # developmental order: a milestone is not realized before the milestone it follows (M2 before M1)
        if e["rel"] == "REALIZES" and g.nodes[s_]["kind"] == "event" and (t := plottime.time_of(g.nodes[s_])) and t["start"] is not None:
            realized.setdefault(d_, []).append(t["start"])
    owned: dict[str, list[tuple[int, str]]] = {}
    for s_, d_, e in g.edges(data=True):
        if e["rel"] == "OWNS" and g.nodes[d_]["kind"] == "milestone" and (m := re.search(r"(\d+)$", d_.rsplit(".", 1)[-1])):
            owned.setdefault(s_, []).append((int(m[1]), d_))
    for parent, ms in owned.items():
        ms.sort()
        for (_, a_), (_, b_) in zip(ms, ms[1:]):
            if a_ in realized and b_ in realized and min(realized[b_]) < min(realized[a_]):
                warnings.append({"node": b_, "message": f"{g.nodes[b_]['title']} is first realized before {g.nodes[a_]['title']}, which comes before it in {g.nodes[parent]['title']}"})
    for r in changes(g):
        if r["said"] and r["previous"] and r["said"].strip().lower() != r["previous"].strip().lower():
            errors.append({"node": r["node"], "message": f"the change says the {r['type']} was '{r['said']}' before, but the last change before it made it '{r['previous']}'"})
        if r["entity"] is None:
            warnings.append({"node": r["node"], "message": "a state change names no entry that exists"})
    return {"errors": errors, "warnings": warnings}


# ---- read commands for the views (the story timeline, the character timeline, the spatial graph)
def _g(ctx, req):
    from . import plotgraph, records

    folder = plotgraph._folder(ctx, req)
    db = plotgraph.open_db(folder)
    v = plotgraph._version_row(db, int(req["version"]) if req.get("version") else None)
    return folder, plotgraph._graph(db, __import__("json").loads(v["manifest"]))


def chronology_cmd(ctx, req: dict) -> dict:
    folder, g = _g(ctx, req)
    a = plottime.anchor(folder)
    return {**plottime.chronology(g, a["day1"]), "day1": a["day1"], "problems": plottime.problems(g)}


def timeline_cmd(ctx, req: dict) -> dict:
    from . import records

    folder, g = _g(ctx, req)
    who = _by_title(g, records.text(req, "target", required=True))
    if not who:
        return {"target": req.get("target"), "rows": [], "notFound": True}
    return {"target": who, "title": g.nodes[who]["title"], "rows": timeline(g, who), "coverage": plottime.coverage(g, who)}


def where_cmd(ctx, req: dict) -> dict:
    from . import records

    folder, g = _g(ctx, req)
    who = _by_title(g, records.text(req, "target", required=True))
    m = moment(g, records.text(req, "at", required=True))
    if not who or m is None:
        return {"notFound": True}
    return {"character": who, "at": plottime.day_of(m), **where(g, who, m), "state": state_at(g, who, m), "inside": {p["place"]: [g.nodes[x]["title"] for x in inside(g, p["place"])] for p in where(g, who, m)["present"] if p["place"]}}


def places_cmd(ctx, req: dict) -> dict:
    """The spatial graph: every place, what holds it, and the characters tied to it or in it, with when."""
    folder, g = _g(ctx, req)
    places = [{"id": n, "title": a["title"], "inside": inside(g, n), "ties": [{"character": s, "relation": e["rel"], "from": (e.get("qualifiers") or {}).get("valid from", ""), "until": (e.get("qualifiers") or {}).get("valid until", "")}
                                                                                for s, _, e in g.in_edges(n, data=True) if g.nodes[s]["kind"] == "character"]} for n, a in g.nodes(data=True) if a["kind"] == "place"]
    return {"places": places, "presence": presence(g)}


COMMANDS = {("studio", "plot2-chronology"): chronology_cmd, ("studio", "plot2-timeline"): timeline_cmd, ("studio", "plot2-where"): where_cmd, ("studio", "plot2-places"): places_cmd}
