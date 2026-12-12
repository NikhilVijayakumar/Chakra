"""When each AI project will finish, from how fast it has actually been finishing tasks (Dhi only).

Pace is tasks finished per day over the last WINDOW days, read from the run log (a successful run is a finished task). Tasks carry no
estimates yet, so this counts tasks, not hours: a forecast is a rough date, not a promise. A project with a blocked task or one waiting on a person
is `held`: the date shown assumes it clears today. A release in the calendar whose product matches the project name gives a target and the slip.
"""
from __future__ import annotations

import json
import math
import time
from datetime import date, datetime, timedelta

from . import dhi, studio

WINDOW = 14  # days of history the pace is taken over
ORDER = {"held": 0, "late": 1, "no_pace": 2, "ok": 3, "done": 4}


def _target(releases: list[dict], name: str) -> str:
    """The earliest open release date of a release whose product and the project name contain each other."""
    n = name.strip().lower()
    dates = [r["target_date"] for r in releases if r.get("target_date") and r["status"] != "published" and r["product"].strip()
             and (r["product"].strip().lower() in n or n in r["product"].strip().lower())]
    return min(dates) if dates else ""


def _pace(sdb, pid: str, now: float) -> float:
    """Tasks finished per day over the window; days since the window start or the first run, whichever is later, so idle days count."""
    since = now - WINDOW * 86400
    runs = [json.loads(r["data"]) for r in sdb.execute("SELECT data FROM project_rows WHERE project_id=? AND tab='WorkLog' AND is_deleted=0", (pid,))]
    done = {r["task_id"]: float(r["at"]) for r in runs if r.get("outcome") == "success" and r.get("at") and float(r["at"]) >= since}
    if not done:
        return 0.0
    return len(done) / max(1.0, (now - max(since, min(done.values()))) / 86400)


def forecast(ctx, req: dict) -> dict:
    actor = dhi.actor_of(ctx, req)
    company = dhi.company_of(ctx, req, actor)
    releases = dhi.visible(ctx, actor, "releases", company, group=True)
    sdb, today, now = studio.studio_db(ctx), date.today(), time.time()
    out = []
    for p in dhi.work_progress(ctx, dhi.apps_of(ctx, {company}) if company else None):
        t = p["tasks"]
        total, done = sum(t.values()), t.get("done", 0)
        left, blocked, waiting = total - done, t.get("blocked", 0), t.get("waiting_on_human", 0)
        pace = _pace(sdb, p["id"], now)
        days = math.ceil(left / pace) if left and pace else None
        finish = (today + timedelta(days=days)).isoformat() if days is not None else ""
        target = _target(releases, p["name"])
        slip = (date.fromisoformat(finish) - date.fromisoformat(target)).days if finish and target else None
        status = "done" if not left else "held" if blocked or waiting else "no_pace" if not pace else "late" if slip and slip > 0 else "ok"
        out.append({"id": p["id"], "name": p["name"], "tasks": total, "done": done, "open": left, "blocked": blocked, "waiting": waiting,
                    "pace": round(pace, 2), "days": days, "finish": finish, "target": target, "slip": slip, "status": status})
    out.sort(key=lambda r: (ORDER[r["status"]], -r["open"]))
    return {"projects": out, "window": WINDOW, "basis": "tasks", "asOf": datetime.now().isoformat(timespec="seconds")}


COMMANDS = {("dhi", "forecast"): forecast}
