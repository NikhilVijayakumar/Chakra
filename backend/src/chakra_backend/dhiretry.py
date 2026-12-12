"""Telegram retry for blocked AI tasks: retry as before, or pick another harness and then a model. Fixed texts, no AI.
Callback data (Telegram allows 64 bytes): `r:<project>` retry, `h:<project>` harness list, `m:<project>:<h>` model list, `g:<project>:<h>:<m>` retry there."""
from __future__ import annotations

from . import delivery, lmstudio, modellist, studioprojects
from .errors import ChakraError


def blocked(ctx, pid: str) -> list[dict]:
    p = studioprojects._p(ctx, {"projectId": pid}, write=False)
    return [t for t in p.rows("Backlog") if t["status"] == "blocked" and t.get("blocker_kind") == "ai_unavailable"]


def _available(ctx) -> list[dict]:
    url = str(ctx.settings.get("lmstudio_url") or lmstudio.DEFAULT_URL)
    return [h for h in modellist.listing(url, str(ctx.settings.get("lmstudio_model") or "")) if h["models"]]


def _reopen(ctx, pid: str, tasks: list[dict]) -> None:
    for t in tasks:
        studioprojects.task_update(ctx, {"projectId": pid, "taskId": t["id"], "record": {"status": "todo", "blocker_kind": "", "blocker_reason": ""}})


def _report(ctx, pid: str, tasks: list[dict]) -> str:
    left = {t["id"] for t in blocked(ctx, pid)}
    fixed = [t["title"] for t in tasks if t["id"] not in left]
    still = [t["title"] for t in tasks if t["id"] in left]
    return ("Resolved: " + "; ".join(fixed) if fixed else "") + ("\n" if fixed and still else "") + ("Still blocked: " + "; ".join(still) if still else "")


def retry(ctx, pid: str) -> str:
    """Run the project's sprint again; the blocked tasks are put back first."""
    tasks = blocked(ctx, pid)
    if not tasks:
        return "Nothing is blocked there any more."
    _reopen(ctx, pid, tasks)
    try:
        delivery.sprint_run(ctx, {"projectId": pid})
    except ChakraError:
        pass  # a task that fails again is blocked again; the report below says so
    return _report(ctx, pid, tasks)


def harness_menu(ctx, pid: str) -> tuple[str, list[list[dict]]]:
    return "Retry with which harness?", [[{"text": h["harness"], "callback_data": f"m:{pid}:{i}"}] for i, h in enumerate(_available(ctx))]


def model_menu(ctx, pid: str, hi: int) -> tuple[str, list[list[dict]]]:
    h = _available(ctx)[hi]
    return f"Which {h['harness']} model?", [[{"text": m[:40], "callback_data": f"g:{pid}:{hi}:{i}"}] for i, m in enumerate(h["models"][:20])]


def go(ctx, pid: str, hi: int, mi: int) -> str:
    h = _available(ctx)[hi]
    tasks = blocked(ctx, pid)
    if not tasks:
        return "Nothing is blocked there any more."
    _reopen(ctx, pid, tasks)
    for t in tasks:
        try:
            lmstudio.run_task(ctx, {"projectId": pid, "taskId": t["id"], "harness": h["harness"], "model": h["models"][mi]})
        except ChakraError:
            pass
    return _report(ctx, pid, tasks)
