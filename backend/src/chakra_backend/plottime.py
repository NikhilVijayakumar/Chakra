"""Time in the plot graph (OpenSpec plot-template-engine E16 to E24, tasks 6.1 and 6.2).

An entry that carries the `temporal` field group (plottemplatedata.GROUPS) has a time. Day 1 is the first day of the story and the anchor, so a story minute is
(day - 1) * 1440 + the minute of the day: Day 1 00:00 is 0, Day 0 is negative. Nothing here calls a model: the chronological order is derived, never written (E24).

`PRECEDES` is the stored BEFORE (the field `before`); AFTER is its inverse and is derived. `DURING`, `OVERLAPS` and `SIMULTANEOUS_WITH` are stored once, by one of the two entries.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import networkx as nx

DAY = 1440
STORED = ("PRECEDES", "DURING", "OVERLAPS", "SIMULTANEOUS_WITH")


def _int(v: str) -> int | None:
    m = re.fullmatch(r"\s*(-?\d+)\s*", v or "")
    return int(m[1]) if m else None


def _minute(v: str) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", v or "")
    return int(m[1]) * 60 + int(m[2]) if m and int(m[1]) < 24 and int(m[2]) < 60 else None


def time_of(a: dict) -> dict | None:
    """The time an entry says, or None when it carries no time block. `start` and `end` are story minutes (None when the entry does not say when); `problems` are text the app could not read."""
    f = {k.lower(): (v or "").strip() for k, v in (a.get("fields") or {}).items()}
    prec = f.get("precision", "").lower()
    if not prec:
        return None
    out: dict = {"precision": prec, "start": None, "end": None, "problems": []}
    day, end_day = _int(f.get("day", "")), _int(f.get("end day", ""))
    tod, end_tod = _minute(f.get("time of day", "")), _minute(f.get("end time of day", ""))
    for label, raw, got in (("time of day", f.get("time of day", ""), tod), ("end time of day", f.get("end time of day", ""), end_tod)):
        if raw and got is None:
            out["problems"].append(f"{label} '{raw}' is not HH:MM")
    if prec == "unknown" or day is None:
        return out
    out["start"] = (day - 1) * DAY + (tod or 0)
    if end_day is not None:
        out["end"] = (end_day - 1) * DAY + (end_tod if end_tod is not None else DAY - 1)
    elif tod is not None:
        out["end"] = (day - 1) * DAY + end_tod if end_tod is not None else out["start"]
    else:
        out["end"] = out["start"] + DAY - 1  # a day with no time of day is the whole day
    if out["end"] < out["start"]:
        out["problems"].append("it ends before it starts")
        out["end"] = out["start"]
    return out


def day_of(minute: int, day1: str = "") -> str:
    """`Day 3 14:20` for a story minute; with the calendar date of Day 1 (E27), `Day 3 14:20 (2026-03-03)`."""
    d, m = divmod(minute, DAY)
    out = f"Day {d + 1} {m // 60:02d}:{m % 60:02d}"
    if day1:
        out += f" ({dt.date.fromisoformat(day1) + dt.timedelta(days=d)})"
    return out


def anchor(folder: Path) -> dict:
    """The optional calendar date of Day 1 (`day1`, `YYYY-MM-DD`) and every earlier value of it; every other date is derived from it (E27)."""
    f = folder / "calendar.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"day1": "", "history": []}


def set_anchor(folder: Path, day1: str) -> dict:
    """Set Day 1's date (empty clears it). The old value is kept in `history`: the dates of the timelines are derived on every read, so they follow at once and nothing stale is stored."""
    if day1:
        dt.date.fromisoformat(day1)
    a = anchor(folder)
    if a["day1"] != day1:
        a["history"].append({"day1": a["day1"], "until": dt.datetime.now().isoformat(timespec="seconds")})
        a["day1"] = day1
        (folder / "calendar.json").write_text(json.dumps(a, indent=1), encoding="utf-8")
    return a


def coverage(g: nx.MultiDiGraph, nid: str) -> list[dict]:
    """The story time a chapter, sequence or the whole plot covers, from the events under it: merged intervals (several when the chapter jumps in time), never a written value."""
    seen, todo = {nid}, [nid]
    while todo:
        n = todo.pop()
        for s, _, e in g.in_edges(n, data=True):
            if e["rel"] in ("BELONGS_TO", "SEQUENCE") and s not in seen:
                seen.add(s)
                todo.append(s)
    spans = sorted((t["start"], t["end"]) for n in seen if (t := time_of(g.nodes[n])) and t["start"] is not None)
    out: list[list[int]] = []
    for a, b in spans:
        if out and a <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [{"start": a, "end": b, "at": day_of(a), "until": day_of(b)} for a, b in out]


def timed(g: nx.MultiDiGraph) -> dict[str, dict]:
    return {n: t for n, a in g.nodes(data=True) if (t := time_of(a))}


def chronology(g: nx.MultiDiGraph, day1: str = "") -> dict:
    """The derived chronological order of the timed entries: a partial order. `order` lists the entries the times or a stored BEFORE put in order, each marked `tied` when nothing
    puts it after the one before it (the tie is shown in id order, it is not calculated). `unordered` lists the entries that say no time and no relation: the app cannot place them."""
    ts = timed(g)
    known = {n: t for n, t in ts.items() if t["start"] is not None}
    d = nx.DiGraph()
    d.add_nodes_from(known)
    for a in known:
        for b in known:
            if a != b and known[a]["end"] < known[b]["start"]:
                d.add_edge(a, b)
    d.add_nodes_from(ts)  # an entry of unknown time is placed only by a relation
    skipped = []
    for s, t, e in g.edges(data=True):  # a stored BEFORE is used unless it contradicts what the times and the earlier relations already say: then it is left out and listed (problems() reports it)
        if e["rel"] == "PRECEDES" and s in ts and t in ts:
            if nx.has_path(d, t, s):
                skipped.append({"from": s, "to": t})
            else:
                d.add_edge(s, t)
    related = {n for s, t, e in g.edges(data=True) if e["rel"] in STORED for n in (s, t)}
    unordered = sorted(n for n, t in ts.items() if t["start"] is None and n not in related)
    seq = [n for n in nx.lexicographical_topological_sort(d) if n not in unordered]
    out, prev = [], None
    for n in seq:
        out.append({"node": n, "title": g.nodes[n]["title"], "start": ts[n]["start"], "end": ts[n]["end"], "at": day_of(ts[n]["start"], day1) if ts[n]["start"] is not None else "", "tied": prev is not None and not nx.has_path(d, prev, n)})
        prev = n
    return {"order": out, "unordered": unordered, "leftOut": skipped}


def problems(g: nx.MultiDiGraph) -> dict:
    """What the stored relations say against the times (E19, E25). `errors` are confirmed contradictions: both times are exact and the relation is false, or the stored BEFORE has a loop.
    `warnings` are the same disagreement when a time is only approximate, a range or unknown, and text the app could not read."""
    ts = timed(g)
    errors, warnings = [], []
    for n, t in ts.items():
        for p in t["problems"]:
            warnings.append({"node": n, "message": p})
    for s, d, e in g.edges(data=True):
        if e["rel"] not in STORED or s not in ts or d not in ts:
            continue
        a, b = ts[s], ts[d]
        if a["start"] is None or b["start"] is None:
            continue
        rel = e["rel"]
        bad = {"PRECEDES": a["end"] > b["start"], "DURING": not (b["start"] <= a["start"] and a["end"] <= b["end"]), "OVERLAPS": a["end"] < b["start"] or b["end"] < a["start"],
               "SIMULTANEOUS_WITH": a["start"] != b["start"]}[rel]
        if bad:
            row = {"node": s, "other": d, "relation": rel, "message": f"{s} {rel.lower().replace('_', ' ')} {d}, but its time is {day_of(a['start'])} to {day_of(a['end'])} and the other's is {day_of(b['start'])} to {day_of(b['end'])}"}
            (errors if a["precision"] == "exact" and b["precision"] == "exact" else warnings).append(row)
    before = nx.DiGraph((s, d) for s, d, e in g.edges(data=True) if e["rel"] == "PRECEDES")
    for c in list(nx.simple_cycles(before))[:5]:
        errors.append({"node": c[0], "message": "BEFORE goes round in a circle: " + " > ".join(c + [c[0]])})
    for s, d, e in g.edges(data=True):  # a cause is not later than its effect
        if e["rel"] == "CAUSES" and s in ts and d in ts and ts[s]["start"] is not None and ts[d]["start"] is not None and ts[s]["start"] > ts[d]["end"]:
            row = {"node": s, "other": d, "relation": "CAUSES", "message": f"{s} is the cause of {d} but happens after it ({day_of(ts[s]['start'])} against {day_of(ts[d]['end'])})"}
            (errors if ts[s]["precision"] == "exact" and ts[d]["precision"] == "exact" else warnings).append(row)
    return {"errors": errors, "warnings": warnings}
