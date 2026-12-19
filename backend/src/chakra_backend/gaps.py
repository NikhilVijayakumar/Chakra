"""What the knowledge stores are missing, and the ways to fill it: write it, talk it through, have it drafted, or book a time for it.

Gaps are read from the stores with no model: a store with no data, or with data and no confirmed common knowledge. A draft or a reply uses a model
only when a person asks, and nothing is saved until the person saves it. A gap names no app: the employee who helps is the one the store names as its owner role.
"""
from __future__ import annotations

import time

from . import agents, knowdata, records, stores, studio
from .errors import ChakraError

SHOWN = 60


def _gap(node: str, key: str, title: str, why: str, fill: str) -> dict:
    return {"node": node, "key": key, "title": title, "why": why, "fill": fill}


def _find(m, under: str) -> list[dict]:
    """Every gap at or below a node: no data first, then data without confirmed knowledge."""
    out: list[dict] = []
    for folder in stores.store_dirs(m.ctx):
        node = f"{stores.ROOT}/{folder.name}"
        if not (under == stores.ROOT or node == under or node.startswith(under + "/") or under.startswith(node + "/")):
            continue
        define = knowdata._define(folder)
        if not knowdata._docs(folder / "data"):
            out.append(_gap(node, "data", f"Data: {define['title']}", f"{define['title']} has no data, so no knowledge can be made. It needs: {'; '.join(define['needs']) or 'not written'}.", "data"))
        elif not any(True for d in knowdata._docs(folder / "common")):
            out.append(_gap(node, "common", f"Common knowledge: {define['title']}", "There is data, but no confirmed knowledge has been made from it. Make it in the Stores tab.", "common"))
    return sorted(out, key=lambda g: g["key"] != "data")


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


def _folder(ctx, gap: dict):
    return knowdata._folder(ctx, gap["node"].split("/")[1])


def _owner(ctx, s, gap: dict) -> dict:
    role = knowdata._define(_folder(ctx, gap))["owner"]
    employee = agents.by_role(s, role) if role else None
    if not employee:
        raise ChakraError("not_found", f"nobody holds the role {role or '(none named)'} that owns this store")
    return employee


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


def _prompt(ctx, gap: dict) -> str:
    define = knowdata._define(_folder(ctx, gap))
    said = "\n".join(f"{'Director' if r['who'] == 'person' else 'You'}: {r['text']}" for r in _said(ctx, _thread(gap["node"], gap["key"])))
    have = ", ".join(d["title"] for d in knowdata._docs(_folder(ctx, gap) / "data")) or "nothing"
    return (f"MISSING: {gap['title']}\nWHY IT MATTERS: {gap['why']}\n\nSTORE: {define['title']}. {define['purpose']}\nDATA IT NEEDS: {'; '.join(define['needs'])}\n"
            f"DATA THERE NOW: {have}\n\nDISCUSSION SO FAR:\n{said or 'none yet'}")


def discuss(ctx, req: dict) -> dict:
    """`{node, key, text?}`: the person says something (or nothing, to open) and the store's owner asks what is still needed."""
    actor, s, _m, gap = _one(ctx, req)
    thread = _thread(gap["node"], gap["key"])
    if text := records.text(req, "text"):
        _say(ctx, actor, thread, "person", text)
    reply = agents.ask(ctx, s, req, _owner(ctx, s, gap), f"{_prompt(ctx, gap)}\n\nYou are helping the director write this. Say in one line what you already "
                       "gather, then ask at most two questions whose answers you still need. Offer a suggestion from your own knowledge only if you call it a suggestion.")
    _say(ctx, actor, thread, "employee", reply)
    return listing(ctx, req | {"id": gap["node"]})


def draft(ctx, req: dict) -> dict:
    """`{node, key}`: a draft of the data from what was discussed. Nothing is saved."""
    _actor, s, _m, gap = _one(ctx, req)
    text = agents.ask(ctx, s, req, _owner(ctx, s, gap), f"{_prompt(ctx, gap)}\n\nWrite the document in short Markdown. Put only what the company has said in the body. "
                      "Anything from your general knowledge goes under '## Suggested (not confirmed)'. What nobody has answered goes under '## Open questions'. Reply with the document only.")
    return {"text": text.strip()}


def save(ctx, req: dict) -> dict:
    """`{node, key, text}`: the person's text becomes data of the store. Its appointment is closed."""
    actor, _s, _m, gap = _one(ctx, req)
    if gap["fill"] != "data":
        raise ChakraError("validation_failed", "this is filled by making knowledge from the store's data, in the Stores tab")
    knowdata._write(_folder(ctx, gap) / "data", gap["title"], records.text(req, "text", required=True), actor)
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
