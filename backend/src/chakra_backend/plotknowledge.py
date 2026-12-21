"""The four common stores of the plot team, seen and built from the screen (spec `plot-knowledge-ui`): team and workflow, genre, product.

`plot-knowledge-status` counts what is in the company graph and reads the ledgers; `plot-knowledge-build {which}` runs the same builds as `knowledge team-build` and `knowledge docs-build` with the
sources the plot team uses. The sources are paths on the owner's machine and may be replaced in the request (`sources`)."""
from __future__ import annotations

import glob
import json
import re
from pathlib import Path

from . import knowgraph, knowteam, plotdocs, studio
from .errors import ChakraError

APP = "kathasutra"
GENRE, GENRE_STORE = "Psychological thriller", "plot-genre-psychological-thriller"
WORK = Path("E:/Workspace/ProductDevelopmentTools")
# genre -> (slug, the folder of the brainstorming notes). Where the genre has them the Narada kit and the KathaSutra kit folders of the slug are sources too.
GENRES = {"Psychological thriller": ("psychological-thriller", "psychological-crime-thriller"), "Action-crime thriller": ("action-crime-thriller", "action-crime-thriller"),
          "Romantic drama": ("romantic-drama", "romantic-drama"), "Romantic thriller": ("romantic-thriller", "romantic-thriller")}


def genre_of(division_name: str) -> str:
    return next((g for g in GENRES if g.lower() in division_name.lower()), GENRE)


def genre_store(genre: str) -> str:
    return f"plot-genre-{GENRES.get(genre, GENRES[GENRE])[0]}"


def genre_sources(genre: str) -> list[str]:
    slug, notes = GENRES.get(genre, GENRES[GENRE])
    found = [WORK / "KathaSutra/docs/brainstorming/refine" / notes, WORK / "Naradasutra/backend/src/naradasutra/kit/genres" / slug, WORK / "KathaSutra/data/kit/genres" / slug]
    return [str(f) for f in found if f.exists()]


GENRE_SOURCES = genre_sources(GENRE)
PRODUCT_STORE = "plot-product"
PRODUCT_TITLE = re.compile(r"(?m)^title:.*\| (Plot|All products) \| Product knowledge")


def _division(ctx, genre: str = GENRE) -> dict:
    s = studio.studio_ctx(ctx)
    found = [d for d in studio._rows(s, "divisions") if d["status"] == "active" and d["app"] == APP and "Plot" in d["name"] and genre in d["name"]]
    if not found:
        raise ChakraError("not_found", f"no active Plot division for {genre}")
    return found[0]


def _genre(req: dict) -> str:
    g = str(req.get("genre") or GENRE)
    if g not in GENRES:
        raise ChakraError("validation_failed", f"genre must be one of: {', '.join(GENRES)}")
    return g


def _product_sources(ctx) -> list[str]:
    from . import stores

    root = next(iter(stores.store_dirs(ctx, "naradasutra")), None)
    if not root:
        return []
    return [f for f in sorted(glob.glob(str(root / "data" / "*.md"))) if PRODUCT_TITLE.search(Path(f).read_text(encoding="utf-8", errors="replace")[:2000])]


def status(ctx, req: dict) -> dict:
    folder = knowgraph._folder(ctx, APP)
    db = knowgraph.sync(folder)
    genre = _genre(req)
    div = _division(ctx, genre)
    count = lambda where, *a: db.execute(f"SELECT COUNT(*) FROM node WHERE {where}", a).fetchone()[0]  # noqa: E731
    out = {"team": {"nodes": count("id LIKE ? OR id LIKE ? OR id LIKE ?", f"team.{div['id'].lower()}%", f"flow.{div['id'].lower()}%", f"guide.{div['id'].lower()}%"), "division": div["name"]}}
    for key, store in (("genre", genre_store(genre)), ("product", PRODUCT_STORE)):
        f = folder / "ledger" / f"{store}.json"
        led = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        out[key] = {"store": store, "built": led.get("built", ""), "documents": led.get("totals", {}).get("documents", 0), "chunks": led.get("totals", {}).get("chunks", 0),
                    "nodes": count("id LIKE ?", f"store.{store}%"), "sources": led.get("sources", [])[:6]}
    out["team"]["built"] = db.execute("SELECT MAX(updated) FROM node WHERE id LIKE ?", (f"team.{div['id'].lower()}%",)).fetchone()[0] or ""
    return out


def build(ctx, req: dict) -> dict:
    """`{which: team|genre|product, sources?}`."""
    which = str(req.get("which") or "")
    genre = _genre(req)
    if which == "team":
        return knowteam.build(ctx, {"company": APP, "divisionId": _division(ctx, genre)["id"], "actor": "plotknowledge"})
    if which not in ("genre", "product"):
        raise ChakraError("validation_failed", "which must be team, genre or product")
    sources = [str(s) for s in req.get("sources") or []] or (genre_sources(genre) if which == "genre" else _product_sources(ctx))
    if not sources:
        raise ChakraError("not_found", f"no sources found for the {which} store")
    title = f"Genre knowledge: {genre}" if which == "genre" else "Product knowledge: Plot"
    return plotdocs.build(ctx, {"company": APP, "store": genre_store(genre) if which == "genre" else PRODUCT_STORE, "title": title, "sources": sources, "actor": "plotknowledge"})


def link(ctx, req: dict) -> dict:
    """`{which: genre|product, runtime?, model?, limit?, dryRun?}`: a model proposes stage and role links for the parts of a common store; code accepts what it can check (`plotlink`).
    `dryRun` (the default for the app's first run) saves nothing. The team and workflow store has nothing to link."""
    from . import plotlink

    which = str(req.get("which") or "")
    if which not in ("genre", "product"):
        raise ChakraError("validation_failed", "which must be genre or product")
    return plotlink.link(ctx, {"company": APP, "store": genre_store(_genre(req)) if which == "genre" else PRODUCT_STORE, "genre": _genre(req), "runtime": req.get("runtime") or "lmstudio", "model": req.get("model") or "",
                               "limit": req.get("limit") or 30, "dryRun": bool(req.get("dryRun")), "actor": "plotknowledge"})


COMMANDS = {("studio", "plot-knowledge-status"): status, ("studio", "plot-knowledge-build"): build, ("studio", "plot-knowledge-link"): link}
