"""`chakra ask plot|genre|product|team ...`: read-only lookups into the graphs of an agile plot project, for the harnesses that can run commands (spec `plot-knowledge-ui`).

  plot versions                  the version line: stage, phase and the problems at each version
  plot nodes [store]             the stores and their node counts, or the cards of one store
  plot node <id>                 one node in full with its links in and out (an id may be given by its last part, as the pack shows it)
  plot near <id> [hops]          the nodes around one node, one or two links away
  plot checks                    what the deterministic checks found now
  plot compare <a> <b>           what was added, changed and removed between two versions, and the stages between
  plot ratings [dimension]       the combined ratings (emotion, pacing, suspense) by version and event
  genre <words> | genre read <id>      the genre store: cards that fit the words, or one chunk in full
  product <words> | product read <id>  the same for the product (craft) store
  team <words>                   the team and workflow nodes of this division

Nothing is written and no model is called. Answers are cards of one line and are capped by `ask`.
"""
from __future__ import annotations

import re

import networkx as nx

from . import knowgraph, plotknowledge, plotsettings, plotstores, studio
from .errors import ChakraError

VERBS = ("plot", "genre", "product", "team")
PREFIX = {"genre": "store.plot-genre", "product": "store.plot-product"}  # `genre` is narrowed to the project's genre where it is used
STOP = set("this that with from have been were their there which would about into than then them they will your what when where while also more most some such only over each other these those".split())


def _line(x, n: int = 200) -> str:
    return " ".join(str(x).split())[:n]


def _folder(ctx, p):
    f = plotstores.folder_of(ctx, p.id)
    if not (f / "versions.json").is_file():
        raise ChakraError("not_found", "this project has no stores yet: they are made after the first stage is built")
    return f


def _resolve(db, ident: str, where: str = "") -> str:
    """A node id from a whole id or its last part (the pack shortens long ids with a leading …)."""
    ident = ident.strip().lstrip("…")
    rows = [r["id"] for r in db.execute(f"SELECT id FROM node WHERE kind != 'index'{where}")]
    if ident in rows:
        return ident
    hits = [i for i in rows if i.endswith(ident)] or [i for i in rows if ident in i]  # the end of an id first: that is how the pack shortens them
    if len(hits) == 1:
        return hits[0]
    raise ChakraError("not_found" if not hits else "validation_failed", f"no node '{ident}'" if not hits else f"'{ident}' fits {len(hits)} nodes: " + ", ".join(hits[:6]))


def _cards(db, ids: list[str]) -> str:
    out = []
    for i in ids:
        r = db.execute("SELECT id, title, kind, summary FROM node WHERE id = ?", (i,)).fetchone()
        if r:
            out.append(f"- {r['id']} | {_line(r['title'], 60)} | {_line(r['summary'])}")
    return "\n".join(out)


def _plot(ctx, p, args: list[str]) -> str:
    sub = (args[0] if args else "versions").lower()
    rest = args[1:]
    folder = _folder(ctx, p)
    versions = plotstores._read_versions(folder)
    if sub == "versions":
        return "\n".join(f"v{v['n']} · {v['stage']} · {v['phase']} · problems {sum(v['quality'].values())} ({', '.join(f'{k} {n}' for k, n in v['quality'].items() if n) or 'none'})" + (f" · WARNING {'; '.join(v['warnings'])}" if v.get("warnings") else "") for v in versions)
    db = knowgraph.sync(folder)
    if sub == "nodes":
        store = rest[0] if rest else ""
        if not store:
            return "\n".join(f"{s}: {db.execute('SELECT COUNT(*) FROM node WHERE tags = ? AND kind != ?', (s, 'index')).fetchone()[0]} nodes" for s in plotstores.STORES)
        ids = [r["id"] for r in db.execute("SELECT id FROM node WHERE tags = ? AND kind != 'index' ORDER BY id LIMIT 80", (store,))]
        return _cards(db, ids) or f"no nodes in {store}"
    if sub == "node":
        nid = _resolve(db, " ".join(rest))
        r = db.execute("SELECT title, summary, sources, updated FROM node WHERE id = ?", (nid,)).fetchone()
        body = db.execute("SELECT body FROM fts WHERE id = ?", (nid,)).fetchone()["body"]
        out_ = [f"{x['rel']} {x['dst']}" for x in db.execute("SELECT rel, dst FROM link WHERE src = ?", (nid,))]
        in_ = [f"{x['src']} {x['rel']}" for x in db.execute("SELECT src, rel FROM link WHERE dst = ?", (nid,))]
        return f"{nid}\n{r['title']} · {str(r['sources']).removeprefix('stage:')} · {r['updated']}\n\n{body}\n\nLinks to: {', '.join(out_) or 'none'}\nLinked from: {', '.join(in_) or 'none'}"
    if sub == "near":
        nid = _resolve(db, rest[0] if rest else "")
        hops = min(2, int(rest[1])) if len(rest) > 1 and rest[1].isdigit() else 1
        g = plotstores.graph_of(folder).to_undirected()
        around = nx.single_source_shortest_path_length(g, nid, cutoff=hops)
        near = [i for i, _ in sorted(around.items(), key=lambda kv: (kv[1], kv[0])) if i != nid][:40]
        return f"{len(near)} nodes within {hops} link(s) of {nid}:\n" + (_cards(db, near) or "none")
    if sub == "checks":
        c = plotstores.checks(folder)
        lines = [f"{k}: {n}" for k, n in c["counts"].items()]
        lines += [f"dead link {d['from']} -> {d['to']}" for d in c["deadLinks"][:10]] + [f"timeline: {x['effect']} not after its cause {x['cause']}" for x in c["timelineConflicts"][:10]]
        lines += [f"character in no event: {i}" for i in c["orphans"][:10]] + [f"clue or term unused: {i}" for i in c["unusedClues"][:10]] + [f"chapter without a hook: {i}" for i in c["chaptersWithoutHook"][:10]]
        return "\n".join(lines)
    if sub == "compare":
        if len(rest) < 2 or not all(x.lstrip("v").isdigit() for x in rest[:2]):
            raise ChakraError("validation_failed", "plot compare <a> <b>, two version numbers")
        d = plotstores.compare(folder, int(rest[0].lstrip("v")), int(rest[1].lstrip("v")))
        return (f"v{d['from']} -> v{d['to']}: " + " -> ".join(f"v{s['n']} {s['stage']} {s['phase']}" for s in d["stages"]) + f"\nadded ({len(d['added'])}): {', '.join(d['added'][:25])}\n"
                f"changed ({len(d['changed'])}): {', '.join(d['changed'][:25])}\nremoved ({len(d['removed'])}): {', '.join(d['removed'][:25])}")
    if sub == "ratings":
        cfg = plotsettings.get(ctx, p.id) or plotsettings.DEFAULTS
        vals = plotstores.combined(plotstores._ratings(folder), cfg)["values"]
        dim = rest[0] if rest else ""
        rows = [v for v in vals if not dim or v["dimension"] == dim]
        return "\n".join(f"v{v['version']} {v['scope']} {v['dimension']} {v['mean']} (spread {v['spread']}, {len(v['raters'])} raters{'' if v['enough'] else ', too few'})" for v in rows[:80]) or "no ratings yet"
    raise ChakraError("not_found", "plot verbs: versions, nodes [store], node <id>, near <id> [hops], checks, compare <a> <b>, ratings [dimension]")


def _common(ctx, p, verb: str, args: list[str]) -> str:
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    db = knowgraph.sync(knowgraph._folder(ctx, div["app"]))
    if verb == "team":
        like, where = f"%{div['id'].lower()}%", " AND (id LIKE 'team.%' OR id LIKE 'flow.%' OR id LIKE 'guide.%')"
    else:
        prefix = PREFIX[verb] if verb != "genre" else f"store.{plotknowledge.genre_store(plotknowledge.genre_of(div['name']))}"  # this plot's genre only
        like, where = prefix + "%", f" AND id LIKE '{prefix}%'"
    if args and args[0].lower() == "read":
        nid = _resolve(db, " ".join(args[1:]), where)
        r = db.execute("SELECT title FROM node WHERE id = ?", (nid,)).fetchone()
        return f"{nid}\n{r['title']}\n\n{db.execute('SELECT body FROM fts WHERE id = ?', (nid,)).fetchone()['body']}"
    words = [w for w in re.findall(r"[a-z0-9]{3,}", " ".join(args).lower()) if w not in STOP]
    if not words:
        raise ChakraError("validation_failed", f"{verb} <words> to search, or {verb} read <id>")
    q = " OR ".join(f'"{w}"' for w in words[:12])
    rows = db.execute("SELECT n.id, n.title, n.summary, f.body FROM fts f JOIN node n ON f.id = n.id WHERE fts MATCH ? AND n.id LIKE ? AND n.kind != 'index' ORDER BY rank LIMIT 8", (q, like)).fetchall()
    if verb == "team":
        rows = [r for r in rows if r["id"].split(".")[1].startswith(div["id"].lower())]
    snip = lambda r: _line(r["summary"]) if r["summary"].strip(" #") != r["title"].strip(" #") else _line(" ".join(ln for ln in r["body"].splitlines() if ln.strip(" #") != r["title"].strip(" #")).strip(" #-"), 160)  # noqa: E731
    return ("\n".join(f"- {r['id']} | {_line(r['title'], 60)} | {snip(r)}" for r in rows) + f"\n\n`chakra ask {verb} read <id>` gives one in full.") if rows else "nothing found"


def run(ctx, p, task: dict | None, verb: str, args: list[str], role_name: str = "") -> str:
    if verb == "plot":
        from . import plotask2

        if plotask2.is_v2(ctx, p):  # a v2 project reads its own graph; a legacy one keeps the old verbs
            return plotask2.run(ctx, p, task, verb, args, role_name)
        return _plot(ctx, p, args)
    return _common(ctx, p, verb, args)


def help_lines(v2: bool = False) -> list[str]:
    if v2:
        from . import plotask2

        return [*plotask2.help_lines(), *_COMMON_HELP]
    return ["  plot versions | nodes [store] | node <id> | near <id> [hops] | checks | compare <a> <b> | ratings [dimension]: this project's stores (story, characters, places, events...)",
            "  genre <words> | genre read <id>: the genre knowledge (this plot's genre)", "  product <words> | product read <id>: the product craft knowledge (Plot)",
            "  team <words>: this team and its workflow, who hands over to whom"]


_COMMON_HELP = ["  genre <words> | genre read <id>: the genre knowledge (this plot's genre)", "  product <words> | product read <id>: the product craft knowledge (Plot)",
                "  team <words>: this team and its workflow, who hands over to whom"]
