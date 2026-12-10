"""Benchmark scores of the models, per category (today: plot).

One score per (category, model, plot): benchmarking the same plot again replaces it. A model's score is the average of its plot scores.
Stored in the studio folder as benchmarks.json; the benchmark scripts save, apps only read the board.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

from . import studio
from .errors import ChakraError


def _file(ctx) -> Path:
    return studio.studio_root(ctx) / "benchmarks.json"


def _load(ctx) -> list[dict]:
    f = _file(ctx)
    return json.loads(f.read_text("utf-8")) if f.is_file() else []


def save(ctx, req: dict) -> dict:
    """`{category, model, plot, score, documents?, finished?, run?}`: one plot's score out of 100."""
    rec = {k: studio._t(req, k, required=True, limit=120) for k in ("category", "model", "plot")}
    score = req.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 100:
        raise ChakraError("validation_failed", "score is a number from 0 to 100")
    rec |= {"score": round(float(score), 1), "documents": int(req.get("documents") or 0), "finished": bool(req.get("finished")),
            "run": studio._t(req, "run", limit=120), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    key = lambda r: (r["category"], r["model"], r["plot"])  # noqa: E731
    rows = [r for r in _load(ctx) if key(r) != key(rec)] + [rec]
    f = _file(ctx)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), "utf-8")
    tmp.replace(f)
    return {"saved": rec}


def _ranked(rows: list[dict]) -> list[dict]:
    return [{"rank": n} | r for n, r in enumerate(sorted(rows, key=lambda r: -r["score"]), 1)]


def board(ctx, req: dict) -> dict:
    """Every category with its models (average of their plot scores) and its plots, both best first."""
    rows = _load(ctx)
    out = []
    for category in sorted({r["category"] for r in rows}):
        plots = [r for r in rows if r["category"] == category]
        models = []
        for model in sorted({r["model"] for r in plots}):
            mine = [r for r in plots if r["model"] == model]
            models.append({"model": model, "score": round(sum(r["score"] for r in mine) / len(mine), 1), "plots": len(mine), "finished": sum(r["finished"] for r in mine)})
        out.append({"category": category, "models": _ranked(models), "plots": _ranked(plots)})
    return {"categories": out}


COMMANDS = {("studio", "benchmark-save"): save, ("studio", "benchmark-board"): board}
