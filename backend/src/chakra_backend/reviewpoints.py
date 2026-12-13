"""Owner review points: the owner may ask to review after a stage, and the AI stops there until the review is finished.

By default the owner reviews once, at the end (the workflow's own last step, defined in Samanvaya). `review_after` lists stages after which the owner
also wants to review. For each, a person's task (`owner_review`, runtime human) is added after the stage's tasks and the tasks that waited on the stage
now wait on it too; the handover rule for a person-only task makes it a Dharma task. Switching a point off removes the wait again. The words of the
task come from the Policy `planning` row (`review_title`, `review_objective`), so they are edited in Samanvaya.

A rejected review sends the stage back: its tasks run again with the owner's comment as feedback, and the review waits for them (see `reject`).
"""
from __future__ import annotations

from . import planning, studio, studioprojects, vfs, writes
from .errors import ChakraError

KIND = "owner_review"
FILE = "projects/{}/review.json"
OFF = "this review point was switched off"


def after(ctx, pid: str) -> list[str]:
    return list((vfs.read_json(ctx, FILE.format(pid)) or {}).get("after") or [])


def _deps(t: dict) -> list[str]:
    return [d for d in str(t.get("depends_on") or "").split(";") if d]


def _stage_tasks(p, stage: str) -> list[dict]:
    return [t for t in p.rows("Backlog") if t.get("kind") != KIND and stage in studio._split(t.get("stage") or "") and t.get("kind") not in planning.KINDS]


def set_points(ctx, req: dict) -> dict:
    """`{projectId, stages?}`: make the review points exactly these stages (ids). Without `stages` it only reports them."""
    p = studioprojects._p(ctx, req, manager=True)
    if "stages" not in req:
        return {"after": after(ctx, p.id)}
    wanted = list(dict.fromkeys(str(s) for s in (req.get("stages") or [])))
    names = {s["id"]: s["name"] for s in studio._rows(ctx, "stages")}
    if any(s not in names for s in wanted):
        raise ChakraError("not_found", "no such stage")
    row = planning.rule(ctx, planning.section_of(ctx, p))
    base = {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}
    have = {t.get("plan_for"): t for t in p.rows("Backlog") if t.get("kind") == KIND and t.get("blocker_reason") != OFF}
    added, removed = [], []
    for stage in wanted:
        if stage in have:
            continue
        work = _stage_tasks(p, stage)
        open_ = [t for t in work if t["status"] != "done"]
        if not work or not open_:
            raise ChakraError("validation_failed", f"stage '{names[stage]}' has no unfinished work in this project: nothing to stop after")
        rec = {"title": row["review_title"].format(stage=names[stage])[:200], "objective": row["review_objective"].format(stage=names[stage]), "kind": KIND, "plan_for": stage,
               "stage": stage, "runtimes": "human", "assignee_id": open_[-1].get("assignee_id", ""), "sprint_id": open_[-1].get("sprint_id", ""),
               "depends_on": ";".join(t["id"] for t in work), "status": "todo"}
        tid = studioprojects.task_add(ctx, base | {"record": rec})["task"]["id"]
        ids = {t["id"] for t in work}
        for t in p.rows("Backlog"):  # what waited on the stage now waits on the review
            if t["id"] != tid and t.get("kind") != KIND and t["id"] not in ids and ids & set(_deps(t)):
                p.put("Backlog", p.need("Backlog", t["id"], "task") | {"depends_on": ";".join([*_deps(t), tid])})
        added.append(tid)
    for stage, t in have.items():
        if stage in wanted:
            continue
        if t["status"] not in ("todo",) or t.get("link_ref"):
            raise ChakraError("validation_failed", f"the owner review after '{names.get(stage, stage)}' is already with the owner")
        for o in p.rows("Backlog"):
            if t["id"] in _deps(o):
                p.put("Backlog", p.need("Backlog", o["id"], "task") | {"depends_on": ";".join(d for d in _deps(o) if d != t["id"])})
        studioprojects.task_update(ctx, base | {"taskId": t["id"], "record": {"status": "done", "blocker_reason": OFF}})
        removed.append(t["id"])
    vfs.write_json(ctx, FILE.format(p.id), {"after": wanted})
    return {"after": wanted, "added": added, "removed": removed}


def decide_task(ctx, p, task: dict, verdict: str, comment: str, author: str) -> dict:
    """A person's verdict on a person-only task of a Riddhi project: approved finishes it; rejected sends the work it waited on back, with the comment."""
    if verdict == "rejected":
        return {"taskId": task["id"], "status": "todo", "sentBack": reject(ctx, p, task, comment, author)}
    studioprojects.task_update(ctx, {"projectId": p.id, "taskId": task["id"], "record": {"status": "done", "review_done": "yes", "link_ref": task.get("link_ref", "")}})
    return {"taskId": task["id"], "status": "done"}


def reject(ctx, p, task: dict, comment: str, author: str) -> list[str]:
    """The owner rejected the review `task`: the tasks it waited on run again with the comment as feedback; the review waits for them again."""
    base = {"projectId": p.id}
    back = []
    for i in _deps(task):
        t = p.need("Backlog", i, "task")
        if t["status"] != "done":
            continue
        fid = writes.next_id(ctx.db, ctx.registry.get("feedback"))
        app = studio._get(ctx, "divisions", p.row["division_id"], "division")["app"]
        studio._save(ctx, "feedback", {"id": fid, "app": app, "project_id": p.id, "task_id": i, "source": "human", "author": author or "owner", "text": comment or "The owner rejected this stage.",
                                       "status": "submitted", "created_at": ""})
        studioprojects.task_update(ctx, base | {"taskId": i, "record": {"status": "todo"}})
        back.append(i)
    studioprojects.task_update(ctx, base | {"taskId": task["id"], "record": {"status": "todo", "link_ref": "", "review_done": ""}})
    return back


COMMANDS = {("studio", "review-points"): set_points}
