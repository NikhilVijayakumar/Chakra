"""Records every app shares, under no app's name: `riddhi/knowledge/knowledge.sqlite`. Notes, role sheets, the company profile, product
reports, meetings and the talk about missing documents. An app keeps only what is confidential to it in its own database."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from . import studio
from .errors import ChakraError

MAX_TEXT = 8000
# What every app of the suite may use lives with the AI studio, under no app's name; dhi.sqlite keeps only what is confidential to Dhi.
SHARED = ("opdivisions", "companies", "divisions", "portfolio", "profile", "products", "sheets", "meetings", "notes", "stores", "talk", "appointments")
_OPEN: dict[Path, sqlite3.Connection] = {}
_COPIED: set[Path] = set()


def connection(ctx) -> sqlite3.Connection:
    path = studio.studio_root(ctx) / "knowledge" / "knowledge.sqlite"
    if path not in _OPEN:
        path.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(path, timeout=30)
        c.row_factory = sqlite3.Row
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, updated_at REAL, updated_by TEXT,
                is_deleted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (kind, id));
            CREATE TABLE IF NOT EXISTS audit (n INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, actor TEXT, action TEXT, ref TEXT, detail TEXT);
            CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
            """
        )
        c.commit()
        _OPEN[path] = c
    if path not in _COPIED:
        _copy(ctx, _OPEN[path], path)
    return _OPEN[path]


def _copy(ctx, c: sqlite3.Connection, path: Path) -> None:
    """Shared records that Dhi's database held before are copied over once; the originals are left as they were."""
    if not c.execute("SELECT 1 FROM kv WHERE k='copied'").fetchone():
        old = studio.studio_root(ctx) / "dhi" / "dhi.sqlite"
        if not old.is_file():
            return  # nothing to copy yet: look again next time
        own = sqlite3.connect(old, timeout=30)
        marks = ",".join("?" * len(SHARED))
        c.executemany("INSERT OR IGNORE INTO records VALUES (?,?,?,?,?,?)",
                      own.execute(f"SELECT kind, id, data, updated_at, updated_by, is_deleted FROM records WHERE kind IN ({marks})", SHARED).fetchall())
        own.close()
        c.execute("INSERT INTO kv VALUES ('copied', '1')")
        c.commit()
    _COPIED.add(path)


def text(req: dict, key: str, required: bool = False) -> str:
    return studio._t(req, key, required=required, limit=MAX_TEXT)


def rows(ctx, kind: str) -> list[dict]:
    return [{"id": r["id"], **json.loads(r["data"])} for r in connection(ctx).execute("SELECT id, data FROM records WHERE kind=? AND is_deleted=0 ORDER BY id", (kind,))]


def get(ctx, kind: str, rid: str) -> dict:
    row = next((r for r in rows(ctx, kind) if r["id"] == rid), None)
    if not row:
        raise ChakraError("not_found", f"no {kind} record '{rid}'")
    return row


def save(ctx, kind: str, rid: str, data: dict, actor: str, action: str) -> dict:
    data = {k: v for k, v in data.items() if k != "id"}
    c = connection(ctx)
    c.execute("INSERT INTO records (kind, id, data, updated_at, updated_by) VALUES (?,?,?,?,?) ON CONFLICT(kind, id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at, updated_by=excluded.updated_by, is_deleted=0",
              (kind, rid, json.dumps(data), time.time(), actor))
    c.execute("INSERT INTO audit (at, actor, action, ref, detail) VALUES (?,?,?,?,?)", (time.time(), actor, action, f"{kind}/{rid}", json.dumps(data)[:2000]))
    c.commit()
    return {"id": rid, **data}


def next_id(ctx, kind: str, prefix: str) -> str:
    n = connection(ctx).execute("SELECT COUNT(*) FROM records WHERE kind=?", (kind,)).fetchone()[0]  # deleted rows still count: an id is never reused
    return f"{prefix}{n + 1:03d}"
