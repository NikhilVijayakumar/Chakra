"""Reading kept sources with a model (map), into a notes ledger that report sections are written from (reduce).

Each source is cut at its headings (tables and code blocks stay whole). The model reads one window at a time: the previous, current and next piece together (whole
neighbours when the model's context allows, the edges of them when it does not), and may extract facts only from the CURRENT piece. Every fact must carry the exact
words it comes from; code checks those words are in the current piece and drops the fact if not, so a note is never an invention. A short carry-over from each
window goes into the next, so meaning travels down the whole page.

The work is saved after every window (`<store>/sources/<topic>/map/<job>/`), so a stop or a crash resumes at the next window, and a call does as many windows as fit
in its time budget and says whether it is finished: the caller (a workflow step or a screen) calls again until it is.
"""
from __future__ import annotations

import difflib
import json
import re
import tempfile
import time
from pathlib import Path

from . import harness, knowchunks, lmstudio, modellist, sources
from .errors import ChakraError

CHARS = knowchunks.CHARS_PER_TOKEN
BIG = 8_000  # tokens of one chunk when the context is large
OVERHEAD = 3_000  # tokens kept for the instructions and the answer
BUDGET = 540  # seconds one call works before it hands back
SYSTEM = """You read one part of a web page for a research report. You only extract facts; you write nothing else.
Rules:
- Use ONLY the CURRENT PART. The PREVIOUS and NEXT parts are context to understand it (what a table's columns are, what "this limit" refers to); never take a fact from them.
- A fact answers the research question or belongs to one of the TOPICS. Skip everything else, and skip navigation, ads and cookie text.
- Every fact has a "quote": the exact words copied from the CURRENT PART that support it (15 to 300 characters, copied character for character, no rewording).
- Never use knowledge from outside the text. If the part has nothing useful, return an empty list.
- "topics" lists the numbers of the TOPICS the fact belongs to (may be empty).
- "carry" is one or two sentences: what this page has established so far that the next part needs. Keep it under 300 characters.
Answer with JSON only: {"facts":[{"fact":"...","quote":"...","topics":[1]}],"carry":"..."}"""


def _flat(text: str) -> str:
    """The words of a text without markup or table bars, for comparing a quote with its page."""
    return re.sub(r"\s+", " ", sources._plain(text).replace("|", " ")).strip()


def _bad(message: str) -> ChakraError:
    return ChakraError("validation_failed", message)


def plan(context_tokens: int | None) -> tuple[int, int]:
    """(chunk characters, margin characters). Margin 0: the whole previous and next chunks are read with the current one."""
    room = (context_tokens or 4 * BIG) - OVERHEAD
    if room >= 3 * BIG:
        return BIG * CHARS, 0
    return max(int(room * 0.6), 400) * CHARS, max(int(room * 0.2), 100) * CHARS


def chunks_of(text: str, limit: int) -> list[tuple[int, int, str]]:
    """(start, end, heading path) pieces of at most `limit` characters, cut at headings, neighbours joined while they fit."""
    out: list[list] = []
    for start, stop, path in knowchunks._sections(text):
        for a, b in knowchunks._pieces(text, start, stop, limit):
            if out and out[-1][1] == a and b - out[-1][0] <= limit:
                out[-1][1] = b
            else:
                out.append([a, b, path])
    return [(a, b, p) for a, b, p in out]


def window_of(text: str, parts: list[tuple[int, int, str]], i: int, margin: int) -> tuple[str, str, str]:
    a, b, _ = parts[i]
    if margin == 0:
        before = text[parts[i - 1][0]:a] if i else ""
        after = text[b:parts[i + 1][1]] if i + 1 < len(parts) else ""
    else:
        before, after = text[max(0, a - margin):a], text[b:b + margin]
    return before, text[a:b], after


# ---- the model
def _json(answer: str) -> dict | None:
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S).strip()
    for text in (answer, answer[answer.find("{"):answer.rfind("}") + 1]):
        try:
            value = json.loads(text)
            return value if isinstance(value, dict) else None
        except ValueError:
            continue
    return None


def _ask(ctx, cfg: dict, user: str, system: str = SYSTEM) -> tuple[str, int]:
    if cfg["harness"] == lmstudio.RUNTIME:
        body = {"model": cfg["model"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "temperature": 0.1}
        reply = lmstudio._post(f"{cfg['base']}/chat/completions", body, cfg["timeout"])
        answer = ((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        return answer, int((reply.get("usage") or {}).get("total_tokens") or 0)
    res = harness.execute(cfg["harness"], system + "\n\n" + user, cfg["model"], Path(tempfile.gettempdir()) / "chakra-harness" / "sources-map", cfg["timeout"])
    return res["answer"], int((res.get("tokens") or {}).get("total") or 0)


def _prompt(req: dict, topics: list[str], meta: dict, path: str, carry: str, before: str, current: str, after: str) -> str:
    listing = "\n".join(f"{n}. {t}" for n, t in enumerate(topics, 1)) or "(none: answer the research question only)"
    return (f"RESEARCH QUESTION: {req['question']}\n\nTOPICS:\n{listing}\n\nPAGE: {meta['title']} ({meta['url']})\nHEADING PATH: {path or '(top of page)'}\n"
            f"WHAT THE PAGE HAS ESTABLISHED SO FAR: {carry or '(this is the first part)'}\n"
            + (f"\nPREVIOUS PART (context only)\n{before}\n" if before else "") + f"\nCURRENT PART\n{current}\n" + (f"\nNEXT PART (context only)\n{after}\n" if after else ""))


# ---- the job
def _dir(ctx, req: dict) -> Path:
    base = sources._base(ctx, req)
    job = sources._slug(str(req.get("job") or req.get("question") or ""))
    if not req.get("job") and not req.get("question"):
        raise _bad("job or question is required")
    d = base / "map" / job
    d.mkdir(parents=True, exist_ok=True)
    return d


def _state(d: Path) -> dict:
    f = d / "state.json"
    return json.loads(f.read_text("utf-8")) if f.is_file() else {}


def _save(d: Path, state: dict) -> None:
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(d / "state.json")


def _notes(d: Path) -> list[dict]:
    f = d / "notes.jsonl"
    return [json.loads(x) for x in f.read_text("utf-8").splitlines() if x.strip()] if f.is_file() else []


def _config(ctx, req: dict) -> dict:
    name = str(req.get("harness") or lmstudio.RUNTIME)
    if name != lmstudio.RUNTIME and name not in harness.HARNESSES:
        raise _bad(f"harness is {lmstudio.RUNTIME} or one of: {', '.join(harness.HARNESSES)}")
    cfg = {"harness": name, "model": str(req.get("model") or ""), "timeout": float(ctx.settings.get("lmstudio_timeout") or 900), "context": int(req.get("contextTokens") or 0) or None,
           "base": str(req.get("baseUrl") or ctx.settings.get("lmstudio_url") or lmstudio.DEFAULT_URL).rstrip("/")}
    if name == lmstudio.RUNTIME:
        model, info = modellist.local_configuration(cfg["base"], cfg["model"] or str(ctx.settings.get("lmstudio_model") or ""))
        if not model:
            raise ChakraError("validation_failed", f"no model: the local server at {cfg['base']} is not answering or holds several (name one)")
        cfg |= {"model": model, "context": cfg["context"] or info.get("context")}
    return cfg


def _windows(base: Path, items: list[dict], chunk: int, margin: int, state: dict) -> None:
    """Add the windows of any source that has none yet (a source added later is read on the next call; one that changed is read again)."""
    have = {w["key"] for w in state["windows"]}
    for item in items:
        text = sources._text(base, item)
        for i, (a, b, path) in enumerate(chunks_of(text, chunk)):
            key = f"{item['id']}:{item['sha256'][:8]}:{i}"
            if key not in have:
                state["windows"].append({"key": key, "source": item["id"], "sha": item["sha256"][:8], "index": i, "start": a, "end": b, "path": path, "status": "pending"})


def run(ctx, req: dict) -> dict:
    """`{store, topic, question, job?, topics?: [section or subsection names], sources?: [ids], harness?, model?, budgetSeconds?, maxWindows?, reset?}`: read the kept sources
    window by window and add the facts found to the job's notes. Works until the time budget or `maxWindows` is used, then returns the progress: call again until `finished`."""
    question = str(req.get("question") or "").strip()
    if not question:
        raise _bad("question is required: what the research must find out")
    d = _dir(ctx, req)
    cfg = _config(ctx, req)
    chunk, margin = plan(cfg["context"])
    base = sources._base(ctx, req)
    items = [i for i in sources._index(base) if not req.get("sources") or i["id"] in req["sources"]]
    if not items:
        raise ChakraError("not_found", "no sources are kept for this topic: collect some first")
    state = _state(d)
    if req.get("reset") or not state or state.get("question") != question or state.get("topics") != [str(t) for t in req.get("topics") or []] or state.get("chunk") != chunk:
        for f in ("notes.jsonl",):
            (d / f).unlink(missing_ok=True)
        state = {"question": question, "topics": [str(t) for t in req.get("topics") or []], "chunk": chunk, "margin": margin, "windows": [], "carry": {}, "rejected": 0, "tokens": 0}
    state |= {"harness": cfg["harness"], "model": cfg["model"]}
    _windows(base, items, chunk, margin, state)
    notes = _notes(d)
    seen = [_flat(n["quote"]) for n in notes]
    started, budget, cap = time.monotonic(), float(req.get("budgetSeconds") or BUDGET), int(req.get("maxWindows") or 10_000)
    done_now = 0
    for w in state["windows"]:
        if w["status"] != "pending":
            continue
        if done_now >= cap or time.monotonic() - started > budget:
            break
        meta = next(i for i in items if i["id"] == w["source"])
        text = sources._text(base, meta)
        parts = chunks_of(text, chunk)
        if w["index"] >= len(parts) or parts[w["index"]][:2] != (w["start"], w["end"]):
            w["status"] = "failed"
            w["error"] = "the source changed under this window"
            continue
        before, current, after = window_of(text, parts, w["index"], margin)
        user = _prompt(req | {"question": question}, state["topics"], meta, w["path"], state["carry"].get(w["source"], ""), before, current, after)
        try:
            answer, used = _ask(ctx, cfg, user)
            data = _json(answer)
            if data is None:  # one more try, saying what was wrong
                answer, more = _ask(ctx, cfg, user + "\n\nYour last answer was not valid JSON. Answer with the JSON object only.")
                used += more
                data = _json(answer)
            if data is None:
                raise ChakraError("runtime_error", "the model did not answer with JSON")
        except ChakraError as e:
            if "cannot reach" in e.message:  # the server is gone: stop here, this window and the rest stay pending
                _save(d, state)
                raise
            w["status"], w["error"] = "failed", e.message[:300]
            _save(d, state)
            continue
        here = _flat(current)
        kept = []
        for f in data.get("facts") or []:
            fact, quote = str((f or {}).get("fact") or "").strip(), str((f or {}).get("quote") or "").strip()
            if len(fact) < 10 or len(quote) < 15 or not (_flat(quote) in here or sources._in(_flat(quote), here)):
                state["rejected"] += 1
                continue
            norm = _flat(quote)
            if any(difflib.SequenceMatcher(None, norm, s).ratio() > 0.92 for s in seen[-300:] if abs(len(s) - len(norm)) < 40):
                continue  # the same words were already noted
            seen.append(norm)
            topics = [state["topics"][int(n) - 1] for n in (f.get("topics") or []) if str(n).isdigit() and 0 < int(n) <= len(state["topics"])]
            kept.append({"id": f"N{len(notes) + len(kept) + 1}", "source": w["source"], "window": w["index"], "heading": w["path"], "fact": fact[:600], "quote": quote[:400], "topics": topics})
        if kept:
            with (d / "notes.jsonl").open("a", encoding="utf-8") as fh:
                fh.writelines(json.dumps(k, ensure_ascii=False) + "\n" for k in kept)
            notes += kept
        state["carry"][w["source"]] = str(data.get("carry") or "")[:300]
        state["tokens"] += used
        w["status"], w["notes"] = "done", len(kept)
        done_now += 1
        _save(d, state)
    _save(d, state)
    return status_of(d) | {"worked": done_now, "elapsedS": round(time.monotonic() - started, 1)}


def status_of(d: Path) -> dict:
    state, notes = _state(d), _notes(d)
    ws = state.get("windows", [])
    count = lambda s: sum(1 for w in ws if w["status"] == s)  # noqa: E731
    return {"question": state.get("question", ""), "windows": len(ws), "done": count("done"), "failed": count("failed"), "pending": count("pending"), "notes": len(notes),
            "rejected": state.get("rejected", 0), "tokens": state.get("tokens", 0), "harness": state.get("harness", ""), "model": state.get("model", ""),
            "finished": bool(ws) and not count("pending"), "errors": [{"window": w["key"], "error": w.get("error", "")} for w in ws if w["status"] == "failed"][:10]}


def status(ctx, req: dict) -> dict:
    return status_of(_dir(ctx, req))


def notes(ctx, req: dict) -> dict:
    """`{store, topic, job|question, section?, maxChars?}`: the notes of a job, or only those of one topic (a section or subsection name), as the facts and quotes a section is written from,
    with the sources they come from so the report can number and list them. Cut at `maxChars` (default 12000) with `truncated` set."""
    d = _dir(ctx, req)
    base = sources._base(ctx, req)
    want = str(req.get("section") or "").strip().lower()
    rows = [n for n in _notes(d) if not want or any(want == t.lower() or want in t.lower() for t in n["topics"])]
    limit, text, used, out = int(req.get("maxChars") or 12_000), "", set(), []
    for n in rows:
        line = f"[{n['source']}] {n['fact']} (\"{n['quote']}\")\n"
        if len(text) + len(line) > limit:
            return {"notes": out, "text": text, "sources": _cited(base, used), "truncated": True, "total": len(rows)}
        text += line
        used.add(n["source"])
        out.append(n)
    return {"notes": out, "text": text, "sources": _cited(base, used), "truncated": False, "total": len(rows)}


def _cited(base: Path, ids: set[str]) -> list[dict]:
    return [{"id": i["id"], "url": i["url"], "title": i["title"], "fetched": i["fetched"][:10]} for i in sources._index(base) if i["id"] in ids]


COMMANDS = {("sources", "map"): run, ("sources", "map-status"): status, ("sources", "notes"): notes}
