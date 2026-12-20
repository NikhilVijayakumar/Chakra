"""Projects, sprints, tasks and time logs (Yojana plans, Kaala works).

The master sheet lists projects (content `projects`); each project has its own spreadsheet with tabs Roles, Members,
Sprints, Backlog, Archive and TimeLog. Rows are cached in `project_rows` (a row's columns as JSON) and edited
offline-first: a change is a dirty row, `project.sync` pushes dirty rows (Archive before Backlog) then pulls.
Who is in a project (product owner flag, allocation %, status) lives in the master sheet (content `project_members`), so
"my projects" needs no project sheet; the project's own `Members` tab only holds each person's role.
A *manager* is the project's creator or a member flagged product owner; members add tasks and log their own time.
A project is `active` or `inactive` (reason: completed, on_hold or abandoned, plus a comment); an inactive one is read-only.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from . import appfeatures, localmode, policy, writes
from . import db as dbm
from . import sync as sync_mod
from .errors import ChakraError

FEATURE = "projects"
BACKLOG = ["id", "title", "description", "role_id", "assignee_id", "estimate_h", "priority", "sprint_id", "status", "created_by", "created_at",
           "progress", "blocker_reason", "blocker_kind", "review_ready", "review_done", "link_ref", "review_sheet"]  # review_sheet: the questionnaire this task is reviewed with (a policy row name, set by the workflow step); the five before it: the app-to-Dhi contract; link_ref is the other suite's opaque task id
TABS = {
    "Roles": ["id", "name", "actions"],  # actions: what the role allows, `;`-separated (policy.ACTIONS); empty means a reviewer
    "Members": ["employee_id", "role_id"],
    "Sprints": ["id", "name", "start", "end", "goal", "status"],
    "Backlog": BACKLOG,
    "Archive": [*BACKLOG, "completed_at"],
    "TimeLog": ["id", "task_id", "employee_id", "date", "hours", "note"],
}
KEY = {"Members": "employee_id"}
PUSH_ORDER = ["Archive", "Roles", "Members", "Sprints", "Backlog", "TimeLog"]  # a completed task is appended to Archive before it leaves Backlog
BLOCKER_KINDS = ("human", "ai_unavailable", "other")  # why a task is blocked; ai_unavailable (any reason the AI cannot work) clears on its own
STATUSES = ("todo", "doing", "blocked", "waiting_on_human", "done")
REASONS = ("completed", "on_hold", "abandoned")
ALLOCATION = (25, 100)  # percent of a person's time given to one project
TASK_EDIT = ("title", "description", "role_id", "assignee_id", "estimate_h", "priority", "status", "progress", "blocker_reason", "blocker_kind", "review_ready", "review_done", "link_ref", "review_sheet")


@dataclass(frozen=True)
class Space:
    """Which contents and tabs a project belongs to. COMPANY is the original behaviour; the studio (studio.py) defines its own."""
    projects: str = "projects"  # master content listing the projects
    members: str = "project_members"  # master content listing who is in each project
    people: str = "employees"  # content the members come from
    feature: str | None = FEATURE  # app feature needed; None: any enabled app (the studio has its own gate)
    uses_drive: bool = True  # False: no Drive folder, no index mirror
    po_manages: bool = True  # a member flagged product owner is a manager (the studio: only the creator, the owner, manages)
    backlog: tuple = tuple(BACKLOG)
    extra_tabs: tuple = ()  # ((tab name, columns), ...) after the common tabs
    task_edit: tuple = TASK_EDIT
    task_fields: Callable | None = None  # (p, record, current) -> extra validated task fields

    @property
    def tabs(self) -> dict:
        return {**TABS, "Backlog": list(self.backlog), "Archive": [*self.backlog, "completed_at"], **{t: list(c) for t, c in self.extra_tabs}}

    @property
    def push_order(self) -> list[str]:
        return [*PUSH_ORDER, *(t for t, _ in self.extra_tabs)]


COMPANY = Space()


def _sp(ctx) -> Space:
    return getattr(ctx, "space", None) or COMPANY


# ---- cache rows
def _kcol(tab: str) -> str:
    return KEY.get(tab, "id")


def _rows(ctx, pid: str, tab: str, *, live: bool = True) -> list[dict]:
    return [json.loads(r[0]) for r in ctx.db.execute("SELECT data, is_deleted FROM project_rows WHERE project_id=? AND tab=?", (pid, tab)) if not (live and r[1])]


def _put(ctx, pid: str, tab: str, rec: dict, *, deleted: bool = False, commit: bool = True) -> None:
    rec = {c: str(rec.get(c, "")) for c in _sp(ctx).tabs[tab]}
    ctx.db.execute("INSERT OR REPLACE INTO project_rows VALUES (?,?,?,?,?,1,?)", (pid, tab, rec[_kcol(tab)], json.dumps(rec), int(ctx.now()), int(deleted)))
    if commit:
        ctx.db.commit()


def _next(ctx, pid: str, prefix: str, *tabs: str) -> str:
    nums = [int(m.group(1)) for t in tabs for r in _rows(ctx, pid, t, live=False) if (m := re.search(r"(\d+)$", r["id"]))]
    return f"{prefix}{max(nums, default=0) + 1:03d}"


def _truthy(v) -> bool:
    return str(v).strip().lower() in ("true", "1", "yes", "y")


def _active(r: dict) -> bool:
    return str(r.get("status", "active")).strip().lower() in ("active", "")


# ---- who and what
def _pm(ctx, pid: str) -> list[dict]:
    """The project's rows of master `project_members` (every status; local edits included)."""
    return [r for r in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).members)) if r["project_id"] == pid]


def _is_active(row: dict) -> bool:
    return str(row.get("status", "")).strip().lower() in ("active", "")


def _store_member(ctx, rec: dict) -> None:
    writes.store(ctx, ctx.registry.get(_sp(ctx).members), rec)


def _employees(ctx) -> dict[str, dict]:
    return {r["id"]: r for r in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).people), hide=True)}


def _person(ctx, emp_id: str, what: str = "employee") -> dict:
    e = _employees(ctx).get(emp_id)
    if not e or str(e.get("status", "")).strip().lower() != "active":
        raise ChakraError("validation_failed", f"{what} '{emp_id}' is not an active employee")
    return e


def _gate(ctx, req: dict) -> str:
    feature = _sp(ctx).feature
    if feature is None and not req.get("appId"):  # the studio runs locally: called without an app, the caller is the owner
        return str(req.get("actorId") or "owner")
    app_id = appfeatures._need(req, "appId")[0]
    if feature is None:
        appfeatures.need_enabled(ctx, req)
    elif feature not in appfeatures.info(ctx, {"appId": app_id})["features"]:
        raise ChakraError("feature_denied", f"app '{app_id}' may not use projects")
    actor = req.get("actorId")
    if not isinstance(actor, str) or not actor:
        raise ChakraError("invalid_request", "actorId is required")
    return actor


class P:
    """One project seen by one actor; refuses (project_forbidden) unless the actor may act as asked."""

    def __init__(self, ctx, req: dict, *, manager: bool = False, write: bool = True):
        self.ctx, self.req, self.actor = ctx, req, _gate(ctx, req)
        pid = req.get("projectId")
        if not isinstance(pid, str) or not pid:
            raise ChakraError("invalid_request", "projectId is required")
        row = next((r for r in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).projects)) if r["id"] == pid), None)
        if not row:
            raise ChakraError("not_found", f"no project '{pid}'")
        if getattr(ctx, "scope", None) is not None and _sp(ctx).feature is None:  # a studio project of another app does not exist for this one
            mine = {d["id"] for d in dbm.effective_rows(ctx.db, ctx.registry.get("divisions")) if d["app"] == ctx.scope}
            if row.get("division_id") not in mine:
                raise ChakraError("not_found", f"no project '{pid}'")
        self.row, self.id, self.sid = row, pid, row["spreadsheet_id"]
        self.pm = [m for m in _pm(ctx, pid) if _active(m)]
        self.manager = self.actor == row["creator_id"] or (_sp(ctx).po_manages and any(m["employee_id"] == self.actor and _truthy(m["is_product_owner"]) for m in self.pm))
        if not self.manager and _sp(ctx).feature is None:  # studio: anyone who is not a virtual employee is the owner (approval by a signed-in person comes later)
            self.manager = not any(r["id"] == self.actor for r in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).people)))
        self.member = self.manager or any(m["employee_id"] == self.actor for m in self.pm)
        if not (self.manager if manager else self.member):
            raise ChakraError("project_forbidden", "only the project's creator or product owner may do this" if manager else "you are not a member of this project")
        if write and not _is_active(row):
            raise ChakraError("project_inactive", "this project is inactive")

    def rows(self, tab: str) -> list[dict]:
        return _rows(self.ctx, self.id, tab)

    def put(self, tab: str, rec: dict, **kw) -> None:
        _put(self.ctx, self.id, tab, rec, **kw)

    def find(self, tab: str, key) -> dict | None:
        if not isinstance(key, str) or not key:
            return None
        return next((r for r in _rows(self.ctx, self.id, tab) if r[_kcol(tab)] == key), None)

    def need(self, tab: str, key, what: str) -> dict:
        r = self.find(tab, key)
        if not r:
            raise ChakraError("not_found", f"no {what} '{key}'")
        return r


def _text(req: dict, key: str, *, required: bool = True, limit: int = 200) -> str:
    v = req.get(key)
    v = v.strip() if isinstance(v, str) else ("" if v is None else str(v).strip())
    if required and not v:
        raise ChakraError("validation_failed", f"{key} is required")
    if len(v) > limit:
        raise ChakraError("validation_failed", f"{key} is too long")
    return v


def _day(v, what: str) -> str:
    try:
        return date.fromisoformat(str(v)).isoformat()
    except ValueError:
        raise ChakraError("validation_failed", f"{what} must be YYYY-MM-DD") from None


def _num(v, what: str, *, low: float = 0, high: float | None = None, strict: bool = False) -> float:
    try:
        n = float(str(v).strip())
    except ValueError:
        raise ChakraError("validation_failed", f"{what} must be a number") from None
    if n != n or n < low or (strict and n == low) or (high is not None and n > high):
        raise ChakraError("validation_failed", f"{what} is out of range")
    return n


def _fmt(n: float) -> str:
    return str(int(n)) if n == int(n) else f"{n:.2f}".rstrip("0").rstrip(".")


# ---- projects
def list_(ctx, req: dict) -> dict:
    """The actor's projects (creator or active member), every status; clients filter by `status`. Master data only."""
    actor = _gate(ctx, req)
    out = []
    members: dict[str, list[dict]] = {}  # read once: asking per project re-read the whole members table for each of them
    for m in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).members)):
        members.setdefault(m["project_id"], []).append(m)
    employee_ids = None
    for r in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).projects)):
        pm = [m for m in members.get(r["id"], []) if _active(m)]
        mine = next((m for m in pm if m["employee_id"] == actor), None)
        manager = actor == r["creator_id"] or bool(mine and _truthy(mine["is_product_owner"]))
        if not manager and _sp(ctx).feature is None:  # studio: a person is the owner of every project, however it was started (same rule as `P`)
            if employee_ids is None:
                employee_ids = {x["id"] for x in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).people))}
            manager = actor not in employee_ids
        if not (manager or mine):
            continue
        tab = {x["employee_id"]: x["role_id"] for x in _rows(ctx, r["id"], "Members")}
        names = {x["id"]: x["name"] for x in _rows(ctx, r["id"], "Roles")}
        out.append({"id": r["id"], "name": r["name"], "status": "active" if _is_active(r) else "inactive", "reason": r.get("reason", ""), "comment": r.get("comment", ""),
                    "creatorId": r["creator_id"], "isManager": manager, "isProductOwner": bool(mine and _truthy(mine["is_product_owner"])),
                    "allocation": int(float(mine["allocation"])) if mine and str(mine["allocation"]).strip() else None,
                    "role": names.get(tab.get(actor, ""), ""), "members": len(pm),
                    "remote": not str(r.get("spreadsheet_id", "")).startswith("local:") and localmode.may_push(ctx, r["id"])})
    return {"projects": out}


def _prepare_tabs(ctx, sid: str) -> list[str]:
    return [t for t, cols in _sp(ctx).tabs.items() if ctx.sheets.ensure_tab(sid, t, [*cols, "sync"])]


def create(ctx, req: dict) -> dict:
    actor = _gate(ctx, req)
    name = _text(req, "name", limit=80)
    if any(r["name"].strip().lower() == name.lower() for r in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).projects))):
        raise ChakraError("validation_failed", f"a project named '{name}' already exists")
    me = _person(ctx, actor, "you")
    po_id = req.get("productOwnerId") or actor
    po = _person(ctx, po_id, "product owner")
    alloc = _alloc(req.get("allocation", ALLOCATION[1]))
    link = req.get("link")
    content = ctx.registry.get(_sp(ctx).projects)
    pid = writes.next_id(ctx.db, content)
    if localmode.projects_local(ctx) and req.get("remote") is not True:  # nothing goes to Google: the tracker is a workbook on this machine
        sid, folder = f"local:projects/{pid}/project.xlsx", ""
    elif isinstance(link, str) and link.strip():
        sid, folder = link.strip(), ""
    else:
        ctx.drive.require()
        folder = ctx.drive.create_folder(name, ctx.drive.root_folder())
        sid = ctx.drive.create_spreadsheet(f"{name} Tracker", folder)
        emails = list(dict.fromkeys(e for e in (ctx.sheets.service_email(), me.get("email"), po.get("email")) if e and "@" in e))
        ctx.drive.share(sid, emails)
    if localmode.projects_local(ctx) and not sid.startswith("local:"):  # asked for Google from the start
        ctx.settings.set("projects_remote", [*localmode.remote_projects(ctx), pid])
    writes.store(ctx, content, {"id": pid, "name": name, "spreadsheet_id": sid, "folder_id": folder, "creator_id": actor, "status": "active", "reason": "", "comment": ""})
    _store_member(ctx, {"project_id": pid, "employee_id": po_id, "is_product_owner": "TRUE", "allocation": alloc, "status": "active"})
    _put(ctx, pid, "Members", {"employee_id": po_id, "role_id": ""})
    out = {"projectId": pid, "spreadsheetId": sid, "folderId": folder, "prepared": True}
    try:
        _prepare_tabs(ctx, sid)
    except ChakraError as e:  # the project exists; `project.prepare` retries
        out.update(prepared=False, error=e.message)
    _mirror(ctx, actor)
    return out


def _remote(ctx, p) -> bool:
    """A Google tracker that is not enabled for Google: local-by-default mode must not touch it."""
    return not p.sid.startswith("local:") and not localmode.may_push(ctx, p.id)


def set_remote(ctx, req: dict) -> dict:
    """`{projectId, on}`: a manager sends this project to Google (on) or stops (off). On a local project it makes the Drive folder and sheet and queues every row."""
    p = P(ctx, req, manager=True)
    on = req.get("on")
    if not isinstance(on, bool):
        raise ChakraError("invalid_request", "on must be true or false")
    ids = [i for i in localmode.remote_projects(ctx) if i != p.id]
    if on and p.sid.startswith("local:"):
        ctx.drive.require()
        me = _person(ctx, p.actor, "you")
        folder = ctx.drive.create_folder(p.row["name"], ctx.drive.root_folder())
        sid = ctx.drive.create_spreadsheet(f"{p.row['name']} Tracker", folder)
        emails = list(dict.fromkeys(e for e in (ctx.sheets.service_email(), me.get("email")) if e and "@" in e))
        ctx.drive.share(sid, emails)
        _prepare_tabs(ctx, sid)
        writes.store(ctx, ctx.registry.get(_sp(ctx).projects), {**{k: p.row.get(k, "") for k in ("id", "name", "creator_id", "status", "reason", "comment")}, "spreadsheet_id": sid, "folder_id": folder})
        ctx.db.execute("UPDATE project_rows SET is_dirty=1 WHERE project_id=?", (p.id,))  # every row goes into the new sheet
        ctx.db.commit()
    if on:
        ids.append(p.id)
    ctx.settings.set("projects_remote", ids)
    return {"projectId": p.id, "remote": on and True, "pending": ctx.db.execute("SELECT COUNT(*) FROM project_rows WHERE project_id=? AND is_dirty=1", (p.id,)).fetchone()[0]}


def prepare(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    if _remote(ctx, p):
        return {"projectId": p.id, "created": [], "skipped": True, "localOnly": True}
    return {"projectId": p.id, "created": _prepare_tabs(ctx, p.sid)}


def update(ctx, req: dict) -> dict:
    """Rename, set active/inactive (inactive needs a reason) and/or leave a comment. Works on an inactive project (that is how it is reopened)."""
    p = P(ctx, req, manager=True, write=False)
    rec = dict(p.row)
    rec.setdefault("reason", "")
    rec.setdefault("comment", "")
    if "name" in req:
        rec["name"] = _text(req, "name", limit=80)
    if "status" in req:
        if req["status"] == "active":
            rec["status"], rec["reason"] = "active", ""
        elif req["status"] == "inactive":
            if req.get("reason") not in REASONS:
                raise ChakraError("validation_failed", f"an inactive project needs a reason: {', '.join(REASONS)}")
            rec["status"], rec["reason"] = "inactive", req["reason"]
        else:
            raise ChakraError("validation_failed", "status must be active or inactive")
    if "comment" in req:
        rec["comment"] = _text(req, "comment", required=False, limit=500)
    writes.store(ctx, ctx.registry.get(_sp(ctx).projects), rec)
    _mirror(ctx, p.actor)
    return {"project": {k: rec[k] for k in ("id", "name", "status", "reason", "comment")}}


def sync(ctx, req: dict) -> dict:
    p = P(ctx, req, write=False)
    dirty = ctx.db.execute("SELECT COUNT(*) FROM project_rows WHERE project_id=? AND is_dirty=1", (p.id,)).fetchone()[0]
    if _remote(ctx, p):  # its changes wait here, marked changed, until local-only mode is turned off
        return {"projectId": p.id, "pushed": 0, "errors": [], "pendingLeft": dirty, "skipped": True, "localOnly": True}
    if not dirty and sync_mod.fresh(ctx, [f"project:{p.id}"], req.get("maxAgeSeconds")):
        return {"projectId": p.id, "pushed": 0, "errors": [], "pendingLeft": 0, "skipped": True}
    pushed, errors = 0, []
    for tab in _sp(ctx).push_order:
        try:
            pushed += _push(ctx, p, tab)
        except ChakraError as e:
            errors.append({"tab": tab, "message": e.message})
    for tab in _sp(ctx).tabs:
        try:
            _pull(ctx, p, tab)
        except ChakraError as e:
            errors.append({"tab": tab, "message": e.message})
    _dedupe(ctx, p)
    left = ctx.db.execute("SELECT COUNT(*) FROM project_rows WHERE project_id=? AND is_dirty=1", (p.id,)).fetchone()[0]
    if not errors:
        ctx.db.execute("INSERT OR REPLACE INTO sync_meta VALUES (?,?,?,NULL)", (f"project:{p.id}", ctx.now(), 0))
        ctx.db.commit()
    if pushed:
        _mirror(ctx, p.actor)
    return {"projectId": p.id, "pushed": pushed, "errors": errors, "pendingLeft": left}


def _push(ctx, p: P, tab: str) -> int:
    dirty = ctx.db.execute("SELECT data, sync, is_deleted, row_id FROM project_rows WHERE project_id=? AND tab=? AND is_dirty=1", (p.id, tab)).fetchall()
    if not dirty:
        return 0
    rows = ctx.sheets.read(p.sid, tab)
    if not rows:
        raise ChakraError("sheets_unavailable", f"tab '{tab}' is empty")
    cols = [*_sp(ctx).tabs[tab], "sync"]
    idx = sync_mod._index(rows[0], cols)
    ki = idx[cols.index(_kcol(tab))]
    at = {sync_mod._cell(r, ki): i for i, r in enumerate(rows) if i and sync_mod._cell(r, ki)}
    updates, appends, removes = {}, [], []
    for d in dirty:
        rec, key = json.loads(d["data"]), d["row_id"]
        if d["is_deleted"]:
            if key in at:
                removes.append(at[key])
            continue
        base = list(rows[at[key]]) if key in at else []
        out = (base + [""] * len(rows[0]))[: max(len(rows[0]), len(base))]
        for c, i in zip(cols, idx):
            out[i] = str(d["sync"] or "") if c == "sync" else str(rec.get(c, ""))
        (updates.__setitem__(at[key], out) if key in at else appends.append(out))
    ctx.sheets.update_rows(p.sid, tab, updates)
    ctx.sheets.append_rows(p.sid, tab, appends)
    ctx.sheets.delete_rows(p.sid, tab, removes)
    with ctx.db:
        ctx.db.execute("DELETE FROM project_rows WHERE project_id=? AND tab=? AND is_dirty=1 AND is_deleted=1", (p.id, tab))
        ctx.db.execute("UPDATE project_rows SET is_dirty=0 WHERE project_id=? AND tab=? AND is_dirty=1", (p.id, tab))
    return len(dirty)


def _pull(ctx, p: P, tab: str) -> None:
    rows = ctx.sheets.read(p.sid, tab)
    if not rows:
        raise ChakraError("sheets_unavailable", f"tab '{tab}' is empty")
    cols = [*_sp(ctx).tabs[tab], "sync"]
    idx = sync_mod._index(rows[0], cols)
    seen: dict[str, tuple[dict, int]] = {}
    for r in rows[1:]:
        rec = {c: sync_mod._cell(r, i) for c, i in zip(cols, idx)}
        key = rec[_kcol(tab)]
        if key and key not in seen:
            seen[key] = ({c: rec[c] for c in _sp(ctx).tabs[tab]}, sync_mod._int(rec["sync"]))
    with ctx.db:  # all or nothing per tab; a locally edited row is kept as it is
        keep = {r[0] for r in ctx.db.execute("SELECT row_id FROM project_rows WHERE project_id=? AND tab=? AND is_dirty=1", (p.id, tab))}
        ctx.db.execute("DELETE FROM project_rows WHERE project_id=? AND tab=? AND is_dirty=0", (p.id, tab))
        ctx.db.executemany("INSERT INTO project_rows VALUES (?,?,?,?,?,0,0)",
                           [(p.id, tab, k, json.dumps(rec), s) for k, (rec, s) in seen.items() if k not in keep])


def _dedupe(ctx, p: P) -> None:
    """A task found in both Backlog and Archive (a completion whose push stopped halfway) keeps its Archive row."""
    done = {r["id"] for r in _rows(ctx, p.id, "Archive")}
    for r in _rows(ctx, p.id, "Backlog"):
        if r["id"] in done:
            _put(ctx, p.id, "Backlog", r, deleted=True, commit=False)
    ctx.db.commit()


# ---- members and roles
def members(ctx, req: dict) -> dict:
    p = P(ctx, req, write=False)
    emp, roles_ = _employees(ctx), {r["id"]: r["name"] for r in p.rows("Roles")}
    role_of = {m["employee_id"]: m["role_id"] for m in p.rows("Members")}
    live = {r["id"] for r in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).projects)) if _is_active(r)}
    mine = [m for m in dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).members)) if _active(m) and m["project_id"] in live]
    out = []
    for m in p.pm:
        e = m["employee_id"]
        total = sum(float(x["allocation"] or 0) for x in mine if x["employee_id"] == e)
        out.append({"employeeId": e, "name": emp.get(e, {}).get("name", e), "email": emp.get(e, {}).get("email", ""), "roleId": role_of.get(e, ""),
                    "role": roles_.get(role_of.get(e, ""), ""), "isProductOwner": _truthy(m["is_product_owner"]),
                    "allocation": int(float(m["allocation"])) if str(m["allocation"]).strip() else None, "totalAllocation": round(total)})
    return {"members": out, "creatorId": p.row["creator_id"]}


INDEX_TITLE = "Chakra Projects Index"
INDEX_TAB = "Projects"
INDEX_COLS = ["project_id", "name", "status", "spreadsheet_id", "tracker_url", "members"]  # members: employee ids, comma separated
_ID = re.compile(r"[A-Za-z0-9_-]+")


def member_ids(cell: str) -> list[str]:
    """The employee ids in an index `members` cell: `EMP002, EMP004` -> [EMP002, EMP004] (blanks and stray spaces ignored)."""
    return _ID.findall(str(cell))


def is_listed(cell: str, employee_id: str) -> bool:
    """Whether the employee is in an index `members` cell. Whole ids only: `EMP02` is not found in `EMP002,EMP020`."""
    return bool(re.search(rf"(?:^|[,;\s])\s*{re.escape(employee_id)}\s*(?=$|[,;\s])", str(cell)))


def _index_rows(ctx) -> list[list[str]]:
    """One row per project: its tracker and the active members' employee ids (removed members are left out)."""
    pm_all = dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).members))
    out = []
    for pr in sorted(dbm.effective_rows(ctx.db, ctx.registry.get(_sp(ctx).projects)), key=lambda r: r["id"]):
        sid = pr.get("spreadsheet_id", "")
        ids = [m["employee_id"] for m in pm_all if m["project_id"] == pr["id"] and _is_active(m)]
        out.append([pr["id"], pr["name"], pr["status"] or "active", sid, f"https://docs.google.com/spreadsheets/d/{sid}" if sid else "", ",".join(ids)])
    return out


def refresh_index(ctx, owner_email: str = "") -> dict:
    """Write every project and its members with roles into the index sheet in the `Chakra Projects` folder (created on first use). A mirror of master + project sheets, never read back."""
    sid = ctx.settings.get("projects_index_sheet")
    if not sid:
        ctx.drive.require()
        sid = ctx.drive.create_spreadsheet(INDEX_TITLE, ctx.drive.root_folder())
        ctx.drive.share(sid, list(dict.fromkeys(e for e in (ctx.sheets.service_email(), owner_email) if e and "@" in e)))
        ctx.settings.set("projects_index_sheet", sid)
    ctx.sheets.ensure_tab(sid, INDEX_TAB, INDEX_COLS)
    old, rows = ctx.sheets.read(sid, INDEX_TAB), [INDEX_COLS, *_index_rows(ctx)]
    ctx.sheets.update_rows(sid, INDEX_TAB, {i: r for i, r in enumerate(rows[:len(old)])})
    if len(rows) > len(old):
        ctx.sheets.append_rows(sid, INDEX_TAB, rows[len(old):])
    if len(old) > len(rows):
        ctx.sheets.delete_rows(sid, INDEX_TAB, list(range(len(rows), len(old))))
    return {"spreadsheetId": sid, "projects": len(rows) - 1}


def _mirror(ctx, actor: str = "") -> None:
    """After a change: update the index, quietly (offline or signed out just leaves it for the next change)."""
    if not _sp(ctx).uses_drive or localmode.projects_local(ctx):
        return
    try:
        refresh_index(ctx, _employees(ctx).get(actor, {}).get("email", ""))
    except Exception:
        pass


def index(ctx, req: dict) -> dict:
    if localmode.projects_local(ctx):
        return {"skipped": True, "localOnly": True}
    return refresh_index(ctx, _employees(ctx).get(_gate(ctx, req), {}).get("email", ""))


def _owners(p: P, *, without: str = "") -> int:
    return sum(1 for m in p.pm if _truthy(m["is_product_owner"]) and m["employee_id"] != without)


def _alloc(v) -> str:
    n = _num(v, "allocation", low=ALLOCATION[0], high=ALLOCATION[1])
    if n != int(n):
        raise ChakraError("validation_failed", "allocation must be a whole percent")
    return str(int(n))


def set_member(ctx, req: dict) -> dict:
    """Add or change a member: role, product owner flag and allocation (25-100 %, required for a new member)."""
    p = P(ctx, req, manager=True)
    emp_id = _text(req, "employeeId")
    _person(ctx, emp_id)
    cur = next((m for m in p.pm if m["employee_id"] == emp_id), None)
    if not cur and "allocation" not in req:
        raise ChakraError("validation_failed", f"allocation is required ({ALLOCATION[0]}-{ALLOCATION[1]} %)")
    tab = p.find("Members", emp_id) or {"employee_id": emp_id, "role_id": ""}
    role = req.get("roleId", tab["role_id"]) or ""
    if role:
        p.need("Roles", role, "role")
    was_owner = bool(cur and _truthy(cur["is_product_owner"]))
    owner = _truthy(req["isProductOwner"]) if "isProductOwner" in req else was_owner
    if was_owner and not owner and _owners(p, without=emp_id) == 0:
        raise ChakraError("last_product_owner", "a project needs at least one product owner")
    alloc = _alloc(req["allocation"]) if "allocation" in req else cur["allocation"]
    rec = {"project_id": p.id, "employee_id": emp_id, "is_product_owner": "TRUE" if owner else "FALSE", "allocation": alloc, "status": "active"}
    _store_member(ctx, rec)
    p.put("Members", {"employee_id": emp_id, "role_id": role})
    _mirror(ctx, p.actor)
    return {"member": {**rec, "role_id": role}}


def remove_member(ctx, req: dict) -> dict:
    """Take a member off the project. Their master row is kept with status `removed` (history; their allocation is freed)."""
    p = P(ctx, req, manager=True)
    emp_id = _text(req, "employeeId")
    cur = next((m for m in p.pm if m["employee_id"] == emp_id), None)
    if not cur:
        raise ChakraError("not_found", f"no member '{emp_id}'")
    if _truthy(cur["is_product_owner"]) and _owners(p, without=emp_id) == 0:
        raise ChakraError("last_product_owner", "a project needs at least one product owner")
    _store_member(ctx, {**cur, "status": "removed"})
    tab = p.find("Members", emp_id)
    if tab:
        p.put("Members", tab, deleted=True)
    _mirror(ctx, p.actor)
    return {"deleted": True}


def roles(ctx, req: dict) -> dict:
    return {"roles": P(ctx, req, write=False).rows("Roles")}


def _unique_role(p: P, name: str, own: str = "") -> None:
    if any(r["name"].lower() == name.lower() and r["id"] != own for r in p.rows("Roles")):
        raise ChakraError("validation_failed", f"the role '{name}' already exists in this project")


def role_add(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    name = _text(req, "name", limit=60)
    _unique_role(p, name)
    rec = {"id": _next(ctx, p.id, "R", "Roles"), "name": name, "actions": _actions(req)}
    p.put("Roles", rec)
    return {"role": rec}


def _actions(req: dict) -> str:
    got = req.get("actions") or []
    bad = [a for a in got if a not in policy.ACTIONS]
    if not isinstance(got, list) or bad:
        raise ChakraError("validation_failed", f"actions must be a list of: {', '.join(policy.ACTIONS)}")
    return ";".join(dict.fromkeys(got))


def role_set_actions(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    cur = p.need("Roles", req.get("roleId"), "role")
    p.put("Roles", {**cur, "actions": _actions(req)})
    return {"role": {**cur, "actions": _actions(req)}}


def role_rename(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    cur = p.need("Roles", req.get("roleId"), "role")
    name = _text(req, "name", limit=60)
    _unique_role(p, name, cur["id"])
    p.put("Roles", {**cur, "name": name})
    return {"role": {**cur, "name": name}}


def role_remove(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    cur = p.need("Roles", req.get("roleId"), "role")
    active = {m["employee_id"] for m in p.pm}
    if any(m["role_id"] == cur["id"] and m["employee_id"] in active for m in p.rows("Members")) or any(t["role_id"] == cur["id"] for t in p.rows("Backlog")):
        raise ChakraError("role_in_use", "that role is still given to a member or a task")
    p.put("Roles", cur, deleted=True)
    return {"deleted": True}


# ---- sprints
def sprints(ctx, req: dict) -> dict:
    return {"sprints": P(ctx, req, write=False).rows("Sprints")}


def _sprint_fields(req: dict, cur: dict | None = None) -> dict:
    src = {**(cur or {}), **req}
    rec = {"name": _text(src, "name", limit=80), "start": _day(_text(src, "start"), "start"), "end": _day(_text(src, "end"), "end"),
           "goal": _text(src, "goal", required=False, limit=500)}
    if rec["start"] > rec["end"]:
        raise ChakraError("sprint_conflict", "a sprint cannot end before it starts")
    return rec


def sprint_create(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    rec = {"id": _next(ctx, p.id, "S", "Sprints"), **_sprint_fields(req), "status": "planned"}
    p.put("Sprints", rec)
    return {"sprint": rec}


def sprint_update(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    cur = p.need("Sprints", req.get("sprintId"), "sprint")
    if cur["status"] == "closed":
        raise ChakraError("sprint_conflict", "a closed sprint cannot be changed")
    rec = {**cur, **_sprint_fields(req, cur)}
    p.put("Sprints", rec)
    return {"sprint": rec}


def sprint_start(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    cur = p.need("Sprints", req.get("sprintId"), "sprint")
    if cur["status"] != "planned":
        raise ChakraError("sprint_conflict", f"only a planned sprint can start (this one is {cur['status']})")
    if any(s["status"] == "active" for s in p.rows("Sprints")):
        raise ChakraError("sprint_conflict", "another sprint is already active; close it first")
    p.put("Sprints", {**cur, "status": "active"})
    return {"sprint": {**cur, "status": "active"}}


def sprint_close(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    cur = p.need("Sprints", req.get("sprintId"), "sprint")
    if cur["status"] != "active":
        raise ChakraError("sprint_conflict", "only the active sprint can be closed")
    carry = req.get("carryTo") or ""
    if carry:
        nxt = p.need("Sprints", carry, "sprint")
        if nxt["status"] != "planned" or carry == cur["id"]:
            raise ChakraError("sprint_conflict", "unfinished tasks can only move to another planned sprint")
    moved = 0
    for t in p.rows("Backlog"):
        if t["sprint_id"] == cur["id"]:
            _put(ctx, p.id, "Backlog", {**t, "sprint_id": carry}, commit=False)
            moved += 1
    _put(ctx, p.id, "Sprints", {**cur, "status": "closed"}, commit=False)
    ctx.db.commit()
    return {"sprint": {**cur, "status": "closed"}, "moved": moved}


# ---- tasks
def tasks(ctx, req: dict) -> dict:
    p = P(ctx, req, write=False)
    scope, sid = req.get("scope", "backlog"), req.get("sprintId") or ""
    if scope == "archive":
        rows = [r for r in p.rows("Archive") if not sid or r["sprint_id"] == sid]
    elif scope == "sprint":
        sid = sid or next((s["id"] for s in p.rows("Sprints") if s["status"] == "active"), "")
        rows = [r for r in p.rows("Backlog") if sid and r["sprint_id"] == sid]
    elif scope == "backlog":
        rows = [r for r in p.rows("Backlog") if not r["sprint_id"]]
    elif scope == "all":
        rows = p.rows("Backlog")
    else:
        raise ChakraError("invalid_request", "scope must be backlog, sprint, all or archive")
    return {"tasks": rows, "sprintId": sid if scope == "sprint" else None}


def _task_fields(p: P, rec: dict, cur: dict | None = None) -> dict:
    out = {}
    if not cur or "title" in rec:
        out["title"] = _text(rec, "title", limit=200)
    if "description" in rec:
        out["description"] = _text(rec, "description", required=False, limit=2000)
    for col in ("role_id", "assignee_id"):
        if col in rec:
            v = _text(rec, col, required=False)
            if v and not (p.find("Roles", v) if col == "role_id" else any(m["employee_id"] == v for m in p.pm)):
                raise ChakraError("validation_failed", f"{col} '{v}' is not part of this project")
            out[col] = v
    if "estimate_h" in rec:
        v = _text(rec, "estimate_h", required=False)
        out["estimate_h"] = _fmt(_num(v, "estimate_h", high=1000)) if v else ""
    if "priority" in rec:
        v = _text(rec, "priority", required=False)
        out["priority"] = str(int(_num(v, "priority", low=1, high=5))) if v else ""
    if "status" in rec:
        if rec["status"] not in STATUSES:
            raise ChakraError("validation_failed", f"status must be one of {', '.join(STATUSES)}")
        out["status"] = rec["status"]
    if "progress" in rec:
        v = _text(rec, "progress", required=False)
        out["progress"] = str(int(_num(v, "progress", low=0, high=100))) if v else ""
    if "blocker_kind" in rec:
        if rec["blocker_kind"] and rec["blocker_kind"] not in BLOCKER_KINDS:
            raise ChakraError("validation_failed", f"blocker_kind must be one of {', '.join(BLOCKER_KINDS)}")
        out["blocker_kind"] = rec["blocker_kind"] or ""
    for col in ("blocker_reason", "link_ref", "review_sheet"):
        if col in rec:
            out[col] = _text(rec, col, required=False, limit=500)
    for col in ("review_ready", "review_done"):
        if col in rec:
            out[col] = "yes" if str(rec[col]).lower() in ("yes", "true", "1") else ""
    extra = _sp(p.ctx).task_fields
    return out | (extra(p, rec, cur) if extra else {})


def task_add(ctx, req: dict, *, commit: bool = True) -> dict:
    p = P(ctx, req)
    rec = req.get("record")
    if not isinstance(rec, dict):
        raise ChakraError("invalid_request", "record must be an object")
    if not p.manager and ("assignee_id" in rec or "role_id" in rec):
        raise ChakraError("project_forbidden", "only a manager may assign a task or give it a role")
    row = {c: "" for c in _sp(ctx).backlog} | {"status": "todo"} | _task_fields(p, rec)
    row |= {"id": _next(ctx, p.id, "T", "Backlog", "Archive"), "sprint_id": "", "created_by": p.actor, "created_at": date.fromtimestamp(ctx.now()).isoformat()}
    p.put("Backlog", row, commit=commit)
    return {"task": row}


def task_update(ctx, req: dict) -> dict:
    p = P(ctx, req)
    cur = p.need("Backlog", req.get("taskId"), "task in the backlog")
    if not (p.manager or p.actor in (cur["created_by"], cur["assignee_id"])):
        raise ChakraError("project_forbidden", "only a manager, the task's creator or its assignee may change it")
    rec = req.get("record")
    if not isinstance(rec, dict):
        raise ChakraError("invalid_request", "record must be an object")
    if not p.manager and ("assignee_id" in rec or "role_id" in rec):
        raise ChakraError("project_forbidden", "only a manager may assign a task or give it a role")
    row = {**cur, **_task_fields(p, {k: v for k, v in rec.items() if k in _sp(ctx).task_edit}, cur)}
    p.put("Backlog", row)
    return {"task": row}


def _ids(req: dict) -> list[str]:
    ids = req.get("taskIds")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
        raise ChakraError("invalid_request", "taskIds must be a list of task ids")
    return ids


def task_plan(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    ids = _ids(req)
    sprint = p.need("Sprints", req.get("sprintId"), "sprint")
    if sprint["status"] == "closed":
        raise ChakraError("sprint_conflict", "a closed sprint takes no new tasks")
    cur = [p.need("Backlog", i, "task in the backlog") for i in ids]
    for t in cur:
        _put(ctx, p.id, "Backlog", {**t, "sprint_id": sprint["id"]}, commit=False)
    ctx.db.commit()
    return {"tasks": [{**t, "sprint_id": sprint["id"]} for t in cur]}


def task_unplan(ctx, req: dict) -> dict:
    p = P(ctx, req, manager=True)
    cur = [p.need("Backlog", i, "task in the backlog") for i in _ids(req)]
    for t in cur:
        _put(ctx, p.id, "Backlog", {**t, "sprint_id": ""}, commit=False)
    ctx.db.commit()
    return {"tasks": [{**t, "sprint_id": ""} for t in cur]}


def task_claim(ctx, req: dict) -> dict:
    """A member picks up an unassigned task (one given to a role only by a member of that role)."""
    p = P(ctx, req)
    cur = p.need("Backlog", req.get("taskId"), "task in the backlog")
    if cur["assignee_id"] and cur["assignee_id"] != p.actor:
        raise ChakraError("task_taken", "that task is already assigned")
    if cur["role_id"] and not p.manager:
        mine = next((m["role_id"] for m in p.rows("Members") if m["employee_id"] == p.actor), "")
        if mine != cur["role_id"]:
            raise ChakraError("project_forbidden", "that task is meant for another role")
    row = {**cur, "assignee_id": p.actor}
    p.put("Backlog", row)
    return {"task": row}


def task_release(ctx, req: dict) -> dict:
    """The assignee (or a manager) hands a task back, unassigned."""
    p = P(ctx, req)
    cur = p.need("Backlog", req.get("taskId"), "task in the backlog")
    if not (p.manager or p.actor == cur["assignee_id"]):
        raise ChakraError("project_forbidden", "only a manager or the assignee may release a task")
    row = {**cur, "assignee_id": ""}
    p.put("Backlog", row)
    return {"task": row}


def task_complete(ctx, req: dict) -> dict:
    p = P(ctx, req)
    cur = p.need("Backlog", req.get("taskId"), "task in the backlog")
    if not (p.manager or p.actor == cur["assignee_id"]):
        raise ChakraError("project_forbidden", "only a manager or the assignee may complete a task")
    done = {**cur, "status": "done", "completed_at": date.fromtimestamp(ctx.now()).isoformat()}
    _put(ctx, p.id, "Archive", done, commit=False)  # one transaction: the task is never in neither or lost
    _put(ctx, p.id, "Backlog", cur, deleted=True, commit=False)
    ctx.db.commit()
    return {"task": done}


# ---- time
def _task_any(p: P, task_id) -> dict:
    t = p.find("Backlog", task_id) or p.find("Archive", task_id)
    if not t:
        raise ChakraError("not_found", f"no task '{task_id}'")
    return t


def time_log(ctx, req: dict) -> dict:
    p = P(ctx, req)
    _task_any(p, req.get("taskId"))
    who = req.get("employeeId") or p.actor
    if who != p.actor and not p.manager:
        raise ChakraError("project_forbidden", "you can only log your own time")
    if not any(m["employee_id"] == who for m in p.pm) and not (p.manager and who == p.actor):
        raise ChakraError("validation_failed", f"'{who}' is not a member of this project")
    day = _day(req.get("date"), "date")
    hours = _num(req.get("hours"), "hours", high=24, strict=True)
    that_day = sum(float(r["hours"] or 0) for r in p.rows("TimeLog") if r["employee_id"] == who and r["date"] == day)
    if that_day + hours > 24:
        raise ChakraError("validation_failed", f"that would make {_fmt(that_day + hours)} hours on {day}; a day has 24")
    rec = {"id": _next(ctx, p.id, "TL", "TimeLog"), "task_id": req["taskId"], "employee_id": who, "date": day, "hours": _fmt(hours), "note": _text(req, "note", required=False, limit=500)}
    p.put("TimeLog", rec)
    return {"entry": rec}


def _visible_time(p: P, req: dict) -> list[dict]:
    rows = p.rows("TimeLog")
    only = req.get("employeeId") if p.manager else p.actor
    if only:
        rows = [r for r in rows if r["employee_id"] == only]
    lo = _day(req["from"], "from") if req.get("from") else ""
    hi = _day(req["to"], "to") if req.get("to") else ""
    return [r for r in rows if (not lo or r["date"] >= lo) and (not hi or r["date"] <= hi)]


def time_list(ctx, req: dict) -> dict:
    p = P(ctx, req, write=False)
    return {"entries": sorted(_visible_time(p, req), key=lambda r: (r["date"], r["id"]))}


def time_delete(ctx, req: dict) -> dict:
    p = P(ctx, req)
    cur = p.need("TimeLog", req.get("entryId"), "time entry")
    if cur["employee_id"] != p.actor and not p.manager:
        raise ChakraError("project_forbidden", "you can only remove your own time")
    p.put("TimeLog", cur, deleted=True)
    return {"deleted": True}


# ---- reports
def report_timesheet(ctx, req: dict) -> dict:
    p = P(ctx, req, write=False)
    by = req.get("groupBy", "person")
    if by not in ("person", "task", "sprint"):
        raise ChakraError("invalid_request", "groupBy must be person, task or sprint")
    emp = _employees(ctx)
    tasks_ = {t["id"]: t for t in [*p.rows("Archive"), *p.rows("Backlog")]}
    sprint_names = {s["id"]: s["name"] for s in p.rows("Sprints")}
    groups: dict[str, list] = {}
    for r in _visible_time(p, req):
        if by == "person":
            key, label = r["employee_id"], emp.get(r["employee_id"], {}).get("name", r["employee_id"])
        elif by == "task":
            key, label = r["task_id"], tasks_.get(r["task_id"], {}).get("title", r["task_id"])
        else:
            key = tasks_.get(r["task_id"], {}).get("sprint_id", "")
            label = sprint_names.get(key, "No sprint")
        g = groups.setdefault(key, [label, 0.0])
        g[1] += float(r["hours"] or 0)
    out = [{"key": k, "label": v[0], "hours": round(v[1], 2)} for k, v in sorted(groups.items(), key=lambda kv: kv[1][0].lower())]
    return {"groups": out, "total": round(sum(g["hours"] for g in out), 2)}


def report_sprint(ctx, req: dict) -> dict:
    p = P(ctx, req, write=False)
    sprint = p.need("Sprints", req.get("sprintId"), "sprint")
    live, done = [t for t in p.rows("Backlog") if t["sprint_id"] == sprint["id"]], [t for t in p.rows("Archive") if t["sprint_id"] == sprint["id"]]
    ids = {t["id"] for t in [*live, *done]}
    by: dict[str, int] = {}
    for t in live:
        by[t["status"]] = by.get(t["status"], 0) + 1
    if done:
        by["archived"] = len(done)
    time_rows = p.rows("TimeLog") if p.manager else [r for r in p.rows("TimeLog") if r["employee_id"] == p.actor]
    return {"sprint": sprint, "tasks": len(ids), "estimate": round(sum(float(t["estimate_h"] or 0) for t in [*live, *done]), 2),
            "logged": round(sum(float(r["hours"] or 0) for r in time_rows if r["task_id"] in ids), 2), "byStatus": by}


COMMANDS = {
    ("project", "list"): list_, ("project", "create"): create, ("project", "set-remote"): set_remote, ("project", "prepare"): prepare, ("project", "update"): update, ("project", "sync"): sync,
    ("project", "members"): members, ("project", "index"): index, ("project", "set-member"): set_member, ("project", "remove-member"): remove_member,
    ("role", "list"): roles, ("role", "add"): role_add, ("role", "rename"): role_rename, ("role", "set-actions"): role_set_actions, ("role", "remove"): role_remove,
    ("sprint", "list"): sprints, ("sprint", "create"): sprint_create, ("sprint", "update"): sprint_update,
    ("sprint", "start"): sprint_start, ("sprint", "close"): sprint_close,
    ("task", "list"): tasks, ("task", "add"): task_add, ("task", "update"): task_update, ("task", "plan"): task_plan,
    ("task", "unplan"): task_unplan, ("task", "complete"): task_complete, ("task", "claim"): task_claim, ("task", "release"): task_release,
    ("time", "log"): time_log, ("time", "list"): time_list, ("time", "delete"): time_delete,
    ("report", "timesheet"): report_timesheet, ("report", "sprint"): report_sprint,
}
