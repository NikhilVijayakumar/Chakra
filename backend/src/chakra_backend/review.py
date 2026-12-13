"""The shared review session every product app uses: start (timer begins by itself), heartbeat, save and close, finish, comments and the questionnaire.

A review is the Dharma task a person got through `handover`. Time is kept as segments (`review_segment`); closing one writes its hours to the project's TimeLog
(Kaala) for that person, so nobody enters time afterwards. A session that was never closed (crash, closed window) ends at its last heartbeat when the person
returns. There is no inactivity pause. Comments are `feedback` rows on the AI task; the answers and the result go back through `handover.complete`.
"""
from __future__ import annotations

import json
from datetime import date

from . import handover, policy, projects, studio, writes
from .errors import ChakraError


def _who(req: dict) -> str:
    actor = str(req.get("actorId") or "")
    if not actor:
        raise ChakraError("forbidden", "a review is done by a signed-in person")
    return actor


def _open(db, ref: str, user: str):
    return db.execute("SELECT * FROM review_segment WHERE task_ref=? AND user=? AND ended IS NULL", (ref, user)).fetchone()


def _close(cctx, seg, at: int) -> float:
    """End a segment and log its hours in Kaala (the project's TimeLog)."""
    at = max(at, seg["started"])
    cctx.db.execute("UPDATE review_segment SET ended=? WHERE id=?", (at, seg["id"]))
    hours = round((at - seg["started"]) / 3600, 2)
    pid, tid = handover._ref(seg["task_ref"])
    if hours > 0:
        day = date.fromtimestamp(seg["started"]).isoformat()
        projects._put(cctx, pid, "TimeLog", {"id": projects._next(cctx, pid, "TL", "TimeLog"), "task_id": tid, "employee_id": seg["user"], "date": day,
                                             "hours": projects._fmt(min(hours, 24)), "note": "review"}, commit=False)
    cctx.db.commit()
    return hours


def _total(cctx, ref: str, user: str) -> float:
    return round(sum((r["ended"] - r["started"]) / 3600 for r in cctx.db.execute("SELECT started, ended FROM review_segment WHERE task_ref=? AND user=? AND ended IS NOT NULL", (ref, user))), 2)


def questionnaire(cctx, project_id: str, content_type: str) -> dict:
    """The review sheet for a content type, most specific first: `comics:horror`, then `comics`, then `general`. It is a `policy` row, edited in Samanvaya.
    `anchor` says what a comment attaches to (panel, scene, timestamp, section, or none); the app shows the matching control."""
    rows: dict[str, dict] = {}
    for r in policy.rows(cctx.db, "questionnaire", project_id):  # the project's own rows come first and win
        rows.setdefault(r["name"], r["data"])
    for key in (content_type, content_type.split(":")[0], "general"):
        if key in rows:
            return {"questions": rows[key]["questions"], "anchor": rows[key].get("anchor", "none"), "sheet": key}
    raise ChakraError("not_found", "no review questionnaire")


def start(ctx, req: dict) -> dict:
    """`{humanTaskRef, actorId, contentType?}` (`section:genre`, e.g. `comics:horror`): begin or resume. The task is given to the person and set to doing; an earlier unfinished segment is closed at its last heartbeat."""
    _, cctx = handover._ctxs(ctx)
    user, ref = _who(req), str(req.get("humanTaskRef") or "")
    pid, task = handover._find(cctx, ref)
    handover._may_act(cctx, pid, user, "review")
    if (old := _open(cctx.db, ref, user)):
        _close(cctx, old, old["last_beat"])
    now = int(ctx.now())
    cctx.db.execute("INSERT INTO review_segment (task_ref, user, started, last_beat) VALUES (?,?,?,?)", (ref, user, now, now))
    cctx.db.commit()
    projects._put(cctx, pid, "Backlog", {**task, "status": "doing", "assignee_id": task["assignee_id"] or user})
    return {"task": {"title": task["title"], "description": task["description"]}, "hoursSoFar": _total(cctx, ref, user), **questionnaire(cctx, pid, str(task.get("review_sheet") or req.get("contentType") or "general"))}


def heartbeat(ctx, req: dict) -> dict:
    _, cctx = handover._ctxs(ctx)
    seg = _open(cctx.db, str(req.get("humanTaskRef") or ""), _who(req))
    if not seg:
        raise ChakraError("not_found", "no review is running for you on this task")
    cctx.db.execute("UPDATE review_segment SET last_beat=? WHERE id=?", (int(ctx.now()), seg["id"]))
    cctx.db.commit()
    return {"running": True}


def pause(ctx, req: dict) -> dict:
    """Save and close: the segment ends, its time is logged, the task stays `doing`."""
    _, cctx = handover._ctxs(ctx)
    user, ref = _who(req), str(req.get("humanTaskRef") or "")
    seg = _open(cctx.db, ref, user)
    if not seg:
        raise ChakraError("not_found", "no review is running for you on this task")
    _close(cctx, seg, int(ctx.now()))
    return {"hoursSoFar": _total(cctx, ref, user)}


def comment(ctx, req: dict) -> dict:
    """`{humanTaskRef, actorId, anchor?, text}`: a comment on the AI task (anchor: a panel, scene, timestamp or section)."""
    sctx, cctx = handover._ctxs(ctx)
    user, ref = _who(req), str(req.get("humanTaskRef") or "")
    pid, task = handover._find(cctx, ref)
    handover._may_act(cctx, pid, user, "comment")
    text = str(req.get("text") or "").strip()
    if not text:
        raise ChakraError("validation_failed", "a comment needs text")
    spid, stid = handover._ref(task["link_ref"])
    div = next((r["division_id"] for r in studio._rows(sctx, "studio_projects") if r["id"] == spid), "")
    if not div:
        raise ChakraError("validation_failed", "this task has no app to comment in")
    anchor = str(req.get("anchor") or "").strip()
    fid = writes.next_id(sctx.db, sctx.registry.get("feedback"))
    studio._save(sctx, "feedback", {"id": fid, "app": studio._get(sctx, "divisions", div, "division")["app"], "project_id": spid, "task_id": stid, "source": "human", "author": user,
                                    "text": (f"[{anchor}] " if anchor else "") + text[:3900], "status": "open", "created_at": date.fromtimestamp(ctx.now()).isoformat()})
    return {"feedbackId": fid}


def finish(ctx, req: dict) -> dict:
    """`{humanTaskRef, actorId, result?, answers?, verdict?}`: close the segment, then hand the result and answers back to the AI task."""
    _, cctx = handover._ctxs(ctx)
    user, ref = _who(req), str(req.get("humanTaskRef") or "")
    if (seg := _open(cctx.db, ref, user)):
        _close(cctx, seg, int(ctx.now()))
    lines = [str(req.get("result") or "").strip(), *(f"{a.get('question', '')}: {a.get('answer', '')}" for a in (req.get("answers") or []) if isinstance(a, dict))]
    out = handover.complete(ctx, {"humanTaskRef": ref, "result": "\n".join(x for x in lines if x), "actorId": user})
    return {**out, "hours": _total(cctx, ref, user)}


COMMANDS = {("review", "start"): start, ("review", "heartbeat"): heartbeat, ("review", "pause"): pause, ("review", "comment"): comment, ("review", "finish"): finish}
