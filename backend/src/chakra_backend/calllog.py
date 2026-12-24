"""One line per call to the local model server, in `<studio>/logs/model-calls.jsonl`: who asked (project, workflow, stage, task, employee) and what it cost
(tokens, time, speed, context). Numbers and labels only: no prompt and no answer text.

The server can be replaced, so its `usage` and `timings` are also kept as sent; a number it does not report is null, never 0.
"""
from __future__ import annotations

import json
import time

# ponytail: one label for the process, since a command process runs one task at a time; make it a ContextVar if tasks ever run side by side
_label: dict = {}


def note(**fields) -> None:
    """Add to the label of the calls that follow. `ctx` says where the log is; without it nothing is written."""
    _label.update(fields)


def write(url: str, body: dict, reply: dict | None, error: str, seconds: float) -> None:
    if "messages" not in body or "ctx" not in _label:
        return
    from . import studio

    reply = reply or {}
    usage, timings = reply.get("usage") or {}, reply.get("timings") or reply.get("stats") or {}
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), **{k: v for k, v in _label.items() if k != "ctx"},
           "server": url.rsplit("/chat/", 1)[0], "model": reply.get("model") or body.get("model"), "ok": not error, "error": error,
           "finish": ((reply.get("choices") or [{}])[0]).get("finish_reason"), "seconds": round(seconds, 2),
           "input": usage.get("prompt_tokens"), "cached": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
           "output": usage.get("completion_tokens"), "thinking": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
           "total": usage.get("total_tokens"), "read_ms": timings.get("prompt_ms"), "write_ms": timings.get("predicted_ms"),
           "read_tps": timings.get("prompt_per_second"), "write_tps": timings.get("predicted_per_second"), "usage": usage, "timings": timings}
    try:
        path = studio.studio_root(_label["ctx"]) / "logs" / "model-calls.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001  a log that cannot be written never stops the work
        pass
