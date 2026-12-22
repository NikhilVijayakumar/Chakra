"""What Chakra knows about the apps of a variant, kept in its database apart from the cache: each app's name, version and CLI (the one it ships and
the one the owner chose), the one data folder every app shares, and the external programs (ComfyUI, audio.cpp ...).

None of it is cache: `sync clear` and a schema rebuild leave it alone (see db.KEEP). The host calls these commands; a hosted page has no way to.
"""
from __future__ import annotations

import json
import re
import os
from pathlib import Path

from .errors import ChakraError

SLUG = re.compile(r"^[a-z][a-z0-9_-]{0,40}$")
EXT_ID = re.compile(r"^[a-z][a-z0-9_-]{0,40}$", re.I)


def _s(req: dict, key: str, default: str = "") -> str:
    v = req.get(key, default)
    if v is None:
        return default
    if not isinstance(v, str):
        raise ChakraError("invalid_request", f"{key} must be a string")
    return v.strip()


def _abs(value: str, what: str) -> str:
    if not value or not Path(value).is_absolute():
        raise ChakraError("validation_failed", f"{what} must be a full path")
    return value


# ---- apps
def _app(r) -> dict:
    cli = r["cli_path"] or ""
    return {"slug": r["slug"], "name": r["name"], "version": r["version"] or "", "bundledCli": r["bundled_cli"] or "", "cliPath": cli,
            "cli": cli or r["bundled_cli"] or "", "present": bool(r["present"])}


def app_list(ctx, req: dict) -> list[dict]:
    return [_app(r) for r in ctx.db.execute("SELECT * FROM app_registry ORDER BY name COLLATE NOCASE")]


def app_register(ctx, req: dict) -> list[dict]:
    """The host reports what is installed: `apps` is a list of {slug, name, version, bundledCli}. A chosen CLI is never touched; an app that is not
    reported any more stays, marked absent, so its settings return with it."""
    apps = req.get("apps")
    if not isinstance(apps, list):
        raise ChakraError("invalid_request", "apps must be a list")
    seen = []
    for a in apps:
        if not isinstance(a, dict) or not SLUG.match(str(a.get("slug", ""))):
            raise ChakraError("validation_failed", "every app needs a slug")
        seen.append(a["slug"])
        ctx.db.execute(
            "INSERT INTO app_registry (slug, name, version, bundled_cli, present) VALUES (?, ?, ?, ?, 1) ON CONFLICT(slug) DO UPDATE SET "
            "name=excluded.name, version=excluded.version, bundled_cli=excluded.bundled_cli, present=1",
            (a["slug"], str(a.get("name") or a["slug"]), str(a.get("version") or ""), str(a.get("bundledCli") or "")))
    ctx.db.execute(f"UPDATE app_registry SET present=0 WHERE slug NOT IN ({','.join('?' * len(seen))})", seen)
    ctx.db.commit()
    return app_list(ctx, {})


def app_set_cli(ctx, req: dict) -> list[dict]:
    """Choose the CLI one app runs (`cliPath`, a full path) or go back to the one it ships (empty). Other apps are not affected."""
    slug, path = _s(req, "slug"), _s(req, "cliPath")
    if not ctx.db.execute("SELECT 1 FROM app_registry WHERE slug=?", (slug,)).fetchone():
        raise ChakraError("not_found", "No such app.")
    if path:
        _abs(path, "The CLI")
    ctx.db.execute("UPDATE app_registry SET cli_path=? WHERE slug=?", (path or None, slug))
    ctx.db.commit()
    return app_list(ctx, {})


# ---- the one data folder
def _entries(folder: Path) -> list[str]:
    try:
        return sorted(e.name for e in folder.iterdir() if not e.name.startswith("."))
    except FileNotFoundError:
        return []


def _chosen(ctx) -> str:
    from . import settings

    if settings.data_root_env():
        return settings.data_root_env()
    r = ctx.db.execute("SELECT path FROM data_root WHERE id=1").fetchone()
    return r["path"] if r else ""


def data_get(ctx, req: dict) -> dict:
    path = _chosen(ctx) or os.environ.get("CHAKRA_HOME", "")  # until someone picks one, apps write where Chakra's own data is
    return {"path": path, "empty": not _entries(Path(path)) if path else True}


def data_set(ctx, req: dict) -> dict:
    """Point every app at one data folder. Refused while the current folder holds anything: Chakra does not move data. The first choice is free."""
    new = _abs(_s(req, "path"), "The data folder")
    cur = _chosen(ctx)
    if cur and Path(cur) != Path(new):
        left = _entries(Path(cur))
        if left:
            raise ChakraError("data_not_empty", f"The data folder is not empty ({left[0]}{' and more' if len(left) > 1 else ''}); empty it first.")
    try:
        Path(new).mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ChakraError("validation_failed", f"The data folder cannot be used: {e}") from e
    ctx.db.execute("INSERT INTO data_root (id, path) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET path=excluded.path", (new,))
    ctx.db.commit()
    return data_get(ctx, {})


# ---- external apps
def _ext(r) -> dict:
    return {"id": r["id"], "name": r["name"], "description": r["description"] or "", "command": r["command"], "args": json.loads(r["args"] or "[]"),
            "cwd": r["cwd"] or "", "url": r["url"] or ""}


def external_list(ctx, req: dict) -> list[dict]:
    return [_ext(r) for r in ctx.db.execute("SELECT * FROM external_app ORDER BY position, id")]


def external_save(ctx, req: dict) -> list[dict]:
    """Add (no `id`) or change one external app: name, description, command (full path), args (a list), cwd (full path), url (http or https)."""
    name, command, cwd, url = _s(req, "name"), _s(req, "command"), _s(req, "cwd"), _s(req, "url")
    args = req.get("args") or []
    if not name or len(name) > 60:
        raise ChakraError("validation_failed", "Give the program a name of up to 60 characters.")
    _abs(command, "The program path")
    if cwd:
        _abs(cwd, "The folder")
    if url and not re.match(r"^https?://", url, re.I):
        raise ChakraError("validation_failed", "The address must start with http:// or https://.")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ChakraError("validation_failed", "args must be a list of text")
    rid = _s(req, "id")
    row = ctx.db.execute("SELECT * FROM external_app WHERE id=?", (rid,)).fetchone() if rid else None
    if rid and not row:
        raise ChakraError("not_found", "No such program.")
    if not rid:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "app"
        base = base if base[0].isalpha() else f"app-{base}"
        rid, n = base, 2
        while ctx.db.execute("SELECT 1 FROM external_app WHERE id=?", (rid,)).fetchone():
            rid, n = f"{base}-{n}", n + 1
    pos = row["position"] if row else (ctx.db.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM external_app").fetchone()[0])
    ctx.db.execute("INSERT OR REPLACE INTO external_app (id, name, description, command, args, cwd, url, position) VALUES (?,?,?,?,?,?,?,?)",
                   (rid, name, _s(req, "description") or None, command, json.dumps(args), cwd or None, url or None, pos))
    ctx.db.commit()
    return external_list(ctx, {})


def external_remove(ctx, req: dict) -> list[dict]:
    rid = _s(req, "id")
    if not ctx.db.execute("SELECT 1 FROM external_app WHERE id=?", (rid,)).fetchone():
        raise ChakraError("not_found", "No such program.")
    ctx.db.execute("DELETE FROM external_app WHERE id=?", (rid,))
    ctx.db.commit()
    return external_list(ctx, {})
