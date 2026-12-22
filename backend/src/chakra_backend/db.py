"""SQLite working copy of the sheets. Rebuildable from Sheets except edits not yet pushed."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .registry import Registry

BUSY_SECONDS = 15  # how long a write waits for another process's write (reads are not blocked by a write until it commits)

SCHEMA_VERSION = 2  # 2: sync/dirty/deleted columns, quarantine; pending_updates removed
# Not cache: kept when the cache is rebuilt and never emptied by `sync clear` (otp, and the app registry: see appregistry.py)
KEEP = ('otp', 'app_registry', 'external_app', 'data_root', 'human_workflow')


# Deterministic notices: a task row that becomes blocked, waiting on a human or review-ready queues one `notice` row, with no AI and no sending
# (the bot service sends, see notices.py). `notice_state` remembers the last event per task, so a save that changes nothing queues nothing and
# a task that is blocked again later does. Rows are written with INSERT OR REPLACE, so the trigger runs on insert and compares with that state.
_EVENT = """(SELECT CASE WHEN json_extract(NEW.data,'$.status')='blocked' THEN 'blocked:'||COALESCE(NULLIF(json_extract(NEW.data,'$.blocker_kind'),''),'other')
    WHEN json_extract(NEW.data,'$.status')='waiting_on_human' THEN 'waiting_on_human'
    WHEN json_extract(NEW.data,'$.review_ready')='yes' THEN 'review_ready' ELSE '' END AS ev)"""
NOTICE_SQL = f"""
CREATE TABLE IF NOT EXISTS policy (id TEXT PRIMARY KEY, scope TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL, name TEXT NOT NULL, data TEXT NOT NULL);  -- rules as data, see policy.py
CREATE TABLE IF NOT EXISTS graph_node (id TEXT PRIMARY KEY, scope TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '', at TEXT NOT NULL DEFAULT '');  -- derived (graph.py): rebuilt per scope, never edited
CREATE TABLE IF NOT EXISTS graph_edge (scope TEXT NOT NULL, src TEXT NOT NULL, dst TEXT NOT NULL, rel TEXT NOT NULL, PRIMARY KEY (scope, src, dst, rel));
CREATE INDEX IF NOT EXISTS graph_edge_dst ON graph_edge (dst);
CREATE TABLE IF NOT EXISTS review_segment (id INTEGER PRIMARY KEY, task_ref TEXT NOT NULL, user TEXT NOT NULL, started INTEGER NOT NULL, last_beat INTEGER NOT NULL, ended INTEGER);  -- one stretch of a review; the total is the sum
CREATE TABLE IF NOT EXISTS notice (id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, task_id TEXT NOT NULL, event TEXT NOT NULL,
    created_at INTEGER NOT NULL, sent_at INTEGER);
CREATE TABLE IF NOT EXISTS notice_state (project_id TEXT NOT NULL, task_id TEXT NOT NULL, last TEXT NOT NULL, PRIMARY KEY (project_id, task_id));
-- the event log a screen reads after a database change (appevents.py): one row per task write, whoever wrote it (the app, a run worker, the CLI)
CREATE TABLE IF NOT EXISTS app_event (seq INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL DEFAULT '', at INTEGER NOT NULL);
DROP TRIGGER IF EXISTS project_rows_event;
CREATE TRIGGER project_rows_event AFTER INSERT ON project_rows WHEN NEW.tab='Backlog' AND NEW.is_deleted=0 AND NEW.is_dirty=1 BEGIN
    INSERT INTO app_event (project_id, kind, ref, at) VALUES (NEW.project_id, 'task', NEW.row_id, strftime('%s','now'));
END;
DROP TRIGGER IF EXISTS project_rows_notice;
CREATE TRIGGER project_rows_notice AFTER INSERT ON project_rows WHEN NEW.tab='Backlog' AND NEW.is_deleted=0 AND NEW.is_dirty=1 BEGIN  -- local writes only: a pull from Sheets must not notify
    INSERT INTO notice (project_id, task_id, event, created_at)
        SELECT NEW.project_id, NEW.row_id, ev, strftime('%s','now') FROM {_EVENT}
        WHERE ev<>'' AND ev <> COALESCE((SELECT last FROM notice_state WHERE project_id=NEW.project_id AND task_id=NEW.row_id), '');
    INSERT INTO app_event (project_id, kind, ref, at)  -- the same moments as a notice, for the screen's desktop notification (appevents.py)
        SELECT NEW.project_id, 'attention:'||ev, NEW.row_id, strftime('%s','now') FROM {_EVENT}
        WHERE ev<>'' AND ev <> COALESCE((SELECT last FROM notice_state WHERE project_id=NEW.project_id AND task_id=NEW.row_id), '');
    INSERT OR REPLACE INTO notice_state (project_id, task_id, last) SELECT NEW.project_id, NEW.row_id, ev FROM {_EVENT};
END;
"""


def connect(path: Path, registry: Registry) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=BUSY_SECONDS)  # several processes share the file: a writer waits this long for another's write, then fails with 'database is locked' instead of waiting for ever
    db.row_factory = sqlite3.Row
    if db.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
        # an older cache is rebuilt (edits it held and had not pushed are lost); the KEEP tables survive
        for (t,) in db.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ({','.join('?' * len(KEEP))})", KEEP).fetchall():
            db.execute(f"DROP TABLE {t}")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS sync_meta (content TEXT PRIMARY KEY, synced_at REAL, row_count INTEGER, error TEXT);
        CREATE TABLE IF NOT EXISTS attendance (employee_id TEXT NOT NULL, year INTEGER NOT NULL, month INTEGER NOT NULL, day INTEGER NOT NULL,
            key TEXT NOT NULL, sync INTEGER, is_dirty INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (employee_id, year, month, day));
        CREATE TABLE IF NOT EXISTS project_rows (project_id TEXT NOT NULL, tab TEXT NOT NULL, row_id TEXT NOT NULL, data TEXT NOT NULL, sync INTEGER,
            is_dirty INTEGER NOT NULL DEFAULT 0, is_deleted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (project_id, tab, row_id));
        CREATE TABLE IF NOT EXISTS otp (email TEXT PRIMARY KEY, otp_hash TEXT, expires_at REAL, reset_hash TEXT, reset_expires REAL);
        CREATE TABLE IF NOT EXISTS app_registry (slug TEXT PRIMARY KEY, name TEXT NOT NULL, version TEXT, bundled_cli TEXT, cli_path TEXT, present INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS external_app (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT, command TEXT NOT NULL, args TEXT, cwd TEXT, url TEXT, position INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS data_root (id INTEGER PRIMARY KEY CHECK (id = 1), path TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS human_workflow (id TEXT PRIMARY KEY, name TEXT NOT NULL, target_kind TEXT NOT NULL, target_id TEXT NOT NULL,
            description TEXT, steps TEXT NOT NULL, updated_by TEXT, updated_at REAL);
        CREATE TABLE IF NOT EXISTS quarantine (id TEXT PRIMARY KEY, content TEXT NOT NULL, record_id TEXT, reason TEXT NOT NULL,
            details TEXT, sheets_data TEXT NOT NULL, local_data TEXT, status TEXT NOT NULL DEFAULT 'pending', created_at INTEGER NOT NULL);
        """
    )
    db.executescript(NOTICE_SQL)
    for c in registry.contents.values():
        cols = ", ".join(f"{x} TEXT" for x in c.columns)
        db.execute(
            f"CREATE TABLE IF NOT EXISTS c_{c.id} ({cols}, sync INTEGER, is_dirty INTEGER NOT NULL DEFAULT 0, "
            f"is_deleted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY ({', '.join(c.key)}))"
        )
        # a registry column added after the table was created (contents.json grew): add it, the next sync fills it
        have = {r[1] for r in db.execute(f"PRAGMA table_info(c_{c.id})")}
        for x in c.columns:
            if x not in have:
                db.execute(f"ALTER TABLE c_{c.id} ADD COLUMN {x} TEXT")
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    db.commit()
    return db


STUDIO_SCHEMA = 1  # the studio database (Dharma's own, apart from chakra.sqlite); see connect_studio
_STUDIO_COPY = ("c_", "project_rows")  # what the first open copies over from the company database


def connect_studio(path: Path, registry: Registry, company: sqlite3.Connection | None = None) -> sqlite3.Connection:
    """The virtual studio's own SQLite database: employees, divisions, templates, projects with every project tab, run records,
    documents and artifact versions. It is the source of truth (there is no remote); every row keeps the `sync`, `is_dirty` and
    `is_deleted` columns of the company cache, so a sync to a remote can be added later without changing the tables.
    Images are not stored here: rows hold a path relative to the studio's `images` folder. The first open copies what the
    company database already held for the studio (left in place there)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists()
    db = sqlite3.connect(path, timeout=BUSY_SECONDS)  # several processes share the file: a writer waits this long for another's write, then fails with 'database is locked' instead of waiting for ever
    db.row_factory = sqlite3.Row
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS sync_meta (content TEXT PRIMARY KEY, synced_at REAL, row_count INTEGER, error TEXT);
        CREATE TABLE IF NOT EXISTS project_rows (project_id TEXT NOT NULL, tab TEXT NOT NULL, row_id TEXT NOT NULL, data TEXT NOT NULL, sync INTEGER,
            is_dirty INTEGER NOT NULL DEFAULT 0, is_deleted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (project_id, tab, row_id));
        CREATE INDEX IF NOT EXISTS project_rows_live ON project_rows (project_id, tab, is_deleted);
        CREATE INDEX IF NOT EXISTS project_rows_task ON project_rows (project_id, tab, json_extract(data, '$.task_id'));
        -- text documents: run records, QA and audit records, execution records, the HR register, skills, rules, names (path = key)
        CREATE TABLE IF NOT EXISTS docs (path TEXT PRIMARY KEY, project_id TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT '', body TEXT NOT NULL,
            updated_at REAL, sync INTEGER, is_dirty INTEGER NOT NULL DEFAULT 1, is_deleted INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS docs_project ON docs (project_id, kind);
        -- every saved version of an artifact; the current one is the highest version
        CREATE TABLE IF NOT EXISTS artifact_versions (project_id TEXT NOT NULL, path TEXT NOT NULL, version INTEGER NOT NULL, body TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, sync INTEGER, is_dirty INTEGER NOT NULL DEFAULT 1, PRIMARY KEY (project_id, path, version));
        """
    )
    db.executescript(NOTICE_SQL)
    for c in registry.local().values():
        cols = ", ".join(f"{x} TEXT" for x in c.columns)
        db.execute(f"CREATE TABLE IF NOT EXISTS c_{c.id} ({cols}, sync INTEGER, is_dirty INTEGER NOT NULL DEFAULT 0, "
                   f"is_deleted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY ({', '.join(c.key)}))")
        have = {r[1] for r in db.execute(f"PRAGMA table_info(c_{c.id})")}
        for x in c.columns:
            if x not in have:
                db.execute(f"ALTER TABLE c_{c.id} ADD COLUMN {x} TEXT")
        # an index on every column rows are looked up by
        for x in {*(col for col, _ in c.relations), *(x for x in ("app", "status", "division_id", "project_id", "role_template_id") if x in c.columns)}:
            if x not in c.key:
                db.execute(f"CREATE INDEX IF NOT EXISTS c_{c.id}_{x} ON c_{c.id} ({x})")
    if fresh and company is not None:
        _copy_studio(company, db, registry)
    db.execute(f"PRAGMA user_version = {STUDIO_SCHEMA}")
    db.commit()
    return db


def _copy_studio(src: sqlite3.Connection, dst: sqlite3.Connection, registry: Registry) -> None:
    for c in registry.local().values():
        have = {r[1] for r in src.execute(f"PRAGMA table_info(c_{c.id})")}
        cols = [x for x in [*c.columns, "sync", "is_dirty", "is_deleted"] if x in have]
        if not cols:
            continue
        rows = src.execute(f"SELECT {', '.join(cols)} FROM c_{c.id}").fetchall()
        dst.executemany(f"INSERT OR IGNORE INTO c_{c.id} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [tuple(r) for r in rows])
    ids = [r[0] for r in dst.execute("SELECT id FROM c_studio_projects")]
    for pid in ids:
        rows = src.execute("SELECT project_id, tab, row_id, data, sync, is_dirty, is_deleted FROM project_rows WHERE project_id=?", (pid,)).fetchall()
        dst.executemany("INSERT OR IGNORE INTO project_rows VALUES (?,?,?,?,?,?,?)", [tuple(r) for r in rows])


def kwhere(content) -> str:
    return " AND ".join(f"{k}=?" for k in content.key)


def kvals(content, rec) -> list[str]:
    return [str(rec[k]) for k in content.key]


def key_of(content, row: dict) -> str:
    return "\x1f".join(str(row[k]) for k in content.key)


def effective_rows(db: sqlite3.Connection, content, where: dict | None = None, *, hide: bool = False) -> list[dict]:
    """Live (not deleted) rows with the content's columns only. `hide` also drops hidden columns."""
    cols = [c for c in content.columns if not (hide and c in content.hidden)]
    rows = [{c: r[c] for c in cols} for r in db.execute(f"SELECT * FROM c_{content.id} WHERE is_deleted=0")]
    if where:
        rows = [r for r in rows if all(str(r.get(k)) == str(v) for k, v in where.items() if k in content.columns)]
    return rows


def dirty_count(db: sqlite3.Connection, registry: Registry, *, local: bool = False) -> int:
    """Rows waiting to be pushed: the Google contents and attendance, or with local=True the studio's local contents."""
    contents = registry.local() if local else registry.google()
    own = 0 if local else db.execute("SELECT COUNT(*) FROM attendance WHERE is_dirty=1").fetchone()[0]
    return own + sum(db.execute(f"SELECT COUNT(*) FROM c_{c.id} WHERE is_dirty=1").fetchone()[0] for c in contents.values())
