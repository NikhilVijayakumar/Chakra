"""Text documents of the studio, kept in the studio database (`docs` table) instead of files.

A document is addressed by a relative posix path (`projects/SPRJ001/runs/T001-1.json`, `skills/SK001.md`); the project id and kind
(the folder under the project) are derived from it and indexed, so a project's run records are one indexed query, not a directory walk.
Rows carry `sync`/`is_dirty`/`is_deleted` like every studio table, ready for a remote that does not exist yet.
"""
from __future__ import annotations

import json


def _norm(path: str) -> str:
    p = str(path).replace("\\", "/").strip("/")
    if not p or ".." in p.split("/"):
        raise ValueError(f"bad document path '{path}'")
    return p


def _parts(p: str) -> tuple[str, str]:
    s = p.split("/")
    return (s[1], s[2] if len(s) > 3 else "") if s[0] == "projects" and len(s) > 2 else ("", s[0])


def read(ctx, path: str) -> str | None:
    r = ctx.db.execute("SELECT body FROM docs WHERE path=? AND is_deleted=0", (_norm(path),)).fetchone()
    return r[0] if r else None


def write(ctx, path: str, body: str, *, commit: bool = True) -> None:
    p = _norm(path)
    pid, kind = _parts(p)
    ctx.db.execute("INSERT OR REPLACE INTO docs (path, project_id, kind, body, updated_at, is_dirty, is_deleted) VALUES (?,?,?,?,?,1,0)", (p, pid, kind, body, ctx.now()))
    if commit:
        ctx.db.commit()


def exists(ctx, path: str) -> bool:
    return read(ctx, path) is not None


def listing(ctx, prefix: str) -> list[str]:
    """Live document paths under a folder, sorted."""
    p = _norm(prefix) + "/"
    return [r[0] for r in ctx.db.execute("SELECT path FROM docs WHERE path >= ? AND path < ? AND is_deleted=0 ORDER BY path", (p, p[:-1] + "0"))]


def remove(ctx, path: str) -> None:
    ctx.db.execute("UPDATE docs SET is_deleted=1, is_dirty=1 WHERE path=?", (_norm(path),))
    ctx.db.commit()


def read_json(ctx, path: str, default=None):
    t = read(ctx, path)
    return json.loads(t) if t is not None else default


def write_json(ctx, path: str, data, *, indent: int = 1, commit: bool = True) -> None:
    write(ctx, path, json.dumps(data, ensure_ascii=False, indent=indent), commit=commit)
