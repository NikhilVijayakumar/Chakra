"""The plot knowledge to read in the Knowledge menu: creative direction, research and workflow, each a set of stores with a graph of its own data only, and step context, the three joined for each stage and step (specs `plot-knowledge-viewer`, `plot-knowledge-graphs`).

The documents are what NaradaSutra shows: its creative direction, exported with `naradasutra creative export` into `<knowledge>/library/naradasutra`, and its product and genre knowledge documents.
The rule cards in `<knowledge>/library/rules/{direction,knowledge}/<template>.md` are short rules, each for a template and, with `[when: tag=value]`, for some ideas only. A rule may start with its fixed id,
`[U01]`, or `[L01 locked]` for one no plot may switch off; the same id in several files is one rule.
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


RULE = re.compile(r"(?m)^- (?:\[([A-Z]+\d+)( locked)?\] )?(.+?)(?: \[when: ([^\]]+)\])? \(from: (.+)\)\s*$")
STAGE_ORDER = ("Core idea", "Bible", "Plot structure", "Chapters", "Events")


def _key(template: str) -> str:
    """`Plot: Bible, world rules` -> `world-rules`, the name a rule file takes."""
    return re.sub(r"^Plot: (Bible, )?", "", template).strip().lower().replace(" ", "-")


def _rules_dir(root: Path, genre: str) -> Path:
    """The genre's rule cards: the default genre's are in `library/rules`, every other genre's in `library/rules/<genre>`; the tag list is shared."""
    base = root / "library" / "rules"
    return base if genre == plotknowledge.GENRE else base / plotknowledge.GENRES[genre][0]


def _rules(rules: Path, kind: str) -> list[dict]:
    """Every rule of one kind: which template file it is in, its text, its tags and its source."""
    return [{"template": f.stem, "id": m[0], "locked": bool(m[1]), "text": m[2], "when": [w.strip() for w in m[3].split(",") if w.strip()], "source": m[4]}
            for f in _md(rules / kind) if f.stem != "tags" for m in RULE.findall(f.read_text(encoding="utf-8").replace("\r\n", "\n"))]


def _steps(ctx, genre: str) -> list[dict]:
    """The steps of the genre's plot workflow, each with its stage name, in workflow order."""
    s = studio.studio_ctx(ctx)
    found = [w for w in studio._rows(s, "workflows", app=APP, status="active") if genre.lower() in w["name"].lower() and "pitch to events" in w["name"]]  # the workflow a new plot is written with
    plots = [(w, json.loads(w["steps"] or "[]")) for w in found]
    steps = next((x for _, x in sorted(plots, key=lambda p: p[0]["id"]) if any(step.get("key") == "core-graph" for step in x)), [])
    stages = {x["id"]: x["name"] for x in studio._rows(s, "stages")}
    return [step | {"stageName": stages.get(step.get("stage"), step.get("stage") or "")} for step in steps]


def _reads(name: str, templates: dict) -> set[str]:
    """The rule files a step filling the template `name` reads: the template's own, `all`, and `data-<object>` for each data object the template fills."""
    placing = _placing(templates)
    objects = {f"data-{_key(part)}" for s in templates.get(name, {}).get("sections", []) for part in _path(s, placing)}
    return {_key(name), "all"} | objects


def _step_text(step: dict, templates: dict, rules: list[dict]) -> str:
    """One step as markdown: what it does, what it waits for, the data it fills and how many rules reach it."""
    lines = [f"# {step['title']}", "", step.get("objective") or "", "", f"- Stage: {step['stageName']}", f"- Waits for: {', '.join(step.get('dependsOn') or []) or 'nothing'}"]
    # `rules` is None for the workflow's own document: it holds no rules
    name = step.get("template") or ""
    if name in templates:
        files = _reads(name, templates)
        lines += [f"- Template: {name}"] + ([f"- {kind.capitalize()} rules: {sum(r['template'] in files for r in rules if r['kind'] == kind)}" for kind in ("direction", "knowledge")] if rules is not None else [])
        lines += ["", "## Data this step fills"]
        for section in templates[name]["sections"]:
            lines += ["", f"### {section.get('heading') or section.get('id') or 'fields'}", ""]
            lines += [f"- **{field}**: {(spec or {}).get('hint') or ''}".rstrip(": ") for field, spec in section.get("fields", {}).items()]
    return "\n".join(lines) + "\n"


def _file_doc(f: Path) -> dict:
    return {"title": _name(f), "file": f"{f.parent.name}/{f.name}", "path": str(f), "text": lambda: f.read_text(encoding="utf-8", errors="replace")}


def _workflow_stores(ctx, genre: str, root: Path) -> list[dict]:
    """The stages of the workflow, twice: as the workflow alone and as step context."""
    steps = _steps(ctx, genre)
    templates = {r["name"]: r["data"] for r in plottemplates._plot_rows(studio.studio_ctx(ctx))}
    rules = [r | {"kind": kind} for kind in ("direction", "knowledge") for r in _rules(_rules_dir(root, genre), kind)]
    out = []
    for stage in sorted({s["stageName"] for s in steps}, key=lambda n: STAGE_ORDER.index(n) if n in STAGE_ORDER else 99):
        mine = [s for s in steps if s["stageName"] == stage]
        docs = [{"title": s["title"], "file": f"{stage}/{s['key']}", "path": "made from the workflow and its templates", "text": lambda s=s: _step_text(s, templates, None)} for s in mine]
        out.append({"key": f"stage-{_key(stage)}", "group": "workflow", "title": stage, "docs": docs, "steps": mine, "templates": templates})
    if out:
        out.insert(0, {"key": "stage-all", "group": "workflow", "title": "All stages", "docs": [d for s in out for d in s["docs"]], "steps": steps, "templates": templates})
    context = []
    for s in out:
        docs = [d | {"text": lambda x=x: _step_text(x, templates, rules)} for d, x in zip(s["docs"], s["steps"])]
        context.append(s | {"key": s["key"].replace("stage-", "context-"), "group": "context", "docs": docs})
    return out + context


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


# the two kinds of rule -> the section they belong to on screen
SECTION = {"direction": "creative", "knowledge": "research"}
# sections that are parts of a character and not objects of their own; the value: does one character hold many of them
MANY_TYPES = ("list", "reflist", "weights")  # field types that hold several values
# the shape says one or several; filled is mandatory, hollow is optional
SYMBOL = {"single": "◆", "collection": "■", "value": "●", "values": "▲", "optional single": "◇", "optional collection": "□", "optional value": "○", "optional values": "△"}


def _placing(templates: dict) -> dict[str, str]:
    """Data name -> the data that holds it, as the template sections declare with `partOf`."""
    out: dict[str, str] = {}
    for tpl in templates.values():
        for sec in tpl.get("sections", []):
            if sec.get("partOf"):
                out[str(sec.get("id") or "")] = str(sec["partOf"])
    return out


def _path(sec: dict, placing: dict[str, str]) -> list[str]:
    """Where a section's data sits, outermost first. `data` fills that data itself; `partOf` puts the section inside another; neither makes it its own data."""
    name = str(sec.get("data") or sec.get("id") or sec.get("heading") or "fields")
    chain = [name]
    up = str(sec.get("partOf") or placing.get(name) or "")
    while up and up not in chain:
        chain.insert(0, up)
        up = placing.get(up, "")
    return chain


def _kind(base: str, needed: bool) -> str:
    return base if needed else f"optional {base}"


def _objects(steps: list[dict], templates: dict) -> list[dict]:
    """The data the workflow's templates describe, as a tree: each one or many, mandatory or optional, with its fields (one value or several), the data inside it and the steps that fill it."""
    placing = _placing(templates)
    top: dict[str, dict] = {}

    def node(holder: dict, name: str) -> dict:
        return holder.setdefault(name, {"title": name, "many": False, "needed": False, "fields": {}, "inside": {}, "steps": [], "templates": set()})

    for step in steps:
        name = step.get("template") or ""
        for sec in templates.get(name, {}).get("sections", []):
            chain = _path(sec, placing)
            holder = top
            for part in chain:
                obj = node(holder, part)
                holder = obj["inside"]
            card = str(sec.get("cardinality") or "1..n")
            needed = not card.startswith("0")
            obj["many"] |= sec.get("each") != "one" and not card.endswith("..1")
            obj["needed"] |= needed
            for field, spec in sec.get("fields", {}).items():
                spec = spec or {}
                state = spec.get("state")
                into = obj
                if spec.get("data"):  # a field may belong to data held inside: it is optional unless one of its fields is required
                    into = node(obj["inside"], str(spec["data"]))
                    into["needed"] |= state == "required"
                had = into["fields"].get(field, {}).get("needed")
                into["fields"][field] = {"many": spec.get("type") in MANY_TYPES or "Separate several" in (spec.get("hint") or ""), "needed": had or state == "required",
                                         "when": state.get("when", "") if isinstance(state, dict) else "", "hint": spec.get("hint") or "", "ref": str(spec.get("ref") or "")}
                for x in (into, obj):
                    if step["title"] not in x["steps"]:
                        x["steps"].append(step["title"])
                    x["templates"] |= {_key(name), *(f"data-{_key(part)}" for part in chain)}
    return list(top.values())


def _walk(obj: dict, path: tuple = ()) -> list[tuple[tuple, dict]]:
    """The data and everything inside it, each with its path."""
    here = (*path, obj["title"])
    return [(here, obj)] + [x for child in obj["inside"].values() for x in _walk(child, here)]


def _mark(obj: dict) -> str:
    return SYMBOL[_kind("collection" if obj["many"] else "single", obj["needed"])]


def _data_text(path: tuple, obj: dict) -> str:
    lines = [f"# {' › '.join(path)}", "", f"- {_mark(obj)} {'Collection' if obj['many'] else 'One'}, {'mandatory' if obj['needed'] else 'optional'}", f"- Filled by: {', '.join(obj['steps'])}"]
    if obj["inside"]:
        lines.append(f"- Holds: {', '.join(f'{_mark(x)} {x[chr(116) + chr(105) + chr(116) + chr(108) + chr(101)]}' for x in obj['inside'].values())}")
    lines += ["", "## Fields", "", f"{SYMBOL['value']} one value, mandatory · {SYMBOL['optional value']} one value, optional · {SYMBOL['values']} several, mandatory · {SYMBOL['optional values']} several, optional", ""]
    lines += [f"- {SYMBOL[_kind('values' if x['many'] else 'value', x['needed'])]} **{f}**{' (needed when ' + str(x['when']) + ')' if x['when'] else ''}: {x['hint']}".rstrip(": ") for f, x in obj["fields"].items()]
    return "\n".join(lines) + "\n"


def _data_stores(steps: list[dict], templates: dict) -> list[dict]:
    out = []
    for obj in _objects(steps, templates):
        docs = [{"title": f"{_mark(x)} {' › '.join(path)}", "file": "/".join(path), "path": "made from the workflow's templates", "text": lambda p=path, o=x: _data_text(p, o)} for path, x in _walk(obj)]
        out.append({"key": f"data-{_key(obj['title'])}", "group": "data", "title": f"{_mark(obj)} {obj['title'].capitalize()}", "docs": docs, "object": obj})
    return sorted(out, key=lambda s: s["object"]["title"])


def _data_graph(stores_: list[dict], one: dict | None, rules: list[dict]) -> dict:
    """Data, the data it holds, and which data a field points at. Without `one`, all of it; with it, that data down to its fields."""
    nodes, edges = {}, []
    ids: dict[str, str] = {}  # a data name -> its node, the outermost first
    for s in stores_:
        for path, x in _walk(s["object"]):
            ids.setdefault(x["title"], "data:" + "/".join(path))

    def node(nid: str, title: str, base: str, needed: bool, **more) -> dict:
        kind = _kind(base, needed)
        return {"id": nid, "title": f"{SYMBOL[kind]} {title}", "kind": kind} | more

    flat = {"data:" + "/".join(path): x for s in stores_ for path, x in _walk(s["object"])}
    for s in [one] if one else stores_:
        for path, x in _walk(s["object"]):
            oid = "data:" + "/".join(path)
            reach = [sum(r["kind"] == k and r["template"] in x["templates"] | {"all"} for r in rules) for k in ("direction", "knowledge")]
            nodes[oid] = node(oid, x["title"], "collection" if x["many"] else "single", x["needed"],
                              detail=f"{'Mandatory' if x['needed'] else 'Optional'}. Filled by: {', '.join(x['steps'])}. Rules that reach it: {reach[0]} creative direction, {reach[1]} research.")
            if len(path) > 1:
                edges.append({"from": "data:" + "/".join(path[:-1]), "to": oid, "kind": "holds"})
            for field, f in x["fields"].items():
                fid = f"{oid}/{field}" if one else oid
                if one:
                    nodes[fid] = node(fid, field, "values" if f["many"] else "value", f["needed"], detail=f["hint"])
                    edges.append({"from": oid, "to": fid, "kind": "holds"})
                other = ids.get({"setting": "location", "crime": "crime design"}.get(f["ref"], f["ref"]))
                if other and other != oid:
                    o = flat[other]
                    nodes.setdefault(other, node(other, o["title"], "collection" if o["many"] else "single", o["needed"]))
                    edges.append({"from": fid, "to": other, "kind": "refers"})
    return _shape(nodes, edges)


# head of a rule's `from:` label -> the store its documents are in
SOURCE_STORES = {"Common": "common-", "Plot direction": "plot-psych", "Genre": "genre-", "Plot": "plot-product"}
SOURCE_ALIASES = {"handover": "what every medium keeps"}


def _source_docs(label: str, stores_: list[dict]) -> list[dict]:
    """The documents a rule says it comes from, found by their titles; empty when none is."""
    head, _, rest = label.partition(": ")
    want = SOURCE_STORES.get(head, "")
    pool = [d for s in stores_ if s["group"] in ("creative", "research") and (s["key"].startswith("plot-") and s["key"] != "plot-product" if head == "Plot direction" else s["key"].startswith(want))
            for d in s["docs"]] if want else []
    parts = rest.split(", ") if head == "Common" else [rest]
    found = []
    for part in parts:
        key = SOURCE_ALIASES.get(part.lower(), part.lower())
        found += [d for d in pool if key in d["title"].lower()][:1]
    return found


def _add_rules(nodes: dict, edges: list, rules: list[dict], stores_: list[dict], kind: str, templates: bool = True) -> None:
    """Rules with the tags they wait for, the documents they come from and, with `templates`, the template they serve."""
    for r in rules:
        rid = f"{kind}:{r['id']}" if r["id"] else "r" + sha256(f"{kind}|{r.get('file') or r['template']}|{r['text']}".encode("utf-8")).hexdigest()[:10]
        if templates:
            nodes.setdefault(r["template"], {"id": r["template"], "title": r["template"].replace("-", " "), "kind": "template"})
        nodes[rid] = {"id": rid, "title": ("🔒 " if r["locked"] else "") + r["text"][:90], "kind": "rule", "detail": (f"{r['id']}{' · locked' if r['locked'] else ''}: " if r["id"] else "") + r["text"], "section": SECTION[kind]}
        if templates:
            edges.append({"from": rid, "to": r["template"], "kind": "serves"})
        for tag in r["when"]:
            nodes[tag] = {"id": tag, "title": tag, "kind": "tag"}
            edges.append({"from": rid, "to": tag, "kind": "when"})
        for d in _source_docs(r["source"], stores_):
            sid = f"src:{d['path']}"
            nodes[sid] = {"id": sid, "title": d["title"], "kind": "source", "detail": d["path"], "section": SECTION[kind]}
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


def _rule_graph(cards: Path, kind: str, stores_: list[dict], whole: bool = False) -> dict:
    """One side's own data: its rules, tags and source documents, nothing of the workflow. `whole` adds the documents no rule uses."""
    nodes, edges = {}, []
    if whole:
        for d in (d for s in stores_ if s["group"] == SECTION[kind] and not s["key"].startswith("rules-") for d in s["docs"]):
            nodes[f"src:{d['path']}"] = {"id": f"src:{d['path']}", "title": d["title"], "kind": "source", "detail": d["path"], "section": SECTION[kind]}
    _add_rules(nodes, edges, _rules(cards, kind), stores_, kind, templates=False)
    return _shape(nodes, edges)


def _step_graph(stores_: list[dict], steps: list[dict], step: dict, templates: dict) -> dict:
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
    return _shape(nodes, edges)


def _stage_rules(cards: Path, stores_: list[dict], steps: list[dict], templates: dict, kind: str) -> dict:
    """One kind of knowledge for some steps (a stage, or one step): the steps, the templates they fill and the rules that reach them with their sources."""
    nodes, edges = {}, []
    rules = _rules(cards, kind)
    for step in steps:
        nodes[step["key"]] = {"id": step["key"], "title": step["title"], "kind": "step"}
        name = step.get("template") or ""
        if name not in templates:
            continue
        key = _key(name)
        nodes[key] = {"id": key, "title": name, "kind": "template"}
        edges.append({"from": step["key"], "to": key, "kind": "fills"})
        _add_rules(nodes, edges, [r | {"template": key, "file": r["template"]} for r in rules if r["template"] in _reads(name, templates)], stores_, kind)
    return _shape(nodes, edges)


def _step_context(cards: Path, stores_: list[dict], steps: list[dict], step: dict, templates: dict) -> dict:
    """One step with everything it is given: its workflow graph, then the creative direction and the research that reach it. A rule an earlier step of the chain already had is also linked to the step that had it
    first, so what is dropped there can be followed to here."""
    out = _step_graph(stores_, steps, step, templates)
    nodes, edges = {n["id"]: n for n in out["nodes"]}, out["edges"]
    for kind in SECTION:
        more = _stage_rules(cards, stores_, [step], templates, kind)
        nodes |= {n["id"]: n for n in more["nodes"] if n["id"] not in nodes}
        edges += more["edges"]
    at = next(i for i, s in enumerate(steps) if s["key"] == step["key"])
    for kind in SECTION:
        rules = _rules(cards, kind)
        for r in {r["id"]: r for r in rules if r["id"]}.values():
            nid = f"{kind}:{r['id']}"
            if nid not in nodes:
                continue
            files = {x["template"] for x in rules if x["id"] == r["id"]}
            used = [(i, s) for i, s in enumerate(steps) if (s.get("template") or "") in templates and files & _reads(s["template"], templates)]
            nodes[nid] = nodes[nid] | {"detail": f"{nodes[nid]['detail']}\n\nUsed in {len(used)} steps, in order: {', '.join(s['title'] for _, s in used)}"}
            first_at, first = used[0]
            if first_at < at:
                nodes.setdefault(first["key"], {"id": first["key"], "title": first["title"], "kind": "step"})
                edges.append({"from": first["key"], "to": nid, "kind": "first used"})
    return _shape(nodes, edges)


def _stage_context(cards: Path, steps: list[dict], templates: dict) -> tuple[dict, list[str]]:
    """The steps of a stage with how many rules of each side reach each, and the gaps: steps whose template has no rule of its own on a side (rules for all templates do not count)."""
    keys = {s["key"] for s in steps}
    nodes = {s["key"]: {"id": s["key"], "title": s["title"], "kind": "step"} for s in steps}
    edges = [{"from": d, "to": s["key"], "kind": "then"} for s in steps for d in s.get("dependsOn") or [] if d in keys]
    gaps = []
    rules = {kind: _rules(cards, kind) for kind in SECTION}
    for s in steps:
        if (s.get("template") or "") not in templates:
            continue
        files = _reads(s["template"], templates)
        for kind, section in SECTION.items():
            reach = [r for r in rules[kind] if r["template"] in files]
            if not any(r["template"] != "all" for r in reach):
                gaps.append(f"{s['title']}: no {'creative direction' if kind == 'direction' else 'research'} of its own")
            if reach:
                nid = f"{s['key']}:{kind}"
                nodes[nid] = {"id": nid, "title": f"{len(reach)} rules", "kind": "rules", "section": section, "detail": "\n".join(r["text"] for r in reach)}
                edges.append({"from": nid, "to": s["key"], "kind": "reaches"})
    return _shape(nodes, edges), gaps


CEILING = re.compile(r"(?i)[;,.]?[ \t]*\b(?:no|never|exclude) explicit nudity or sexual content")


def plot_text(text: str) -> str:
    """Direction text as a plot step reads it: without the media content ceiling (owner: a plot states what happens; each medium decides what it shows)."""
    return CEILING.sub("", text)


def for_step(ctx, genre: str, template: str, off: list[str], tags: list[str] = (), project_id: str | None = None) -> str:
    """The rules a plot run gives the step that fills `template`: creative direction, then research. A rule is given when its `content` topics are not in `off` and, for every other tag key it names, one of its
    values is among the plot's `tags` (`pov=close`). A locked rule is always given."""
    if not template:
        return ""
    cards, out = _rules_dir(plotknowledge.data_dir(ctx), genre), []
    templates = {r["name"]: r["data"] for r in plottemplates._plot_rows(studio.studio_ctx(ctx), project_id)} if ctx is not None else {}
    files = _reads(template, templates)
    for kind, head in (("direction", "Creative direction (must be followed)"), ("knowledge", "Research (guidance)")):
        texts = {}
        for r in _rules(cards, kind):
            wanted: dict[str, set[str]] = {}
            for w in r["when"]:
                k, _, v = w.partition("=")
                wanted.setdefault(k, set()).add(w if k != "content" else v)
            fits = not wanted.pop("content", set()) & set(off) and all(values & set(tags) for values in wanted.values())
            if r["template"] in files and (r["locked"] or fits):
                texts[r["id"] or r["text"]] = r["text"]
        if texts:
            out += [f"## {head}", *(f"- {t}" for t in texts.values()), ""]
    return "\n".join(out).strip()


def check(ctx, req: dict) -> dict:
    """`{genre?}`: the knowledge and the workflow measured by plain code (networkx), and the ledger of where each rule comes from. No model. The ledger keeps the text each source had when the rule was
    first seen, so a source that changed since is named."""
    genre = plotknowledge._genre(req)
    root = plotknowledge.data_dir(ctx)
    all_stores = _stores(ctx, genre)
    flow = next((s for s in all_stores if s["key"] == "stage-all"), None)
    steps = flow["steps"] if flow else []
    templates = flow["templates"] if flow else {}
    rules = [r | {"kind": kind} for kind in ("direction", "knowledge") for r in _rules(_rules_dir(root, genre), kind)]

    g = nx.DiGraph()
    g.add_nodes_from(s["key"] for s in steps)
    g.add_edges_from((d, s["key"]) for s in steps for d in s.get("dependsOn") or [])
    filled = {_key(s["template"]): s["title"] for s in steps if s.get("template") in templates}
    read = set().union(*(_reads(s["template"], templates) for s in steps if s.get("template") in templates), {"all"})
    tag_file = root / "library" / "rules" / "tags.md"
    known = {f"{m[0]}={v.strip()}" for m in re.findall(r"(?m)^\| (\w+) \| (.+?) \|\s*$", tag_file.read_text(encoding="utf-8") if tag_file.is_file() else "") if m[0] != "Tag" for v in m[1].split(",")}

    ledger_file = root / "library" / ("ledger.json" if genre == plotknowledge.GENRE else f"ledger-{plotknowledge.GENRES[genre][0]}.json")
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
    ids: dict[str, set[str]] = {}
    for r in rules:
        if r["id"]:  # one rule in several files: written again on purpose, but it must read the same
            ids.setdefault(f"{r['kind']} {r['id']}", set()).add(f"{r['text']}|{r['locked']}")
        else:
            texts.setdefault(r["text"].lower(), []).append(f"{r['kind']}/{r['template']}")
    have = lambda kind: {r["template"] for r in rules if r["kind"] == kind}
    idle = [d["title"] for s in all_stores if s["group"] in ("creative", "research") and s["key"].startswith(("common-", "plot-", "genre-")) and s["key"] != "plot-product" for d in s["docs"] if d["path"] not in used]
    found = [
        ("error", "Steps that wait for each other in a loop", [" -> ".join(c) for c in list(nx.simple_cycles(g))[:10]]),
        ("error", "Steps that wait for a step the workflow does not have", sorted({d for s in steps for d in s.get("dependsOn") or [] if d not in {x["key"] for x in steps}})),
        ("error", "Rules with no source document", unsourced),
        ("error", "Rule ids that do not read the same everywhere", sorted(k for k, v in ids.items() if len(v) > 1)),
        ("warning", "Sources changed since their rule was written", changed),
        ("warning", "Templates of the workflow with no knowledge rule", sorted(k for k in filled if k not in have("knowledge"))),
        ("warning", "Templates of the workflow with no direction rule of their own", sorted(k for k in filled if k not in have("direction"))),
        ("warning", "Rule files no step of the workflow reads", sorted({r["template"] for r in rules if r["template"] not in read})),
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
    titles = {d["path"]: d["title"] for s in all_stores if s["group"] in ("creative", "research") for d in s["docs"]}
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
    cards = _rules_dir(root, genre)
    rows = [
        ("rules-direction", "creative", "Rules for the steps", _md(cards / "direction")),
        ("rules-knowledge", "research", "Rules for the steps", _md(cards / "knowledge") + [f for f in [root / "library" / "rules" / "tags.md"] if f.is_file()]),
        (f"common-{slug}", "creative", "Common direction", _md(export / "documents" / "common", export / "documents" / "shared" / "common", mine / "genre")),
        (f"plot-{slug}", "creative", "Plot direction", _md(mine / "plot")),
        ("plot-product", "research", "Product knowledge: Plot", [Path(f) for f in plotknowledge._product_sources(ctx)]),
        (f"genre-{slug}", "research", f"Genre knowledge: {genre}", _genre_knowledge(ctx, genre)),
    ]
    flow = _workflow_stores(ctx, genre, root)
    whole = next((s for s in flow if s["key"] == "stage-all"), None)
    data = _data_stores(whole["steps"], whole["templates"]) if whole else []
    return [{"key": k, "group": g, "title": t, "files": f, "docs": [_file_doc(x) for x in f]} for k, g, t, f in rows] + flow + data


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
    """`{key, build?, genre?}`: the store's own graph as nodes and edges; it is made from the store's documents when missing or older than them, and again with `build`. Plain code, no model."""
    root = plotknowledge.data_dir(ctx)
    genre = plotknowledge._genre(req)
    all_stores = _stores(ctx, genre)
    cards = _rules_dir(root, genre)
    group = {"group-creative": "direction", "group-research": "knowledge"}.get(str(req.get("key")))
    if group:  # every rule of one kind, with its sources
        return {"built": True} | _rule_graph(cards, group, all_stores, whole=True)
    if str(req.get("key")) == "group-data" or str(req.get("key")).startswith("data-"):
        objects = [s for s in all_stores if s["group"] == "data"]
        one = next((s for s in objects if s["key"] == req.get("key")), None)
        return {"built": True} | _data_graph(objects, one, [r | {"kind": k} for k in SECTION for r in _rules(cards, k)])
    wanted = {"group-workflow": "stage-all", "group-context": "context-all"}.get(str(req.get("key")), req.get("key"))
    s = next((x for x in all_stores if x["key"] == wanted), None)
    if not s:
        raise ChakraError("not_found", "no such knowledge store")
    if s["group"] in ("workflow", "context"):  # made from the workflow each time: nothing to build
        i = req.get("id")
        step = next(x for x in s["steps"] if x["title"] == s["docs"][i]["title"]) if isinstance(i, int) and 0 <= i < len(s["docs"]) else None
        if step:  # one step's own graph
            steps = next(x for x in all_stores if x["key"] == "stage-all")["steps"]
            args = (all_stores, steps, step, s["templates"])
            return {"built": True} | (_step_context(cards, *args) if s["group"] == "context" else _step_graph(*args))
        if s["group"] == "context":
            graph_, gaps = _stage_context(cards, s["steps"], s["templates"])
            return {"built": True, "gaps": gaps} | graph_
        return {"built": True} | _workflow_graph(s)
    if s["key"].startswith("rules-"):
        return {"built": True} | _rule_graph(cards, s["key"].split("-", 1)[1], all_stores)
    store = f"plot-lib-{s['key']}"
    folder = knowgraph._folder(ctx, APP)
    ledger = folder / "ledger" / f"{plotdocs._slug(store)}.json"
    if req.get("build") and not s["files"]:
        raise ChakraError("not_found", "this store has no documents")
    # built on first view and after a document changes; plain code, so no reason to wait for a click
    if s["files"] and (req.get("build") or not ledger.is_file() or ledger.stat().st_mtime < max(f.stat().st_mtime for f in s["files"])):
        plotdocs.build(ctx, {"company": APP, "store": store, "title": s["title"], "sources": [str(f) for f in s["files"]], "noEntities": True, "actor": "plotknowledge"})
    if not ledger.is_file():
        return {"built": False, "nodes": [], "edges": []}
    return {"built": True} | knowgraph.map_(ctx, {"company": APP, "id": f"store.{plotdocs._slug(store)}", "hops": 2})


def graph(ctx, req: dict) -> dict:
    """`{key, id?, build?, genre?}`: a graph of the knowledge or the workflow with what it says about itself. `group-creative`, `group-research`, `group-workflow` and `group-context` are a whole tab; a workflow or context store with
    `id` is one step's own graph. A context graph of a stage also names its `gaps`."""
    out = _graph(ctx, req)
    return out | {"insights": insights(out)}


COMMANDS = {("studio", "plot-library"): listing, ("studio", "plot-library-doc"): doc, ("studio", "plot-library-graph"): graph, ("studio", "plot-library-check"): check}
