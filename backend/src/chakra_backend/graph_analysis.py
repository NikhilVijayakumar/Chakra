"""Graph analysis: named `analysis` rows of `policy` run a fixed metric (below) over part of the graph with NetworkX.

The store is graph.py (tables and builders), questions about one node are graph.query; this module only measures structure. It says nothing about quality:
a plot with an isolated subplot is a signal for a benchmark or a person, not a score. NetworkX is imported when an analysis runs, so the rest of Chakra works without it.
"""
from __future__ import annotations

from collections import defaultdict

from . import graph, handover, policy
from .errors import ChakraError


def _nx():
    try:
        import networkx
    except ImportError as e:  # pragma: no cover
        raise ChakraError("dependency_missing", "NetworkX is not installed; the graph analysis needs it") from e
    return networkx


def _label(node: dict) -> str:
    return node["label"] or node["id"]


# a metric gets the directed graph (edge = src waits on / reports to dst) and returns (value, items); items are [{id, value}]
def _longest_path(nx, g):
    if not nx.is_directed_acyclic_graph(g):
        return -1, []
    path = nx.dag_longest_path(g)
    return max(len(path) - 1, 0), [{"id": n, "value": i} for i, n in enumerate(path)]


def _cycles(nx, g):
    found = []
    for c in nx.simple_cycles(g):
        found.append(c)
        if len(found) >= 20:
            break
    return len(found), [{"id": n, "value": i} for i, c in enumerate(found) for n in c]


def _role_mismatch(nx, g):
    """Tasks whose employee's role differs from the role their task template was written for."""
    def roles(node, via):
        return {r for x in g.successors(node) if g.nodes[x].get("kind") == via for r in g.successors(x) if g.nodes[r].get("kind") == "role"}
    items = []
    for t, a in g.nodes(data=True):
        if a.get("kind") == "task":
            by_emp, by_tpl = roles(t, "employee"), roles(t, "template")
            if by_emp and by_tpl and by_emp != by_tpl:
                items.append({"id": t, "value": 1, "note": f"employee is {', '.join(sorted(by_emp))}; template is for {', '.join(sorted(by_tpl))}"})
    return len(items), items


def _scored(scores: dict) -> tuple[int, list]:
    top = sorted(scores.items(), key=lambda x: -x[1])
    return (round(top[0][1], 4) if top else 0), [{"id": n, "value": round(v, 4)} for n, v in top]  # the value is the highest score


def _clusters(nx, g):
    """Groups that are tied together more than to the rest; one item per group, valued by its size, its id naming some members."""
    cs = sorted(nx.community.greedy_modularity_communities(g.to_undirected()), key=len, reverse=True) if g.number_of_edges() else []
    return len(cs), [{"id": f"{len(c)} members: " + ", ".join(sorted(c)[:3]), "value": len(c)} for c in cs]


METRICS = {
    "role_mismatch": _role_mismatch,
    "longest_path": _longest_path,
    "cycles": _cycles,
    "isolated": lambda nx, g: (lambda n: (len(n), [{"id": i, "value": 0} for i in n]))(list(nx.isolates(g))),
    "sources": lambda nx, g: (lambda n: (len(n), [{"id": i, "value": g.out_degree(i)} for i in n]))([i for i in g if g.in_degree(i) == 0]),  # nothing waits on them
    "sinks": lambda nx, g: (lambda n: (len(n), [{"id": i, "value": g.in_degree(i)} for i in n]))([i for i in g if g.out_degree(i) == 0]),  # they wait on nothing
    "most_connected": lambda nx, g: _scored(dict(g.degree())),
    "bottlenecks": lambda nx, g: _scored(nx.betweenness_centrality(g, normalized=False)),
    "components": lambda nx, g: (lambda cs: (len(cs), [{"id": i, "value": k} for k, c in enumerate(cs) for i in c]))(sorted(nx.weakly_connected_components(g), key=len, reverse=True)),
    "communities": lambda nx, g: _clusters(nx, g),
}


def _build(nx, G: graph.G, spec: dict, members: set[str] | None = None):
    kinds, rels = set(spec["kinds"]), set(spec["rels"])
    ids = {i for i, n in G.node.items() if n["kind"] in kinds and (members is None or i in members)}
    d = nx.DiGraph()
    d.add_nodes_from((i, {"kind": G.node[i]["kind"]}) for i in ids)
    d.add_edges_from((s, t) for s, lst in G.out.items() if s in ids for t, r in lst if t in ids and r in rels)
    return d


def run(ctx, req: dict) -> dict:
    """`{name?, group?, projectId?}`: run one analysis (by name), one group (such as `fit`) or all of them; analyses of scope `project` need a projectId; each result is the metric's value and the top items."""
    nx = _nx()
    db = graph._db(ctx)
    G = graph._g(ctx, {"projectId": req.get("projectId") or ""})
    out = []
    for a in policy.rows(db, "analysis", ""):
        spec = a["data"]
        if (req.get("name") and a["name"] != req["name"]) or (req.get("group") and spec.get("group") != req["group"]) or (spec.get("scope") == "project" and not req.get("projectId")):
            continue
        if spec["metric"] not in METRICS:
            raise ChakraError("validation_failed", f"analysis '{a['name']}': unknown metric '{spec['metric']}'")
        top, label = int(spec.get("top") or 10), (lambda i: _label(G.node[i]) if i in G.node else i)
        if spec.get("group_by"):  # once per workflow, say; the groups with the biggest value first
            groups: dict[str, set] = defaultdict(set)
            for i, n in G.node.items():
                if n["kind"] in spec["kinds"]:
                    for t, r in G.out.get(i, []):
                        if r == spec["group_by"]:
                            groups[t].add(i)
            rows = []
            for gid, members in groups.items():
                value, _ = METRICS[spec["metric"]](nx, _build(nx, G, spec, members))
                if value >= int(spec.get("min") or 0):
                    rows.append({"id": gid, "label": label(gid), "value": value})
            rows.sort(key=lambda r: -r["value"])
            out.append({"name": a["name"], "metric": spec["metric"], "groups": len(groups), "matching": len(rows), "items": rows[:top]})
            continue
        value, items = METRICS[spec["metric"]](nx, _build(nx, G, spec))
        if spec.get("only_kind"):
            items = [x for x in items if G.node.get(x["id"], {}).get("kind") == spec["only_kind"]]
            value = len(items) if spec["metric"] in ("isolated", "sinks", "sources") else value
        out.append({"name": a["name"], "metric": spec["metric"], "value": value, "items": [{**x, "label": label(x["id"])} for x in items[:top]]})
    return {"analyses": out}


COMMANDS = {("graph", "metrics"): run}
