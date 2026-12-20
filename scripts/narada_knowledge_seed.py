"""NaradaSutra's market knowledge, first load: what KathaSutra and NaradaSutra already hold, brought into NaradaSutra's knowledge store (data area) in four sections:
Target audience, Content rules, Product knowledge, Genre knowledge. A document is titled `<name> | <scope> | <section>`; the market research workflows (A1, F1, K1, P1) update it from then on.
Safe to run again: a document whose text did not change is left alone; a changed one is replaced and the old text kept in the store's overrides.   python scripts/narada_knowledge_seed.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import knowdata, knowfiles  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

STORE = "co001-app-naradasutra"
WORK = Path("E:/Workspace/ProductDevelopmentTools")
KATHA, NARADA = WORK / "KathaSutra", WORK / "Naradasutra"
GENRES = {"action-crime-thriller": "Action-crime thriller", "psychological-thriller": "Psychological thriller"}
PRODUCTS = {"audio": "Audio", "comic": "Comics", "novel": "Novel", "scene": "All products"}
FILM_GENRE = {"genre-action-crime.md", "crime-method-and-motive.md", "subgenres-and-arcs.md"}  # short-film notes that are about the genre, not the film


def human(rel: Path) -> str:
    parts = [re.sub(r"^\d{2}-", "", p.removesuffix(".md")).replace("-", " ").replace("_", " ").strip() for p in rel.parts]
    parts = [p[:1].upper() + p[1:] for p in parts if p]
    return f"{parts[0]}: {' - '.join(parts[1:])}" if len(parts) > 1 else parts[0]


def plain(text: str) -> str:
    found = re.match(r"^---\s*\n.*?\n---\s*\n?(.*)$", text, re.S)
    return (found.group(1) if found else text).strip() + "\n"


def collect() -> list[tuple[str, str, str, str, str]]:
    """(name, scope, section, text, source)"""
    out: list[tuple[str, str, str, str, str]] = []

    def md(path: Path, name: str, scope: str, section: str, base: Path) -> None:
        out.append((name, scope, section, plain(path.read_text(encoding="utf-8", errors="replace")), str(path.relative_to(base)).replace("\\", "/")))

    def js(path: Path, name: str, scope: str, section: str) -> None:
        out.append((name, scope, section, f"# {name}\n\n```json\n{path.read_text(encoding='utf-8').strip()}\n```\n", str(path.relative_to(NARADA)).replace("\\", "/")))

    kit = KATHA / "data" / "kit"
    for folder, genre in GENRES.items():
        for f in sorted((kit / "knowledge" / folder).rglob("*.md")):
            md(f, human(f.relative_to(kit / "knowledge" / folder)), genre, "Genre knowledge", KATHA)
        md(kit / "genres" / folder / "rules.md", "Global rules of the genre", genre, "Genre knowledge", KATHA)
        for f in sorted((kit / "genres" / folder / "knowledge").rglob("*.md")):
            md(f, "Audio: " + human(f.relative_to(kit / "genres" / folder / "knowledge" / "audio")), genre, "Genre knowledge", KATHA)
    for folder, product in PRODUCTS.items():
        for f in sorted((kit / "knowledge" / "craft" / folder).rglob("*.md")):
            md(f, "Craft: " + human(f.relative_to(kit / "knowledge" / "craft" / folder)), "Plot" if "plot-structure" in f.parts else product, "Product knowledge", KATHA)
    film = KATHA / "data" / "crews" / "short_film"
    for f in sorted([*(film / "knowledge").glob("*.md"), *(film / "5_minute" / "knowledge").glob("*.md")]):
        genre = f.name in FILM_GENRE
        md(f, human(Path(f.name)) if genre else "Short film: " + human(Path(f.name)), "Action-crime thriller" if genre else "Film", "Genre knowledge" if genre else "Product knowledge", KATHA)
    # The reference files in docs/research (brand goals, forbidden lists, the audience profile, the example story) are NOT loaded: every genre's audience, content rules
    # and genre knowledge are researched for that genre. Only the general novel craft notes are kept.
    docs = NARADA / "docs" / "research"
    for f in sorted((docs / "novel_general").glob("*.md")):
        md(f, "Craft: " + human(Path(f.name)), "Novel", "Product knowledge", NARADA)
    film_formats = KATHA / "data" / "shortfilm" / "prompt"
    for f in sorted(film_formats.glob("*.md")):
        if re.search(r"(15|30)-Minute (Film|Screen)|5 Minutes Screenplay", f.name):
            md(f, "Short film format: " + human(Path(f.name.strip())), "Film", "Product knowledge", KATHA)
    chitra = WORK / "ChitraKathaSutra" / "docs"
    for name in ("ChitraKathaSutra_Comic_Panel_Layout_Library", "ChitraKathaSutra_Layered_Panel_Compositing_Spec", "characters-settings", "comics-panels", "post-process", "workflow"):
        md(chitra / "ref" / f"{name}.md", "Comics: " + human(Path(name.replace("ChitraKathaSutra_", "") + ".md")).replace("_", " "), "Comics", "Product knowledge", WORK / "ChitraKathaSutra")
    md(chitra / "character-builder-workflow.md", "Comics: Character builder workflow", "Comics", "Product knowledge", WORK / "ChitraKathaSutra")
    md(chitra / "brainstoming" / "ip direction.md", "IP direction", "All products", "Product knowledge", WORK / "ChitraKathaSutra")
    md(chitra / "brainstoming" / "2d-3d-desgn direction.md", "2D and 3D design direction", "Film", "Product knowledge", WORK / "ChitraKathaSutra")
    for f in sorted((chitra / "brainstoming" / "animation").glob("*.md")):
        if "download" not in f.name and f.name != "detail.md.md":
            md(f, "Animation: " + human(Path(f.name)), "Film", "Product knowledge", WORK / "ChitraKathaSutra")
    vani = WORK / "Vani" / "knowledge" / "concepts"
    for name in ("audio-processing", "character-voice-design", "voice-evaluation", "extended-audio-production", "comparable-production-evidence"):
        md(vani / f"{name}.md", "Voice and audio: " + human(Path(name + ".md")), "Audio", "Product knowledge", WORK / "Vani")
    return out


def main() -> int:
    ctx = default_context()
    try:
        folder = knowdata._folder(ctx, STORE)
        used: dict[str, str] = {}
        made = same = changed = 0
        for name, scope, section, text, source in collect():
            title, n = f"{name} | {scope} | {section}", 1
            while knowfiles._slug(title) in used:  # two source files with the same name: the second is numbered
                n += 1
                title = f"{name} ({n}) | {scope} | {section}"
            slug = knowfiles._slug(title)
            used[slug] = title
            file = folder / "data" / f"{slug}.md"
            if file.is_file() and plain(file.read_text(encoding="utf-8", errors="replace").split("---", 2)[-1]).strip() == text.strip():
                same += 1
                continue
            r = knowfiles.file_save(ctx, {"store": STORE, "title": title, "text": text, "replace": True, "owner": "Direction Product Owner", "set": {"note": f"Imported from {source}"},
                                          "actor": "narada_knowledge_seed", "reason": f"first load from {source}"})
            changed += r["replaced"]
            made += not r["replaced"]
        print(f"{folder}\ncreated {made}, replaced {changed}, unchanged {same}")
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
