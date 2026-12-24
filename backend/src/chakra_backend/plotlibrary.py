"""The plot knowledge as documents to read, in two groups, creative direction and research, one store each, with its own graph (spec `plot-knowledge-viewer`).

The documents are markdown files in the data folder; nothing here writes to them. `plot-library-import` copies the NaradaSutra kit documents in (files are only added)."""
from __future__ import annotations

import shutil
from pathlib import Path

from . import knowgraph, plotdocs, plotknowledge, studio
from .errors import ChakraError

APP = plotknowledge.APP
RESEARCH_NOTES = ("06-", "12-", "14-")  # the genre notes that are research; the other notes are direction
# folder of the NaradaSutra kit -> folder under <knowledge>/library
KIT = {"direction/documents/common": "direction/common", "direction/documents/product-connections": "direction/product-connections",
       "direction/documents/novel": "direction/novel", "knowledge/craft/novel": "craft/novel"}


def _md(*folders: Path) -> list[Path]:
    return [f for d in folders if d.is_dir() for f in sorted(d.rglob("*.md"))]


def _stores(ctx, genre: str) -> list[dict]:
    root = plotknowledge.data_dir(ctx)
    lib = root / "library"
    slug, notes = plotknowledge.GENRES[genre]
    genre_notes = _md(root / "genres" / notes)
    research = [f for f in genre_notes if f.name.startswith(RESEARCH_NOTES)]
    market = root.parent.parent / "naradasutra" / "research" / "novel"
    rows = [
        ("common", "creative", "Common creative direction", _md(lib / "direction" / "common", lib / "direction" / "product-connections")),
        ("novel-direction", "creative", "Novel creative direction", _md(lib / "direction" / "novel")),
        ("novel-craft", "creative", "Novel writing craft", _md(lib / "craft" / "novel")),
        ("plot-product", "creative", "Plot product knowledge", [Path(f) for f in plotknowledge._product_sources(ctx)]),
        (f"direction-{slug}", "creative", f"Genre direction: {genre}", [f for f in genre_notes if f not in research] + _md(root / "narada-kit" / slug, root / "kit" / slug)),
        (f"research-{slug}", "research", f"Genre research: {genre}", research),
        ("novel-market", "research", "Novel market research", _md(market)),
    ]
    return [{"key": k, "group": g, "title": t, "files": f} for k, g, t, f in rows]


def _store(ctx, req: dict) -> dict:
    found = next((s for s in _stores(ctx, plotknowledge._genre(req)) if s["key"] == req.get("key")), None)
    if not found:
        raise ChakraError("not_found", "no such knowledge store")
    return found


def _name(f: Path) -> str:
    return f"{f.parent.name}/{f.name}"


def listing(ctx, req: dict) -> dict:
    """`{genre?}`: every store with its documents. A document is named by its number in its store."""
    return {"stores": [{"key": s["key"], "group": s["group"], "title": s["title"], "documents": [{"id": i, "title": _name(f)} for i, f in enumerate(s["files"])]}
                       for s in _stores(ctx, plotknowledge._genre(req))]}


def doc(ctx, req: dict) -> dict:
    """`{key, id, genre?}`: the text of one document. Only a document of the listing can be read."""
    files = _store(ctx, req)["files"]
    i = req.get("id")
    if not isinstance(i, int) or not 0 <= i < len(files):
        raise ChakraError("not_found", "no such document")
    return {"title": _name(files[i]), "path": str(files[i]), "text": files[i].read_text(encoding="utf-8", errors="replace")}


def graph(ctx, req: dict) -> dict:
    """`{key, build?, genre?}`: the store's own graph as nodes and edges; `build` makes it (again) from the store's documents first. Plain code, no model."""
    s = _store(ctx, req)
    store = f"plot-lib-{s['key']}"
    folder = knowgraph._folder(ctx, APP)
    if req.get("build"):
        if not s["files"]:
            raise ChakraError("not_found", "this store has no documents")
        plotdocs.build(ctx, {"company": APP, "store": store, "title": s["title"], "sources": [str(f) for f in s["files"]], "noEntities": True, "actor": "plotknowledge"})
    if not (folder / "ledger" / f"{plotdocs._slug(store)}.json").is_file():
        return {"built": False, "nodes": [], "edges": []}
    return {"built": True} | knowgraph.map_(ctx, {"company": APP, "id": f"store.{plotdocs._slug(store)}", "hops": 2})


def import_kit(ctx, req: dict) -> dict:
    """`{kit}`: copy the NaradaSutra kit documents these stores read into the data folder. A file already there stays; the source is only read."""
    kit = Path(str(req.get("kit") or ""))
    if not req.get("kit") or not kit.is_dir():
        raise ChakraError("not_found", "name the NaradaSutra kit folder as `kit`")
    lib, got = plotknowledge.data_dir(ctx) / "library", {}
    for src, dest in KIT.items():
        copied = kept = 0
        for f in _md(kit / src):
            to = lib / dest / f.relative_to(kit / src)
            if to.exists():
                kept += 1
                continue
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to)
            copied += 1
        got[dest] = {"copied": copied, "kept": kept}
    return got


COMMANDS = {("studio", "plot-library"): listing, ("studio", "plot-library-doc"): doc, ("studio", "plot-library-graph"): graph, ("studio", "plot-library-import"): import_kit}
