"""The comparison of two plot projects, legacy against v2 (spec `plot-v2-comparison-runs`): read-only, from the records both keep.

`plot2-compare {legacy, v2}` (two project ids) reads each project's work log and tasks and reports, side by side: logical tasks, executions (work-log rows), attempts and retries, input and output
tokens, time (wall, from the first to the last row; model-active, the sum of the rows) overall and by kind of task, lookup rounds (v2), issues or feedback by severity or status, and the tasks that
needed a person. It does not run anything and does not score story quality: the judge scores of `benchmark-plot` are shown when they exist and are labelled as model judgements.

A claim of a saving is made only when the two runs are matched (same genre, same set of models, both finished); otherwise `claim` says why there is none. A project that did not finish is reported
`interrupted` and is never put next to a finished one as an equal.
"""
from __future__ import annotations

import time
from collections import defaultdict

from . import plotgraph, plotissues, plotbench, studio, studioprojects
from .errors import ChakraError

NO_CLAIM = "no claim: the runs are not matched"


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _stamp(x: str) -> float:
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return time.mktime(time.strptime(str(x)[:19], f))
        except ValueError:
            continue
    return 0.0


def _side(ctx, pid: str, v2: bool) -> dict:
    p = studioprojects._p(ctx, {"projectId": pid}, write=False)
    tasks = {t["id"]: t for t in p.rows("Backlog")}
    log = [w for w in p.rows("WorkLog") if w["task_id"] in tasks]
    by_kind: dict[str, dict] = defaultdict(lambda: {"tasks": set(), "executions": 0, "seconds": 0.0, "tokensIn": 0, "tokensOut": 0})
    for w in log:
        k = by_kind[str(tasks[w["task_id"]].get("kind") or "work")]
        k["tasks"].add(w["task_id"])
        k["executions"] += 1
        k["seconds"] += _num(w.get("duration_s"))
        k["tokensIn"] += int(_num(w.get("tokens_in")))
        k["tokensOut"] += int(_num(w.get("tokens_out")))
    when = [t for t in (_stamp(w.get("at") or w.get("created") or "") for w in log) if t]
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    genre = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")["name"]
    models = sorted({f"{w.get('runtime', '')}:{w.get('model', '')}" for w in log if w.get("runtime") and w.get("runtime") != "deterministic"})
    open_ = [t["id"] for t in tasks.values() if t["status"] != "done"]
    out = {"projectId": pid, "genre": genre, "models": models, "tasks": len(tasks), "loggedTasks": len({w["task_id"] for w in log}), "executions": len(log),
           "failedAttempts": sum(1 for w in log if w.get("outcome") and w["outcome"] != "success"), "retries": int(sum(_num(w.get("retries")) for w in log)),
           "tokensIn": sum(int(_num(w.get("tokens_in"))) for w in log), "tokensOut": sum(int(_num(w.get("tokens_out"))) for w in log),
           "modelSeconds": round(sum(_num(w.get("duration_s")) for w in log), 1), "wallSeconds": round(max(when) - min(when), 1) if len(when) > 1 else None,
           "byKind": {k: {**v, "tasks": len(v["tasks"]), "seconds": round(v["seconds"], 1)} for k, v in sorted(by_kind.items())},
           "neededPerson": sum(1 for t in tasks.values() if t.get("blocker_kind") or t["status"] in ("waiting_on_human",)),
           "interrupted": bool(open_), "open": open_[:12]}
    if v2:
        f = plotgraph.folder_of(ctx, pid)
        if (f / "graph.sqlite").is_file():
            db = plotissues.db_of(f)
            out["lookupRounds"] = db.execute("SELECT COUNT(*) FROM lookup_log").fetchone()[0] if db.execute("SELECT 1 FROM sqlite_master WHERE name='lookup_log'").fetchone() else 0
            out["issues"] = {r["severity"]: r["n"] for r in db.execute("SELECT severity, COUNT(*) n FROM issue GROUP BY severity")}
            out["issuesByStatus"] = {r["status"]: r["n"] for r in db.execute("SELECT status, COUNT(*) n FROM issue GROUP BY status")}
            out["counters"] = {r["kind"]: r["n"] for r in db.execute("SELECT kind, SUM(n) n FROM counter GROUP BY kind")}
    else:
        notes = [r for r in studio._rows(ctx, "feedback") if r["project_id"] == pid]
        out["feedbackByStatus"] = {s: sum(r["status"] == s for r in notes) for s in sorted({r["status"] for r in notes})}
    try:
        out["judgeScore"] = plotbench._summary(ctx, p).get("score")  # a model's reading of the text, not a blind human score
    except (ChakraError, KeyError, ValueError):
        out["judgeScore"] = None
    return out


def compare(ctx, req: dict) -> dict:
    """`{legacy, v2}`: two project ids made from the same input."""
    a, b = str(req.get("legacy") or ""), str(req.get("v2") or "")
    if not a or not b or a == b:
        raise ChakraError("validation_failed", "give two different project ids: legacy and v2")
    legacy, new = _side(ctx, a, False), _side(ctx, b, True)
    why = [x for x in (None if legacy["genre"] == new["genre"] else f"genres differ ({legacy['genre']}, {new['genre']})",
                       None if legacy["models"] == new["models"] else f"models differ ({', '.join(legacy['models']) or 'none'} against {', '.join(new['models']) or 'none'})",
                       "legacy run did not finish" if legacy["interrupted"] else None, "v2 run did not finish" if new["interrupted"] else None) if x]
    claim = NO_CLAIM + ": " + "; ".join(why) if why else "matched: genre, models and completion are the same; quality is not established by these numbers (score samples blind against the pinned rubric)"
    ratio = lambda k: round(new[k] / legacy[k], 2) if not why and legacy.get(k) else None  # noqa: E731
    return {"legacy": legacy, "v2": new, "matched": not why, "claim": claim, "ratios": {k: ratio(k) for k in ("executions", "tokensIn", "tokensOut", "modelSeconds", "wallSeconds")}}


COMMANDS = {("studio", "plot2-compare"): compare}
