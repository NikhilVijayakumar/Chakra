"""Proposals other apps send to Dhi, and what Dhi does with them when it is opened.

An app only saves a proposal into Dhi's own database (`proposal-send`) and reads its state (`proposal-list`); nothing else happens then. When a director
opens the Dhi app, `intake` takes what arrived: Operations and the CEO question it, the sender's product owner and architect answer, the CEO says PASS or
DISMISS, and a director approves or declines the passed ones. No notification about a proposal leaves before Dhi is opened. A proposal holds nothing
about a person, and only its state goes back.

States: sent, discussing, with_directors, approved, declined.
"""
from __future__ import annotations

import re
import uuid
from datetime import date

from . import dhi, dhiapproval, dhipeople, handover, projects, studio, studioprojects, writes
from .errors import ChakraError

WORKFLOW = "Product proposal review"
DRAFT, SHARES = "Proposal: draft", "Proposal: pass to Operations or drop"  # the titles of Vyasa's steps
ANSWERED_BY = {"product": "", "technical": "Software Architect"}  # step -> the Vyasa role that answers it; "" is the product's owner
RECOMMENDS = "recommend"


SENDERS = ("vyasa", *studio.APPS)  # Vyasa and the Karma apps; no other app sends proposals


def _db(ctx):
    db = dhi.db(ctx)
    db.execute("""CREATE TABLE IF NOT EXISTS app_proposals (id TEXT PRIMARY KEY, app TEXT NOT NULL, product TEXT NOT NULL, ref TEXT, title TEXT NOT NULL,
        description TEXT NOT NULL, status TEXT NOT NULL, source TEXT UNIQUE, created_at REAL NOT NULL, decided_at REAL)""")
    return db


def _row(ctx, pid: str) -> dict:
    found = _db(ctx).execute("SELECT * FROM app_proposals WHERE id=?", (pid,)).fetchone()
    if not found:
        raise ChakraError("not_found", "no such proposal")
    return dict(found)


def _set(ctx, pid: str, status: str, only: str = "") -> bool:
    """Move a proposal on; with `only`, just from that state (so two openings cannot both take it)."""
    db = _db(ctx)
    decided = ctx.now() if status in ("approved", "declined") else None
    changed = db.execute("UPDATE app_proposals SET status=?, decided_at=? WHERE id=?" + (" AND status=?" if only else ""),
                         (status, decided, pid, *([only] if only else []))).rowcount
    db.commit()
    return bool(changed)


def _keep(ctx, app: str, product: str, title: str, description: str, ref: str = "", source: str | None = None) -> str:
    pid = uuid.uuid4().hex[:12]
    db = _db(ctx)
    added = db.execute("INSERT OR IGNORE INTO app_proposals (id, app, product, ref, title, description, status, source, created_at) VALUES (?,?,?,?,?,?,'sent',?,?)",
                       (pid, app, product, ref, title, description, source, ctx.now())).rowcount
    db.commit()
    return pid if added else ""


def send(ctx, req: dict) -> dict:
    """`{product, ref?, title, description}`: save a proposal of the calling app into Dhi. Nothing is processed or notified now."""
    studioprojects._actor(ctx, req)
    app = str(req.get("app") or "")
    if app not in SENDERS:
        raise ChakraError("forbidden", "only Vyasa and the Karma apps send proposals")
    return {"proposalId": _keep(ctx, app, studio._t(req, "product", required=True, limit=80), studio._t(req, "title", required=True, limit=200),
                                studio._t(req, "description", required=True, limit=4000), studio._t(req, "ref", limit=200))}


def sent(ctx, req: dict) -> dict:
    """`{}`: the calling app's own proposals and their state."""
    studioprojects._actor(ctx, req)
    rows = _db(ctx).execute("SELECT id, product, ref, title, description, status, created_at, decided_at FROM app_proposals WHERE app=? ORDER BY created_at DESC",
                            (str(req.get("app") or ""),))
    return {"items": [dict(r) for r in rows]}


def _says(answer: str, word: str) -> bool:
    return answer.strip().lstrip("*# ").upper().startswith(word)


def dismissed(answer: str) -> bool:
    """Only a clear DISMISS stops it; anything unclear goes to the directors."""
    return _says(answer, "DISMISS")


def raise_shared(ctx, s) -> None:
    """Save the drafts an app's own workflow ended with SHARE, once per story."""
    apps = {d["id"]: d["app"] for d in studio._rows(s, "divisions") if d["app"] in SENDERS}
    for project in studio._rows(s, "studio_projects"):
        app = apps.get(project.get("division_id"))
        if not app:
            continue
        done = [*projects._rows(s, project["id"], "Backlog"), *projects._rows(s, project["id"], "Archive")]
        for t in done:
            if t["title"] != SHARES or t["status"] != "done" or not t.get("output_ref"):
                continue
            item = t.get("item_id")
            draft = next((d for d in done if d.get("item_id") == item and d["title"] == DRAFT and d.get("output_ref")), None)
            read = lambda path: studioprojects.artifact_read(s, {"projectId": project["id"], "path": path})["content"]  # noqa: E731
            if not draft or not _says(read(t["output_ref"]), "SHARE"):
                continue
            story = studioprojects._p(s, {"projectId": project["id"]}, write=False).need("Items", item, "work item")
            _keep(ctx, app, project["name"], story["title"][:200], read(draft["output_ref"])[:4000], source=f"{project['id']}:{item}")


def intake(ctx, req: dict) -> dict:
    """`{}`, from the Dhi app when it is opened: take what other apps sent, discuss it, and tell the directors what waits for them."""
    from . import dhireview, dhirun

    actor = dhi.actor_of(ctx, req, human=True)
    s = handover._ctxs(ctx)[0]  # the studio's own columns (a task's kind, its output)
    wf = next((w for w in studio._rows(s, "workflows") if w["app"] == "dhi" and w["name"] == WORKFLOW and w["status"] == "active"), None)
    if not wf or not dhiapproval.is_director(ctx, actor):
        return {"taken": [], "failed": []}
    raise_shared(ctx, s)
    runs = {r["proposal"]: r for r in dhi.rows(ctx, dhirun.KIND) if r.get("proposal")}
    taken, failed = [], []
    for row in [dict(r) for r in _db(ctx).execute("SELECT * FROM app_proposals WHERE status IN ('sent', 'discussing') ORDER BY created_at")]:
        run = runs.get(row["id"])
        try:
            if not run:
                if not _set(ctx, row["id"], "discussing", only="sent"):
                    continue
                scope = sorted(c["id"] for c in dhi.rows(ctx, "companies") if row["app"] in [str(a).lower() for a in c.get("apps", [])])
                question = f"Proposal for {row['product']}: {row['title']}\n\n{row['description']}"[:dhi.MAX_TEXT]
                try:
                    run = dhirun.start(studio.studio_ctx(ctx), {}, wf, question, scope, actor, row["product"])
                except ChakraError:
                    _set(ctx, row["id"], "sent", only="discussing")  # take it again next time
                    raise
                dhi.save(ctx, dhirun.KIND, run["id"], run | {"proposal": row["id"]}, "run", "proposal")
                taken.append(row["id"])
            if run["status"] == "running":
                dhirun.advance(ctx, run["id"], {})
        except ChakraError as e:  # one proposal must not stop the others; the next opening tries again
            failed.append(f"{row['title']}: {e.message}")
            dhi.log(ctx, actor, "failed", f"proposals/{row['id']}", e.message)
            dhi.db(ctx).commit()
    dhireview.announce(ctx)
    return {"taken": taken, "failed": failed}


def speaker(s, pid: str, step: str) -> str:
    """The persona that answers for the sending app: its owner of the product (else the general one), or the role the step names."""
    s = handover._ctxs(s)[0]
    row = _row(s, pid)
    name = re.sub(r"[^a-z0-9]", "", row["product"].lower())
    roles = {r["id"]: r for r in studio._rows(s, "role_templates") if r["app"] == row["app"]}
    people = {roles[e["role_template_id"]]["name"]: e for e in studio._rows(s, "virtual_employees")
              if e["app"] == row["app"] and e["status"] == "active" and e["role_template_id"] in roles}
    owners = {re.sub(r"[^a-z0-9]", "", role.removesuffix(" Product Owner").lower()): e for role, e in people.items() if role.endswith(" Product Owner")}
    e = people.get(ANSWERED_BY[step]) if ANSWERED_BY[step] else owners.get(name) or owners.get("general")
    if not e:
        return f"You speak for the team of {row['product']} ({row['app']}). Answer as its {ANSWERED_BY[step] or 'product owner'}."
    return dhipeople._persona(s, e, roles[e["role_template_id"]])


def with_directors(s, run: dict) -> None:
    _set(s, run["proposal"], "with_directors")


def conclude(ctx, rid: str, run: dict, verdict: str) -> dict:
    """Finish the run and record the verdict, and nothing else, on the proposal."""
    s = handover._ctxs(ctx)[0]
    for task in projects._rows(s, run["project_id"], "Backlog"):
        if task["id"] in run["tasks"].values() and task["status"] != "done":
            projects._put(s, run["project_id"], "Backlog", {**task, "status": "done"})
    _set(ctx, run["proposal"], verdict)
    row = _row(ctx, run["proposal"])
    if verdict == "approved":  # it becomes active work in the sender's product
        divisions = {d["id"] for d in studio._rows(s, "divisions") if d["app"] == row["app"]}
        project = next((p for p in studio._rows(s, "studio_projects") if p.get("division_id") in divisions and p["name"] == row["product"]), None)
        if project:
            studioprojects.item_save(studioprojects._sctx(s), {"projectId": project["id"], "title": f"Build: {row['title']}"[:200], "description": row["description"], "status": "approved"})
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


COMMANDS = {("studio", "proposal-send"): send, ("studio", "proposal-list"): sent}
DHI_COMMANDS = {("dhi", "intake"): intake}
