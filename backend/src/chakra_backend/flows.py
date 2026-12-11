"""The organisation's own workflows: who does what, among people.

One workflow belongs to a Dharma app or to a project (the ones managed in Yojana) and is a list of steps, each given to an
employee. Kept in the company database; AI employees and their workflows are Riddhi's and never appear here.
"""
from __future__ import annotations

import json
import uuid

from . import appfeatures, db as dbm, studio
from .errors import ChakraError

KINDS = ("app", "project")


def _actor(ctx, req: dict) -> str:
    if req.get("dataSource") == "virtual":
        raise ChakraError("forbidden", "these are the organisation's workflows; Riddhi's are the AI employees'")
    if req.get("appId"):
        appfeatures.need_enabled(ctx, req)
    who = str(req.get("actorId") or "")
    if who not in {p["id"] for p in _people(ctx)}:
        raise ChakraError("forbidden", "a signed-in employee manages the organisation's workflows")
    return who


def _rows(ctx, content: str) -> list[dict]:
    return dbm.effective_rows(ctx.db, ctx.registry.get(content))


def _people(ctx) -> list[dict]:
    return [{"id": r["id"], "name": r["name"]} for r in _rows(ctx, "employees") if str(r["status"]).strip().lower() == "active"]


def _targets(ctx) -> dict[str, list[dict]]:
    apps = [{"id": r["id"], "name": r["name"]} for r in _rows(ctx, "apps")
            if r["status"] == "active" and str(r["name"]).replace(" ", "").lower() in studio.DHARMA_APPS and str(r["name"]).lower() != "chakra"]
    return {"app": apps, "project": [{"id": r["id"], "name": r["name"]} for r in _rows(ctx, "projects")]}


def targets(ctx, req: dict) -> dict:
    _actor(ctx, req)
    found = _targets(ctx)
    return {"apps": found["app"], "projects": found["project"], "people": _people(ctx)}


def _out(row) -> dict:
    return {"id": row["id"], "name": row["name"], "kind": row["target_kind"], "targetId": row["target_id"],
            "description": row["description"], "steps": json.loads(row["steps"])}


def list_(ctx, req: dict) -> dict:
    _actor(ctx, req)
    rows = ctx.db.execute("SELECT * FROM human_workflow WHERE target_kind=? AND target_id=? ORDER BY name", (str(req.get("kind")), str(req.get("targetId"))))
    return {"items": [_out(r) for r in rows]}


def _text(value, what: str, limit: int, required: bool = False) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if required and not text:
        raise ChakraError("validation_failed", f"{what} is required")
    if len(text) > limit:
        raise ChakraError("validation_failed", f"{what} is too long")
    return text


def save(ctx, req: dict) -> dict:
    who = _actor(ctx, req)
    kind, target = req.get("kind"), str(req.get("targetId") or "")
    if kind not in KINDS or target not in {t["id"] for t in _targets(ctx)[kind]}:
        raise ChakraError("validation_failed", "choose a Dharma app or a project")
    steps = req.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
        raise ChakraError("validation_failed", "a workflow has 1 to 100 steps")
    people = {p["id"] for p in _people(ctx)}
    clean = []
    for n, s in enumerate(steps, 1):
        s = s if isinstance(s, dict) else {}
        employee = str(s.get("employeeId") or "")
        if employee and employee not in people:
            raise ChakraError("validation_failed", f"step {n}: not an active employee")
        clean.append({"title": _text(s.get("title"), f"step {n}: what is done", 200, True), "employeeId": employee, "note": _text(s.get("note"), f"step {n}: note", 2000)})
    rid = str(req.get("id") or "")
    if rid and not ctx.db.execute("SELECT 1 FROM human_workflow WHERE id=?", (rid,)).fetchone():
        raise ChakraError("not_found", "no such workflow")
    rid = rid or f"HWF-{uuid.uuid4().hex[:8]}"
    ctx.db.execute("INSERT OR REPLACE INTO human_workflow VALUES (?,?,?,?,?,?,?,?)",
                   (rid, _text(req.get("name"), "name", 200, True), kind, target, _text(req.get("description"), "description", 4000), json.dumps(clean), who, ctx.now()))
    ctx.db.commit()
    return {"workflow": _out(ctx.db.execute("SELECT * FROM human_workflow WHERE id=?", (rid,)).fetchone())}


def delete(ctx, req: dict) -> dict:
    _actor(ctx, req)
    done = ctx.db.execute("DELETE FROM human_workflow WHERE id=?", (str(req.get("id") or ""),)).rowcount
    ctx.db.commit()
    if not done:
        raise ChakraError("not_found", "no such workflow")
    return {"deleted": True}


COMMANDS = {("flow", "targets"): targets, ("flow", "list"): list_, ("flow", "save"): save, ("flow", "delete"): delete}
