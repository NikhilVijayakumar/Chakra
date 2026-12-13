"""What needs a person, found in the apps' own data. Dhi reads it; the apps change nothing.

Two signals, no app has an "awaiting review" state yet: a task `blocked`, and a sign-off or approval step the AI finished that nobody has confirmed
(no Review row by a person). Telegram or mail goes out as one digest a day, so a test project's backlog never floods a phone.
The `watch:` key prefix is the message's purpose: a bot per purpose later means choosing the token by this prefix in dhitelegram.
"""
from __future__ import annotations

import json
from datetime import date

from . import dhi, studio

LIMIT = 15  # items named in one digest; the rest are counted


def items(ctx) -> list[dict]:
    sdb = studio.studio_db(ctx)
    kind = {r["id"]: (r["kind"], r["title"]) for r in sdb.execute("SELECT id, kind, title FROM c_task_templates")}
    out = []
    for p in sdb.execute("SELECT id, name FROM c_studio_projects WHERE is_deleted=0 AND status='active'").fetchall():
        reviewed = {json.loads(r["data"]).get("task_id") for r in sdb.execute("SELECT data FROM project_rows WHERE project_id=? AND tab='Reviews' AND is_deleted=0", (p["id"],))
                    if not str(json.loads(r["data"]).get("reviewer_id", "")).startswith("VE")}
        for r in sdb.execute("SELECT data FROM project_rows WHERE project_id=? AND tab='Backlog' AND is_deleted=0", (p["id"],)):
            t = json.loads(r["data"])
            k, title = kind.get(t.get("task_template_id"), ("", ""))
            if t.get("status") == "blocked":
                out.append({"what": "blocked", "project": p["name"], "id": p["id"], "task": t["id"], "title": t["title"]})
            elif t.get("status") == "done" and (k == "qa_signoff" or title.startswith("Approve")) and t["id"] not in reviewed:
                out.append({"what": "needs your confirmation", "project": p["name"], "id": p["id"], "task": t["id"], "title": t["title"]})
    return out


def digest(ctx) -> int:
    """Tell everyone linked what needs a person, once a day and only while something does. Returns how many items."""
    found = items(ctx)
    if found:
        lines = [dhi.say(ctx, "dhi-watch-line", what=i["what"], title=i["title"], project=i["project"]) for i in found[:LIMIT]]
        more = dhi.say(ctx, "dhi-watch-more", n=len(found) - LIMIT) if len(found) > LIMIT else ""
        dhi.notify_all(ctx, f"watch:{date.today()}", dhi.say(ctx, "dhi-watch-digest", n=len(found), lines="\n".join(lines), more=more))
    return len(found)


def watch(ctx, req: dict) -> dict:
    """Read-only: what needs a person now."""
    dhi.actor_of(ctx, req)
    return {"items": items(ctx)}


COMMANDS = {("dhi", "watch"): watch}
