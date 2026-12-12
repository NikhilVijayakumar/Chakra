"""What HR would look at, found in the data (Dhi only). Dhi reads; every fix is a person's decision through the usual proposals.

People (Dharma): who is not fully set up, attendance that is missing or contradicts the timesheet, and timesheets that look wrong.
AI employees (Riddhi): roles and templates with no skill, open work nobody is assigned to, feedback not yet acted on, and where the hours went.
Attendance keys are data: a key whose description says leave, absent or loss of pay is time away; any other key is a working day.
"""
from __future__ import annotations

import calendar
import json
from collections import defaultdict
from datetime import date

from . import dhi, graph_analysis, handover, studio, writes
from . import db as dbm
from .errors import ChakraError

AWAY = ("leave", "absent", "loss of pay")
LONG_DAY_H = 12.0  # hours one person logs in a day before it is flagged
DEFAULT_APPS = ("Chakra", "Rita")  # every employee needs these; any other app is asked for
SHOW = 5  # days or items named per person; the rest are counted


def _live(db, table: str, where: str = "", args: tuple = ()) -> list:
    return db.execute(f"SELECT * FROM {table} WHERE is_deleted=0" + (f" AND {where}" if where else ""), args).fetchall()


def _month(req: dict) -> tuple[int, int]:
    y, m = str(req.get("month") or date.today().isoformat()[:7]).split("-")[:2]
    return int(y), int(m)


def _hours(db, year: int, month: int) -> dict[tuple[str, str], float]:
    """Hours logged per (employee, day) in the month, over every project's TimeLog."""
    out: dict[tuple[str, str], float] = defaultdict(float)
    for r in db.execute("SELECT data FROM project_rows WHERE tab='TimeLog' AND is_deleted=0"):
        t = json.loads(r["data"])
        if str(t.get("date", "")).startswith(f"{year}-{month:02d}"):
            try:
                out[(t["employee_id"], t["date"])] += float(t.get("hours") or 0)
            except ValueError:
                pass
    return out


def people(cctx, year: int, month: int, today: date) -> dict:
    db = cctx.db
    keys = {r["short_key"]: r["full_description"].lower() for r in _live(db, "c_attendance_keys")}
    away = {k for k, d in keys.items() if any(w in d for w in AWAY)}
    holidays = {r["date"] for r in _live(db, "c_holidays")}
    marks = {(r["employee_id"], r["day"]): r["key"] for r in db.execute("SELECT employee_id, day, key FROM attendance WHERE year=? AND month=?", (year, month))}
    hours = _hours(db, year, month)
    last = min(calendar.monthrange(year, month)[1], today.day if (year, month) == (today.year, today.month) else 99)
    days = [d for d in range(1, last + 1) if date(year, month, d).weekday() < 5 and date(year, month, d).isoformat() not in holidays]
    has = lambda table, col, e: bool(db.execute(f"SELECT 1 FROM {table} WHERE {col}=? AND is_deleted=0 LIMIT 1", (e,)).fetchone())  # noqa: E731
    out = []
    for e in _live(db, "c_employees", "status='active'"):
        who = e["id"]
        gaps = [g for g, ok in (("department", e["department_id"]), ("designation", e["designation_id"]), ("team", has("c_employee_teams", "employee_id", who)),
                                ("app access", has("c_app_employees", "employee_id", who)), ("project", has("c_project_members", "employee_id", who))) if not ok]
        missing = [d for d in days if (who, d) not in marks]
        contradiction = [d for d in days if marks.get((who, d)) in away and hours.get((who, date(year, month, d).isoformat()), 0) > 0]
        unlogged = [d for d in days if (who, d) in marks and marks[(who, d)] not in away and not hours.get((who, date(year, month, d).isoformat()))]
        long_days = sorted(int(day[8:]) for (emp, day), h in hours.items() if emp == who and h > LONG_DAY_H)
        total = round(sum(h for (emp, _), h in hours.items() if emp == who), 2)
        out.append({"id": who, "name": e["name"], "setup": gaps, "noAttendance": len(missing), "noAttendanceDays": missing[:SHOW],
                    "awayButLogged": contradiction[:SHOW], "presentNoHours": len(unlogged), "longDays": long_days[:SHOW], "hours": total})
    return {"month": f"{year}-{month:02d}", "workdays": len(days), "people": out,
            "findings": sum(bool(p["setup"]) + bool(p["noAttendance"]) + bool(p["awayButLogged"]) + bool(p["longDays"]) for p in out)}


def workforce(ctx, year: int, month: int) -> dict:
    sdb = studio.studio_db(ctx)
    open_unassigned, hours = [], defaultdict(float)
    for p in sdb.execute("SELECT id, name FROM c_studio_projects WHERE is_deleted=0 AND status='active'").fetchall():
        rows = [json.loads(r["data"]) for r in sdb.execute("SELECT data FROM project_rows WHERE project_id=? AND tab='Backlog' AND is_deleted=0", (p["id"],))]
        n = sum(1 for t in rows if t.get("status") != "done" and not t.get("assignee_id"))
        if n:
            open_unassigned.append({"project": p["name"], "tasks": n})
        for r in sdb.execute("SELECT data FROM project_rows WHERE project_id=? AND tab='TimeLog' AND is_deleted=0", (p["id"],)):
            t = json.loads(r["data"])
            if str(t.get("date", "")).startswith(f"{year}-{month:02d}") and str(t.get("employee_id", "")).startswith("VE"):
                hours[t["employee_id"]] += float(t.get("hours") or 0)
    names = {r["id"]: r["name"] for r in sdb.execute("SELECT id, name FROM c_virtual_employees WHERE is_deleted=0")}
    feedback: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in sdb.execute("SELECT source, status FROM c_feedback WHERE is_deleted=0"):
        feedback[r["source"] or "?"][r["status"] or "?"] += 1
    fit = [{"name": a["name"], "count": a.get("value", len(a["items"])), "examples": [i.get("label") or i["id"] for i in a["items"][:3]]}
           for a in graph_analysis.run(ctx, {"group": "fit", "scope": "company"})["analyses"]]
    return {"unassigned": sorted(open_unassigned, key=lambda x: -x["tasks"]), "fit": fit, "feedback": {k: dict(v) for k, v in feedback.items()},
            "hours": [{"id": i, "name": names.get(i, i), "hours": round(h, 2)} for i, h in sorted(hours.items(), key=lambda x: -x[1])[:10]]}


def hr(ctx, req: dict) -> dict:
    dhi.actor_of(ctx, req)
    _, cctx = handover._ctxs(ctx)
    y, m = _month(req)
    return {"human": people(cctx, y, m, date.today()), "ai": workforce(ctx, y, m)}


def gaps(ctx, req: dict) -> dict:
    """The roles and task templates that have no skill, and the skills there are to give them (Dhi only)."""
    dhi.actor_of(ctx, req)
    sctx = studio.studio_ctx(ctx)
    active = lambda r: str(r.get("status", "")).lower() in ("active", "")  # noqa: E731
    return {"roles": [{"id": r["id"], "name": r["name"]} for r in studio._rows(sctx, "role_templates") if active(r) and not r["skill_ids"]],
            "templates": [{"id": r["id"], "name": r["title"]} for r in studio._rows(sctx, "task_templates") if active(r) and not r["skill_ids"]],
            "skills": [{"id": r["id"], "name": r["name"], "description": r["description"]} for r in studio._rows(sctx, "skills") if active(r)]}


def onboard(ctx, req: dict) -> dict:
    """`{employeeId, apps?}`: a person gives an active employee access to Chakra and Rita and to the other apps named. Attendance follows: Rita lists every active employee."""
    actor = dhi.actor_of(ctx, req, human=True)
    _, cctx = handover._ctxs(ctx)
    who = str(req.get("employeeId") or "")
    if not any(e["id"] == who and str(e.get("status", "")).lower() == "active" for e in dbm.effective_rows(cctx.db, cctx.registry.get("employees"))):
        raise ChakraError("not_found", f"no active employee '{who}'")
    apps = {a["name"].strip().lower(): a for a in dbm.effective_rows(cctx.db, cctx.registry.get("apps")) if str(a.get("status", "")).lower() == "active"}
    content = cctx.registry.get("app_employees")
    have = {r["app_id"] for r in dbm.effective_rows(cctx.db, content, {"employee_id": who}) if str(r.get("status", "")).lower() == "active"}
    given = []
    for name in dict.fromkeys([*DEFAULT_APPS, *map(str, req.get("apps") or [])]):
        app = apps.get(name.strip().lower())
        if not app:
            raise ChakraError("validation_failed", f"no active app '{name}'")
        if app["id"] not in have:
            writes.store(cctx, content, {"employee_id": who, "app_id": app["id"], "status": "active"})
            given.append(app["name"])
    dhi.log(ctx, actor, "onboard", f"employee/{who}", ", ".join(given) or "nothing new")
    dhi.db(ctx).commit()
    return {"employeeId": who, "given": given}


COMMANDS = {("dhi", "hr"): hr, ("dhi", "hr-gaps"): gaps, ("dhi", "onboard"): onboard}
