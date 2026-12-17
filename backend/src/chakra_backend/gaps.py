"""What the knowledge map is missing, and the ways to fill it: write it, talk it through, have it drafted, or book a time for it.

Gaps are read from the graph with no model. A draft or a reply uses one, only when a person asks, and nothing is saved until the person saves it.
What is saved goes to the fact's one home: the vision to the company profile, a product fact to its report, anything else to a note on the node.
"""
from __future__ import annotations

import time

from . import agents, orgmap, records, rolesheets, stores, studio
from .errors import ChakraError

SHOWN = 60
WHY_EARNS = "Why it matters and how it earns"
REPORT = (("purpose", "What it is for"), ("vision", "Product vision"), ("users", "Who uses it"), ("features", "What it does"),
          ("how_it_works", "How it works"), ("market", "Market and revenue"), ("risks", "Risks"))


def _gap(node: str, key: str, title: str, why: str, fill: str = "note") -> dict:
    return {"node": node, "key": key, "title": title, "why": why, "fill": fill}


def _noted(m, node: str, title: str) -> bool:
    return any(r["node"] == node and r["title"] == title and r["status"] == "confirmed" for r in records.rows(m.ctx, "notes"))


def _find(m, under: str) -> list[dict]:
    """Every gap at or below a node, the ones that block the most first."""
    out: list[dict] = []
    below = lambda node: under == stores.ROOT or node == under or node.startswith(under + "/")  # noqa: E731
    if not any(r.get("value") and "vision" in str(r.get("attribute", "")).lower() for r in records.rows(m.ctx, "profile")):
        out.append(_gap("company/vision", "vision", "Company vision", "Every employee is told the company vision; there is none to tell.", "vision"))
    subjects = list(m.subjects.values())
    flows_seen: set[str] = set()
    for x in subjects:
        if x["kind"] == "software":
            node = f"company/software/{x['name']}"
        elif x["kind"] == "division":
            node = f"company/entertainment/{x['name'].replace(' · ', '/')}"
        elif x["kind"] == "function":
            node = f"company/operations/{x['name']}"
        else:
            continue
        if not (below(node) or under.startswith(node + "/")):
            continue
        if x["kind"] != "function" and not _noted(m, node, WHY_EARNS):
            out.append(_gap(node, "earns", WHY_EARNS, f"Its team cannot know why {x['name']} matters or how it brings money."))
        if x["kind"] == "software":
            report = stores._report(m, x["name"])
            out += [_gap(node, f"report:{f}", f"{title}: {x['name']}", "The product report does not say.", f"report:{f}") for f, title in REPORT if not report.get(f)]
        if not stores._sheets_of(m, x["id"]) and not _noted(m, node, "Roles and responsibilities"):
            out.append(_gap(node, "roles", "Roles and responsibilities", f"Nobody has written what they decide or whom to ask in {x['name']}."))
        for wf in rolesheets._flows(m.s, x):
            if wf["name"] in flows_seen:  # software products share their workflows: say it once
                continue
            flows_seen.add(wf["name"])
            flow = rolesheets._flow(m.s, x, wf)
            holes = list(flow["gaps"])
            if bare := [st["key"] for st in flow["steps"] if not st["acceptance"]]:
                holes.append(f"No 'good enough' written for: {', '.join(bare)}.")
            if holes:
                out.append(_gap(f"{node}/workflows/{wf['name']}" if x["kind"] == "software" else node, f"flow:{wf['name']}", f"Workflow: {wf['name']}", " ".join(holes)))
    rank = {"vision": 0, "earns": 1}
    return sorted((g for g in out if below(g["node"])), key=lambda g: rank.get(g["key"], 2 if g["key"].startswith("report:") else 3))


def _thread(node: str, key: str) -> str:
    return f"gap:{node}#{key}"


def _said(ctx, thread: str) -> list[dict]:
    """The talk about one missing document. It is knowledge, so every app shares it."""
    return sorted((r for r in records.rows(ctx, "talk") if r["thread"] == thread), key=lambda r: r["n"])


def _say(ctx, actor: str, thread: str, who: str, text: str) -> None:
    rid = records.next_id(ctx, "talk", "TLK")
    records.save(ctx, "talk", rid, {"thread": thread, "n": int(rid[3:]), "who": who, "text": text[:records.MAX_TEXT], "at": time.strftime("%Y-%m-%d %H:%M")}, actor, "talk")


def _one(ctx, req: dict) -> tuple:
    actor = stores._writer(req)
    s = studio.studio_ctx(ctx)
    m = stores._Map(ctx, s)
    node, key = records.text(req, "node", required=True), records.text(req, "key", required=True)
    gap = next((g for g in _find(m, node) if g["node"] == node and g["key"] == key), None)
    if not gap:
        raise ChakraError("not_found", "nothing is missing there any more")
    return actor, s, m, gap


def _booked(ctx) -> dict[str, dict]:
    return {r["thread"]: r for r in records.rows(ctx, "appointments") if r["status"] == "booked"}


def listing(ctx, req: dict) -> dict:
    """`{id?}`: what is missing at or below a node, with its discussion and appointment."""
    stores._reader(req)
    found = _find(stores._Map(ctx, studio.studio_ctx(ctx)), str(req.get("id") or stores.ROOT))
    booked = _booked(ctx)
    out = []
    for g in found[:SHOWN]:
        thread = _thread(g["node"], g["key"])
        out.append(g | {"at": booked.get(thread, {}).get("at", ""), "messages": [{"who": r["who"], "text": r["text"], "at": r["at"]} for r in _said(ctx, thread)]})
    return {"gaps": out, "total": len(found)}


def _prompt(ctx, m, gap: dict) -> str:
    try:
        node = stores.node_of(m, gap["node"], None)
    except ChakraError:
        node = {"body": "", "children": []}
    said = "\n".join(f"{'Director' if r['who'] == 'person' else 'You'}: {r['text']}" for r in _said(ctx, _thread(gap["node"], gap["key"])))
    return (f"MISSING DOCUMENT: {gap['title']} (at {gap['node'].replace('/', ' > ')})\nWHY IT MATTERS: {gap['why']}\n\n{orgmap.company_text(ctx)}\n\n"
            f"WHAT IS WRITTEN THERE:\n{node['body'][:4000] or 'nothing'}\nBelow it: {', '.join(c['title'] for c in node['children'][:40]) or 'nothing'}\n\n"
            f"DISCUSSION SO FAR:\n{said or 'none yet'}")


def discuss(ctx, req: dict) -> dict:
    """`{node, key, text?}`: the person says something (or nothing, to open) and the CEO asks what is still needed."""
    actor, s, m, gap = _one(ctx, req)
    thread = _thread(gap["node"], gap["key"])
    if text := records.text(req, "text"):
        _say(ctx, actor, thread, "person", text)
    ceo = agents.ceo(s)
    reply = agents.ask(ctx, s, req, ceo, f"{_prompt(ctx, m, gap)}\n\nYou are helping the director write this document. Say in one line what you already "
                         "gather, then ask at most two questions whose answers you still need. Offer a suggestion from your own knowledge only if you call it a suggestion.")
    _say(ctx, actor, thread, "employee", reply)
    return listing(ctx, req | {"id": gap["node"]})


def draft(ctx, req: dict) -> dict:
    """`{node, key}`: a draft from what is known and was discussed. Nothing is saved."""
    _actor, s, m, gap = _one(ctx, req)
    text = agents.ask(ctx, s, req, agents.ceo(s), f"{_prompt(ctx, m, gap)}\n\nWrite the document in short Markdown. Put only what the company has said in the body. "
                        "Anything from your general knowledge goes under '## Suggested (not confirmed)'. What nobody has answered goes under '## Open questions'. Reply with the document only.")
    return {"text": text.strip()}


def save(ctx, req: dict) -> dict:
    """`{node, key, text}`: the person's text is the fact. Saved in its one home; its appointment is closed."""
    actor, _s, _m, gap = _one(ctx, req)
    text = records.text(req, "text", required=True)
    if gap["fill"] == "vision":
        records.save(ctx, "profile", records.next_id(ctx, "profile", "PRF"), {"attribute": "Vision", "value": text}, actor, "gap-save")
    elif gap["fill"].startswith("report:"):
        name = gap["node"].split("/")[2]
        old = next((r for r in records.rows(ctx, "products") if orgmap.key(r["name"]) == orgmap.key(name)), None)
        row = old or {f: "" for f in orgmap.FIELDS} | {"name": name, "status": "draft"}
        records.save(ctx, "products", old["id"] if old else records.next_id(ctx, "products", "PRD"), row | {gap["fill"][7:]: text}, actor, "gap-save")
    else:
        records.save(ctx, "notes", records.next_id(ctx, "notes", "NTE"), {"node": gap["node"], "title": gap["title"], "body": text, "topics": [], "status": "confirmed",
                                                                 "by": actor, "updated": time.strftime("%Y-%m-%d %H:%M")}, actor, "note")
    if row := _booked(ctx).get(_thread(gap["node"], gap["key"])):
        records.save(ctx, "appointments", row["id"], row | {"status": "done"}, actor, "done")
    return {"saved": True}


def book(ctx, req: dict) -> dict:
    """`{node, key, at: "YYYY-MM-DD HH:MM"}`: a time to talk it through. A reminder goes out when it comes."""
    actor, _s, _m, gap = _one(ctx, req)
    try:
        at = time.strftime("%Y-%m-%d %H:%M", time.strptime(records.text(req, "at", required=True).replace("T", " "), "%Y-%m-%d %H:%M"))
    except ValueError as e:
        raise ChakraError("validation_failed", "give the time as YYYY-MM-DD HH:MM") from e
    thread = _thread(gap["node"], gap["key"])
    old = _booked(ctx).get(thread)
    records.save(ctx, "appointments", old["id"] if old else records.next_id(ctx, "appointments", "APT"),
             {"thread": thread, "node": gap["node"], "title": gap["title"], "at": at, "status": "booked"}, actor, "book")
    return {"at": at}


def due(ctx) -> list[dict]:
    now = time.strftime("%Y-%m-%d %H:%M")
    return [r for r in _booked(ctx).values() if r["at"] <= now]


COMMANDS = {("knowledge", "gaps"): listing, ("knowledge", "gap-discuss"): discuss, ("knowledge", "gap-draft"): draft,
            ("knowledge", "gap-save"): save, ("knowledge", "gap-book"): book}
