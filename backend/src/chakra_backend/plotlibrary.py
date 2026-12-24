"""The plot knowledge to read in the Knowledge menu: creative direction, research and workflow, each a set of stores with their own graph (specs `plot-knowledge-viewer`, `plot-knowledge-graphs`).

The documents are what NaradaSutra shows: its creative direction, exported with `naradasutra creative export` into `<knowledge>/library/naradasutra`, and its product and genre knowledge documents.
The rule cards in `<knowledge>/library/rules/{direction,knowledge}/<template>.md` are short rules, each for a template and, with `[when: tag=value]`, for some ideas only.
The workflow stores are made from the plot workflow and its templates when asked for. Nothing here writes to any of them; only a store's graph is built."""
from __future__ import annotations

import glob
import json
import re
from pathlib import Path

from . import knowgraph, plotdocs, plotknowledge, plottemplates, stores, studio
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


RULE = re.compile(r"(?m)^- (.+?)(?: \[when: ([^\]]+)\])? \(from: (.+)\)\s*$")
STAGE_ORDER = ("Core idea", "Bible", "Plot structure", "Chapters", "Events")


def _key(template: str) -> str:
    """`Plot: Bible, world rules` -> `world-rules`, the name a rule file takes."""
    return re.sub(r"^Plot: (Bible, )?", "", template).strip().lower().replace(" ", "-")


def _rules(root: Path, kind: str) -> list[dict]:
    """Every rule of one kind: which template file it is in, its text, its tags and its source."""
    return [{"template": f.stem, "text": m[0], "when": [w.strip() for w in m[1].split(",") if w.strip()], "source": m[2]}
            for f in _md(root / "library" / "rules" / kind) if f.stem != "tags" for m in RULE.findall(f.read_text(encoding="utf-8").replace("\r\n", "\n"))]


def _steps(ctx, genre: str) -> list[dict]:
    """The steps of the genre's plot workflow, each with its stage name, in workflow order."""
    s = studio.studio_ctx(ctx)
    found = [w for w in studio._rows(s, "workflows", app=APP, status="active") if genre.lower() in w["name"].lower() and "pitch to events" in w["name"]]  # the workflow a new plot is written with
    plots = [(w, json.loads(w["steps"] or "[]")) for w in found]
    steps = next((x for _, x in sorted(plots, key=lambda p: p[0]["id"]) if any(step.get("key") == "core-graph" for step in x)), [])
    stages = {x["id"]: x["name"] for x in studio._rows(s, "stages")}
    return [step | {"stageName": stages.get(step.get("stage"), step.get("stage") or "")} for step in steps]


def _step_text(step: dict, templates: dict, rules: list[dict]) -> str:
    """One step as markdown: what it does, what it waits for, the data it fills and how many rules reach it."""
    lines = [f"# {step['title']}", "", step.get("objective") or "", "", f"- Stage: {step['stageName']}", f"- Waits for: {', '.join(step.get('dependsOn') or []) or 'nothing'}"]
    name = step.get("template") or ""
    if name in templates:
        key = _key(name)
        lines += [f"- Template: {name}"] + [f"- {kind.capitalize()} rules: {sum(r['template'] in (key, 'all') for r in rules if r['kind'] == kind)}" for kind in ("direction", "knowledge")]
        lines += ["", "## Data this step fills"]
        for section in templates[name]["sections"]:
            lines += ["", f"### {section.get('heading') or section.get('id') or 'fields'}", ""]
            lines += [f"- **{field}**: {(spec or {}).get('hint') or ''}".rstrip(": ") for field, spec in section.get("fields", {}).items()]
    return "\n".join(lines) + "\n"


def _file_doc(f: Path) -> dict:
    return {"title": _name(f), "file": f"{f.parent.name}/{f.name}", "path": str(f), "text": lambda: f.read_text(encoding="utf-8", errors="replace")}


def _workflow_stores(ctx, genre: str, root: Path) -> list[dict]:
    steps = _steps(ctx, genre)
    templates = {r["name"]: r["data"] for r in plottemplates._plot_rows(studio.studio_ctx(ctx))}
    rules = [r | {"kind": kind} for kind in ("direction", "knowledge") for r in _rules(root, kind)]
    out = []
    for stage in sorted({s["stageName"] for s in steps}, key=lambda n: STAGE_ORDER.index(n) if n in STAGE_ORDER else 99):
        mine = [s for s in steps if s["stageName"] == stage]
        docs = [{"title": s["title"], "file": f"{stage}/{s['key']}", "path": "made from the workflow and its templates", "text": lambda s=s: _step_text(s, templates, rules)} for s in mine]
        out.append({"key": f"stage-{_key(stage)}", "group": "workflow", "title": stage, "docs": docs, "steps": mine, "templates": templates})
    if out:
        out.insert(0, {"key": "stage-all", "group": "workflow", "title": "All stages", "docs": [d for s in out for d in s["docs"]], "steps": steps, "templates": templates})
    return out


def _workflow_graph(store: dict) -> dict:
    """Steps and what each waits for; in one stage, also the template each step fills and the sections of it."""
    steps = store["steps"]
    keys = {s["key"] for s in steps}
    nodes = {s["key"]: {"id": s["key"], "title": s["title"], "kind": "step"} for s in steps}
    edges = [{"from": d, "to": s["key"], "kind": "then"} for s in steps for d in s.get("dependsOn") or [] if d in keys]
    if store["key"] != "stage-all":
        for s in steps:
            name = s.get("template") or ""
            if name not in store["templates"]:
                continue
            nodes[name] = {"id": name, "title": name, "kind": "template"}
            edges.append({"from": s["key"], "to": name, "kind": "fills"})
            for section in store["templates"][name]["sections"]:
                title = str(section.get("heading") or section.get("id") or "fields")
                nodes[f"{name}/{title}"] = {"id": f"{name}/{title}", "title": title, "kind": "data"}
                edges.append({"from": name, "to": f"{name}/{title}", "kind": "holds"})
    return {"nodes": list(nodes.values()), "edges": list({(e["from"], e["to"], e["kind"]): e for e in edges}.values())}


def _rule_graph(root: Path, kind: str) -> dict:
    """Templates, their rules and the tags the rules wait for."""
    nodes, edges = {}, []
    for i, r in enumerate(_rules(root, kind)):
        nodes[r["template"]] = {"id": r["template"], "title": r["template"].replace("-", " "), "kind": "template"}
        nodes[f"r{i}"] = {"id": f"r{i}", "title": r["text"][:90], "kind": "rule"}
        edges.append({"from": f"r{i}", "to": r["template"], "kind": "serves"})
        for tag in r["when"]:
            nodes[tag] = {"id": tag, "title": tag, "kind": "tag"}
            edges.append({"from": f"r{i}", "to": tag, "kind": "when"})
    return {"nodes": list(nodes.values()), "edges": edges}


def _stores(ctx, genre: str) -> list[dict]:
    root = plotknowledge.data_dir(ctx)
    export = root / "library" / "naradasutra"
    slug = plotknowledge.GENRES[genre][0]
    mine = export / "genres" / slug / "documents"
    rows = [
        ("rules-direction", "creative", "Rules for the steps", _md(root / "library" / "rules" / "direction")),
        ("rules-knowledge", "research", "Rules for the steps", _md(root / "library" / "rules" / "knowledge") + _md(root / "library" / "rules")[-1:]),
        (f"common-{slug}", "creative", "Common direction", _md(export / "documents" / "common", export / "documents" / "shared" / "common", mine / "genre")),
        (f"plot-{slug}", "creative", "Plot direction", _md(mine / "plot")),
        ("plot-product", "research", "Product knowledge: Plot", [Path(f) for f in plotknowledge._product_sources(ctx)]),
        (f"genre-{slug}", "research", f"Genre knowledge: {genre}", _genre_knowledge(ctx, genre)),
    ]
    return [{"key": k, "group": g, "title": t, "files": f, "docs": [_file_doc(x) for x in f]} for k, g, t, f in rows] + _workflow_stores(ctx, genre, root)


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
    return {"stores": [{"key": s["key"], "group": s["group"], "title": s["title"], "documents": [{"id": i, "title": d["title"], "file": d["file"]} for i, d in enumerate(s["docs"])]}
                       for s in _stores(ctx, plotknowledge._genre(req))]}


def doc(ctx, req: dict) -> dict:
    """`{key, id, genre?}`: the text of one document. Only a document of the listing can be read."""
    docs = _store(ctx, req)["docs"]
    i = req.get("id")
    if not isinstance(i, int) or not 0 <= i < len(docs):
        raise ChakraError("not_found", "no such document")
    return {"title": docs[i]["title"], "path": docs[i]["path"], "text": docs[i]["text"]()}


def graph(ctx, req: dict) -> dict:
    """`{key, build?, genre?}`: the store's own graph as nodes and edges; `build` makes it (again) from the store's documents first. Plain code, no model."""
    s = _store(ctx, req)
    if s["group"] == "workflow":  # made from the workflow each time: nothing to build
        return {"built": True} | _workflow_graph(s)
    if s["key"].startswith("rules-"):
        return {"built": True} | _rule_graph(plotknowledge.data_dir(ctx), s["key"].split("-", 1)[1])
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
