"""Director authorization for Dhi advisory and reminder execution."""
from __future__ import annotations

import hashlib
import json
import time
from uuid import uuid4

from . import appfeatures, dhi, studio
from .errors import ChakraError

PROJECT = "start"
MODES = {"ask_every_time", "ai_decides", "one_time"}


def _db(ctx):
    db = dhi.db(ctx)
    db.execute("""CREATE TABLE IF NOT EXISTS workflow_approvals (
        id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, request TEXT NOT NULL,
        status TEXT NOT NULL, mode TEXT, decided_by TEXT, created_at REAL NOT NULL,
        decided_at REAL, note TEXT, run_id TEXT)""")
    return db


def is_director(ctx, actor: str) -> bool:
    company = studio.company(ctx)
    found = company.execute("""SELECT 1 FROM c_employees e JOIN c_designations d ON d.id=e.designation_id
        WHERE e.id=? AND e.is_deleted=0 AND d.is_deleted=0
        AND lower(trim(e.status))='active' AND lower(trim(d.name))='director'""", (actor,)).fetchone()
    if not found:
        return False
    try:
        app = appfeatures.resolve_app(ctx, {"appName": dhi.APP_NAME})
        appfeatures.require_user_access(ctx, {"appId": app["appId"]}, actor)
    except ChakraError:
        return False
    return True


def _fingerprint(ctx, wf: dict | None, payload: dict) -> str:
    approved = {k: v for k, v in payload.items() if k not in {"requested_by", "occurrence"}}
    if wf is None:
        return hashlib.sha256(json.dumps(approved, sort_keys=True).encode()).hexdigest()
    steps = json.loads(wf["steps"])
    ids = {step["taskTemplateId"] for step in steps}
    templates = {t["id"]: t for t in studio._rows(studio.studio_ctx(ctx), "task_templates") if t["id"] in ids}
    if templates.keys() != ids or any(t["status"] != "active" for t in templates.values()):
        raise ChakraError("validation_failed", "The workflow has missing or inactive task templates.")
    revision = [wf["id"], wf["name"], wf["section"], wf["description"], wf["input_spec"], steps, templates]
    return hashlib.sha256(json.dumps([approved, revision], sort_keys=True).encode()).hexdigest()


def _schedule_revision(schedule: dict) -> dict:
    return {key: schedule.get(key, "") for key in ("id", "name", "status", "action", "frequency", "workflow", "web", "message")}


def request(ctx, wf: dict, question: str, scope: list[str], actor: str, req: dict, *, schedule: dict | None = None) -> dict:
    payload = {"workflow": wf["id"], "name": wf["name"], "question": question, "scope": scope,
               "product": dhi._text(req, "product"), "requested_by": actor,
               "settings": {"harness": dhi._text(req, "harness") or "lmstudio", "model": dhi._text(req, "model"), "web": req.get("web") is True}}
    return _enqueue(ctx, wf, payload, schedule)


def request_reminder(ctx, schedule: dict) -> dict:
    payload = {"kind": "reminder", "name": schedule["name"], "question": schedule.get("message") or schedule["name"],
               "scope": sorted(dhi.allowed(ctx, "cli")), "product": "", "requested_by": "cli", "settings": {}}
    return _enqueue(ctx, None, payload, schedule)


def request_service_notice(ctx, rule: dict, occurrence: str, title: str, description: str, scope: list[str]) -> dict:
    """Queue a built-in notification. The rule identifies the grant, the occurrence identifies one delivery."""
    payload = {"kind": "service_notice", "name": title, "question": description,
               "scope": sorted(scope), "product": "", "requested_by": "cli", "settings": {},
               "service": rule, "occurrence": occurrence}
    return _enqueue(ctx, None, payload, None)


def _enqueue(ctx, wf: dict | None, payload: dict, schedule: dict | None) -> dict:
    if schedule is not None:
        payload["schedule"] = _schedule_revision(schedule)
    fingerprint = _fingerprint(ctx, wf, payload)
    occurrence = payload.get("occurrence")
    rid = hashlib.sha256(f"{fingerprint}:{occurrence}".encode()).hexdigest()[:20] if occurrence else uuid4().hex[:20]
    db = _db(ctx)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if schedule is not None:
            current = dhi.get(ctx, "schedules", schedule["id"])
            if current != schedule or current["status"] != "on":
                return {"approval": {"status": "schedule_changed"}}
            # Claim the occurrence and record its approval together. A competing bot sees
            # the new marker, and a rollback leaves the occurrence eligible on the next tick.
            dhi._put(db, "schedules", current["id"], {k: v for k, v in current.items() if k != "id"} | {"last_run": ctx.now()}, "scheduler")
            dhi.log(ctx, "scheduler", "schedule:request", current["id"])
        if occurrence:
            pending = db.execute("SELECT id,status FROM workflow_approvals WHERE id=?", (rid,)).fetchone()
            if not pending:
                db.execute("""UPDATE workflow_approvals SET status='expired' WHERE fingerprint=? AND status='pending'
                    AND substr(json_extract(request, '$.occurrence'),1,10)<>?""", (fingerprint, occurrence[:10]))
        else:
            pending = db.execute("SELECT id,status FROM workflow_approvals WHERE fingerprint=? AND status IN ('pending','queued','dispatching') ORDER BY rowid DESC LIMIT 1", (fingerprint,)).fetchone()
        if pending:
            return {"approval": dict(pending)}
        grant = db.execute("SELECT mode,decided_by FROM workflow_approvals WHERE fingerprint=? AND decided_at IS NOT NULL ORDER BY decided_at DESC, rowid DESC LIMIT 1", (fingerprint,)).fetchone()
        # Limited automatic decision: an unchanged local scheduler request may run under the conditional grant.
        # Online calls, different inputs or settings, and a director losing access always ask again.
        routine = ((schedule is not None or occurrence is not None) and payload["settings"].get("harness", "lmstudio") == "lmstudio"
                   and not payload["settings"].get("web"))
        allowed = grant and is_director(ctx, grant["decided_by"]) and (grant["mode"] == "one_time" or (grant["mode"] == "ai_decides" and routine))
        status = "queued" if allowed else "pending"
        db.execute("INSERT INTO workflow_approvals (id,fingerprint,request,status,created_at,decided_by) VALUES (?,?,?,?,?,?)",
                   (rid, fingerprint, json.dumps(payload), status, time.time(), grant["decided_by"] if allowed else None))
    return {"approval": {"id": rid, "status": status}}


def waiting(ctx) -> list[dict]:
    items = []
    companies = {r["id"]: r["name"] for r in dhi.rows(ctx, "companies")}
    for row in _db(ctx).execute("SELECT id,request FROM workflow_approvals WHERE status='pending' ORDER BY created_at"):
        request = json.loads(row["request"])
        scope = ", ".join(companies.get(cid, cid) for cid in request["scope"])
        settings = request["settings"]
        details = f"{settings['harness']} · {settings['model'] or 'default model'}" if settings else "Scheduled reminder"
        objective = f"{request['question']}\n\n{scope} · {details}"
        if settings.get("web"):
            objective += " · web research"
        if request["product"]:
            objective += f" · {request['product']}"
        if schedule := request.get("schedule"):
            objective += f" · {schedule['name']} ({schedule['frequency']})"
        if occurrence := request.get("occurrence"):
            objective += f"\nOccurrence: {occurrence}"
        items.append({"projectId": PROJECT, "project": "Workflow start", "taskId": row["id"], "title": request["name"],
                      "objective": objective, "work": [], "kind": "workflow_start"})
    return items


def standing(ctx) -> list[dict]:
    rows = _db(ctx).execute("""SELECT id, request, mode FROM workflow_approvals a
        WHERE mode IN ('one_time','ai_decides') AND decided_at IS NOT NULL
        AND id=(SELECT id FROM workflow_approvals WHERE fingerprint=a.fingerprint AND decided_at IS NOT NULL
                ORDER BY decided_at DESC, rowid DESC LIMIT 1) ORDER BY decided_at DESC""")
    return [{"id": r["id"], "title": json.loads(r["request"])["name"], "question": json.loads(r["request"])["question"],
             "mode": r["mode"]} for r in rows]


def stop_standing(ctx, actor: str, rid: str) -> dict:
    if not is_director(ctx, actor):
        raise ChakraError("forbidden", "A director with Dhi access must decide.")
    db = _db(ctx)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT fingerprint,mode FROM workflow_approvals WHERE id=? AND decided_at IS NOT NULL", (rid,)).fetchone()
        latest = row and db.execute("SELECT id FROM workflow_approvals WHERE fingerprint=? AND decided_at IS NOT NULL ORDER BY decided_at DESC, rowid DESC LIMIT 1", (row["fingerprint"],)).fetchone()
        if not latest or latest["id"] != rid or row["mode"] not in {"ai_decides", "one_time"}:
            raise ChakraError("validation_failed", "That standing approval is no longer active.")
        db.execute("UPDATE workflow_approvals SET mode='ask_every_time' WHERE id=?", (rid,))
        db.execute("UPDATE workflow_approvals SET status='pending', decided_by=NULL WHERE fingerprint=? AND status='queued' AND decided_at IS NULL", (row["fingerprint"],))
        dhi.log(ctx, actor, "workflow-start:stop-standing", rid, row["mode"])
    return {"approvalStatus": "ask_every_time"}


def decide(ctx, actor: str, rid: str, decision: str, mode: str, note: str) -> dict:
    if not is_director(ctx, actor):
        raise ChakraError("forbidden", "A director with Dhi access must decide.")
    if decision not in {"approve", "reject"} or mode not in MODES:
        raise ChakraError("validation_failed", "Choose a valid workflow decision and approval mode.")
    db = _db(ctx)
    with db:
        status = "queued" if decision == "approve" else "rejected"
        changed = db.execute("UPDATE workflow_approvals SET status=?, mode=?, decided_by=?, decided_at=?, note=? WHERE id=? AND status='pending'",
                             (status, mode if decision == "approve" else "ask_every_time", actor, time.time(), note, rid)).rowcount
        if not changed:
            raise ChakraError("validation_failed", "nothing is waiting for a decision there (it may have been decided already)")
        row = db.execute("SELECT request FROM workflow_approvals WHERE id=?", (rid,)).fetchone()
        dhi.log(ctx, actor, f"workflow-start:{decision}", rid, mode if decision == "approve" else "")
    return {"title": json.loads(row["request"])["name"], "project": "Workflow start", "approvalStatus": status}


def dispatch(ctx) -> None:
    from . import dhirun

    db = _db(ctx)
    for row in db.execute("SELECT * FROM workflow_approvals WHERE status='queued' ORDER BY created_at").fetchall():
        rid = row["id"]
        with db:
            if not db.execute("UPDATE workflow_approvals SET status='dispatching' WHERE id=? AND status='queued'", (rid,)).rowcount:
                continue
        payload = json.loads(row["request"])
        run_id = None
        try:
            if row["decided_at"] is None:
                grant = db.execute("SELECT mode,decided_by FROM workflow_approvals WHERE fingerprint=? AND decided_at IS NOT NULL ORDER BY decided_at DESC,rowid DESC LIMIT 1", (row["fingerprint"],)).fetchone()
                if not grant or grant["mode"] not in {"ai_decides", "one_time"} or grant["decided_by"] != row["decided_by"]:
                    with db:
                        db.execute("UPDATE workflow_approvals SET status='pending', decided_by=NULL WHERE id=?", (rid,))
                    continue
            if not is_director(ctx, row["decided_by"]):
                raise ChakraError("validation_failed", "The approval or workflow definition is no longer valid. Request approval again.")
            if not set(payload["scope"]) <= dhi.allowed(ctx, row["decided_by"]):
                raise ChakraError("forbidden", "The director no longer has access to the requested company scope.")
            if schedule := payload.get("schedule"):
                if _schedule_revision(dhi.get(ctx, "schedules", schedule["id"])) != schedule:
                    raise ChakraError("validation_failed", "The schedule was changed or paused. Request approval again.")
            if payload.get("kind") in {"reminder", "service_notice"}:
                if payload["kind"] == "service_notice":
                    from . import dhitelegram

                    dhitelegram.dispatch_service_notice(ctx, payload)
                else:
                    dhi.notify_all(ctx, f"approved-reminder:{rid}", payload["question"], payload["scope"])
                with db:
                    db.execute("UPDATE workflow_approvals SET status='started' WHERE id=?", (rid,))
                continue
            s = studio.studio_ctx(ctx)
            wf = studio._get(s, "workflows", payload["workflow"], "workflow")
            if wf["app"] != "dhi" or wf["status"] != "active" or _fingerprint(ctx, wf, payload) != row["fingerprint"]:
                raise ChakraError("validation_failed", "The workflow definition changed. Request approval again.")
            run = dhirun.start(s, payload["settings"], wf, payload["question"], payload["scope"], row["decided_by"], payload["product"])
            run_id = run["id"]
            with db:
                db.execute("UPDATE workflow_approvals SET status='started', run_id=? WHERE id=?", (run_id, rid))
            dhirun.advance(ctx, run_id, {})
        except Exception as exc:
            with db:
                if run_id is None:
                    db.execute("UPDATE workflow_approvals SET status='failed' WHERE id=?", (rid,))
                dhi.log(ctx, "scheduler", "workflow-dispatch-failed", rid, getattr(exc, "code", type(exc).__name__))
