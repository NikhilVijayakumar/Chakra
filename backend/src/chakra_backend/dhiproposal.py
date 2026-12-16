"""A product's feature proposal, taken through Dhi: Vyasa shares it, Dhi discusses it, any one director decides.

Vyasa's `Feature proposal` workflow ends with its product owner saying SHARE or DROP. Each scheduler tick Dhi raises a shared one as a task of kind
`proposal` in the product's Riddhi project (it holds nothing about a person) and runs `Product proposal review`: Operations and the CEO question it, the
product's owner and architect answer, the CEO says PASS or DISMISS, and a director approves or declines the passed ones. There is one director decision,
at the end; the discussion needs no start approval. Only `approved` or `declined` goes back, and an approved one becomes active work in the product.

States of the proposal task: todo (raised), doing (in discussion), waiting_on_human (with the directors), done (`output_ref` approved or declined).
"""
from __future__ import annotations

import json
import re
from datetime import date

from . import dhi, dhiapproval, dhipeople, handover, projects, studio, studioprojects, writes
from .errors import ChakraError

WORKFLOW = "Product proposal review"
SOURCE = "vyasa"  # the app whose projects raise proposals
DRAFT, SHARES = "Proposal: draft", "Proposal: pass to Operations or drop"  # the titles of Vyasa's steps
ANSWERED_BY = {"product": "", "technical": "Software Architect"}  # step -> the Vyasa role that answers it; "" is the product's owner
RECOMMENDS = "recommend"


def _task(s, ref: str):
    pid, tid = handover._ref(ref)
    p = studioprojects._p(s, {"projectId": pid}, write=False)
    return p, p.need("Backlog", tid, "proposal")


def _mark(s, ref: str, **change) -> None:
    p, task = _task(s, ref)
    if task["status"] != "done":
        projects._put(s, p.id, "Backlog", {**task, **change})


def _says(answer: str, word: str) -> bool:
    return answer.strip().lstrip("*# ").upper().startswith(word)


def dismissed(answer: str) -> bool:
    """Only a clear DISMISS stops it; anything unclear goes to the directors."""
    return _says(answer, "DISMISS")


def _theirs(s) -> list[dict]:
    divisions = {d["id"] for d in studio._rows(s, "divisions") if d["app"] == SOURCE}
    return [p for p in studio._rows(s, "studio_projects") if p.get("division_id") in divisions]


def raise_shared(s) -> list[str]:
    """Make the proposal task for every draft the product owner said to SHARE, once per story."""
    raised = []
    for project in _theirs(s):
        done = [*projects._rows(s, project["id"], "Backlog"), *projects._rows(s, project["id"], "Archive")]
        already = {t.get("item_id") for t in done if t.get("kind") == "proposal"}
        for t in done:
            item = t.get("item_id")
            if t["title"] != SHARES or t["status"] != "done" or not t.get("output_ref") or item in already:
                continue
            draft = next((d for d in done if d.get("item_id") == item and d["title"] == DRAFT and d.get("output_ref")), None)
            read = lambda path: studioprojects.artifact_read(s, {"projectId": project["id"], "path": path})["content"]  # noqa: E731
            if not draft or not _says(read(t["output_ref"]), "SHARE"):
                continue
            p = studioprojects._p(s, {"projectId": project["id"]}, write=False)
            story = p.need("Items", item, "work item")
            tid = projects._next(s, project["id"], "T", "Backlog", "Archive")
            projects._put(s, project["id"], "Backlog", {c: "" for c in studioprojects.STUDIO.backlog} | {
                "id": tid, "title": story["title"][:200], "description": read(draft["output_ref"])[:4000], "status": "todo", "kind": "proposal",
                "item_id": item, "created_by": "vyasa", "created_at": date.fromtimestamp(s.now()).isoformat()})
            already.add(item)
            raised.append(f"{project['id']}:{tid}")
    return raised


def pick(ctx) -> list[str]:
    """One round: raise what was shared, start the review of each new proposal, and go on with reviews a model failure stopped. Safe to run again."""
    from . import dhirun

    s = handover._ctxs(ctx)[0]  # the studio's own columns (a task's kind, its output)
    wf = next((w for w in studio._rows(s, "workflows") if w["app"] == "dhi" and w["name"] == WORKFLOW and w["status"] == "active"), None)
    director = next((i for i in dhi.employees(ctx) if dhiapproval.is_director(ctx, i)), None)
    if not wf or not director:  # nobody could decide: nothing is started
        return []
    raise_shared(s)
    scope = sorted(c["id"] for c in dhi.rows(ctx, "companies") if SOURCE in [str(a).lower() for a in c.get("apps", [])])
    runs = {r["proposal"]: r for r in dhi.rows(ctx, dhirun.KIND) if r.get("proposal")}
    picked = []
    for project in _theirs(s):
        for task in projects._rows(s, project["id"], "Backlog"):
            ref = f"{project['id']}:{task['id']}"
            if task.get("kind") != "proposal" or task["status"] not in ("todo", "doing"):
                continue
            run = runs.get(ref)
            try:
                if not run:
                    question = f"Proposal for {project['name']}: {task['title']}\n\n{task.get('description', '')}"[:dhi.MAX_TEXT]
                    run = dhirun.start(studio.studio_ctx(ctx), {}, wf, question, scope, director, project["name"])
                    dhi.save(ctx, dhirun.KIND, run["id"], run | {"proposal": ref}, "run", "proposal")
                    _mark(s, ref, status="doing")
                    picked.append(ref)
                if run["status"] == "running":
                    dhirun.advance(ctx, run["id"], {})
            except ChakraError as e:  # one proposal must not stop the others; the next tick tries again
                dhi.log(ctx, "scheduler", "failed", f"proposals/{ref}", e.message)
                dhi.db(ctx).commit()
    return picked


def speaker(s, ref: str, step: str) -> str:
    """The persona that answers for Vyasa: the product's owner (else the general one), or the role the step names."""
    s = handover._ctxs(s)[0]
    name = re.sub(r"[^a-z0-9]", "", _task(s, ref)[0].row["name"].lower())
    roles = {r["id"]: r for r in studio._rows(s, "role_templates") if r["app"] == SOURCE}
    people = {roles[e["role_template_id"]]["name"]: e for e in studio._rows(s, "virtual_employees")
              if e["app"] == SOURCE and e["status"] == "active" and e["role_template_id"] in roles}
    owners = {re.sub(r"[^a-z0-9]", "", role.removesuffix(" Product Owner").lower()): e for role, e in people.items() if role.endswith(" Product Owner")}
    e = people.get(ANSWERED_BY[step]) if ANSWERED_BY[step] else owners.get(name) or owners.get("general")
    if not e:
        raise ChakraError("validation_failed", f"Vyasa has no {ANSWERED_BY[step] or 'product owner'} to answer")
    return dhipeople._persona(s, e, roles[e["role_template_id"]])


def with_directors(s, run: dict) -> None:
    s = handover._ctxs(s)[0]
    _mark(s, run["proposal"], status="waiting_on_human")


def conclude(ctx, rid: str, run: dict, verdict: str) -> dict:
    """Finish the run and write the verdict, and nothing else, on the proposal."""
    s = handover._ctxs(ctx)[0]  # the studio's own columns (a task's kind, its output)
    for task in projects._rows(s, run["project_id"], "Backlog"):
        if task["id"] in run["tasks"].values() and task["status"] != "done":
            projects._put(s, run["project_id"], "Backlog", {**task, "status": "done"})
    _mark(s, run["proposal"], status="done", output_ref=verdict)
    if verdict == "approved":  # it becomes active work in the product, for Vyasa to build
        project, task = _task(s, run["proposal"])
        base = {"projectId": project.id}
        studioprojects.item_save(studioprojects._sctx(s), base | {"title": f"Build: {task['title']}"[:200], "description": task.get("description", ""), "status": "approved"})
    run = dhi.save(ctx, "runs", rid, run | {"status": "finished", "verdict": verdict}, "run", "finished")
    return {"run": {k: v for k, v in run.items() if k != "outputs"}}


def decided(ctx, run: dict, task: dict, verdict: str) -> None:
    """A director decided in Dhi or on Telegram: close their Dharma copy, if one was made, and conclude."""
    if task.get("link_ref"):
        cctx = handover._ctxs(ctx)[1]
        pid, tid = handover._ref(task["link_ref"])
        if human := next((t for t in projects._rows(cctx, pid, "Backlog") if t["id"] == tid), None):
            projects._put(cctx, pid, "Archive", {**human, "status": "done", "review_done": "yes", "completed_at": date.fromtimestamp(ctx.now()).isoformat()}, commit=False)
            projects._put(cctx, pid, "Backlog", human, deleted=True, commit=False)
            cctx.db.commit()
    conclude(ctx, run["id"], run, verdict)
