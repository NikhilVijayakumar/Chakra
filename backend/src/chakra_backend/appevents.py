"""What changed in the studio, for a screen to read after the database file changes (specs `plot-v2-event-delivery`).

A trigger (db.NOTICE_SQL) writes one `app_event` row for every task write, by any process: the app, a run worker or the CLI. The host
watches the database file, asks here for what is new after the last sequence number it saw, and pushes it to the open screens. A screen
that starts or reconnects asks with no number to get the newest one, and reads the current state itself.
"""
from __future__ import annotations

import time

from . import records, studio

KEEP_DAYS = 7  # older events are dropped when somebody reads
CAP = 500  # most events one answer carries; a screen behind by more reads state instead


def events(ctx, req: dict) -> dict:
    db = studio.studio_db(ctx)
    db.execute("DELETE FROM app_event WHERE at < ?", (int(time.time()) - KEEP_DAYS * 86400,))
    db.commit()
    last = db.execute("SELECT COALESCE(MAX(seq), 0) FROM app_event").fetchone()[0]
    path = str(studio.studio_root(ctx) / "riddhi.sqlite")
    if req.get("since") in (None, ""):
        return {"events": [], "last": last, "path": path, "behind": False}
    since = int(req["since"])
    project = records.text(req, "projectId")
    where, args = ("seq > ?", [since]) if not project else ("seq > ? AND project_id = ?", [since, project])
    rows = db.execute(f"SELECT seq, project_id, kind, ref, at FROM app_event WHERE {where} ORDER BY seq LIMIT ?", (*args, CAP + 1)).fetchall()
    behind = len(rows) > CAP
    seen: dict[tuple, dict] = {}  # one event per project, kind and item: the newest, so a burst of writes to one task is one event
    for r in rows[:CAP]:
        seen[(r["project_id"], r["kind"], r["ref"])] = {"seq": r["seq"], "projectId": r["project_id"], "kind": r["kind"], "ref": r["ref"], "at": r["at"]}
    out = sorted(seen.values(), key=lambda e: e["seq"])
    names = {r["id"]: r["name"] for r in db.execute(f"SELECT id, name FROM c_studio_projects WHERE id IN ({','.join('?' * len({e['projectId'] for e in out}))})", [*{e["projectId"] for e in out}]).fetchall()} if out else {}
    for e in out:
        e["project"] = names.get(e["projectId"], e["projectId"])  # a name for the notification text
    return {"events": out, "last": rows[min(len(rows), CAP) - 1]["seq"] if rows else since, "path": path, "behind": behind}


COMMANDS = {("studio", "plot-event-list"): events}
