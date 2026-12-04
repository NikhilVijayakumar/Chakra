"""Create, update and delete: change the cache, mark rows dirty; the next sync pushes them."""
from __future__ import annotations

import re

import bcrypt

from . import appfeatures, validate
from . import db as dbm
from .errors import ChakraError


def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode(), bcrypt.gensalt(10)).decode()


def next_id(db, content) -> str:
    """Prefix plus (highest trailing number + 1), zero padded to 3. Deleted rows still count."""
    nums = [int(m.group(1)) for (i,) in db.execute(f"SELECT id FROM c_{content.id}") if (m := re.search(r"(\d+)$", i or ""))]
    return f"{content.id_prefix}{max(nums, default=0) + 1:03d}"


def _writable(ctx, req: dict):
    appfeatures.need_enabled(ctx, req)
    content = ctx.registry.get(req.get("content") if isinstance(req.get("content"), str) else "")
    if not content.writable or not content.direct_write:
        raise ChakraError("content_read_only", f"'{content.id}' cannot be changed")
    return content


def _key(content, req: dict) -> list[str] | None:
    """Key values from `id` (single key) or `key` (object, composite key); None when absent or malformed."""
    if content.key == ["id"]:
        vals = [req.get("id")]
    else:
        k = req.get("key")
        vals = [k.get(c) for c in content.key] if isinstance(k, dict) else [None]
    return vals if all(isinstance(v, str) and v for v in vals) else None


def _find(ctx, content, req: dict, *, live: bool = True):
    vals = _key(content, req)
    if not vals:
        return None
    return ctx.db.execute(f"SELECT * FROM c_{content.id} WHERE {dbm.kwhere(content)}" + (" AND is_deleted=0" if live else ""), vals).fetchone()


def _record(req: dict) -> dict:
    rec = req.get("record")
    if not isinstance(rec, dict):
        raise ChakraError("invalid_request", "record must be an object")
    return rec


def _clean(ctx, content, rec: dict) -> dict:
    """Allowed columns only; a plain password becomes the stored hash. Controlled fields are ignored."""
    allowed = set(content.columns)
    pw_col = ctx.registry.auth.get("password_hash") if ctx.registry.auth.get("content") == content.id else None
    out = {}
    for k, v in rec.items():
        if k == "password" and pw_col:
            if not isinstance(v, str) or not v:
                raise ChakraError("validation_failed", "password must be a non-empty string")
            out[pw_col] = hash_password(v)
        elif k in allowed and k != pw_col:
            out[k] = "" if v is None else str(v)
        elif k not in ("sync", "is_dirty", "is_deleted"):
            raise ChakraError("validation_failed", f"unknown field '{k}'")
    return out


def store(ctx, content, rec: dict) -> None:
    """Insert or replace one row as a dirty edit."""
    cols = [*content.columns, "sync", "is_dirty", "is_deleted"]
    vals = [rec.get(c, "") for c in content.columns] + [int(ctx.now()), 1, 0]
    ctx.db.execute(f"INSERT OR REPLACE INTO c_{content.id} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
    ctx.db.commit()


def _public(content, rec: dict) -> dict:
    return {c: rec.get(c, "") for c in content.columns if c not in content.hidden}


def _fail(content, rec, db, registry):
    bad = validate.check(db, registry, content, rec)
    if bad:
        raise ChakraError("validation_failed", bad[1])


def create(ctx, req: dict) -> dict:
    content = _writable(ctx, req)
    rec = _clean(ctx, content, _record(req))
    pw_col = ctx.registry.auth.get("password_hash") if ctx.registry.auth.get("content") == content.id else None
    if pw_col and not rec.get(pw_col):
        default = ctx.settings.get("default_password")
        if not default:
            raise ChakraError("validation_failed", "password is required (no default_password is configured)")
        rec[pw_col] = hash_password(default)
    if content.id_prefix and not rec.get("id", "").strip():
        rec["id"] = next_id(ctx.db, content)
    _fail(content, rec, ctx.db, ctx.registry)  # missing key columns are reported first
    row = ctx.db.execute(f"SELECT is_deleted FROM c_{content.id} WHERE {dbm.kwhere(content)}", dbm.kvals(content, rec)).fetchone()
    if row and not row[0]:
        raise ChakraError("validation_failed", f"{'id' if content.key == ['id'] else 'key'} '{dbm.key_of(content, rec).replace(chr(31), '/')}' already exists")
    store(ctx, content, rec)
    return {"row": _public(content, rec)}


def update(ctx, req: dict) -> dict:
    content = _writable(ctx, req)
    cur = _find(ctx, content, req)
    if not cur:
        raise ChakraError("not_found", f"no '{content.id}' row with that id")
    patch = _clean(ctx, content, _record(req))
    for k in content.key:
        patch.pop(k, None)
    rec = {c: cur[c] for c in content.columns} | patch
    _fail(content, rec, ctx.db, ctx.registry)
    store(ctx, content, rec)
    return {"row": _public(content, rec)}


def delete(ctx, req: dict) -> dict:
    content = _writable(ctx, req)
    cur = _find(ctx, content, req)
    if not cur:
        raise ChakraError("not_found", f"no '{content.id}' row with that id")
    ctx.db.execute(f"UPDATE c_{content.id} SET is_deleted=1, is_dirty=1, sync=? WHERE {dbm.kwhere(content)}",
                   [int(ctx.now()), *dbm.kvals(content, cur)])
    ctx.db.commit()
    return {"deleted": True}
