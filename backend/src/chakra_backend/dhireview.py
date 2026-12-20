"""Owner decisions on Dhi's own work: approve, reject or change, in Dhi or on Telegram, not in Yojana.

A Dhi workflow has steps only a person can do (the owner's permission to start, the owner's review of the result, and any review point the owner asked for).
They are tasks of Dhi's projects in Riddhi that wait on a person. Dhi lists them, tells the directors once on Telegram with Approve and Reject buttons, and a
decision from the app or from a linked Telegram chat finishes the task (approve) or sends the work it waited on back with the comment (reject).

The review of another app's work is that app's own screen (`review.finish` with a verdict); Dhi does not decide for it.
"""
from __future__ import annotations

import json

from . import dhi, dhiapproval, dhiproposal, dhirun, handover, policy, reviewpoints, studio, studioprojects
from .errors import ChakraError

START = "workflow-start:"  # a request to start; Telegram answers it with the same buttons as a review
KEY = "review:"  # the purpose of the message goes in its key; the project and the task follow
VERDICTS = {"approve": "approved", "reject": "rejected"}


def waiting(ctx) -> list[dict]:
    """The person-only tasks of Dhi's projects whose work is done and that wait for a decision."""
    s = studio.studio_ctx(ctx)
    app_of = {d["id"]: d["app"] for d in studio._rows(s, "divisions")}
    out = []
    from . import knowflow  # late: knowflow reads the studio too

    knowledge = knowflow.project_ids(ctx)  # made by Dhi's division, but not Dhi's to decide: the knowledge run passes its own review points
    for r in studio._rows(s, "studio_projects"):
        if r["status"] != "active" or app_of.get(r.get("division_id")) != "dhi" or r["id"] in knowledge:
            continue
        tasks = {t["id"]: t for t in studioprojects.projects._rows(s, r["id"], "Backlog")}
        for t in tasks.values():
            deps = [d for d in str(t.get("depends_on") or "").split(";") if d]
            if t["status"] in ("todo", "waiting_on_human") and policy.needs_person(s.db, t) and all(tasks.get(d, {}).get("status") == "done" for d in deps):
                out.append({"projectId": r["id"], "project": r["name"], "taskId": t["id"], "title": t["title"], "objective": t.get("objective", ""), "kind": t.get("kind", ""),
                            "stage": t.get("stage", ""), "work": [{"id": d, "title": tasks[d]["title"], "output": tasks[d].get("output_ref", "")} for d in deps if d in tasks]})
                run = dhirun.run_of(ctx, r["id"], t)
                if run and run.get("proposal"):  # a director reads the proposal and the recommendation here
                    out[-1]["objective"] = f"{run['question']}\n\nOperations recommendation:\n{run['outputs'].get(dhiproposal.RECOMMENDS, '')}"
    return out


def listing(ctx, req: dict) -> dict:
    actor = dhi.actor_of(ctx, req)
    director = dhiapproval.is_director(ctx, actor)
    return {"items": (dhiapproval.waiting(ctx, actor) if director else []) + waiting(ctx),
            "standing": dhiapproval.standing(ctx, actor) if director else [],
            "dispatches": dhiapproval.activity(ctx, actor) if director else []}


def _decide(ctx, actor: str, project_id: str, task_id: str, decision: str, comment: str) -> dict:
    if decision not in VERDICTS:
        raise ChakraError("validation_failed", "decision must be approve or reject")
    item = next((i for i in waiting(ctx) if i["projectId"] == project_id and i["taskId"] == task_id), None)
    if not item:
        raise ChakraError("validation_failed", "nothing is waiting for a decision there (it may have been decided already)")
    s = studio.studio_ctx(ctx)
    p = studioprojects._p(s, {"projectId": project_id}, write=False)
    task = p.need("Backlog", task_id, "task in the backlog")
    run = dhirun.run_of(ctx, project_id, task)
    if run and run.get("proposal"):  # a decision, not a redo: declining ends it, and the comment stays in Dhi
        if not dhiapproval.is_director(ctx, actor):
            raise ChakraError("forbidden", "A director with Dhi access must decide.")
        dhiproposal.decided(ctx, run, task, "approved" if decision == "approve" else "declined")
        dhi.log(ctx, actor, f"review:{decision}", f"{project_id}:{task_id}", comment[:200])
        dhi.db(ctx).commit()
        return {"title": item["title"], "project": item["project"], "run": run["id"]}
    if task.get("link_ref"):  # a person's task was also made in Dharma: close that one too
        out = handover.complete(ctx, {"humanTaskRef": task["link_ref"], "result": comment, "actorId": "", "verdict": VERDICTS[decision]})
    else:
        out = reviewpoints.decide_task(s, p, task, VERDICTS[decision], comment, actor)
    dhi.log(ctx, actor, f"review:{decision}", f"{project_id}:{task_id}", comment[:200])
    dhi.db(ctx).commit()
    run = dhirun.run_of(ctx, project_id, task)
    went = dhirun.advance(ctx, run["id"], {}) if run and run["status"] == "running" else {}  # the owner decided: the run goes on (or redoes the step)
    return out | {"title": item["title"], "project": item["project"], "run": went.get("run", {}).get("id", "") or (went.get("recommendation") or {}).get("id", "")}


def decide(ctx, req: dict) -> dict:
    """`{projectId, taskId, decision: approve|reject, comment?}`: a person decides. Only a person."""
    actor = dhi.actor_of(ctx, req, human=True)
    if req.get("projectId") == dhiapproval.PROJECT and req.get("decision") == "reconcile_dispatch":
        return dhiapproval.reconcile_dispatch(ctx, actor, str(req.get("taskId") or ""))
    if req.get("projectId") == dhiapproval.PROJECT and req.get("decision") in {"stop_standing", "change_standing"}:
        mode = "ask_every_time" if req["decision"] == "stop_standing" else str(req.get("mode") or "")
        return dhiapproval.change_standing(ctx, actor, str(req.get("taskId") or ""), mode, dhi._text(req, "expiresOn"))
    if req.get("projectId") == dhiapproval.PROJECT:
        return dhiapproval.decide(ctx, actor, str(req.get("taskId") or ""), str(req.get("decision") or ""),
                                  str(req.get("mode") or "ask_every_time"), dhi._text(req, "comment"), dhi._text(req, "expiresOn"))
    return _decide(ctx, actor, str(req.get("projectId") or ""), str(req.get("taskId") or ""), str(req.get("decision") or ""), dhi._text(req, "comment"))


def decide_by(ctx, person: str, project_id: str, task_id: str, decision: str) -> dict:
    """From a linked Telegram chat: the person is the one the chat is linked to (never a typed name)."""
    return _decide(ctx, person, project_id, task_id, decision, "")


def announce(ctx) -> int:
    """Tell the directors, once per task, what waits for them. Returns how many tasks wait."""
    n = 0
    directors = [actor for actor in dhi.employees(ctx) if dhiapproval.is_director(ctx, actor)]
    for actor in directors:
        for i in dhiapproval.waiting(ctx, actor):
            text = f"{dhi.say(ctx, 'dhi-workflow-start', title=i['title'])}\n\n{i['objective'][:600]}"  # which one, and why
            dhi.notify(ctx, actor, text, f"{START}{i['taskId']}:{actor}")
            n += 1
    for i in waiting(ctx):
        work = "\n".join(f"- {w['title']}" for w in i["work"]) or "- (nothing yet)"
        if dhi.notify_all(ctx, f"{KEY}{i['projectId']}:{i['taskId']}", dhi.say(ctx, "dhi-review-waiting", project=i["project"], title=i["title"], objective=i["objective"], work=work)):
            n += 1
    return n


COMMANDS = {("dhi", "review-list"): listing, ("dhi", "review-decide"): decide}
