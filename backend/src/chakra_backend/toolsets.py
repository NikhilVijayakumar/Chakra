"""Which tools an employee gets for a task: `toolset` rows of `policy`, matched on the task and the employee's role, most specific first.

A row says who it is for (`match`: template, role, kind, section, level, department; a list means any of) and what it gives: `tools` (names of `tool` rows),
`analyses` (analysis groups it may run, see graph_analysis) and `scope` (`project` or `company`: how far the graph questions may reach). An empty `match` is the default.
The tools of the matching rows are joined, the most specific row's first, and cut to `max` (the first matching row that sets one, else MAX_DEFAULT).
Only the tools a task needs are listed to it: a small model sees a few, a director more. Nothing here writes anything.
"""
from __future__ import annotations

from . import policy, studio

MAX_DEFAULT = 6
WEIGHT = {"template": 5, "role": 4, "kind": 3, "section": 2, "level": 2, "department": 1}
HARNESSES = ("claude", "codex", "agy", "opencode")  # runtimes that can run `chakra ask`; the local model cannot call anything


def _facts(task: dict, role: dict | None) -> dict[str, set[str]]:
    role = role or {}
    low = lambda *xs: {str(x).strip().lower() for x in xs if x}  # noqa: E731
    return {"template": low(task.get("output_template"), task.get("task_template_id")), "role": low(role.get("name")), "kind": low(task.get("kind")),
            "section": low(role.get("section")), "level": low(role.get("level")), "department": low(role.get("department"))}


def resolve(sctx, task: dict | None, role: dict | None) -> dict:
    """`{tools, analyses, scope, rows}` for a task (and the role of whoever does it). Without a task only the default applies."""
    facts = _facts(task or {}, role)
    hits = []
    for r in policy.rows(studio.studio_db(sctx), "toolset"):
        match = r["data"].get("match") or {}
        if all(facts.get(k, set()) & {str(x).strip().lower() for x in (v if isinstance(v, list) else [v])} for k, v in match.items()):
            hits.append((sum(WEIGHT.get(k, 1) for k in match), r))
    hits.sort(key=lambda h: (-h[0], h[1]["name"]))
    tools = list(dict.fromkeys(t for _, r in hits for t in r["data"].get("tools", [])))
    cap = next((int(r["data"]["max"]) for _, r in hits if r["data"].get("max")), MAX_DEFAULT)
    return {"tools": tools[:cap], "analyses": list(dict.fromkeys(a for _, r in hits for a in r["data"].get("analyses", []))),
            "scope": "company" if any(r["data"].get("scope") == "company" for _, r in hits) else "project", "rows": [r["name"] for _, r in hits]}
