"""Judge a store's data with a model: `knowledge.analyse`. The health report's own coverage counts words and is the same every time; this is the other half, a model reading what the store needs
against what its data says. It is not deterministic: run it again and the wording, even a verdict, may differ, so every result carries the harness and model that gave it and when.

For each need of the store it answers one of covered, partial or missing, quotes where the data says it, and says what to add. It also lists statements in the data that contradict each other and data
that has nothing to do with any need. The answer is kept (kind `knowanalysis`, one per store, the newest) and `knowledge.health` shows it beside the deterministic coverage; nothing in the report
changes status because of it. A model runs, so only a signed-in person starts it, never the background service.
"""
from __future__ import annotations

import json
import re
import time

from . import agents, harness, knowdata, records, stores
from .errors import ChakraError

KIND = "knowanalysis"
LIMIT = 40_000  # characters of data the model reads; more is cut, and the answer says so
SYSTEM = ("You check whether a company's documents tell what a store of knowledge needs. Use only the documents given; never fill a gap from your own knowledge. "
          "Reply with one JSON object and nothing else.")


def _ask(define: dict, data: list[dict]) -> tuple[str, bool]:
    body = "\n\n".join(f"### {d['title']}\n{d['body']}" for d in data)
    cut = len(body) > LIMIT
    needs = "\n".join(f"{n}. {x}" for n, x in enumerate(define["needs"], 1)) or "(the store lists no needs: judge against its purpose)"
    return (f"STORE: {define['title']}\nPURPOSE: {define['purpose']}\nNEEDS:\n{needs}\n\nDOCUMENTS:\n{body[:LIMIT]}\n\n"
            'Answer as {"needs":[{"need":"<the need>","state":"covered|partial|missing","evidence":"<document title and the words that say it, or empty>","add":"<what to add, or empty>"}],'
            '"contradictions":["<two statements that disagree, with the titles>"],"unrelated":["<document title that serves no need>"],"summary":"<two sentences>"}'), cut


def _parse(text: str) -> dict:
    found = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(found.group(0)) if found else {}
    except ValueError:
        data = {}
    needs = [{"need": str(x.get("need", ""))[:300], "state": x.get("state") if x.get("state") in ("covered", "partial", "missing") else "partial", "evidence": str(x.get("evidence", ""))[:400], "add": str(x.get("add", ""))[:400]}
             for x in data.get("needs", []) if isinstance(x, dict)]
    return {"needs": needs, "contradictions": [str(x)[:400] for x in data.get("contradictions", [])], "unrelated": [str(x)[:200] for x in data.get("unrelated", [])], "summary": str(data.get("summary", ""))[:600]}


def analyse(ctx, req: dict) -> dict:
    """`{store, harness?, model?}`: ask a model whether the store's data covers what the store needs; keep the answer."""
    actor = stores._writer(req)
    if harness.background():
        raise ChakraError("forbidden", "the background service runs no model")
    folder = knowdata._folder(ctx, records.text(req, "store", required=True))
    define = knowdata._define(folder)
    data = knowdata._docs(folder / "data")
    if not data:
        raise ChakraError("validation_failed", "the store has no data to judge")
    prompt, cut = _ask(define, data)
    runtime = agents.runtime_of({"harness": req.get("harness") or ""}, {})
    model = str(req.get("model") or "")
    answer = agents.model_answer(ctx, runtime, model, SYSTEM, prompt)
    got = _parse(str(answer))
    if not got["needs"] and not got["summary"]:
        raise ChakraError("runtime_error", "the model's answer could not be read; run it again or try another model")
    row = got | {"store": folder.name, "at": time.strftime("%Y-%m-%d %H:%M"), "harness": runtime, "model": model or "(the harness's own)", "cut": cut, "by": actor}
    records.save(ctx, KIND, folder.name, row, actor, "analyse")
    return {"analysis": row}


def latest(ctx) -> dict[str, dict]:
    """The newest analysis of each store, for the health report."""
    return {r["id"]: {k: v for k, v in r.items() if k != "id"} for r in records.rows(ctx, KIND)}


COMMANDS = {("knowledge", "analyse"): analyse}
