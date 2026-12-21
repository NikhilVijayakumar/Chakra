"""Markdown documents as a small graph, with a ledger, and no model: `knowledge docs-build {store, title, sources: [path..], into?}` (pass 1 of the genre and product stores).

For each Markdown file: split by heading (`knowchunks._sections`; a long section is cut at a paragraph), one graph node per chunk under a node for the document under a node for the store.
A chunk's id comes from its document and heading path, so editing its text keeps the id and changes its hash; the hash is how a rebuild sees what changed.
The ledger (`<graph folder>/ledger/<store>.json`) says, for every document, its hash and its chunks. A chunk whose heading is gone is removed with its node. Nothing else is deleted, and the
source files are only read, never moved or changed.

Entity mapping is plain matching of known names (the roles and divisions of Samanvaya, and the stage names) in the chunk text; a chunk that names nothing stays, unlinked, and is listed.
"""
from __future__ import annotations

import json
import re
import time
from hashlib import sha256
from pathlib import Path

from . import knowchunks, knowfiles, knowgraph, records, studio
from .errors import ChakraError

MAX_CHUNK = 4000  # characters; a section longer than this is cut at a paragraph
MAX_LINKS = 20


def _slug(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(x).lower()).strip("-")


def _front(text: str) -> str:
    found = re.match(r"^---\s*\n.*?\n---\s*\n?(.*)$", text, re.S)
    return found.group(1) if found else text


def _files(sources: list[str]) -> list[tuple[Path, Path, int]]:
    """(file, the folder it is shown relative to, the number of its source): two sources may hold a file of the same name."""
    out = []
    for i, s in enumerate(sources, 1):
        path = Path(s)
        if path.is_dir():
            out += [(f, path, i) for f in sorted(path.rglob("*.md"))]
        elif path.is_file():
            out.append((path, path.parent, i))
        else:
            raise ChakraError("not_found", f"no such source '{s}'")
    return out


def _entities(ctx) -> list[tuple[str, str, re.Pattern]]:
    """(node id, kind, pattern) of what a chunk may name: roles and divisions (ids as `knowledge graph-build` makes them) and the stage names (kept as tags)."""
    s = studio.studio_ctx(ctx)
    live = lambda r: r.get("status") not in ("retired", "inactive", "archived")  # noqa: E731
    out: list[tuple[str, str, re.Pattern]] = []
    for r in studio._rows(s, "role_templates"):
        if live(r) and len(r["name"]) > 4:
            out.append((f"role.{_slug(r['id'])}", "role", re.compile(r"\b" + re.escape(r["name"]) + r"\b", re.I)))
    for st in studio._rows(s, "stages"):
        if len(st["name"]) > 4:
            out.append((f"stage:{_slug(st['name'])}", "stage", re.compile(r"\b" + re.escape(st["name"]) + r"\b", re.I)))
    return out


def _line_of(text: str) -> str:
    return " ".join(str(text).split())[:240]


def _chunks(body: str):
    """(heading path, text) pieces of one document body."""
    for start, stop, path in knowchunks._sections(body):
        for a, b in knowchunks._pieces(body, start, stop, MAX_CHUNK):
            text = body[a:b].strip()
            if text:
                yield path, text


def build(ctx, req: dict) -> dict:
    by, _ = knowfiles._author(req)
    store = _slug(records.text(req, "store", required=True))
    title = req.get("title") or store
    sources = [str(x) for x in req.get("sources") or []]
    if not sources:
        raise ChakraError("validation_failed", "name at least one source folder or file")
    folder = Path(req["into"]) if req.get("into") else knowgraph._folder(ctx, records.text(req, "company", required=True))
    (folder / "ledger").mkdir(parents=True, exist_ok=True)
    ledger_file = folder / "ledger" / f"{store}.json"
    old = json.loads(ledger_file.read_text(encoding="utf-8")) if ledger_file.is_file() else {"documents": {}}
    entities = _entities(ctx) if not req.get("noEntities") else []
    parent = str(req.get("parent") or "")
    root = f"store.{store}"
    knowgraph.put(folder, root, str(title)[:160], "index", 2, parent, f"{title}: built from {len(sources)} sources, in pieces by heading. Open a document to see its parts.",
                  "Sources:\n" + "\n".join(f"- {s}" for s in sources), [], tags="store", sources="; ".join(sources)[:600], by=by, via="script")
    docs: dict[str, dict] = {}
    unlinked: list[str] = []
    counts = {"new": 0, "changed": 0, "same": 0, "removed": 0}
    for file, base, n_src in _files(sources):
        rel = str(file.relative_to(base)).replace("\\", "/")
        text = _front(file.read_text(encoding="utf-8", errors="replace"))
        doc_hash = sha256(text.encode("utf-8")).hexdigest()[:16]
        doc_id = f"{root}.s{n_src}.{_slug(Path(rel).with_suffix('').as_posix())}"
        before = old["documents"].get(doc_id, {})
        ids: dict[str, str] = {}
        for path, chunk in _chunks(text):
            base = f"{doc_id}.{_slug(path.split(' / ')[-1])[:40] or 'top'}-{sha256(path.encode('utf-8')).hexdigest()[:6]}"  # the heading path decides the id; a text edit keeps it
            cid, n = base, 1
            while cid in ids:  # the same heading twice, or a long section cut in pieces
                n += 1
                cid = f"{base}.{n}"
            h = sha256(chunk.encode("utf-8")).hexdigest()[:16]
            hit = [(eid, kind) for eid, kind, rx in entities if rx.search(chunk) or rx.search(path)]
            links = [f"mentions>{eid}" for eid, kind in hit if kind == "role"][:MAX_LINKS]
            links += [f"applies_to>{eid.replace(':', '.', 1)}" for eid, kind in hit if kind == "stage"][:3]  # the stage nodes made below
            if ids:
                links.append(f"follows>{list(ids)[-1]}")  # the part before it in the same document: a walk along a document
            kept = knowgraph._parse(folder / f"{cid}.md")["tracking"].get("pass2") if (folder / f"{cid}.md").is_file() else None
            if kept and kept.get("chunk") == h:  # links a model proposed and code accepted stay while the text is the same
                links += [x for x in kept.get("links", []) if x not in links]
            tags = ",".join(sorted({eid for eid, kind in hit if kind == "stage"}))
            if not hit:
                unlinked.append(cid)
            prev = (before.get("chunks") or {}).get(cid)
            counts["new" if not prev else "same" if prev == h else "changed"] += 1
            first = next((ln.strip(" -*#") for ln in chunk.splitlines() if ln.strip(" -*#")), path)
            knowgraph.put(folder, cid, (path.split(" / ")[-1] or rel)[:160], "chunk", 4, doc_id, first[:240], chunk, links, tags=tags, sources=f"{sources[n_src - 1]}/{rel}#{path}"[:300], by=by, via="script",
                          tracking={"chunk": h, "document": rel, "headingPath": path, **({"pass2": kept} if kept and kept.get("chunk") == h else {})})
            ids[cid] = h
        for gone in set((before.get("chunks") or {})) - set(ids):  # a heading that is no longer in the document
            (folder / f"{gone}.md").unlink(missing_ok=True)
            counts["removed"] += 1
        heads = "\n".join(f"- {c}" for c in ids)
        knowgraph.put(folder, doc_id, rel[:160], "document", 3, root, f"{rel} (source {n_src}): {len(ids)} parts.", heads, [], sources=f"{sources[n_src - 1]}/{rel}"[:300], by=by, via="script", tracking={"hash": doc_hash})
        docs[doc_id] = {"path": rel, "hash": doc_hash, "chunks": ids}
    for gone in set(old["documents"]) - set(docs):  # a document that is no longer among the sources
        for cid in old["documents"][gone].get("chunks", {}):
            (folder / f"{cid}.md").unlink(missing_ok=True)
            counts["removed"] += 1
        (folder / f"{gone}.md").unlink(missing_ok=True)
    for st in studio._rows(studio.studio_ctx(ctx), "stages"):  # the stage nodes the chunks point to
        if len(st["name"]) > 4:
            knowgraph.put(folder, f"stage.{_slug(st['name'])}", f"Stage: {st['name']}", "concept", 2, "", _line_of(st.get("description") or st["name"]), st.get("description") or st["name"], [],
                          tags="stage", by=by, via="script")
    ledger = {"store": store, "title": title, "built": time.strftime("%Y-%m-%d %H:%M"), "sources": sources, "documents": docs,
              "totals": {"documents": len(docs), "chunks": sum(len(d["chunks"]) for d in docs.values())}}
    ledger_file.write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
    knowgraph.sync(folder)
    return {"folder": str(folder), "ledger": str(ledger_file), "documents": len(docs), "chunks": ledger["totals"]["chunks"], "counts": counts, "unlinked": len(unlinked),
            "unlinkedSample": unlinked[:10]}


COMMANDS = {("knowledge", "docs-build"): build}
