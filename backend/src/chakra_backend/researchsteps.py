"""The code steps of a research report: collect its sources, read them into notes, check the finished report against them.

A workflow lists these steps by their titles ("Collect sources: X", "Read sources: X", "Check sources: X"); the seed gives them a kind and no model of their own. They are
done by plain code as the employee they are given to, and the model that reads the pages is the harness and model of the run. The sources and notes of one report live in
the app's knowledge store under `sources/<topic>/`, where the topic is the project and the report, so the audit finds them again from the report alone.

Each step either finishes or says what is missing and leaves the task as it was, so it can be run again: a read that did not finish carries on at the next window.
"""
from __future__ import annotations

import re

from . import audittrail, sourcemap, sources, stores, studioprojects
from .errors import ChakraError

COLLECT, READ, CHECK = "sources_collect", "sources_read", "sources_check"
BY_TITLE = {"Collect sources: ": COLLECT, "Read sources: ": READ, "Check sources: ": CHECK}
LIMIT = 4  # pages kept for each search
BUDGET = 780  # seconds a read works in one run (a task run is cut at 900)
NOTES_CHARS = 30_000


def store_of(ctx, req: dict | None = None) -> str:
    app = str(getattr(ctx, "scope", "") or (req or {}).get("appId") or "")
    found = [s.name for s in stores.every_store(ctx) if s.name.endswith(f"-app-{app}")] if app else []
    if len(found) != 1:
        raise ChakraError("not_found", f"cannot tell which knowledge store holds the sources of app '{app}'")
    return found[0]


def topic_of(p, report: str) -> str:
    return sources._slug(f"{p.row['name']} {report}")


def _name(task: dict) -> str:
    return next(task["title"][len(k):] for k in BY_TITLE if task["title"].startswith(k)).strip()


def _line(task: dict, label: str) -> str:
    m = re.search(rf"(?im)^{label}:\s*(.+)$", task.get("objective") or "")
    return m[1].strip() if m else ""


def _out(summary: str, checked: int = 1, failed: list | None = None, **more) -> dict:
    failed = failed or []
    return {"score": 100 if not failed else max(0, 100 - 10 * len(failed)), "failures": len(failed), "checked": checked, "failed": failed, "summary": summary, **more}


def collect(ctx, p, task: dict, me: dict) -> dict:
    store, name = store_of(ctx, me), _name(task)
    topic, scope = topic_of(p, name), str(p.row["name"]).split(" - ")[-1]
    kept, failed = 0, []
    for query in (f"{name} {scope}", f"{name} {_line(task, 'Search') or ''}".strip()):
        got = sources.collect(ctx, {"store": store, "topic": topic, "query": query, "limit": LIMIT})
        failed += [f"{f.get('url', '')}: {f.get('reason') or f.get('error', '')}" for f in got.get("failed", [])]
    kept = len(sources._index(sources._base(ctx, {"store": store, "topic": topic})))
    if not kept:
        raise ChakraError("runtime_error", "no source could be collected: the search found nothing readable"
                          + (f" ({failed[0]})" if failed else "") + ". Run this step again, or add pages by hand with `sources add`.")
    return _out(f"{kept} sources kept for {name}", checked=kept, topic=topic, notReadable=failed[:10])


def read(ctx, p, task: dict, me: dict) -> dict:
    store, name = store_of(ctx, me), _name(task)
    topic, run = topic_of(p, name), me.get("_run") or {}
    question = _line(task, "Research question") or f"What does the evidence say for the {name} report?"
    topics = [t.strip() for t in _line(task, "Topics").split(";") if t.strip()]
    req = {"store": store, "topic": topic, "job": "read", "question": question, "topics": topics, "harness": run.get("harness") or "lmstudio",
           "model": run.get("model") or "", "baseUrl": run.get("baseUrl") or "", "budgetSeconds": BUDGET}
    got = sourcemap.run(ctx, req)
    if not got["finished"]:
        raise ChakraError("runtime_error", f"reading the sources is {got['done']} of {got['windows']} windows done: run this step again and it carries on")
    d = sourcemap._dir(ctx, req)
    notes = sourcemap._notes(d)
    by: dict[str, list[str]] = {}
    for n in notes:
        for t in (n["topics"] or ["General"]):
            by.setdefault(t, []).append(f"[{n['source']}] {n['fact']} (\"{n['quote']}\")")
    text = "\n\n".join(f"### {t}\n" + "\n".join(lines) for t, lines in by.items())[:NOTES_CHARS]
    cited = sourcemap._cited(sources._base(ctx, req), {n["source"] for n in notes})
    listing = "\n".join(f"[{c['id']}] {c['title']} - {c['url']} (read {c['fetched']})" for c in cited)
    return _out(f"{len(notes)} notes from {len(cited)} sources ({got['rejected']} facts dropped for lacking their words in the page)", checked=got["windows"],
                notes=text or "(no usable notes: say that the sources did not cover this)", sources=listing, topic=topic)


def check(ctx, p, task: dict, me: dict) -> dict:
    store, name = store_of(ctx, me), _name(task)
    dep = next((studioprojects._own_task(p, d) for d in (task.get("depends_on") or "").split(";") if d and (studioprojects._own_task(p, d).get("title") or "").startswith("Assemble: ")), None)
    if not dep or not dep.get("output_ref"):
        raise ChakraError("not_found", "the report to check is not assembled yet")
    text = studioprojects.artifact_read(ctx, me | {"path": dep["output_ref"]})["content"]
    got = sources.check(ctx, {"store": store, "topic": topic_of(p, name), "text": text})
    errs, warns = got["errors"], got["warnings"]
    audittrail._add(ctx, p.id, dep["output_ref"], "checks", "code", "deterministic", summary=f"{len(errs)} errors, {len(warns)} warnings")
    return _out(f"{len(errs)} errors, {len(warns)} warnings", checked=max(1, got["stats"]["quotes"] + got["stats"]["cited"]),
                failed=[f"{e['kind']} (line {e['line']}): {e['text']}" for e in errs][:40], warnings=[f"{w['kind']} (line {w['line']}): {w['text']}" for w in warns][:40])


def topic_for_report(ctx, p, rel: str) -> tuple[str, str] | None:
    """(store, topic) of the sources a report was written from, found from the report's path, or None when it was not written from kept sources."""
    task = next((t for tab in ("Backlog", "Archive") for t in p.rows(tab) if t.get("output_ref") == rel and str(t.get("title", "")).startswith("Assemble: ")), None)
    if not task:
        return None
    try:
        store = store_of(ctx)
        topic = topic_of(p, task["title"][len("Assemble: "):].strip())
        return (store, topic) if sources._index(sources._base(ctx, {"store": store, "topic": topic})) else None
    except ChakraError:
        return None


CODE = {COLLECT: collect, READ: read, CHECK: check}
