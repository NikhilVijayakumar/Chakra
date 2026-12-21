"""The brainstorm vote of a plot project: every employee scores every idea, plain code adds the scores and ranks the ideas (no model does the arithmetic).

`rank` is a pure function. `report` is the code step of the task kind `brainstorm_rank` (see `lmstudio._run_deterministic`): it reads the scores the task waits for, ranks, and
writes the markdown record the project manager keeps. A tie at the edge of the shortlist is not broken here: it is reported, and the product owner chooses.
"""
from __future__ import annotations

import json

from . import planning, studioprojects

KIND = "brainstorm_rank"
SHORTLIST = 3


def rank(ideas: list[str], scores: dict[str, dict[str, float]], members: list[str] | None = None, top: int = SHORTLIST) -> dict:
    """`scores[employee][idea]` is a number. Returns the ranking (best first), who has not scored what, the shortlist and the tie that needs the owner, if any."""
    members = members if members is not None else list(scores)
    totals = []
    missing: dict[str, list[str]] = {}
    for idea in ideas:
        given = {e: scores[e][idea] for e in members if e in scores and isinstance(scores[e].get(idea), (int, float))}
        gone = [e for e in members if e not in given]
        if gone:
            missing[idea] = gone
        totals.append({"idea": idea, "total": sum(given.values()), "count": len(given), "mean": round(sum(given.values()) / len(given), 2) if given else 0.0})
    order = sorted(totals, key=lambda x: (-x["total"], x["idea"]))  # equal totals keep a fixed order; the tie below says it needs the owner
    shortlist = [x["idea"] for x in order[:top]]
    tie: list[str] = []
    if len(order) > top and order[top - 1]["total"] == order[top]["total"]:
        edge = order[top - 1]["total"]
        tie = [x["idea"] for x in order if x["total"] == edge]
        shortlist = [x["idea"] for x in order if x["total"] > edge]
    return {"ranking": order, "missing": missing, "shortlist": shortlist, "tie": tie, "needsOwner": bool(tie), "complete": not missing}


def markdown(result: dict) -> str:
    lines = ["# Brainstorm ranking", "", "| Rank | Idea | Total | Mean | Scores |", "|---|---|---|---|---|"]
    lines += [f"| {i} | {x['idea']} | {x['total']} | {x['mean']} | {x['count']} |" for i, x in enumerate(result["ranking"], 1)]
    lines += ["", "Shortlist: " + (", ".join(result["shortlist"]) or "none yet")]
    if result["tie"]:
        lines.append("Tie at the edge of the shortlist, the product owner chooses among: " + ", ".join(result["tie"]))
    for idea, who in result["missing"].items():
        lines.append(f"Missing scores for '{idea}': {', '.join(who)}")
    return "\n".join(lines) + "\n"


def report(ctx, p, task: dict, me: dict) -> dict:
    """The code step: the scores are the outputs of the tasks this one waits for, each `{"scores": {idea: number}}` (and `ideas` from the record task when present)."""
    scores: dict[str, dict[str, float]] = {}
    ideas: list[str] = []
    for tid in [d for d in task.get("depends_on", "").split(";") if d]:
        t = p.find("Backlog", tid) or p.find("Archive", tid)
        if not t or not t.get("output_ref"):
            continue
        try:
            data = planning._json(planning._read(ctx, me, t))
        except (ValueError, KeyError, TypeError):
            continue
        if isinstance(data, dict) and isinstance(data.get("ideas"), list):
            ideas = [str(i) for i in data["ideas"]]
        if isinstance(data, dict) and isinstance(data.get("scores"), dict) and t.get("assignee_id"):
            scores[t["assignee_id"]] = {str(k): v for k, v in data["scores"].items() if isinstance(v, (int, float))}
    ideas = ideas or sorted({i for s in scores.values() for i in s})
    result = rank(ideas, scores)
    studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": "brainstorm/ranking.md", "content": markdown(result), "reason": "brainstorm ranking by code"})
    studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": "brainstorm/ranking.json", "content": json.dumps(result, ensure_ascii=False, indent=1), "reason": "brainstorm ranking by code"})
    return {"score": 100, "failures": 0, "checked": len(scores), "failed": [], "ranking": result,
            "summary": f"{len(scores)} employees scored {len(ideas)} ideas; shortlist: {', '.join(result['shortlist']) or 'none'}" + ("; a tie needs the product owner" if result["tie"] else "")}


CODE = {KIND: report}
