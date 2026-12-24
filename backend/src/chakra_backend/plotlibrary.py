"""The plot knowledge to read in the Knowledge menu: creative direction, research and workflow, each a set of stores with their own graph (specs `plot-knowledge-viewer`, `plot-knowledge-graphs`).

The documents are what NaradaSutra shows: its creative direction, exported with `naradasutra creative export` into `<knowledge>/library/naradasutra`, and its product and genre knowledge documents.
The rule cards in `<knowledge>/library/rules/{direction,knowledge}/<template>.md` are short rules, each for a template and, with `[when: tag=value]`, for some ideas only.
The workflow stores are made from the plot workflow and its templates when asked for. Nothing here writes to any of them; only a store's graph is built."""
from __future__ import annotations

import glob
import json
import re
import time
from hashlib import sha256
from pathlib import Path

import networkx as nx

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


# head of a rule's `from:` label -> the store its documents are in
SOURCE_STORES = {"Common": "common-", "Plot direction": "plot-psych", "Genre": "genre-", "Plot": "plot-product"}
SOURCE_ALIASES = {"handover": "what every medium keeps"}


def _source_docs(label: str, stores_: list[dict]) -> list[dict]:
    """The documents a rule says it comes from, found by their titles; empty when none is."""
    head, _, rest = label.partition(": ")
    want = SOURCE_STORES.get(head, "")
    pool = [d for s in stores_ if s["group"] != "workflow" and (s["key"].startswith("plot-") and s["key"] != "plot-product" if head == "Plot direction" else s["key"].startswith(want))
            for d in s["docs"]] if want else []
    parts = rest.split(", ") if head == "Common" else [rest]
    found = []
    for part in parts:
        key = SOURCE_ALIASES.get(part.lower(), part.lower())
        found += [d for d in pool if key in d["title"].lower()][:1]
    return found


def _add_rules(nodes: dict, edges: list, rules: list[dict], stores_: list[dict]) -> None:
    """Rules with the template they serve, the tags they wait for and the documents they come from."""
    for r in rules:
        rid = "r" + sha256(f"{r['template']}|{r['text']}".encode("utf-8")).hexdigest()[:10]
        nodes.setdefault(r["template"], {"id": r["template"], "title": r["template"].replace("-", " "), "kind": "template"})
        nodes[rid] = {"id": rid, "title": r["text"][:90], "kind": "rule", "detail": r["text"]}
        edges.append({"from": rid, "to": r["template"], "kind": "serves"})
        for tag in r["when"]:
            nodes[tag] = {"id": tag, "title": tag, "kind": "tag"}
            edges.append({"from": rid, "to": tag, "kind": "when"})
        for d in _source_docs(r["source"], stores_):
            sid = f"src:{d['path']}"
            nodes[sid] = {"id": sid, "title": d["title"], "kind": "source", "detail": d["path"]}
            edges.append({"from": sid, "to": rid, "kind": "gives"})


def insights(graph: dict) -> dict:
    """What any {nodes, edges} graph says about itself (networkx): how many of each kind, the most connected, the bridges everything passes through, the separate parts and what nothing touches."""
    g = nx.Graph()
    g.add_nodes_from(n["id"] for n in graph["nodes"])
    g.add_edges_from((e["from"], e["to"]) for e in graph["edges"] if e["from"] in g and e["to"] in g)
    title = {n["id"]: n["title"] for n in graph["nodes"]}
    kinds: dict[str, int] = {}
    for n in graph["nodes"]:
        kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
    top = sorted(g.degree, key=lambda x: -x[1])[:8]
    between = sorted(nx.betweenness_centrality(g).items(), key=lambda x: -x[1])[:8] if 2 < len(g) <= 600 else []
    return {"nodes": len(g), "links": g.number_of_edges(), "parts": nx.number_connected_components(g) if len(g) else 0, "alone": [title[n] for n in nx.isolates(g)][:20],
            "kinds": [{"label": k, "value": v} for k, v in sorted(kinds.items(), key=lambda x: -x[1])],
            "connected": [{"label": title[i], "value": d} for i, d in top if d], "bridges": [{"label": title[i], "value": round(v * 100)} for i, v in between if v > 0.01]}


def _shape(nodes: dict, edges: list) -> dict:
    return {"nodes": list(nodes.values()), "edges": list({(e["from"], e["to"], e["kind"]): e for e in edges}.values())}


def _rule_graph(root: Path, kind: str, stores_: list[dict]) -> dict:
    nodes, edges = {}, []
    _add_rules(nodes, edges, _rules(root, kind), stores_)
    return _shape(nodes, edges)


def _step_graph(root: Path, stores_: list[dict], steps: list[dict], step: dict, templates: dict) -> dict:
    """One step's own graph: what it waits for and leads to, the template and data it fills, and the rules that reach it with their sources."""
    nodes = {step["key"]: {"id": step["key"], "title": step["title"], "kind": "step"}}
    edges = []
    for s in steps:
        if s["key"] in (step.get("dependsOn") or []):
            nodes[s["key"]] = {"id": s["key"], "title": s["title"], "kind": "step"}
            edges.append({"from": s["key"], "to": step["key"], "kind": "then"})
        if step["key"] in (s.get("dependsOn") or []):
            nodes[s["key"]] = {"id": s["key"], "title": s["title"], "kind": "step"}
            edges.append({"from": step["key"], "to": s["key"], "kind": "then"})
    name = step.get("template") or ""
    if name not in templates:
        return _shape(nodes, edges)
    key = _key(name)
    nodes[key] = {"id": key, "title": name, "kind": "template"}
    edges.append({"from": step["key"], "to": key, "kind": "fills"})
    for section in templates[name]["sections"]:
        head = str(section.get("heading") or section.get("id") or "fields")
        sid = f"{key}/{head}"
        nodes[sid] = {"id": sid, "title": head, "kind": "data"}
        edges.append({"from": key, "to": sid, "kind": "holds"})
        for field, spec in section.get("fields", {}).items():
            nodes[f"{sid}/{field}"] = {"id": f"{sid}/{field}", "title": field, "kind": "field", "detail": (spec or {}).get("hint") or ""}
            edges.append({"from": sid, "to": f"{sid}/{field}", "kind": "holds"})
    for kind in ("direction", "knowledge"):
        mine = [r | {"template": key} for r in _rules(root, kind) if r["template"] in (key, "all")]
        _add_rules(nodes, edges, mine, stores_)
    nodes[key] = {"id": key, "title": name, "kind": "template"}
    return _shape(nodes, edges)


def check(ctx, req: dict) -> dict:
    """`{genre?}`: the knowledge and the workflow measured by plain code (networkx), and the ledger of where each rule comes from. No model. The ledger keeps the text each source had when the rule was
    first seen, so a source that changed since is named."""
    genre = plotknowledge._genre(req)
    root = plotknowledge.data_dir(ctx)
    all_stores = _stores(ctx, genre)
    flow = next((s for s in all_stores if s["key"] == "stage-all"), None)
    steps = flow["steps"] if flow else []
    templates = flow["templates"] if flow else {}
    rules = [r | {"kind": kind} for kind in ("direction", "knowledge") for r in _rules(root, kind)]

    g = nx.DiGraph()
    g.add_nodes_from(s["key"] for s in steps)
    g.add_edges_from((d, s["key"]) for s in steps for d in s.get("dependsOn") or [])
    filled = {_key(s["template"]): s["title"] for s in steps if s.get("template") in templates}
    tag_file = root / "library" / "rules" / "tags.md"
    known = {f"{m[0]}={v.strip()}" for m in re.findall(r"(?m)^\| (\w+) \| (.+?) \|\s*$", tag_file.read_text(encoding="utf-8") if tag_file.is_file() else "") if m[0] != "Tag" for v in m[1].split(",")}

    ledger_file = root / "library" / "ledger.json"
    old = json.loads(ledger_file.read_text(encoding="utf-8")) if ledger_file.is_file() else {"rules": {}}
    ledger, unsourced, changed, used = {}, [], [], set()
    for r in rules:
        rid = sha256(f"{r['kind']}|{r['template']}|{r['text']}".encode("utf-8")).hexdigest()[:12]
        docs = _source_docs(r["source"], all_stores)
        used |= {d["path"] for d in docs}
        now = {d["path"]: sha256(d["text"]().encode("utf-8")).hexdigest()[:16] for d in docs}
        was = old["rules"].get(rid, {}).get("sources") or now
        if not docs:
            unsourced.append(f"{r['template']}: {r['source']}")
        changed += [f"{r['template']}: {Path(p).name}" for p, h in now.items() if was.get(p, h) != h]
        ledger[rid] = {"kind": r["kind"], "template": r["template"], "rule": r["text"], "when": r["when"], "from": r["source"], "sources": {p: was.get(p, h) for p, h in now.items()}}

    texts: dict[str, list[str]] = {}
    for r in rules:
        texts.setdefault(r["text"].lower(), []).append(f"{r['kind']}/{r['template']}")
    have = lambda kind: {r["template"] for r in rules if r["kind"] == kind}
    idle = [d["title"] for s in all_stores if s["group"] != "workflow" and s["key"].startswith(("common-", "plot-psych", "genre-")) for d in s["docs"] if d["path"] not in used]
    found = [
        ("error", "Steps that wait for each other in a loop", [" -> ".join(c) for c in list(nx.simple_cycles(g))[:10]]),
        ("error", "Steps that wait for a step the workflow does not have", sorted({d for s in steps for d in s.get("dependsOn") or [] if d not in {x["key"] for x in steps}})),
        ("error", "Rules with no source document", unsourced),
        ("warning", "Sources changed since their rule was written", changed),
        ("warning", "Templates of the workflow with no knowledge rule", sorted(k for k in filled if k not in have("knowledge"))),
        ("warning", "Templates of the workflow with no direction rule of their own", sorted(k for k in filled if k not in have("direction"))),
        ("warning", "Rule files no step of the workflow reads", sorted({r["template"] for r in rules if r["template"] != "all" and r["template"] not in filled})),
        ("warning", "Tags that are not in the tag list", sorted({w for r in rules for w in r["when"] if w not in known})),
        ("info", "Rules written more than once", [f"{v[0]} and {v[1]}: {k[:70]}" for k, v in texts.items() if len(v) > 1]),
        ("info", "Documents no rule uses yet", idle),
    ]
    ledger_file.parent.mkdir(parents=True, exist_ok=True)
    ledger_file.write_text(json.dumps({"checked": time.strftime("%Y-%m-%d %H:%M"), "rules": ledger}, ensure_ascii=False, indent=1), encoding="utf-8")
    longest = nx.dag_longest_path(g) if nx.is_directed_acyclic_graph(g) else []
    coverage = [{"label": k, "direction": sum(r["template"] == k and r["kind"] == "direction" for r in rules), "knowledge": sum(r["template"] == k and r["kind"] == "knowledge" for r in rules)}
                for k in filled]
    usage: dict[str, int] = {}
    titles = {d["path"]: d["title"] for s in all_stores if s["group"] != "workflow" for d in s["docs"]}
    for r in ledger.values():
        for path in r["sources"]:
            usage[titles.get(path, Path(path).name)] = usage.get(titles.get(path, Path(path).name), 0) + 1
    return {"coverage": coverage, "usage": [{"label": k, "value": v} for k, v in sorted(usage.items(), key=lambda x: -x[1])[:12]], "totals": {"steps": len(steps), "templates": len(filled), "rules": len(rules), "sources": len(used), "longestChain": len(longest)},
            "findings": [{"level": level, "what": what, "count": len(items), "items": items[:40]} for level, what, items in found if items], "ledger": str(ledger_file)}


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


def _graph(ctx, req: dict) -> dict:
    """`{key, build?, genre?}`: the store's own graph as nodes and edges; `build` makes it (again) from the store's documents first. Plain code, no model."""
    root = plotknowledge.data_dir(ctx)
    all_stores = _stores(ctx, plotknowledge._genre(req))
    group = {"group-creative": "direction", "group-research": "knowledge"}.get(str(req.get("key")))
    if group:  # every rule of one kind, with its sources
        return {"built": True} | _rule_graph(root, group, all_stores)
    wanted = "stage-all" if req.get("key") == "group-workflow" else req.get("key")
    s = next((x for x in all_stores if x["key"] == wanted), None)
    if not s:
        raise ChakraError("not_found", "no such knowledge store")
    if s["group"] == "workflow":  # made from the workflow each time: nothing to build
        i = req.get("id")
        if isinstance(i, int) and 0 <= i < len(s["docs"]):  # one step's own graph
            step = next(x for x in s["steps"] if x["title"] == s["docs"][i]["title"])
            steps = next(x for x in all_stores if x["key"] == "stage-all")["steps"]
            return {"built": True} | _step_graph(root, all_stores, steps, step, s["templates"])
        return {"built": True} | _workflow_graph(s)
    if s["key"].startswith("rules-"):
        return {"built": True} | _rule_graph(root, s["key"].split("-", 1)[1], all_stores)
    store = f"plot-lib-{s['key']}"
    folder = knowgraph._folder(ctx, APP)
    if req.get("build"):
        if not s["files"]:
            raise ChakraError("not_found", "this store has no documents")
        plotdocs.build(ctx, {"company": APP, "store": store, "title": s["title"], "sources": [str(f) for f in s["files"]], "noEntities": True, "actor": "plotknowledge"})
    if not (folder / "ledger" / f"{plotdocs._slug(store)}.json").is_file():
        return {"built": False, "nodes": [], "edges": []}
    return {"built": True} | knowgraph.map_(ctx, {"company": APP, "id": f"store.{plotdocs._slug(store)}", "hops": 2})


def graph(ctx, req: dict) -> dict:
    """`{key, id?, build?, genre?}`: a graph of the knowledge or the workflow with what it says about itself. `group-creative`, `group-research` and `group-workflow` are a whole tab; a workflow store with
    `id` is one step's own graph."""
    out = _graph(ctx, req)
    return out | {"insights": insights(out)}


COMMANDS = {("studio", "plot-library"): listing, ("studio", "plot-library-doc"): doc, ("studio", "plot-library-graph"): graph, ("studio", "plot-library-check"): check}
