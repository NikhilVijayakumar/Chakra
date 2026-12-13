"""Chakra without the company: no splash (CHAKRA_SPLASH=off) and no sign-in or Google Sheet (CHAKRA_LOGIN=off).

Without sign-in there is one local person with every installed app. Their records go into the same tables a sheet would
fill, so every access rule works unchanged. It is refused on a data folder that holds a company's people: turning the
setting on can never open an existing company's data without a password.
"""
from __future__ import annotations

import getpass
import os

from . import db as dbm
from .errors import ChakraError

USER = "LOCAL"
_OFF = ("off", "no", "false", "0")


def _off(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _OFF


def login_off() -> bool:
    return _off("CHAKRA_LOGIN")


PROJECT_CONTENTS = {"projects": "id", "project_members": "project_id"}  # the master rows of Yojana and Kaala projects -> the column holding the project id


def projects_local(ctx) -> bool:
    """Setting `projects_local_only` (or CHAKRA_PROJECTS_LOCAL_ONLY): Dharma projects, with their tasks (Yojana) and time (Kaala), are local by default.
    A local project is created, read and written on this machine only. One goes to Google Drive and the sheets only when a manager enables it in Yojana
    (`project.set-remote`), which adds it to the setting `projects_remote`. Changes to a project that is not enabled wait here, marked changed."""
    return str(ctx.settings.get("projects_local_only") or "").strip().lower() in ("1", "true", "yes", "on")


def remote_projects(ctx) -> list[str]:
    got = ctx.settings.get("projects_remote") or []
    return [x.strip() for x in got.split(",") if x.strip()] if isinstance(got, str) else [str(x) for x in got]


def may_push(ctx, pid: str) -> bool:
    """False while projects are local by default and this one has not been enabled for Google."""
    return not projects_local(ctx) or pid in remote_projects(ctx)


def mode(_ctx, _req: dict) -> dict:
    return {"login": not login_off(), "splash": not _off("CHAKRA_SPLASH")}


def _name() -> str:
    try:
        return os.environ.get("CHAKRA_LOCAL_USER", "").strip() or getpass.getuser()
    except (OSError, KeyError):
        return "Me"


def _put(db, content, values: dict) -> None:
    row = {c: values.get(c, "") for c in content.columns}
    db.execute(f"INSERT OR IGNORE INTO c_{content.id} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def ensure(ctx, names: list[str]) -> None:
    """The local person, a record for each named app and the grant to open it. Safe to repeat."""
    db = ctx.cdb or ctx.db
    if db.execute("SELECT 1 FROM c_employees WHERE id<>?", (USER,)).fetchone():
        raise ChakraError("forbidden", "CHAKRA_LOGIN=off needs a data folder of its own: this one holds a company's people. Point CHAKRA_HOME at an empty folder.")
    _put(db, ctx.registry.get("employees"), {"id": USER, "name": _name(), "email": "local@localhost", "status": "active"})  # no password hash: it cannot be signed in to
    apps = {r["name"].strip().lower(): r["id"] for r in dbm.effective_rows(db, ctx.registry.get("apps"))}
    for name in names:
        if name.strip().lower() not in apps:
            apps[name.strip().lower()] = app_id = f"APP{len(apps) + 1:03d}"
            _put(db, ctx.registry.get("apps"), {"id": app_id, "name": name.strip(), "status": "active"})
    for app_id in apps.values():
        _put(db, ctx.registry.get("app_employees"), {"employee_id": USER, "app_id": app_id, "status": "active"})
    for cid in ctx.registry.google():  # nothing is ever fetched: mark the tables ready
        count = db.execute(f"SELECT COUNT(*) FROM c_{cid} WHERE is_deleted=0").fetchone()[0]
        db.execute("INSERT OR REPLACE INTO sync_meta VALUES (?,?,?,NULL)", (cid, ctx.now(), count))
    db.commit()


def installed(ctx) -> list[str]:
    """The app names the host has told the registry about."""
    return [r["name"] for r in (ctx.cdb or ctx.db).execute("SELECT name FROM app_registry WHERE present=1 ORDER BY slug")]


def local(ctx, req: dict) -> dict:
    """`{appName}`: the signed-in user when sign-in is off."""
    if not login_off():
        raise ChakraError("forbidden", "sign in with your email and password")
    ensure(ctx, [str(req.get("appName") or "Chakra"), *installed(ctx)])  # also done as the name is resolved
    return {"user": {"id": USER, "email": "local@localhost", "name": _name(), "role": None}}


COMMANDS = {("auth", "mode"): mode, ("auth", "local"): local}
