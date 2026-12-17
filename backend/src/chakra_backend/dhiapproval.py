"""Director authorization for Dhi advisory and reminder execution."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time as day_time, timedelta
import time
from uuid import uuid4

from . import appfeatures, dhi, localmode, planning, policy, studio
from . import harness
from .errors import ChakraError

PROJECT = "start"
CLAIM_TIMEOUT = 900
MAX_NOTICE_ATTEMPTS = 3
MODES = {"ask_every_time", "ai_decides", "one_time"}


def _db(ctx):
    db = dhi.db(ctx)
    db.execute("""CREATE TABLE IF NOT EXISTS workflow_approvals (
        id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, request TEXT NOT NULL,
        status TEXT NOT NULL, mode TEXT, decided_by TEXT, created_at REAL NOT NULL,
        decided_at REAL, note TEXT, run_id TEXT)""")
    columns = {row["name"] for row in db.execute("PRAGMA table_info(workflow_approvals)")}
    additions = {"claimed_at": "REAL", "attempts": "INTEGER NOT NULL DEFAULT 0", "retry_at": "REAL", "result": "TEXT", "expires_at": "REAL", "grant_by": "TEXT"}
    if additions.keys() - columns:
        with db:
            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(workflow_approvals)")}
            for name, definition in additions.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE workflow_approvals ADD COLUMN {name} {definition}")
    return db


def is_director(ctx, actor: str) -> bool:
    """An active person with access to Dhi. Where the company has a `Director` designation, they must also hold it; a machine
    without that data (Dharma's, not synced here; or no sign-in) has no such designation, and access to Dhi is enough."""
    if actor == localmode.USER:  # no sign-in: whoever is at the machine decides; with sign-in on, a leftover decides nothing
        return localmode.login_off()
    company = studio.company(ctx)
    named = company.execute("SELECT 1 FROM c_designations WHERE is_deleted=0 AND lower(trim(name))='director'").fetchone()
    found = company.execute("""SELECT d.name FROM c_employees e LEFT JOIN c_designations d ON d.id=e.designation_id AND d.is_deleted=0
        WHERE e.id=? AND e.is_deleted=0 AND lower(trim(e.status))='active'""", (actor,)).fetchone()
    if not found or (named and str(found["name"] or "").strip().lower() != "director"):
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
    revision = [wf["id"], wf["app"], wf["name"], wf["section"], wf["description"], wf["input_spec"], steps, templates]
    if wf["app"] == "dhi":
        s = studio.studio_ctx(ctx)
        access = [r for r in policy.rows(s.db, "access") if r["name"] in {"default", wf["section"].lower()}]
        named = {name: {step.get(name) for step in steps} - {None, ""} for name in ("template", "sheet")}
        revision += [access, planning.rule(s, wf["section"]), policy.rows(s.db, "tool"),
                     [r for r in policy.rows(s.db, "template") if r["name"] in named["template"]],
                     [r for r in policy.rows(s.db, "questionnaire") if r["name"] in named["sheet"]]]
    return hashlib.sha256(json.dumps([approved, revision], sort_keys=True).encode()).hexdigest()


def _schedule_revision(schedule: dict) -> dict:
    return {key: schedule.get(key, "") for key in ("id", "name", "status", "action", "frequency", "workflow", "web", "message", "project_id", "business_company_id")}


def request(ctx, wf: dict, question: str, scope: list[str], actor: str, req: dict, *, schedule: dict | None = None) -> dict:
    payload = {"workflow": wf["id"], "name": wf["name"], "question": question, "scope": scope,
               "product": dhi._text(req, "product"), "requested_by": actor,
               "settings": {"harness": dhi._text(req, "harness") or "lmstudio", "model": dhi._text(req, "model"), "web": req.get("web") is True}}
    if target := dhi._text(req, "evidenceProjectId"):
        from . import dhievidence

        project = dhievidence.project_for(ctx, target, scope, actor)
        payload["evidence_project"] = project["id"]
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


def _expiry(ctx, through: str) -> float | None:
    """A standing decision is active through its selected calendar day."""
    if not through:
        return None
    try:
        last_day = date.fromisoformat(through)
        instant = datetime.combine(last_day + timedelta(days=1), day_time.min).timestamp()
    except (ValueError, OverflowError, OSError) as exc:
        raise ChakraError("validation_failed", "Choose a valid standing approval expiry date.") from exc
    if instant <= ctx.now():
        raise ChakraError("validation_failed", "Choose a standing approval expiry date that has not passed.")
    return instant


def _active_grant(ctx, grant) -> bool:
    return bool(grant and (grant["expires_at"] is None or grant["expires_at"] > ctx.now())
                and is_director(ctx, grant["decided_by"]))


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
            if not pending and schedule is not None:
                pending = db.execute("""SELECT id,status FROM workflow_approvals WHERE fingerprint=?
                    AND status IN ('pending','queued','dispatching','retrying') ORDER BY rowid DESC LIMIT 1""", (fingerprint,)).fetchone()
            if not pending and schedule is None:
                db.execute("""UPDATE workflow_approvals SET status='expired' WHERE fingerprint=? AND status='pending'
                    AND substr(json_extract(request, '$.occurrence'),1,10)<>?""", (fingerprint, occurrence[:10]))
        else:
            pending = db.execute("SELECT id,status FROM workflow_approvals WHERE fingerprint=? AND status IN ('pending','queued','dispatching','retrying') ORDER BY rowid DESC LIMIT 1", (fingerprint,)).fetchone()
        if pending:
            return {"approval": dict(pending)}
        grant = db.execute("SELECT mode,COALESCE(grant_by,decided_by) AS decided_by,expires_at FROM workflow_approvals WHERE fingerprint=? AND decided_at IS NOT NULL ORDER BY decided_at DESC, rowid DESC LIMIT 1", (fingerprint,)).fetchone()
        # Limited automatic decision: an unchanged local scheduler request may run under the conditional grant.
        # Online calls, different inputs or settings, and a director losing access always ask again.
        routine = ((schedule is not None or occurrence is not None) and payload.get("kind") != "product" and payload["settings"].get("harness", "lmstudio") == "lmstudio"
                   and not payload["settings"].get("web"))
        allowed = _active_grant(ctx, grant) and (grant["mode"] == "one_time" or (grant["mode"] == "ai_decides" and routine))
        status = "queued" if allowed else "pending"
        db.execute("INSERT INTO workflow_approvals (id,fingerprint,request,status,created_at,decided_by) VALUES (?,?,?,?,?,?)",
                   (rid, fingerprint, json.dumps(payload), status, time.time(), grant["decided_by"] if allowed else None))
    return {"approval": {"id": rid, "status": status}}


def waiting(ctx, actor: str = "cli") -> list[dict]:
    items = []
    companies = {r["id"]: r["name"] for r in dhi.rows(ctx, "companies")}
    allowed = dhi.allowed(ctx, actor)
    for row in _db(ctx).execute("SELECT id,request FROM workflow_approvals WHERE status='pending' ORDER BY created_at"):
        if not set(json.loads(row["request"])["scope"]) <= allowed:
            continue
        request = json.loads(row["request"])
        scope = ", ".join(companies.get(cid, cid) for cid in request["scope"])
        settings = request["settings"]
        details = "Product workflow" if request.get("kind") == "product" else "Scheduled reminder"
        if request.get("kind") == "product":
            details += f" · Business company: {companies.get(request['company'], request['company'])}"
        if settings:
            details = f"{settings['harness']} · {settings['model'] or 'default model'}"
        objective = f"{request['question']}\n\n{scope} · {details}"
        if settings.get("web"):
            objective += " · web research"
        if request["product"]:
            objective += f" · {request['product']}"
        if request.get("evidence_project"):
            objective += f"\nEvidence project {request['evidence_project']}"
        if schedule := request.get("schedule"):
            objective += f" · {schedule['name']} ({schedule['frequency']})"
        if (occurrence := request.get("occurrence")) and request.get("kind") != "product":
            objective += f"\nOccurrence: {occurrence}"
        items.append({"projectId": PROJECT, "project": "Workflow start", "taskId": row["id"], "title": request["name"],
                      "objective": objective, "work": [], "kind": "workflow_start"})
    return items


def _display_status(ctx, row) -> str:
    if row["status"] == "dispatching" and (row["claimed_at"] is None or row["claimed_at"] < ctx.now() - CLAIM_TIMEOUT):
        return "interrupted"
    return row["status"]


def activity(ctx, actor: str) -> list[dict]:
    allowed = dhi.allowed(ctx, actor)
    activity = []
    rows = _db(ctx).execute("""SELECT id,request,status,run_id,claimed_at FROM workflow_approvals
        WHERE status<>'pending' ORDER BY created_at DESC, rowid DESC""")
    for row in rows:
        request = json.loads(row["request"])
        if not set(request["scope"]) <= allowed:
            continue
        status = _display_status(ctx, row)
        activity.append({"id": row["id"], "title": request["name"], "status": status, "runId": row["run_id"]})
        if len(activity) == 50:
            break
    return activity


def standing(ctx, actor: str = "cli") -> list[dict]:
    rows = _db(ctx).execute("""SELECT id, request, mode, expires_at, COALESCE(grant_by,decided_by) AS decided_by FROM workflow_approvals a
        WHERE mode IN ('one_time','ai_decides') AND decided_at IS NOT NULL
        AND id=(SELECT id FROM workflow_approvals WHERE fingerprint=a.fingerprint AND decided_at IS NOT NULL
                ORDER BY decided_at DESC, rowid DESC LIMIT 1) ORDER BY decided_at DESC""")
    return [{"id": r["id"], "title": json.loads(r["request"])["name"], "question": json.loads(r["request"])["question"],
             "mode": r["mode"], "expiresOn": (datetime.fromtimestamp(r["expires_at"]) - timedelta(seconds=1)).date().isoformat() if r["expires_at"] else ""}
            for r in rows if _active_grant(ctx, r) and set(json.loads(r["request"])["scope"]) <= dhi.allowed(ctx, actor)]


def change_standing(ctx, actor: str, rid: str, mode: str, through: str = "") -> dict:
    if not is_director(ctx, actor):
        raise ChakraError("forbidden", "A director with Dhi access must decide.")
    if mode not in MODES:
        raise ChakraError("validation_failed", "Choose a valid standing approval mode.")
    expiry = _expiry(ctx, through) if mode != "ask_every_time" else None
    db = _db(ctx)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT fingerprint,mode,request FROM workflow_approvals WHERE id=? AND decided_at IS NOT NULL", (rid,)).fetchone()
        if row and not set(json.loads(row["request"])["scope"]) <= dhi.allowed(ctx, actor):
            raise ChakraError("forbidden", "You do not have access to the approved company scope.")
        latest = row and db.execute("SELECT id FROM workflow_approvals WHERE fingerprint=? AND decided_at IS NOT NULL ORDER BY decided_at DESC, rowid DESC LIMIT 1", (row["fingerprint"],)).fetchone()
        if not latest or latest["id"] != rid or row["mode"] not in {"ai_decides", "one_time"}:
            raise ChakraError("validation_failed", "That standing approval is no longer active.")
        # An edit applies to future starts and sends previously reused, unstarted requests back to review.
        db.execute("UPDATE workflow_approvals SET mode=?, expires_at=?, grant_by=? WHERE id=?",
                   (mode, expiry, actor, rid))
        db.execute("UPDATE workflow_approvals SET status='pending', decided_by=NULL WHERE fingerprint=? AND status IN ('queued','retrying') AND decided_at IS NULL", (row["fingerprint"],))
        dhi.log(ctx, actor, "workflow-start:change-standing", rid, mode)
    return {"approvalStatus": mode}


def stop_standing(ctx, actor: str, rid: str) -> dict:
    return change_standing(ctx, actor, rid, "ask_every_time")


def reconcile_dispatch(ctx, actor: str, rid: str) -> dict:
    if not is_director(ctx, actor):
        raise ChakraError("forbidden", "A director with Dhi access must decide.")
    db = _db(ctx)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM workflow_approvals WHERE id=?", (rid,)).fetchone()
        if not row:
            raise ChakraError("validation_failed", "That approval request was not found.")
        request = json.loads(row["request"])
        if not set(request["scope"]) <= dhi.allowed(ctx, actor):
            raise ChakraError("forbidden", "You do not have access to the requested company scope.")
        # If a run/dispatch record exists, recover to started; otherwise fail the stuck dispatch.
        db.execute("""UPDATE workflow_approvals AS a SET status='started',
            result=(SELECT json_extract(data,'$.result') FROM records WHERE kind='product_dispatches' AND is_deleted=0 AND id=a.id),
            run_id=(SELECT json_extract(data,'$.project_id') FROM records WHERE kind='product_dispatches' AND is_deleted=0 AND id=a.id)
            WHERE id=? AND status='dispatching' AND EXISTS (SELECT 1 FROM records WHERE kind='product_dispatches' AND is_deleted=0 AND id=a.id)""", (rid,))
        db.execute("""UPDATE workflow_approvals AS a SET status='started', run_id=(SELECT id FROM records
            WHERE kind='runs' AND is_deleted=0 AND json_extract(data,'$.approval_id')=a.id)
            WHERE id=? AND status='dispatching' AND EXISTS (SELECT 1 FROM records
            WHERE kind='runs' AND is_deleted=0 AND json_extract(data,'$.approval_id')=a.id)""", (rid,))
        row = db.execute("SELECT * FROM workflow_approvals WHERE id=?", (rid,)).fetchone()
        if row["status"] == "started":
            dhi.log(ctx, actor, "workflow-start:reconcile", rid, "started")
            return {"approvalStatus": "started"}
        if _display_status(ctx, row) != "interrupted":
            raise ChakraError("validation_failed", "Only an interrupted dispatch can be reconciled.")
        note = (row["note"] or "") + ("\n" if row["note"] else "") + "reconciled: no run record found"
        db.execute("UPDATE workflow_approvals SET status='failed', note=? WHERE id=? AND status='dispatching'", (note[:dhi.MAX_TEXT], rid))
        dhi.log(ctx, actor, "workflow-start:reconcile", rid, "failed")
    return {"approvalStatus": "failed"}


def decide(ctx, actor: str, rid: str, decision: str, mode: str, note: str, through: str = "") -> dict:
    if not is_director(ctx, actor):
        raise ChakraError("forbidden", "A director with Dhi access must decide.")
    if decision not in {"approve", "reject"} or mode not in MODES:
        raise ChakraError("validation_failed", "Choose a valid workflow decision and approval mode.")
    db = _db(ctx)
    with db:
        db.execute("BEGIN IMMEDIATE")
        pending = db.execute("SELECT request FROM workflow_approvals WHERE id=? AND status='pending'", (rid,)).fetchone()
        if pending and not set(json.loads(pending["request"])["scope"]) <= dhi.allowed(ctx, actor):
            raise ChakraError("forbidden", "You do not have access to the requested company scope.")
        status = "queued" if decision == "approve" else "rejected"
        expiry = _expiry(ctx, through) if decision == "approve" and mode != "ask_every_time" else None
        changed = db.execute("UPDATE workflow_approvals SET status=?, mode=?, decided_by=?, decided_at=?, note=?, expires_at=? WHERE id=? AND status='pending'",
                             (status, mode if decision == "approve" else "ask_every_time", actor, time.time(), note, expiry, rid)).rowcount
        if not changed:
            raise ChakraError("validation_failed", "nothing is waiting for a decision there (it may have been decided already)")
        row = db.execute("SELECT request FROM workflow_approvals WHERE id=?", (rid,)).fetchone()
        dhi.log(ctx, actor, f"workflow-start:{decision}", rid, mode if decision == "approve" else "")
    return {"title": json.loads(row["request"])["name"], "project": "Workflow start", "approvalStatus": status}


def _recover_runs(ctx, db) -> None:
    # The run and its request ID are persisted together, even if the worker stops before updating the ledger.
    if not db.execute("SELECT 1 FROM workflow_approvals WHERE status='dispatching' LIMIT 1").fetchone():
        return
    with db:
        db.execute("""UPDATE workflow_approvals AS a SET status='started',
            result=(SELECT json_extract(data,'$.result') FROM records WHERE kind='product_dispatches' AND is_deleted=0 AND id=a.id),
            run_id=(SELECT json_extract(data,'$.project_id') FROM records WHERE kind='product_dispatches' AND is_deleted=0 AND id=a.id)
            WHERE status='dispatching' AND EXISTS (SELECT 1 FROM records WHERE kind='product_dispatches' AND is_deleted=0 AND id=a.id)""")
        db.execute("""UPDATE workflow_approvals AS a SET status='started', run_id=(SELECT id FROM records
            WHERE kind='runs' AND is_deleted=0 AND json_extract(data,'$.approval_id')=a.id)
            WHERE status='dispatching' AND EXISTS (SELECT 1 FROM records
            WHERE kind='runs' AND is_deleted=0 AND json_extract(data,'$.approval_id')=a.id)""")


def dispatch(ctx, only: str = "") -> None:
    """`only`: one approval, leaving the other queued ones where they are."""
    from . import dhiproduct, dhirun

    db = _db(ctx)
    _recover_runs(ctx, db)
    now = ctx.now()
    with db:
        # Notification preparation is idempotent by occurrence key and recipient. Workflow creation can leave partial work.
        db.execute("""UPDATE workflow_approvals SET status=CASE WHEN attempts<? THEN 'retrying' ELSE 'failed' END, retry_at=?
            WHERE status='dispatching' AND claimed_at<? AND json_extract(request,'$.kind') IN ('reminder','service_notice')""",
                   (MAX_NOTICE_ATTEMPTS, now, now - CLAIM_TIMEOUT))
    for row in db.execute("""SELECT * FROM workflow_approvals WHERE status='queued'
        OR (status='retrying' AND retry_at<=?) ORDER BY created_at""", (now,)).fetchall():
        rid = row["id"]
        if only and rid != only:
            continue
        if harness.background() and json.loads(row["request"]).get("kind") not in {"reminder", "service_notice"}:
            continue  # approved work needs a model: it waits in the notifications
        with db:
            if not db.execute("""UPDATE workflow_approvals SET status='dispatching', claimed_at=?, attempts=attempts+1
                WHERE id=? AND status=? AND attempts=?""", (now, rid, row["status"], row["attempts"])).rowcount:
                continue
        payload = json.loads(row["request"])
        attempt = row["attempts"] + 1
        claim = (rid, attempt)
        run_id = None
        valid = False
        try:
            if row["decided_at"] is None:
                grant = db.execute("SELECT mode,COALESCE(grant_by,decided_by) AS decided_by,expires_at FROM workflow_approvals WHERE fingerprint=? AND decided_at IS NOT NULL ORDER BY decided_at DESC,rowid DESC LIMIT 1", (row["fingerprint"],)).fetchone()
                if not _active_grant(ctx, grant) or grant["mode"] not in {"ai_decides", "one_time"} or grant["decided_by"] != row["decided_by"]:
                    with db:
                        db.execute("UPDATE workflow_approvals SET status='pending', decided_by=NULL WHERE id=? AND attempts=? AND status='dispatching'", claim)
                    continue
            if not is_director(ctx, row["decided_by"]):
                raise ChakraError("validation_failed", "The approval or workflow definition is no longer valid. Request approval again.")
            if not set(payload["scope"]) <= dhi.allowed(ctx, row["decided_by"]):
                raise ChakraError("forbidden", "The director no longer has access to the requested company scope.")
            if schedule := payload.get("schedule"):
                if _schedule_revision(dhi.get(ctx, "schedules", schedule["id"])) != schedule:
                    raise ChakraError("validation_failed", "The schedule was changed or paused. Request approval again.")
            if payload.get("kind") == "service_notice":
                from datetime import datetime

                if not payload["occurrence"].startswith(datetime.fromtimestamp(ctx.now()).date().isoformat()):
                    with db:
                        db.execute("UPDATE workflow_approvals SET status='expired' WHERE id=? AND attempts=? AND status='dispatching'", claim)
                    continue
            if payload.get("kind") in {"reminder", "service_notice"}:
                valid = True
                if payload["kind"] == "service_notice":
                    from . import dhitelegram

                    dhitelegram.dispatch_service_notice(ctx, payload)
                else:
                    dhi.notify_all(ctx, f"approved-reminder:{rid}", payload["question"], payload["scope"])
                with db:
                    db.execute("UPDATE workflow_approvals SET status='started' WHERE id=? AND attempts=? AND status='dispatching'", claim)
                continue
            s = studio.studio_ctx(ctx)
            if payload.get("kind") == "product":
                product_ctx, req = dhiproduct.prepare(s, payload, row["fingerprint"])
                valid = True
                result = dhiproduct.start(product_ctx, req, payload, rid)
                with db:
                    db.execute("UPDATE workflow_approvals SET status='started', result=?, run_id=? WHERE id=? AND attempts=? AND status='dispatching'",
                               (json.dumps(result), result.get("projectId"), *claim))
                continue
            wf = studio._get(s, "workflows", payload["workflow"], "workflow")
            if wf["app"] != "dhi" or wf["status"] != "active" or _fingerprint(ctx, wf, payload) != row["fingerprint"]:
                raise ChakraError("validation_failed", "The workflow definition changed. Request approval again.")
            if payload.get("evidence_project"):
                from . import dhievidence

                dhievidence.project_for(s, payload["evidence_project"], payload["scope"], row["decided_by"])
            valid = True
            run = dhirun.start(s, payload["settings"] | {"evidence_project": payload.get("evidence_project", "")}, wf, payload["question"], payload["scope"], row["decided_by"], payload["product"], approval_id=rid)
            run_id = run["id"]
            with db:
                db.execute("UPDATE workflow_approvals SET status='started', run_id=? WHERE id=?", (run_id, rid))
            dhirun.advance(ctx, run_id, {})
            break  # one run a round: between runs the bot sends what waits for the owner and reads their taps
        except Exception as exc:
            with db:
                if run_id is None:
                    retry = valid and payload.get("kind") in {"reminder", "service_notice"} and not isinstance(exc, ChakraError) and attempt < MAX_NOTICE_ATTEMPTS
                    status = "retrying" if retry else ("failed" if valid else "stale")
                    db.execute("""UPDATE workflow_approvals SET status=?, retry_at=? WHERE id=? AND attempts=? AND status='dispatching'""",
                               (status, ctx.now() + 60 * attempt if retry else None, *claim))
                dhi.log(ctx, "scheduler", "workflow-dispatch-failed", rid, getattr(exc, "code", type(exc).__name__))
