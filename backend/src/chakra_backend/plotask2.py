"""`chakra ask plot ...` for a v2 plot project (spec `plot-v2-knowledge-ask`): read-only questions over the v2 graph. Nothing is written except the lookup log, and no model is called.

  plot versions                         the version line
  plot nodes [kind]                     the kinds and their counts, or the cards of one kind
  plot node <id>                        one node in full, its links in and out
  plot near <id> [hops] [rel,rel]       neighbours one or two links away, optionally by relation
  plot query <kind> [field=value ...]   nodes of a kind whose fields contain the values
  plot state <id> [at <event id>]       one entity as of an event: its fields and what touches it up to that story step
  plot timeline [story|presented|discovered]   events in one of the three orders
  plot path <a> <b> [rel,rel]           the shortest path along the given relations
  plot coverage [stage]                 per theme, subgenre, protagonist and villain: set up, developed, paid off, missing
  plot analyse [domain]                 the analyzer findings of the version (`plot2-analyse` makes them)
  plot provenance <id>                  where a node came from: artifact, section, evidence kind
  plot source <artifact> [section]      what was made from an artifact or one of its sections
  plot issues                           what is waiting for a correction sprint
  plot impact <id>                      what depends on a node: its neighbours, and the sections and later nodes that read it
  plot intent [stage]                   themes, subgenres, protagonists, villains and what serves them
Options on any verb: `limit=N` (default 25, at most 60) and `page=N` (from 1), `version=N`. Order is by id. Ids are always whole.
"""
from __future__ import annotations

import json
import time

import networkx as nx

from . import plotanalysis, plotdomains, plotgraph, plotsettings, plotv2
from .errors import ChakraError

LIMIT, MAX_LIMIT = 25, 60
VERBS = ("versions", "nodes", "node", "near", "query", "state", "timeline", "path", "coverage", "analyse", "analyze", "provenance", "source", "issues", "impact", "intent")
# a role (a word in its name, lower case) may read only the domains listed; a role not listed here reads everything. Settings `askScope` replaces this table.
SCOPE: dict[str, tuple[str, ...]] = {}
LOG = "CREATE TABLE IF NOT EXISTS lookup_log (id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT NOT NULL, verb TEXT NOT NULL, args TEXT NOT NULL, ids TEXT NOT NULL, sources TEXT NOT NULL, at TEXT NOT NULL)"


def is_v2(ctx, p) -> bool:
    return plotv2.enabled(ctx, p.id) and (plotgraph.folder_of(ctx, p.id) / "graph.sqlite").is_file()


def _opts(args: list[str]) -> tuple[list[str], dict[str, int]]:
    rest, o = [], {"limit": LIMIT, "page": 1, "version": 0}
    for a in args:
        k, _, v = a.partition("=")
        if k in o and v.isdigit():
            o[k] = int(v)
        else:
            rest.append(a)
    o["limit"] = max(1, min(o["limit"], MAX_LIMIT))
    o["page"] = max(1, o["page"])
    return rest, o


def _page(lines: list[str], o: dict) -> str:
    a = (o["page"] - 1) * o["limit"]
    out = lines[a:a + o["limit"]]
    last = len(lines) <= a + o["limit"]
    more = f"\n(page {o['page']} of {max(1, -(-len(lines) // o['limit']))}, {len(lines)} in all" + ("" if last else f"; `page={o['page'] + 1}` for the next") + ")" if len(lines) > o["limit"] else ""
    return ("\n".join(out) if out else "nothing") + more


def _card(g, i: str) -> str:
    a = g.nodes[i]
    return f"- {i} | {a['kind']} | {' '.join(a['title'].split())[:60]} | " + " ".join((a["body"] or "").split())[:140]


def _id(g, ident: str) -> str:
    ident = ident.strip()
    if ident in g:
        return ident
    hits = [i for i in g if i.lower() == ident.lower() or g.nodes[i]["title"].lower() == ident.lower()] or [i for i in g if ident.lower() in g.nodes[i]["title"].lower()]
    if len(hits) == 1:
        return hits[0]
    raise ChakraError("not_found" if not hits else "validation_failed", f"no node '{ident}'" if not hits else f"'{ident}' fits {len(hits)} nodes: " + ", ".join(sorted(hits)[:6]))


def _scope(ctx, p, task, role_name: str) -> set[str] | None:
    table = (plotsettings.get(ctx, p.id) or {}).get("askScope") or SCOPE
    for word, domains in table.items():
        if word in role_name.lower():
            return set(domains)
    return None


def _allowed(g, i: str, scope: set[str] | None) -> bool:
    return scope is None or plotdomains.STORE_DOMAINS_INV.get(g.nodes[i]["store"], "") in scope


def run(ctx, p, task: dict | None, verb: str, args: list[str], role_name: str = "") -> str:
    sub = (args[0] if args else "versions").lower()
    rest, o = _opts(args[1:])
    folder = plotgraph.folder_of(ctx, p.id)
    scope = _scope(ctx, p, task, role_name)
    db = plotgraph.open_db(folder)
    if sub == "versions":
        return "\n".join(f"v{r['n']} · {r['state']} · {r['stage']} · {r['phase']}" + (" · ACCEPTED" if str(r["n"]) == plotgraph._ptr(db, "accepted") else "") for r in db.execute("SELECT * FROM version ORDER BY n"))
    if sub == "issues":
        from . import plotissues

        rows = plotissues.of(plotissues.db_of(folder), "", (*plotissues.OPEN, "carried"))  # carried: what an earlier stage passed on
        return _page([f"- {x['id']} | {x['severity']} | {x['status']} | {x['stage']} | {x['entity'] or '-'} | {x['text'][:160]}" for x in rows], o) if rows else "no open issues"
    g, n = plotgraph.load(folder, o["version"] or None)
    seen: list[str] = []
    out = _dispatch(ctx, p, g, n, sub, rest, o, scope, db, folder, seen)
    _log(db, task, sub, args, seen)
    return out


def _dispatch(ctx, p, g, n, sub, rest, o, scope, db, folder, seen) -> str:
    if sub == "nodes":
        if not rest:
            kinds: dict[str, int] = {}
            for _, a in g.nodes(data=True):
                kinds[a["kind"]] = kinds.get(a["kind"], 0) + 1
            return f"version {n}\n" + "\n".join(f"{k}: {c}" for k, c in sorted(kinds.items()))
        ids = sorted(i for i, a in g.nodes(data=True) if a["kind"] == rest[0].lower() and _allowed(g, i, scope))
        seen += ids[:o["limit"]]
        return _page([_card(g, i) for i in ids], o)
    if sub == "node":
        i = _id(g, " ".join(rest))
        if not _allowed(g, i, scope):
            raise ChakraError("forbidden", "your role does not read that part of the story")
        seen.append(i)
        a = g.nodes[i]
        outs = [f"{e['rel']} {d}" for _, d, e in sorted(g.out_edges(i, data=True), key=lambda x: (x[2]["rel"], x[1]))]
        ins = [f"{s} {e['rel']}" for s, _, e in sorted(g.in_edges(i, data=True), key=lambda x: (x[0], x[2]["rel"]))]
        return (f"{i} · {a['kind']} · {a['title']} · stage {a['stage']} · version {n}\n\n{a['body']}\n\nLinks to: {', '.join(outs[:40]) or 'none'}\nLinked from: {', '.join(ins[:40]) or 'none'}"
                + (f"\nNot found anywhere yet: {', '.join(a['unresolved'])}" if a["unresolved"] else ""))
    if sub == "near":
        i = _id(g, rest[0] if rest else "")
        hops = min(2, int(rest[1])) if len(rest) > 1 and rest[1].isdigit() else 1
        rels = next((x.split(",") for x in rest[1:] if x and not x.isdigit()), None)
        h = plotgraph.project(g, *rels).to_undirected() if rels else nx.Graph(g)
        around = nx.single_source_shortest_path_length(h, i, cutoff=hops) if i in h else {}
        near = [j for j, _ in sorted(around.items(), key=lambda kv: (kv[1], kv[0])) if j != i and _allowed(g, j, scope)]
        seen += near[:o["limit"]]
        return f"{len(near)} nodes within {hops} link(s) of {i}" + (f" by {', '.join(rels)}" if rels else "") + ":\n" + _page([_card(g, j) for j in near], o)
    if sub == "query":
        if not rest:
            raise ChakraError("validation_failed", "plot query <kind> [field=value ...]")
        want = {k.lower(): v.lower() for k, _, v in (x.partition("=") for x in rest[1:]) if v}
        ids = sorted(i for i, a in g.nodes(data=True) if a["kind"] == rest[0].lower() and _allowed(g, i, scope) and all(v in a["fields"].get(k, "").lower() for k, v in want.items()))
        seen += ids[:o["limit"]]
        return _page([_card(g, i) for i in ids], o)
    if sub == "state":
        i = _id(g, rest[0] if rest else "")
        at = _id(g, rest[rest.index("at") + 1]) if "at" in rest[:-1] else ""
        step = plotdomains._num(g.nodes[at]["fields"].get("order")) if at else None
        touches = sorted((j for j in [*g.predecessors(i), *g.successors(i)] if g.nodes[j]["kind"] == "event" and (step is None or (plotdomains._num(g.nodes[j]["fields"].get("order")) or 0) <= step)),
                         key=lambda j: (plotdomains._num(g.nodes[j]["fields"].get("order")) or 0, j))
        seen += [i, *touches[:o["limit"]]]
        fields = "\n".join(f"{k}: {v}" for k, v in sorted(g.nodes[i]["fields"].items()))
        return f"{i} · {g.nodes[i]['title']}" + (f" as of {at} (story step {step})" if at else "") + f"\n{fields}\nevents so far: " + (", ".join(f"{j} ({g.nodes[j]['title']})" for j in touches[:o["limit"]]) or "none")
    if sub == "timeline":
        t = plotdomains.timeline(g)
        which = (rest[0] if rest else "story").lower()
        if which not in t["orders"]:
            raise ChakraError("validation_failed", "timeline story|presented|discovered")
        seen += t["orders"][which][:o["limit"]]
        return _page([f"{k + 1}. {i} | {g.nodes[i]['title']}" for k, i in enumerate(t["orders"][which])], o) + (f"\nnot placed in this order: {', '.join(t['unplaced'][:15])}" if t["unplaced"] and which == "story" else "")
    if sub == "path":
        if len(rest) < 2:
            raise ChakraError("validation_failed", "plot path <a> <b> [rel,rel]")
        a, b = _id(g, rest[0]), _id(g, rest[1])
        h = plotgraph.project(g, *rest[2].split(",")) if len(rest) > 2 else nx.DiGraph(g)
        try:
            path = nx.shortest_path(h, a, b)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return f"no path from {a} to {b}" + (f" along {rest[2]}" if len(rest) > 2 else "") + "."
        seen += path
        return " -> ".join(path)
    if sub == "coverage":
        w = plotanalysis.weakness(g, rest[0] if rest else "Events", ctx, p.id)
        seen += [x["id"] for x in w["items"]]
        return "\n".join(f"- {x['id']} | {x['kind']} | {x['title']} | set up {x['setUp']}, developed {x['developed']}, paid off {x['paidOff']}" + (f" | missing {', '.join(x['missing'])} (fix in {x['fixIn']}, {x['severity']})" if x["missing"] else "")
                         for x in w["items"]) or "no themes, subgenres, protagonists or villains yet"
    if sub in ("analyse", "analyze"):
        row = db.execute("SELECT result FROM analysis_run WHERE version=? ORDER BY at DESC LIMIT 1", (n,)).fetchone() if _has(db, "analysis_run") else None
        if not row:
            return f"no analysis of version {n} has been run yet"
        res = json.loads(row["result"])
        dom = rest[0].lower() if rest else ""
        fs = [f for f in res["findings"] if not dom or dom in f["domains"]]
        seen += [i for f in fs[:o["limit"]] for i in f["ids"]]
        return f"stage {res['stage']}: {res['counts']}\n" + _page([f"- {f['severity']} | {f['code']} | {f['message']} | {', '.join(f['ids'])}" for f in fs], o)
    if sub == "provenance":
        i = _id(g, " ".join(rest))
        seen.append(i)
        rows = plotgraph.trace(folder, i)["entries"][:8]
        return "\n".join(f"v{r['version']} · {r['artifact']} r{r['revision']} · section {r['section_id']} · {r['evidence']}" + (" · STALE: the source changed" if r["stale"] else "") for r in rows) or f"no recorded source for {i}"
    if sub == "source":
        if not rest:
            raise ChakraError("validation_failed", "plot source <artifact> [section]")
        rows = plotgraph.sources(folder, rest[0], rest[1] if len(rest) > 1 else "")["targets"]
        seen += [r["target_id"] for r in rows[:o["limit"]]]
        return _page([f"- {r['target_type']} {r['target_id']} (v{r['version']})" + (" STALE" if r["stale"] else "") for r in rows], o)
    if sub == "impact":
        i = _id(g, " ".join(rest))
        down = sorted(nx.descendants(g, i) | nx.ancestors(g, i))
        seen += [i, *down[:o["limit"]]]
        srcs = plotgraph.trace(folder, i)["entries"][:3]
        return f"{i} touches {len(down)} nodes (direct and indirect):\n" + _page([_card(g, j) for j in down if _allowed(g, j, scope)], o) + ("\nsource: " + "; ".join(f"{r['artifact']} {r['section_id']}" for r in srcs) if srcs else "")
    if sub == "intent":
        r = plotdomains.intent(g, rest[0] if rest else "Events")
        seen += [x["id"] for x in r["items"]]
        return "\n".join(f"- {x['id']} | {x['kind']} | {x['title']} | {x['status']}" + (f" | missing {', '.join(x['missing'])}" if x["missing"] else "") for x in r["items"]) or "none recorded"
    raise ChakraError("not_found", "plot verbs: " + ", ".join(v for v in VERBS if v != "analyze"))


def _has(db, table: str) -> bool:
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone())


def _log(db, task, sub: str, args: list[str], ids: list[str]) -> None:
    """Which entities a lookup read, and from which sources, for the run's evidence record."""
    db.execute(LOG)
    srcs = sorted({f"{r['artifact']}#{r['section_id']}" for i in ids[:10] for r in db.execute("SELECT artifact, section_id FROM ledger WHERE target_id=? ORDER BY version DESC LIMIT 1", (i,))})
    with db:
        db.execute("INSERT INTO lookup_log (task, verb, args, ids, sources, at) VALUES (?,?,?,?,?,?)", ((task or {}).get("id", ""), sub, " ".join(args)[:200], json.dumps(ids[:60]), json.dumps(srcs[:30]), time.strftime("%Y-%m-%d %H:%M:%S")))


def lookups(ctx, project_id: str, task_id: str) -> list[dict]:
    db = plotgraph.open_db(plotgraph.folder_of(ctx, project_id))
    db.execute(LOG)
    return [{**dict(r), "ids": json.loads(r["ids"]), "sources": json.loads(r["sources"])} for r in db.execute("SELECT * FROM lookup_log WHERE task=? ORDER BY id", (task_id,))]


def help_lines() -> list[str]:
    return ["  plot versions | nodes [kind] | node <id> | near <id> [hops] [rel,rel] | query <kind> [field=value] | state <id> [at <event>] | timeline [story|presented|discovered] | path <a> <b> [rel,rel]",
            "  plot coverage [stage] | analyse [domain] | provenance <id> | source <artifact> [section] | issues | impact <id> | intent [stage]  (options: limit=N page=N version=N)"]
