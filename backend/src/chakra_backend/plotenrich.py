"""Graph enrichment (spec `plot-v2-layered-knowledge` §6b): code builds the first graph from the content, then a **separate** model call adds the links that need meaning.

The writer never sees any of this. For each item (or small group) of a stage the brief holds only the item's passage, its neighbours, a closed list of things it may link to, and the relations with what each
means. The model answers with link lines and nothing else:

    EVT-004 -USES-> TECH-002 | the journal search runs on the archive index
    CH-003 -CARRIES 2-> THEME-001 | the chapter turns on whom Iris can trust

**Code accepts only what it can check**, as `plotlink` does for craft knowledge: the relation is in the vocabulary, both ids are ones the model was shown, one end is the item it was asked about, a weight
(0-3) is given for CARRIES and for nothing else, a reason is given, and the link is not already in the graph. A rejected line is named; the caller asks once more for those lines only. Accepted links are
published as one candidate version (`plotgraph.add_model_links`) and kept while the text they were made from is unchanged.
"""
from __future__ import annotations

import re
from pathlib import Path

import networkx as nx

from . import plotgraph, records
from .errors import ChakraError

LINE = re.compile(r"^\s*([A-Z]+-\d+)\s*-\s*([A-Z_]+)(?:\s+(\d+))?\s*->\s*([A-Z]+-\d+)\s*(?:\|\s*(.*\S))?\s*$")
CONTEXT = ("intent", "character", "setting", "technology", "crime", "relationship", "psychological")  # stores a link may point at even when the item has no link to them yet
SKIP_KINDS = ("emotion", "pacing")  # derived from an item; they get no link of their own


def focus_of(g: nx.MultiDiGraph, stage: str) -> list[str]:
    """What a stage's enrichment is asked about: the items of that stage (not the intent nodes, not the derived ones), in story order when they have one."""
    ids = [i for i, a in g.nodes(data=True) if a["stage"] == stage and a["store"] != "intent" and a["kind"] not in SKIP_KINDS]
    return sorted(ids, key=lambda i: (int(m[0]) if (m := re.match(r"\d+", g.nodes[i]["fields"].get("order", ""))) else 10**6, i))


def _near(g: nx.MultiDiGraph, i: str) -> list[tuple[str, str, str]]:
    return [("->", e["rel"], d) for _, d, e in g.out_edges(i, data=True)] + [("<-", e["rel"], s) for s, _, e in g.in_edges(i, data=True)]


SCORE = re.compile(r"^\s*([A-Z]+-\d+)\s+SCORE\s+([a-z][a-z ]*?)\s*=?\s+(\d+)\s*(?:\|\s*(.*\S))?\s*$")


def spec(ctx, project: str, stage: str) -> dict:
    """The fields of the stage's template the writer is not asked for (`by: analysis`), by (store, kind): `scores` {name: (lo, hi, what it means)} and `look` [(name, what it means)] for the links."""
    from . import plottemplates

    out: dict = {}
    for sec in ((plottemplates.contract_for(ctx, project, stage) or {}).get("template") or {}).get("sections", []):
        for name, f in sec["fields"].items():
            if f.get("by") != "analysis":
                continue
            k = out.setdefault((sec["store"], sec["kind"]), {"scores": {}, "look": []})
            what = f.get("full") or f.get("hint") or ""
            if f["type"] == "number":
                k["scores"][name] = (int(f.get("min", 1)), int(f.get("max", 5)), what)
            else:
                k["look"].append((name, what))
    return out


def brief(g: nx.MultiDiGraph, focus: list[str], wanted: dict | None = None) -> dict:
    """`{text, shown}`: the brief for one call and the ids it may use. Nothing is cut: the model gets the whole passage of each item."""
    shown = set(focus)
    lines = ["Relations you may use (name, then what it means):", *(f"- {k}: {v}" for k, v in plotgraph.RELATIONS.items()), "", "Items to link (id, kind, title, passage, and what it is linked to already):"]
    for i in focus:
        a = g.nodes[i]
        near = _near(g, i)
        shown.update(n for _, _, n in near)
        lines += [f"\n[{i}] {a['kind']}: {a['title']}", a["body"] or "(no text)", "linked: " + ("; ".join(f"{d} {r} {n} ({g.nodes[n]['title']})" for d, r, n in near) or "nothing yet")]
    levels = []
    for i in focus:
        w = (wanted or {}).get((g.nodes[i]["store"], g.nodes[i]["kind"]))
        if not w:
            continue
        if w["look"]:
            lines += [f"\nLook for these links of [{i}]:", *(f"- {n}: {what}" for n, what in w["look"])]
        levels += [f"{i} SCORE {n} <{lo} to {hi}> | reason   ({what})" for n, (lo, hi, what) in w["scores"].items()]
    context = [i for i, a in g.nodes(data=True) if a["store"] in CONTEXT and i not in focus]
    shown.update(context)
    lines += ["", "Things you may link to, besides the above (id, kind, title):", *(f"- {i} {g.nodes[i]['kind']}: {g.nodes[i]['title']}" for i in sorted(context))]
    lines += ["", "Answer with link lines only, one per line, in this form, and nothing else:", "<id> -RELATION-> <id> | reason", "<id> -CARRIES 0..3-> <intent id> | reason   (how much the item shows a genre, subgenre or theme; 0 absent, 3 central)",
              "Every link needs one of the items above at one end and a reason. Give no link you cannot justify from the text."]
    if levels:
        lines += ["", "Also declare every level below, one line each, in exactly this form:", *levels]
    return {"text": "\n".join(lines), "shown": sorted(shown)}


def parse_links(text: str) -> tuple[list[dict], list[dict]]:
    """Link lines of an answer: (links, rejected lines). Blank lines, headings and code fences are ignored."""
    links, bad = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "```", "//")) or SCORE.match(line):
            continue
        m = LINE.match(line)
        if not m:
            bad.append({"line": line[:200], "message": "not a link line; use `<id> -RELATION-> <id> | reason`"})
            continue
        links.append({"src": m[1], "rel": m[2], "weight": int(m[3]) if m[3] is not None else None, "dst": m[4], "reason": (m[5] or "").strip(), "line": line[:200]})
    return links, bad


def check(g: nx.MultiDiGraph, links: list[dict], focus: list[str], shown: list[str]) -> dict:
    """`{accepted, rejected, known}`: what the graph can take, what it cannot (each with its exact problem), and how many were already there."""
    ok, bad, known = [], [], 0
    have = {(s, e["rel"], d) for s, d, e in g.edges(data=True)}
    for l in links:
        why = ""
        if l["rel"] not in plotgraph.RELATIONS:
            why = f"{l['rel']} is not a relation; use one of {', '.join(plotgraph.RELATIONS)}"
        elif l["src"] not in shown or l["dst"] not in shown or l["src"] not in g or l["dst"] not in g:
            why = "an id is not one you were shown"
        elif l["src"] == l["dst"]:
            why = "a link needs two different ids"
        elif l["src"] not in focus and l["dst"] not in focus:
            why = "one end must be an item you were asked about"
        elif l["rel"] == "CARRIES" and (l["weight"] is None or l["weight"] > 3):
            why = "CARRIES needs a weight from 0 to 3, like `-CARRIES 2->`"
        elif l["rel"] == "CARRIES" and g.nodes[l["dst"]]["store"] != "intent":
            why = "CARRIES points at a genre, subgenre or theme"
        elif l["rel"] != "CARRIES" and l["weight"] is not None:
            why = "only CARRIES takes a weight"
        elif len(l["reason"]) < 3:
            why = "give a reason after `|`"
        if why:
            bad.append({**l, "message": why})
        elif (l["src"], l["rel"], l["dst"]) in have:
            known += 1
        else:
            ok.append(l)
            have.add((l["src"], l["rel"], l["dst"]))
    return {"accepted": ok, "rejected": bad, "known": known}


def repair_request(rejected: list[dict], cap: int = 20) -> str:
    """What to ask again: only the failing lines, with the exact problem."""
    rows = [f"- `{r.get('line', '')}`: {r['message']}" for r in rejected[:cap]]
    return "Fix only these lines and answer with the corrected link lines only:\n" + "\n".join(rows) + (f"\n(and {len(rejected) - cap} more)" if len(rejected) > cap else "")


# ---- commands
def _load(ctx, req: dict):
    folder = plotgraph._folder(ctx, req)
    g, n = plotgraph.load_latest(folder) if not req.get("version") else plotgraph.load(folder, int(req["version"]))
    return folder, g, n


def brief_cmd(ctx, req: dict) -> dict:
    """`{projectId, stage, size?, ids?}`: one brief per item (or per `size` items) of the stage, from the newest version. `ids` names the items itself."""
    _, g, n = _load(ctx, req)
    stage = records.text(req, "stage", required=True)
    focus = [i for i in (req.get("ids") or focus_of(g, stage)) if i in g]
    size = max(1, int(req.get("size") or 1))
    wanted = spec(ctx, req.get("projectId"), stage)
    calls = [{"focus": focus[k:k + size], **brief(g, focus[k:k + size], wanted)} for k in range(0, len(focus), size)]
    return {"version": n, "stage": stage, "calls": calls}


def check_scores(g: nx.MultiDiGraph, answer: str, focus: list[str], wanted: dict) -> tuple[list[dict], list[dict]]:
    """(accepted, rejected) SCORE lines of an answer."""
    ok, bad = [], []
    for raw in answer.splitlines():
        if not (m := SCORE.match(raw.strip())):
            continue
        i, name, value, reason = m[1], m[2], int(m[3]), (m[4] or "").strip()
        rng = (wanted.get((g.nodes[i]["store"], g.nodes[i]["kind"])) or {}).get("scores", {}).get(name) if i in focus else None
        why = f"{name} is not a level asked of {i}" if not rng else f"{name} is from {rng[0]} to {rng[1]}" if not rng[0] <= value <= rng[1] else "give a reason after `|`" if len(reason) < 3 else ""
        (bad if why else ok).append({"id": i, "name": name, "value": value, "reason": reason, "line": raw.strip()[:200], **({"message": why} if why else {})})
    return ok, bad


def apply(folder: Path, stage: str, focus: list[str], answer: str, model: str = "", by: str = "enrichment", wanted: dict | None = None) -> dict:
    """Parse and check one answer for `focus` against the newest version, and publish the accepted links as a candidate version. Rejected lines come back with a ready repair request."""
    g, n = plotgraph.load_latest(folder)
    focus = [i for i in focus if i in g]
    if not focus:
        raise ChakraError("validation_failed", "name the items the answer was for: focus [ids]")
    links, bad = parse_links(answer)
    got = check(g, links, focus, brief(g, focus)["shown"])
    scores, odd = check_scores(g, answer, focus, wanted or {})
    rejected = [*bad, *got["rejected"], *odd]
    done = plotgraph.add_model_links(folder, [{**l, "model": model} for l in got["accepted"]], stage, by, [{**s, "model": model} for s in scores]) if got["accepted"] or scores else {"changed": False, "version": n, "added": 0}
    return {"version": done["version"], "changed": bool(done.get("changed")), "added": done["added"], "alreadyThere": got["known"], "rejected": rejected, "repair": repair_request(rejected) if rejected else ""}


def apply_cmd(ctx, req: dict) -> dict:
    """`{projectId, stage, focus: [ids], answer, model?, accept?}`: one answer checked and published; see `apply`."""
    folder = plotgraph._folder(ctx, req)
    out = apply(folder, records.text(req, "stage", required=True), list(req.get("focus") or []), str(req.get("answer") or ""), str(req.get("model") or ""), str(req.get("by") or "enrichment"), spec(ctx, req.get("projectId"), records.text(req, "stage", required=True)))
    if req.get("accept") and out["changed"]:
        out |= plotgraph.accept(ctx, {"projectId": req.get("projectId"), "version": out["version"], "into": str(folder) if req.get("into") else ""})
    return out


COMMANDS = {("studio", "plot2-enrich-brief"): brief_cmd, ("studio", "plot2-enrich-apply"): apply_cmd}
