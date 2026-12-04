"""Yearly attendance spreadsheets (Rita): one spreadsheet per year, one tab per month.

Tab layout: header `Employee, Mon 1 .. Wed 31`; one row per employee id; a cell holds an attendance key
(`short_key` of the attendance_keys content). The cache keeps one row per employee/day. Pull never overwrites
a cell edited locally and not yet pushed; push sends dirty cells then clears their flag.
"""
from __future__ import annotations

import calendar
import json
from datetime import date

from . import appfeatures
from . import sync as sync_mod
from . import db as dbm
from .errors import ChakraError

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FEATURE = "attendance"


def _year(req: dict) -> int:
    y = req.get("year")
    if not isinstance(y, int) or isinstance(y, bool) or not 1970 <= y <= 2200:
        raise ChakraError("invalid_request", "year must be a whole number")
    return y


def _map(ctx) -> dict:
    v = ctx.settings.get("attendance_sheets") or {}
    try:
        v = json.loads(v) if isinstance(v, str) else v
    except ValueError:
        v = {}
    return v if isinstance(v, dict) else {}


def _sheet_id(ctx, year: int) -> str:
    sid = _map(ctx).get(str(year))
    if not sid:
        raise ChakraError("config_missing", f"no attendance spreadsheet is set for {year}")
    return sid


def _allowed(ctx, req: dict) -> None:
    app_id = appfeatures._need(req, "appId")[0]
    if FEATURE not in appfeatures.info(ctx, {"appId": app_id})["features"]:
        raise ChakraError("feature_denied", f"app '{app_id}' may not use attendance")


def _header(year: int, month: int) -> list[str]:
    n = calendar.monthrange(year, month)[1]
    return ["Employee", *[f"{date(year, month, d):%a} {d}" for d in range(1, n + 1)]]


def get(ctx, req: dict) -> dict:
    _allowed(ctx, req)
    year = _year(req)
    sql, args = "SELECT employee_id, month, day, key FROM attendance WHERE year=? AND key<>''", [year]
    if req.get("month") is not None:
        sql, args = sql + " AND month=?", [*args, req["month"]]
    if isinstance(req.get("employeeId"), str):
        sql, args = sql + " AND employee_id=?", [*args, req["employeeId"]]
    cells = [{"employeeId": r[0], "year": year, "month": r[1], "day": r[2], "key": r[3]}
             for r in ctx.db.execute(sql + " ORDER BY month, day, employee_id", args)]
    dirty = ctx.db.execute("SELECT COUNT(*) FROM attendance WHERE year=? AND is_dirty=1", (year,)).fetchone()[0]
    return {"cells": cells, "dirty": dirty}


def set_(ctx, req: dict) -> dict:
    _allowed(ctx, req)
    emp, day, key = req.get("employeeId"), req.get("date"), req.get("key")
    if not isinstance(emp, str) or not isinstance(day, str) or not isinstance(key, str):
        raise ChakraError("invalid_request", "employeeId, date and key are required")
    try:
        d = date.fromisoformat(day)
    except ValueError:
        raise ChakraError("validation_failed", "date must be YYYY-MM-DD") from None
    if not any(r["id"] == emp for r in dbm.effective_rows(ctx.db, ctx.registry.get("employees"))):
        raise ChakraError("validation_failed", f"employee '{emp}' does not exist")
    if key and not any(r["short_key"] == key for r in dbm.effective_rows(ctx.db, ctx.registry.get("attendance_keys"))):
        raise ChakraError("validation_failed", f"attendance key '{key}' does not exist")
    ctx.db.execute("INSERT OR REPLACE INTO attendance (employee_id, year, month, day, key, sync, is_dirty) VALUES (?,?,?,?,?,?,1)",
                   (emp, d.year, d.month, d.day, key, int(ctx.now())))
    ctx.db.commit()
    return {"employeeId": emp, "date": d.isoformat(), "key": key}


def _push(ctx, sid: str, year: int) -> int:
    pushed = 0
    for month in range(1, 13):
        dirty = ctx.db.execute("SELECT * FROM attendance WHERE year=? AND month=? AND is_dirty=1", (year, month)).fetchall()
        if not dirty:
            continue
        tab = MONTHS[month - 1]
        rows = ctx.sheets.read(sid, tab) or [_header(year, month)]
        width = len(_header(year, month))
        at = {r[0].strip(): i for i, r in enumerate(rows) if i and r and r[0].strip()}
        updates, appends = {}, []
        for emp in sorted({c["employee_id"] for c in dirty}):
            base = list(rows[at[emp]]) if emp in at else [emp]
            row = (base + [""] * width)[:max(width, len(base))]
            for c in dirty:
                if c["employee_id"] == emp:
                    row[c["day"]] = c["key"]
            (updates.__setitem__(at[emp], row) if emp in at else appends.append(row))
        ctx.sheets.update_rows(sid, tab, updates)
        ctx.sheets.append_rows(sid, tab, appends)
        ctx.db.executemany("UPDATE attendance SET is_dirty=0 WHERE employee_id=? AND year=? AND month=? AND day=?",
                           [(c["employee_id"], year, month, c["day"]) for c in dirty])
        ctx.db.commit()
        pushed += len(dirty)
    return pushed


def _pull(ctx, sid: str, year: int, month: int) -> int:
    rows = ctx.sheets.read(sid, MONTHS[month - 1])
    n = calendar.monthrange(year, month)[1]
    cells = [(r[0].strip(), year, month, d, r[d].strip(), int(ctx.now()))
             for r in rows[1:] if r and r[0].strip() for d in range(1, min(n, len(r) - 1) + 1) if r[d].strip()]
    with ctx.db:  # all-or-nothing per month; locally edited cells survive
        ctx.db.execute("DELETE FROM attendance WHERE year=? AND month=? AND is_dirty=0", (year, month))
        ctx.db.executemany("INSERT OR IGNORE INTO attendance (employee_id, year, month, day, key, sync, is_dirty) VALUES (?,?,?,?,?,?,0)", cells)
    return len(cells)


def sync(ctx, req: dict) -> dict:
    _allowed(ctx, req)
    year = _year(req)
    sid = _sheet_id(ctx, year)
    if not ctx.db.execute("SELECT 1 FROM attendance WHERE year=? AND is_dirty=1", (year,)).fetchone() and sync_mod.fresh(ctx, [f"attendance:{year}"], req.get("maxAgeSeconds")):
        return {"year": year, "pushed": 0, "months": 0, "errors": [], "pendingLeft": 0, "skipped": True}  # fresh and nothing to push
    pushed = _push(ctx, sid, year)
    months, errors = 0, []
    for month in range(1, 13):
        try:
            _pull(ctx, sid, year, month)
            months += 1
        except ChakraError as e:
            errors.append({"month": month, "message": e.message})
    left = ctx.db.execute("SELECT COUNT(*) FROM attendance WHERE year=? AND is_dirty=1", (year,)).fetchone()[0]
    if not errors:  # remembered so an automatic sync can skip while this is fresh
        ctx.db.execute("INSERT OR REPLACE INTO sync_meta VALUES (?,?,?,NULL)", (f"attendance:{year}", ctx.now(), months))
        ctx.db.commit()
    return {"year": year, "pushed": pushed, "months": months, "errors": errors, "pendingLeft": left}


def status(ctx, req: dict) -> dict:
    """Is the year's attendance spreadsheet set, reachable, and complete (every month tab present)?"""
    _allowed(ctx, req)
    year = _year(req)
    sid = _map(ctx).get(str(year))
    dirty = ctx.db.execute("SELECT COUNT(*) FROM attendance WHERE year=? AND is_dirty=1", (year,)).fetchone()[0]
    if not sid:
        return {"year": year, "configured": False, "spreadsheetId": None, "reachable": False, "missing": MONTHS, "dirty": dirty}
    if req.get("check") is False:  # cheap: is a year set at all? (no Sheets call, so reachability and tabs are unknown)
        return {"year": year, "configured": True, "spreadsheetId": sid, "reachable": None, "missing": [], "dirty": dirty}
    try:
        have = set(ctx.sheets.tab_names(sid))
    except ChakraError as e:
        return {"year": year, "configured": True, "spreadsheetId": sid, "reachable": False, "missing": [], "dirty": dirty, "error": e.message}
    return {"year": year, "configured": True, "spreadsheetId": sid, "reachable": True, "missing": [m for m in MONTHS if m not in have], "dirty": dirty}


def init_year(ctx, req: dict) -> dict:
    """Point a year at a spreadsheet and create any missing month tab with its header and employee rows.
    With `create: true` and no spreadsheet yet, Chakra first creates the spreadsheet and shares it with `shareWith`."""
    _allowed(ctx, req)
    year = _year(req)
    sid = req.get("spreadsheetId") or _map(ctx).get(str(year))
    created_sheet = False
    if (not isinstance(sid, str) or not sid) and req.get("create") is True:
        ctx.drive.require()  # the service account has no storage: the file is created as a connected person, then shared with it
        sid = ctx.drive.create_spreadsheet(f"Attendance {year}", ctx.drive.root_folder())
        created_sheet = True
        emails = [e.strip() for e in req.get("shareWith") or [] if isinstance(e, str) and "@" in e]
        ctx.drive.share(sid, [ctx.sheets.service_email(), *emails])
        ctx.settings.set("attendance_sheets", {**_map(ctx), str(year): sid})  # remember it before the tabs, so a retry reuses it
    if not isinstance(sid, str) or not sid:
        raise ChakraError("invalid_request", "spreadsheetId is required for a year that is not set (or pass create: true)")
    people = [r["id"] for r in dbm.effective_rows(ctx.db, ctx.registry.get("employees"))
              if str(r.get("status", "")).lower() == "active"]
    created = []
    for month in range(1, 13):
        if ctx.sheets.ensure_tab(sid, MONTHS[month - 1], _header(year, month)):
            ctx.sheets.append_rows(sid, MONTHS[month - 1], [[p] for p in people])
            created.append(MONTHS[month - 1])
    ctx.settings.set("attendance_sheets", {**_map(ctx), str(year): sid})
    return {"year": year, "created": created, "spreadsheetId": sid, "createdSheet": created_sheet}
