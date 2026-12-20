"""Sends the notices the database trigger queued (db.NOTICE_SQL): fixed templates, no AI. One message per project and event, so a limit that
blocks many tasks is one message. A notice stays queued until somebody is linked to receive it."""
from __future__ import annotations

import json

from . import dhi, knowflow, policy, studio

SHOWN = 5  # task titles named in one message


RETRY_KEY = "retry:"  # a message with this key carries the retry buttons (dhitelegram)


def _flush_db(ctx, db, projects: str, retry: bool = False) -> int:
    rows = db.execute("SELECT id, project_id, task_id, event FROM notice WHERE sent_at IS NULL ORDER BY id").fetchall()
    groups: dict[tuple, list] = {}
    for r in rows:
        groups.setdefault((r["project_id"], r["event"]), []).append(r)
    sent = 0
    quiet = knowflow.project_ids(ctx)  # knowledge projects tell nobody: what happens there is seen in the Knowledge menu
    for (pid, event), items in groups.items():
        if pid in quiet:
            db.executemany("UPDATE notice SET sent_at=strftime('%s','now') WHERE id=?", [(r["id"],) for r in items])
            continue
        name = next(iter(db.execute(f"SELECT name FROM {projects} WHERE id=?", (pid,)).fetchall()), {"name": pid})["name"]
        titles = []
        for r in items[:SHOWN]:
            row = db.execute("SELECT data FROM project_rows WHERE project_id=? AND tab IN ('Backlog','Archive') AND row_id=? ORDER BY tab", (pid, r["task_id"])).fetchone()
            t = json.loads(row["data"]) if row else {}
            titles.append(t.get("title") or r["task_id"])
        more = f" and {len(items) - SHOWN} more" if len(items) > SHOWN else ""
        text = policy.template(db, event).format(n=len(items), project=name, tasks="; ".join(titles) + more)
        key = f"{RETRY_KEY}{pid}:{items[0]['id']}" if retry and event == "blocked:ai_unavailable" else f"notice:{items[0]['id']}"
        if dhi.notify_all(ctx, key, text):
            db.executemany("UPDATE notice SET sent_at=strftime('%s','now') WHERE id=?", [(r["id"],) for r in items])
            sent += len(items)
    db.commit()
    return sent


def flush(ctx) -> int:
    """Send what the triggers queued in the studio database (AI projects) and in the company database (human projects)."""
    return _flush_db(ctx, studio.studio_db(ctx), "c_studio_projects", retry=True) + _flush_db(ctx, ctx.db, "c_projects")
