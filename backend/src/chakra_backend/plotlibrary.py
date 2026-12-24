"""The plot knowledge as documents to read, in two groups, creative direction and research, one store each, with its own graph (spec `plot-knowledge-viewer`).

The documents are what NaradaSutra shows: its creative direction, exported with `naradasutra creative export` into `<knowledge>/library/naradasutra`, and its product and genre knowledge documents.
Nothing here writes to any of them."""
from __future__ import annotations

import glob
import re
from pathlib import Path

from . import knowgraph, plotdocs, plotknowledge, stores, studio
from .errors import ChakraError

APP = plotknowledge.APP


def _md(*folders: Path) -> list[Path]:
    return [f for d in folders if d.is_dir() for f in sorted(d.rglob("*.md"))]


def _genre_knowledge(ctx, genre: str) -> list[Path]:
    root = next(iter(stores.store_dirs(ctx, "naradasutra")), None)
    if not root:
        return []
    title = re.compile(rf"(?m)^title:.*\| {re.escape(genre)} \| Genre knowledge")
    return [Path(f) for f in sorted(glob.glob(str(root / "data" / "*.md"))) if title.search(Path(f).read_text(encoding="utf-8", errors="replace")[:2000])]


def _stores(ctx, genre: str) -> list[dict]:
    root = plotknowledge.data_dir(ctx)
    export = root / "library" / "naradasutra"
    slug = plotknowledge.GENRES[genre][0]
    mine = export / "genres" / slug / "documents"
    rows = [
        (f"common-{slug}", "creative", "Common direction", _md(export / "documents" / "common", export / "documents" / "shared" / "common", mine / "genre")),
        (f"plot-{slug}", "creative", "Plot direction", _md(mine / "plot")),
        ("plot-product", "research", "Product knowledge: Plot", [Path(f) for f in plotknowledge._product_sources(ctx)]),
        (f"genre-{slug}", "research", f"Genre knowledge: {genre}", _genre_knowledge(ctx, genre)),
    ]
    return [{"key": k, "group": g, "title": t, "files": f} for k, g, t, f in rows]


def _store(ctx, req: dict) -> dict:
    found = next((s for s in _stores(ctx, plotknowledge._genre(req)) if s["key"] == req.get("key")), None)
    if not found:
        raise ChakraError("not_found", "no such knowledge store")
    return found


def _name(f: Path) -> str:
    """The document's own title, as NaradaSutra lists it (without the scope after the bar); else its file name."""
    m = re.search(r'(?m)\A---\s*\n(?:.*\n)*?title:\s*(.+)$', f.read_text(encoding="utf-8", errors="replace")[:2000])
    return m.group(1).strip().strip("\"'").split(" | ")[0] if m else f.name


def listing(ctx, req: dict) -> dict:
    """`{genre?}`: every store with its documents. A document is named by its number in its store."""
    return {"stores": [{"key": s["key"], "group": s["group"], "title": s["title"], "documents": [{"id": i, "title": _name(f), "file": f"{f.parent.name}/{f.name}"} for i, f in enumerate(s["files"])]}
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


COMMANDS = {("studio", "plot-library"): listing, ("studio", "plot-library-doc"): doc, ("studio", "plot-library-graph"): graph}
