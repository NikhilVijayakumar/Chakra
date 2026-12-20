"""Web sources for research, shared by every app: search, fetch and clean a page, keep it as a numbered source, and check a report against its sources.

The model never browses. Code searches and fetches; the pages are saved under the knowledge store (`<store>/sources/<topic>/`) as plain text with
an index (address, title, date read, hash); a report is then written from those files and checked by code: does every cited source exist and was it
opened, does every quoted line appear in it, does every number near a citation appear in it, are the template's headings there.

Search is best effort: free engines throttle and change. The order tried is a SearXNG you run (CHAKRA_SEARXNG_URL), the Brave Search API
(CHAKRA_BRAVE_API_KEY), then the engines of the `ddgs` library. Fetching a given address does not depend on search at all.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

from . import knowdata
from .errors import ChakraError

MAX_BYTES = 3_000_000
MAX_TEXT = 400_000
CACHE_DAYS = 7
STALE_DAYS = 180
ENGINES = ("yahoo", "startpage", "brave", "mojeek", "duckduckgo")  # the order tried; whichever answers first wins
AGENT = os.environ.get("CHAKRA_FETCH_AGENT") or "ChakraResearch/1.0 (automated research tool; reads public pages, one request at a time)"  # says what it is: sites decide whether to answer


def _bad(message: str) -> ChakraError:
    return ChakraError("validation_failed", message)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80] or "topic"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _age_days(iso: str) -> float:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() / 86400
    except ValueError:
        return 10_000


# ---- the store
def _base(ctx, req: dict) -> Path:
    folder = knowdata._folder(ctx, str(req.get("store") or ""))
    topic = _slug(str(req.get("topic") or ""))
    if not req.get("topic"):
        raise _bad("topic is required: the name of the research these sources belong to")
    base = folder / "sources" / topic
    base.mkdir(parents=True, exist_ok=True)
    return base


def _index(base: Path) -> list[dict]:
    f = base / "index.json"
    return json.loads(f.read_text("utf-8")) if f.is_file() else []


def _norm_url(url: str) -> str:
    u = urldefrag(url.strip())[0]
    p = urlparse(u)
    return f"{p.scheme}://{p.netloc.lower()}{p.path.rstrip('/')}" + (f"?{p.query}" if p.query else "")


def _save_index(base: Path, items: list[dict]) -> None:
    tmp = base / "index.json.tmp"
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(base / "index.json")


def _text(base: Path, item: dict) -> str:
    f = base / f"{item['id']}.txt"
    return f.read_text("utf-8") if f.is_file() else ""


# ---- search
def _search_cache(base: Path, key: str) -> Path:
    return base.parent / ".search-cache" / f"{hashlib.sha256(key.encode()).hexdigest()[:24]}.json"


def _from_searxng(query: str, limit: int) -> list[dict]:
    import httpx
    r = httpx.get(os.environ["CHAKRA_SEARXNG_URL"].rstrip("/") + "/search", params={"q": query, "format": "json"}, timeout=20, headers={"User-Agent": AGENT})
    r.raise_for_status()
    return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("content", "")} for x in r.json().get("results", [])[:limit]]


def _from_brave(query: str, limit: int) -> list[dict]:
    import httpx
    r = httpx.get("https://api.search.brave.com/res/v1/web/search", params={"q": query, "count": limit}, timeout=20,
                  headers={"X-Subscription-Token": os.environ["CHAKRA_BRAVE_API_KEY"], "Accept": "application/json"})
    r.raise_for_status()
    return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("description", "")} for x in r.json().get("web", {}).get("results", [])[:limit]]


def _from_ddgs(query: str, limit: int) -> list[dict]:
    from ddgs import DDGS
    last = "no engine answered"
    for engine in ENGINES:
        try:
            rows = DDGS(timeout=15).text(query, max_results=limit, backend=engine)
        except Exception as e:  # an engine that throttles or changed its page: the next one
            last = str(e)
            continue
        out = [{"title": x.get("title", ""), "url": x.get("href", ""), "snippet": x.get("body", "")} for x in rows if str(x.get("href", "")).startswith("http")]
        if out:
            return out
    raise RuntimeError(last)


def search_web(query: str, limit: int = 8) -> list[dict]:
    attempts = [(os.environ.get("CHAKRA_SEARXNG_URL"), _from_searxng), (os.environ.get("CHAKRA_BRAVE_API_KEY"), _from_brave), (True, _from_ddgs)]
    errors = []
    for enabled, fn in attempts:
        if not enabled:
            continue
        for wait in (0, 2):  # one retry after a short pause
            try:
                time.sleep(wait)
                rows = fn(query, limit)
                if rows:
                    return rows
                break
            except Exception as e:
                errors.append(f"{fn.__name__[6:]}: {str(e)[:120]}")
    raise ChakraError("search_failed", "no search engine answered (" + "; ".join(dict.fromkeys(errors)) + "). Give the addresses to fetch directly, or set CHAKRA_SEARXNG_URL or CHAKRA_BRAVE_API_KEY.")


def search(ctx, req: dict) -> dict:
    """`{query, limit?, store?, topic?}`: results `[{title, url, snippet}]`. Answers are kept 7 days next to the sources, so one question is asked once."""
    query = str(req.get("query") or "").strip()
    if not query:
        raise _bad("query is required")
    limit = min(max(int(req.get("limit") or 8), 1), 20)
    cache = _search_cache(_base(ctx, req), f"{query}|{limit}") if req.get("store") and req.get("topic") else None
    if cache and cache.is_file() and _age_days(json.loads(cache.read_text("utf-8"))["at"]) < CACHE_DAYS:
        return {"results": json.loads(cache.read_text("utf-8"))["results"], "cached": True}
    rows = search_web(query, limit)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"at": _now(), "results": rows}, ensure_ascii=False), "utf-8")
    return {"results": rows, "cached": False}


# ---- fetch
def _public(url: str) -> str:
    """Only public web addresses: a page the model names must not reach this machine or the office network."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise _bad("only http and https addresses are fetched")
    try:
        found = {ipaddress.ip_address(a[4][0]) for a in socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))}
    except OSError as e:
        raise ChakraError("fetch_failed", f"cannot find {p.hostname}: {e}") from e
    if any(not ip.is_global for ip in found):
        raise _bad("that address is not a public web address")
    return url


def _download(url: str) -> tuple[str, str, str]:
    """(final address, content type, body text): redirects are followed by hand, each checked."""
    import httpx
    with httpx.Client(timeout=20, headers={"User-Agent": AGENT, "Accept": "text/html,text/plain,application/xhtml+xml"}) as client:
        for _ in range(5):
            _public(url)
            with client.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                if r.status_code >= 400:
                    raise ChakraError("fetch_failed", f"{url} answered {r.status_code}")
                kind = r.headers.get("content-type", "").split(";")[0].strip().lower()
                if kind and not (kind.startswith("text/") or "html" in kind or "xml" in kind):
                    raise ChakraError("unsupported", f"{url} is {kind}, not a web page (PDF and files are not read yet)")
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        break
                return url, kind, body.decode(r.encoding or "utf-8", errors="replace")
    raise ChakraError("fetch_failed", "too many redirects")


def clean(html: str, url: str) -> tuple[str, str, str]:
    """(title, date, readable Markdown text) of a page."""
    import trafilatura
    text = trafilatura.extract(html, url=url, output_format="markdown", include_tables=True, include_links=False, favor_recall=True) or ""
    meta = trafilatura.extract_metadata(html, default_url=url)
    return (getattr(meta, "title", "") or "", getattr(meta, "date", "") or "", text[:MAX_TEXT])


def fetch(ctx, req: dict) -> dict:
    """`{store, topic, url, query?}`: open the page, keep its readable text as the next source (S1, S2 ...), return the entry. A page already kept and under 7 days old is not fetched again."""
    base = _base(ctx, req)
    url = str(req.get("url") or "").strip()
    if not url:
        raise _bad("url is required")
    items = _index(base)
    held = next((i for i in items if _norm_url(i["url"]) == _norm_url(url) or _norm_url(i.get("requested", "")) == _norm_url(url)), None)
    if held and _age_days(held["fetched"]) < CACHE_DAYS:
        return held | {"cached": True}
    final, _, html = _download(url)
    title, date, text = clean(html, final)
    if len(text.strip()) < 200:
        raise ChakraError("no_text", f"{final} has no readable text (a page that needs scripts, or a login). Give another address.")
    entry = {"id": held["id"] if held else f"S{max([int(i['id'][1:]) for i in items] + [0]) + 1}", "url": final, "requested": url, "title": title or final, "published": date,
             "fetched": _now(), "sha256": hashlib.sha256(text.encode()).hexdigest(), "chars": len(text), "query": str(req.get("query") or "")}
    (base / f"{entry['id']}.txt").write_text(text, "utf-8")
    _save_index(base, [entry if i["id"] == entry["id"] else i for i in items] if held else items + [entry])
    return entry | {"cached": False}


def add(ctx, req: dict) -> dict:
    """`{store, topic, title, text, url?}`: keep text a person gives (a page that refuses automatic fetching, saved or pasted from their own browser) as the next source,
    marked `manual`. The address is optional but a report can only cite it by that address, so give the page's own address when there is one."""
    base = _base(ctx, req)
    text = str(req.get("text") or "").strip()[:MAX_TEXT]
    if len(text) < 200:
        raise _bad("text is required (at least a few sentences)")
    url = str(req.get("url") or "").strip()
    items = _index(base)
    held = next((i for i in items if url and _norm_url(i["url"]) == _norm_url(url)), None)
    entry = {"id": held["id"] if held else f"S{max([int(i['id'][1:]) for i in items] + [0]) + 1}", "url": url or f"manual:{hashlib.sha256(text.encode()).hexdigest()[:12]}", "requested": url,
             "title": str(req.get("title") or url or "Pasted text").strip()[:200], "published": str(req.get("published") or ""), "fetched": _now(), "sha256": hashlib.sha256(text.encode()).hexdigest(),
             "chars": len(text), "query": "", "manual": True}
    (base / f"{entry['id']}.txt").write_text(text, "utf-8")
    _save_index(base, [entry if i["id"] == entry["id"] else i for i in items] if held else items + [entry])
    return entry


def collect(ctx, req: dict) -> dict:
    """`{store, topic, query?, urls?, limit?}`: fetch the given addresses and the top results of a search (one page per site), skipping pages that fail. Returns what was kept and what failed, with the reason."""
    urls = [str(u) for u in req.get("urls") or []]
    limit = min(max(int(req.get("limit") or 5), 1), 12)
    failed, kept, seen = [], [], set()
    if req.get("query"):
        try:
            for row in search(ctx, req | {"limit": limit * 2})["results"]:
                urls.append(row["url"])
        except ChakraError as e:
            failed.append({"url": "", "reason": getattr(e, "message", str(e))})
    for u in urls:
        site = urlparse(u).netloc.lower()
        if site in seen and u not in (req.get("urls") or []):
            continue
        if len(kept) >= max(limit, len(req.get("urls") or [])):
            break
        try:
            kept.append({k: v for k, v in fetch(ctx, req | {"url": u}).items() if k in ("id", "url", "title", "published", "fetched", "chars", "cached")})
            seen.add(site)
        except ChakraError as e:
            failed.append({"url": u, "reason": getattr(e, "message", str(e))})
    return {"sources": kept, "failed": failed}


def list_(ctx, req: dict) -> dict:
    base = _base(ctx, req)
    return {"sources": [i | {"stale": _age_days(i["fetched"]) > STALE_DAYS} for i in _index(base)]}


def read(ctx, req: dict) -> dict:
    """`{store, topic, id, from?, to?}`: the text of one source, or a slice of it (characters)."""
    base = _base(ctx, req)
    item = next((i for i in _index(base) if i["id"] == str(req.get("id"))), None)
    if not item:
        raise ChakraError("not_found", "no such source")
    text = _text(base, item)
    a, b = int(req.get("from") or 0), int(req.get("to") or len(text))
    return item | {"text": text[a:b], "length": len(text)}


# ---- checks (code only, no model)
_MARK = re.compile(r"\[(S?\d+(?:\s*[,;]\s*S?\d+)*)\](?!\()")
_QUOTE = re.compile(r"[“\"]([^”\"\n]{20,})[”\"]")
_NUM = re.compile(r"(?<![\w.])(?:[$₹€£]\s?)?\d[\d,]*(?:\.\d+)?\s?(?:%|percent|million|billion|crore|lakh|k\b)?", re.I)
_BAD = re.compile(r"\b(as an ai|i cannot browse|i can't browse|i don't have access to|i do not have access to|knowledge cutoff|as a language model)\b", re.I)
_URL = re.compile(r"https?://[^\s)>\]]+")


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    t = t.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'").replace("–", "-").replace("—", "-").replace("…", "...")
    return re.sub(r"\s+", " ", re.sub(r"[*_`#>]", "", t)).strip()


def _in(needle: str, hay: str) -> bool:
    parts = [p.strip(" .,;:") for p in re.split(r"\.\.\.", _plain(needle)) if len(p.strip(" .,;:")) >= 15]
    return bool(parts) and all(p in hay for p in parts)


def _digits(token: str) -> str:
    return re.sub(r"[^\d.]", "", token).rstrip(".")


def check(ctx, req: dict) -> dict:
    """`{store, topic, text, headings?, maxAgeDays?}`: check a Markdown report against the sources kept for the topic. Errors are what makes a claim unsafe
    (a cited source never opened, a quote not in it, a missing heading, a broken table); warnings are for a person to look at (a number not in the cited source,
    a figure with no source, an old source)."""
    base = _base(ctx, req)
    text = str(req.get("text") or "")
    if not text.strip():
        raise _bad("text is required")
    items = _index(base)
    by_url = {_norm_url(i["url"]): i for i in items} | {_norm_url(i.get("requested", "")): i for i in items if i.get("requested")}
    by_id = {i["id"]: i for i in items}
    body = {i["id"]: _plain(_text(base, i)) for i in items}
    errors: list[dict] = []
    warnings: list[dict] = []
    add = lambda sink, kind, n, quote, detail="": sink.append({"kind": kind, "line": n, "text": quote.strip()[:140], "detail": detail})  # noqa: E731
    lines = text.splitlines()

    # the source list: number -> source kept for this topic
    listed: dict[str, dict | None] = {}
    inside = False
    for n, line in enumerate(lines, 1):
        h = re.match(r"^#{1,6}\s*(.+?)\s*$", line)
        if h:
            inside = bool(re.search(r"sources?|references?|citations?", h[1], re.I))
            continue
        if inside:
            m = re.match(r"^\s*(?:[-*]\s*)?\[?(S?\d+)[\].):]\s*(.*)$", line)
            if m:
                key = m[1]
                u = _URL.search(m[2])
                src = by_url.get(_norm_url(u[0].rstrip(".,;"))) if u else by_id.get(key) if key.startswith("S") else None
                if key in listed:
                    add(warnings, "duplicate_source_number", n, line, f"number {key} is listed twice")
                listed[key] = src
                if not u and not src:
                    add(errors, "source_without_address", n, line, "a listed source has no address")
                elif not src:
                    add(errors, "source_not_opened", n, line, "this page was never fetched for this research: it may be invented or from memory")
    seen_urls: dict[str, str] = {}
    for key, src in listed.items():
        if src:
            if src["id"] in seen_urls:
                add(warnings, "duplicate_source", 0, src["url"], f"listed as {seen_urls[src['id']]} and {key}")
            seen_urls[src["id"]] = key
            if _age_days(src["fetched"]) > int(req.get("maxAgeDays") or STALE_DAYS):
                add(warnings, "old_source", 0, src["url"], f"read on {src['fetched'][:10]}")

    in_list: set[int] = set()
    inside = False
    for n, line in enumerate(lines, 1):
        h = re.match(r"^#{1,6}\s*(.+?)\s*$", line)
        if h:
            inside = bool(re.search(r"sources?|references?|citations?", h[1], re.I))
        elif inside:
            in_list.add(n)

    # inline citations, quotes, numbers
    cited: set[str] = set()
    quotes = found = 0
    table: list[tuple[int, int]] = []
    for n, line in enumerate(lines, 1):
        if line.lstrip().startswith("|") and not re.match(r"^\s*\|?\s*:?-{3,}", line):
            table.append((n, line.strip().strip("|").count("|") + 1))
        elif table:
            if len({c for _, c in table}) > 1:
                add(errors, "table_columns", table[0][0], lines[table[0][0] - 1], "rows of one table have different numbers of columns")
            table = []
        if re.match(r"^#{1,6}\s", line) or re.match(r"^\s*\|?\s*:?-{3,}", line) or n in in_list:
            continue
        marks = [m for g in _MARK.findall(line) for m in re.split(r"\s*[,;]\s*", g)]
        for m in marks:
            cited.add(m)
            if m not in listed and not (m.startswith("S") and m in by_id):
                add(errors, "citation_without_source", n, line, f"[{m}] is not in the source list")
        srcs = [s for s in (listed.get(m) or (by_id.get(m) if m.startswith("S") else None) for m in marks) if s]
        hay = " ".join(body[s["id"]] for s in srcs)
        for q in _QUOTE.findall(line) + ([line.lstrip()[1:].strip()] if line.lstrip().startswith(">") else []):
            if len(q) < 20 or _MARK.fullmatch(q.strip()):
                continue
            quotes += 1
            ok = _in(q, hay) if srcs else any(_in(q, b) for b in body.values())
            found += ok
            if not ok:
                add(errors, "quote_not_in_source", n, q, "the quoted words are not in the cited source" if srcs else "the quoted words are in no source, and no source is cited")
        figures = [t for t in _NUM.findall(re.sub(r"https?://\S+", "", re.sub(r"\[\S+?\]", "", line))) if re.search(r"[%$₹€£]|percent|million|billion|crore|lakh", t, re.I) or len(_digits(t).split(".")[0]) >= 3]
        if figures and not marks:
            add(warnings, "figure_without_source", n, line, "a figure with no citation: " + ", ".join(f.strip() for f in figures[:3]))
        for f in figures if srcs else []:
            d = _digits(f)
            if d and d not in hay.replace(",", ""):
                add(warnings, "number_not_in_source", n, line, f"{f.strip()} is not in the cited source")
        if _BAD.search(line):
            add(errors, "model_talk", n, line, "text that is the model speaking about itself, not a finding")
    if table and len({c for _, c in table}) > 1:
        add(errors, "table_columns", table[0][0], lines[table[0][0] - 1], "rows of one table have different numbers of columns")
    for key in listed:
        if key not in cited:
            add(warnings, "source_not_cited", 0, key, "listed but never cited")

    have = {_plain(m[1]) for m in re.findall(r"(?m)^(#{1,6})\s+(.+?)\s*$", text)}
    for need in req.get("headings") or []:
        if _plain(str(need)) not in have:
            add(errors, "heading_missing", 0, str(need), "a heading of the template is not in the report")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "stats": {"sources": len(listed), "cited": len(cited), "quotes": quotes, "quotesFound": found, "errors": len(errors), "warnings": len(warnings)}}


COMMANDS = {("sources", "search"): search, ("sources", "fetch"): fetch, ("sources", "collect"): collect, ("sources", "add"): add, ("sources", "list"): list_, ("sources", "read"): read, ("sources", "check"): check}
