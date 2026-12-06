"""Riddhi's data: the same operations, answered from the virtual workforce instead of the company.

The tools inside Riddhi (Rita, Mula, Arpana, Yojana, Kaala) are the same builds as Dharma's and call the same operations. The host puts
`dataSource: virtual` on every call; from then on the operations that carry master data and project work are answered
from the studio database (`dharma.sqlite`), never from the company's:

    employees      <- virtual employees (no e-mail, no password: they never sign in)
    departments    <- the app's feature areas: `kathasutra-plot`, `kathasutra-comics` ...
    designations   <- the role the employee has
    teams          <- the divisions: `kathasutra-plot-action-crime-thriller` ...
    employee_teams <- who is in which division
    app_teams      <- each team may use the app it works on (the app and its id come from the company's App tab)
    apps, config   <- the company's, read only (the one shared master data)
    projects, project_members <- the studio's projects and members
    attendance keys, holidays, leaves, attendance: not applicable to AI employees (empty)

Projects, roles, sprints, tasks, time and reports run the project rules in the studio space. Everything here is read only except
the project rules themselves; people are hired and changed in the studio (Samanvaya, HR), not in the master-data tools.
"""
from __future__ import annotations

import dataclasses
import re
from datetime import date

from . import appfeatures, db as dbm, studio, studioprojects
from .errors import ChakraError

SOURCE = "virtual"
PROJECT_GROUPS = ("project", "role", "sprint", "task", "time", "report")
NOT_APPLICABLE = ("app_employees", "attendance_keys", "holidays", "leaves")
READ_ONLY = "Virtual employees are managed in Samanvaya and the studio, not in this tool."


def on(req: dict) -> bool:
    """The host marks the calls of a page inside Riddhi (`dataSource` in the request is set by the host, never taken from the page)."""
    return req.get("dataSource") == SOURCE


def vctx(ctx):
    """The studio database as `db` (the company's stays `cdb`), the studio's project rules, every studio visible."""
    if ctx.cdb is None:
        ctx = dataclasses.replace(ctx, db=studio.studio_db(ctx), cdb=ctx.db)
    return dataclasses.replace(ctx, space=studioprojects.STUDIO, scope=None)


def slug(*parts) -> str:
    return "-".join(s for s in (re.sub(r"[^a-z0-9]+", "-", str(p).lower()).strip("-") for p in parts) if s)


def _bits(ctx) -> dict:
    vc = vctx(ctx)
    rows = lambda cid: studio._rows(vc, cid)  # noqa: E731
    return {"emps": rows("virtual_employees"), "roles": rows("role_templates"), "divs": rows("divisions"), "packs": {g["id"]: g["name"] for g in rows("genre_packs")}, "rows": rows}


def _department(e: dict) -> str:
    return slug(e["app"], e["section"] or "studio")


def _team_name(b: dict, d: dict) -> str:
    owner = next((e for e in b["emps"] if e["division_id"] == d["id"] and e["level"] == "owner"), None)
    return slug(d["app"], owner["section"] if owner else "", b["packs"].get(d["genre_pack_id"], d["name"]))


def rows_of(ctx, cid: str) -> list[dict]:
    """The rows of a company content as the virtual workforce has them."""
    company = ctx.cdb if ctx.cdb is not None else ctx.db
    if cid in ("apps", "config"):
        return dbm.effective_rows(company, ctx.registry.get(cid))
    if cid in NOT_APPLICABLE:
        return []
    b = _bits(ctx)
    active = lambda s: "active" if s == "active" else "inactive"  # noqa: E731
    if cid == "employees":
        return [{"id": e["id"], "name": e["name"], "email": "", "password_hash": "", "department_id": _department(e), "designation_id": e["role_template_id"], "status": active(e["status"])} for e in b["emps"]]
    if cid == "departments":
        names = dict.fromkeys(_department(e) for e in b["emps"])
        return [{"id": n, "name": n, "status": "active"} for n in names]
    if cid == "designations":
        return [{"id": r["id"], "name": r["name"], "status": active(r["status"])} for r in b["roles"]]
    if cid == "teams":
        return [{"id": d["id"], "name": _team_name(b, d), "status": active(d["status"])} for d in b["divs"]]
    if cid == "employee_teams":
        return [{"id": f"{e['id']}-{e['division_id']}", "employee_id": e["id"], "team_id": e["division_id"], "status": active(e["status"])} for e in b["emps"] if e["division_id"]]
    if cid == "app_teams":
        by_slug = {str(a["name"]).replace(" ", "").lower(): a["id"] for a in dbm.effective_rows(company, ctx.registry.get("apps")) if a["status"] == "active"}
        return [{"app_id": by_slug[d["app"]], "team_id": d["id"], "status": active(d["status"])} for d in b["divs"] if d["app"] in by_slug]
    if cid == "projects":
        return [{"id": p["id"], "name": p["name"], "spreadsheet_id": "", "folder_id": "", "creator_id": p["creator_id"], "status": p["status"], "reason": p["reason"], "comment": p["comment"]} for p in b["rows"]("studio_projects")]
    if cid == "project_members":
        return b["rows"]("studio_project_members")
    raise ChakraError("not_applicable", f"'{cid}' has no virtual counterpart")


def _content(fn, command: str):
    def run(ctx, req: dict):
        if not on(req):
            return fn(ctx, req)
        appfeatures.need_enabled(ctx, req)
        if command != "get":
            raise ChakraError("virtual_read_only", READ_ONLY)
        content = ctx.registry.get(req.get("content") if isinstance(req.get("content"), str) else "")
        if not content.feature or content.feature not in appfeatures.info(ctx, {"appId": req["appId"]})["features"]:
            raise ChakraError("feature_denied", f"app '{req['appId']}' may not read '{content.id}'")
        where = req.get("where")
        if where is not None and not isinstance(where, dict):
            raise ChakraError("invalid_request", "where must be an object")
        rows = [{k: v for k, v in r.items() if k not in content.hidden} for r in rows_of(ctx, content.id)]
        return {"rows": [r for r in rows if all(str(r.get(k)) == str(v) for k, v in (where or {}).items() if k in content.columns)]}
    return run


def _project(fn, key: tuple[str, str]):
    def run(ctx, req: dict):
        if not on(req):
            return fn(ctx, req)
        if key == ("project", "create"):
            raise ChakraError("virtual_start_from_division", "A virtual project starts from a division: use Start project in Samanvaya.")
        if key in (("project", "prepare"), ("project", "sync")):  # no workbook to prepare or push: every tab is in the studio database
            return {"prepared": True, "synced": 0, "skipped": True}
        return fn(vctx(ctx), req)
    return run


def _attendance(fn, command: str):
    def run(ctx, req: dict):
        if not on(req):
            return fn(ctx, req)
        appfeatures.need_enabled(ctx, req)
        year = req.get("year") if isinstance(req.get("year"), int) else date.today().year
        if command == "get":
            return {"cells": [], "dirty": 0}
        if command == "status":
            return {"year": year, "configured": False, "spreadsheetId": None, "reachable": False, "missing": [], "dirty": 0}
        if command in ("sync", "init-year"):
            return {"year": year, "pushed": 0, "months": 0, "errors": [], "pendingLeft": 0, "skipped": True, "created": [], "spreadsheetId": None, "createdSheet": False}
        raise ChakraError("not_applicable", "AI employees have no attendance.")
    return run


def _quarantine(fn, command: str):
    def run(ctx, req: dict):
        if not on(req):
            return fn(ctx, req)
        if command == "list":
            return {"entries": []}
        if command == "count":
            return {"count": 0}
        raise ChakraError("not_applicable", "There is no company data to repair in the virtual workforce.")
    return run


def wrap(key: tuple[str, str], fn):
    """A command as it answers when the session's data source is virtual; unchanged otherwise."""
    group, command = key
    if group in PROJECT_GROUPS:
        return _project(fn, key)
    if group == "content":
        return _content(fn, command)
    if group == "attendance":
        return _attendance(fn, command)
    if group == "quarantine":
        return _quarantine(fn, command)
    return fn
