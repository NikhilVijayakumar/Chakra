"""Refresh of the common plot stores with a recorded diff (spec `plot-v2-common-knowledge-refresh`).

`plot-knowledge-refresh {which, sources?}` runs the same build as `plot-knowledge-build` and records what that build added, changed and removed (by node id, with the sources used) in a log kept beside the
company graph. It is plain code: no model runs, so it needs no approval. The link step (`plot-knowledge-link`, a model proposing stage and role links that code checks) stays a separate call.
It runs when the app opens, and only when a source changed (`ifChanged`): the digest of the sources' paths, sizes and times is compared with the one the last refresh logged. There is no schedule. A model
step on the store (`plot-knowledge-link`) is never part of it: that runs when a person asks.
"""
from __future__ import annotations

import json
import time
from hashlib import sha256
from pathlib import Path

from . import knowgraph, plotdocs, plotknowledge
from .errors import ChakraError

LOG = "plot-refresh-log.json"
KEEP = 60  # entries kept


def _snapshot(folder: Path, store: str) -> dict[str, tuple]:
    db = knowgraph.sync(folder)
    return {r["id"]: (r["updated"], r["chars"], r["sources"]) for r in db.execute("SELECT id, updated, chars, sources FROM node WHERE id = ? OR id LIKE ?", (f"store.{store}", f"store.{store}.%"))}


def _log(folder: Path) -> list[dict]:
    f = folder / LOG
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []


def _digest(sources: list[str]) -> str:
    return sha256("|".join(f"{f}:{f.stat().st_size}:{int(f.stat().st_mtime)}" for f, _, _ in plotdocs._files(sources)).encode("utf-8")).hexdigest()[:16]


def refresh(ctx, req: dict) -> dict:
    """`{which: genre|product, sources?, genre?}`: build again, and say what changed. Chunks are compared by id and by their text length and update time; a source that moved shows as removed and added."""
    which = str(req.get("which") or "")
    if which not in ("genre", "product"):
        raise ChakraError("validation_failed", "which must be genre or product (the team store is built from the workflow tables, not from documents)")
    genre = plotknowledge._genre(req)
    store = plotknowledge.genre_store(genre) if which == "genre" else plotknowledge.PRODUCT_STORE
    folder = knowgraph._folder(ctx, plotknowledge.APP)
    srcs = [str(x) for x in req.get("sources") or []] or (plotknowledge.genre_sources(ctx, genre) if which == "genre" else plotknowledge._product_sources(ctx))
    digest = _digest(srcs) if srcs else ""
    last = next((e for e in _log(folder) if e.get("store") == store), None)
    if req.get("ifChanged") and digest and last and last.get("digest") == digest:
        return {"skipped": True, "store": store, "reason": "no source changed since the last refresh"}
    before = _snapshot(folder, store)
    built = plotknowledge.build(ctx, req)
    after = _snapshot(folder, store)
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(i for i in set(after) & set(before) if after[i][1] != before[i][1] or after[i][2] != before[i][2])
    sources = sorted({str(x) for v in after.values() for x in str(v[2] or "").split(";") if x})[:40]
    entry = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "which": which, "store": store, "added": len(added), "changed": len(changed), "removed": len(removed),
             "sample": {"added": added[:8], "changed": changed[:8], "removed": removed[:8]}, "sources": sources, "digest": digest, "built": {k: v for k, v in (built or {}).items() if isinstance(v, (int, str))}}
    (folder / LOG).write_text(json.dumps([entry, *_log(folder)][:KEEP], ensure_ascii=False, indent=1), encoding="utf-8")
    return entry


def log_cmd(ctx, req: dict) -> dict:
    """`{limit?}`: the recorded refreshes, newest first."""
    folder = knowgraph._folder(ctx, plotknowledge.APP)
    return {"refreshes": _log(folder)[: max(1, min(int(req.get("limit") or 20), KEEP))]}


COMMANDS = {("studio", "plot-knowledge-refresh"): refresh, ("studio", "plot-knowledge-refresh-log"): log_cmd}
