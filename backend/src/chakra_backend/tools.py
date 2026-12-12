"""Tools: read-only information a brief or a template fetches from the project, defined as `tool` rows of `policy` (policy.TOOL_PRIMITIVES says what a row can do).

A tool writes nothing and calls no model. `{project}` and `{task.<field>}` in a row's `where` fill in; a list value means any of; `line` is a line of text per row.
`auto` tools are put into every task's brief by evolve.task_info; a template names the others.
"""
from __future__ import annotations

from collections import Counter

from . import graph, studio


def _fmt(line: str, row: dict) -> str:
    out = line.format_map(graph._Row({k: ("" if v is None else str(v)) for k, v in row.items()}))
    return out.rstrip(": ").rstrip()


def _where(spec: dict, p, task: dict | None) -> dict:
    sub = {"{project}": p.id if p else "", **{"{task.%s}" % k: str(v) for k, v in (task or {}).items()}}
    out = {}
    for k, v in (spec.get("where") or {}).items():
        out[k] = [sub.get(x, x) for x in v] if isinstance(v, list) else sub.get(v, v)
    return out


def _match(row: dict, where: dict) -> bool:
    return all(str(row.get(k, "")) in (v if isinstance(v, list) else [v]) for k, v in where.items())


def _graph(sctx, p, spec: dict, task: dict | None) -> list[str]:
    if not task:
        return []
    g = graph._g(sctx, {"projectId": p.id}, company=False)
    nid = f"task:{p.id}/{task['id']}"
    if nid not in g.node:
        return []
    q = spec["query"]
    if q == "why_blocked":
        found = graph.why_blocked(g, nid)
    else:
        walk = g.walk(nid, ("depends_on",) if q != "neighbours" else None, reverse=(q == "downstream"), depth=int(spec.get("depth") or 99))
        found = [{**g.node[i], "distance": d} for i, d in sorted(walk.items(), key=lambda x: x[1]) if i in g.node and g.node[i]["kind"] == "task"]
    if spec.get("skip_direct"):
        found = [f for f in found if f["distance"] > 1]
    if len(found) < int(spec.get("min") or 1):
        return []
    lines = []
    for f in found:
        out = next((d.split("/", 1)[1] for d, r in g.out.get(f["id"], []) if r == "produces" and "/" in d), "")
        lines.append(_fmt(spec["line"], {**f, "output": f"-> {out}" if out else ""}))
    return lines


def run(sctx, p, spec: dict, task: dict | None = None) -> str:
    """The text one tool gives for a project (and task, for the graph tools); empty when there is nothing."""
    prim, limit = spec["primitive"], int(spec.get("limit") or 50)
    if p is None and prim in ("memory", "rows", "count", "graph"):  # Dhi's design workflows have no project: only the studio's own data
        return ""
    if prim == "align":
        from . import alignment
        where = _where(spec, p, task)
        lines = [_fmt(spec["line"], f) for f in alignment.run(sctx, where.get("app", ""), where.get("roleId", ""))][:limit]
    elif prim == "policy":
        from . import policy
        lines = [_fmt(spec["line"], {"name": r["name"], **{k: v for k, v in r["data"].items() if isinstance(v, (str, int))}, "headings": ", ".join(x["heading"] for x in r["data"].get("sections", []) if isinstance(x, dict))})
                 for r in policy.rows(sctx.db, spec["kind"])][:limit]
    elif prim == "memory":
        from . import studiodocs
        return studiodocs.memory_read(sctx, {"projectId": p.id}).strip()
    elif prim == "rows":
        where = _where(spec, p, task)
        lines = [_fmt(spec["line"], r) for r in p.rows(spec["tab"]) if _match(r, where)][:limit]
    elif prim == "content":
        where = _where(spec, p, task)
        lines = [_fmt(spec["line"], r) for r in studio._rows(sctx, spec["content"]) if _match(r, where)][:limit]
    elif prim == "count":
        where = _where(spec, p, task)
        lines = [f"{k or '-'}: {n}" for k, n in Counter(str(r.get(spec["by"], "")) for r in p.rows(spec["tab"]) if _match(r, where)).most_common()]
    else:
        lines = _graph(sctx, p, spec, task)
    text = "\n".join(x for x in lines if x)
    cap = int(spec.get("max_chars") or 0)
    return text if not cap or len(text) <= cap else text[:cap].rsplit("\n", 1)[0] + "\n- ... (more not shown)"
