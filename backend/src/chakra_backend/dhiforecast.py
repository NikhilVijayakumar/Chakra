"""When each AI project will finish, from how fast it has actually been finishing tasks (Dhi only).

Pace is tasks finished per day over the last WINDOW days, read from the run log (a successful run is a finished task). Tasks carry no
estimates yet, so this counts tasks, not hours: a forecast is a rough date, not a promise. A project with a blocked task or one waiting on a person
is `held`: its conditional date assumes the holds clear today. A release can link to a project ID so a rename preserves its target.
"""
from __future__ import annotations

import json
import math
import time
from collections import Counter
from datetime import date, datetime, timedelta

from . import dhi, studio

WINDOW = 14  # days of history the pace is taken over
ORDER = {"held": 0, "late": 1, "no_pace": 2, "ok": 3, "done": 4}


def _target(releases: list[dict], project: dict, unique_name: bool) -> tuple[str, str]:
    """Prefer a stable project link. An unlinked older release may match a unique exact name."""
    active = [r for r in releases if r.get("target_date") and r["status"] != "published"]
    links = [r for r in active if r.get("project_id") == project["id"]]
    if not links and unique_name:
        name = project["name"].strip().casefold()
        links = [r for r in active if not r.get("project_id") and r["product"].strip().casefold() == name]
    if not links:
        return "", ""
    target = min(links, key=lambda r: (r["target_date"], r["id"]))
    return target["target_date"], target["id"]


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
    projects = dhi.work_progress(ctx, dhi.apps_of(ctx, {company}) if company else None, companies={company} if company else None, actor=actor)
    names = Counter(p["name"].strip().casefold() for p in projects)
    for p in projects:
        t = p["tasks"]
        total, done = sum(t.values()), t.get("done", 0)
        left, blocked, waiting = total - done, t.get("blocked", 0), t.get("waiting_on_human", 0)
        pace = _pace(sdb, p["id"], now)
        days = math.ceil(left / pace) if left and pace else None
        finish = (today + timedelta(days=days)).isoformat() if days is not None else ""
        target, release = _target(releases, p, names[p["name"].strip().casefold()] == 1)
        slip = (date.fromisoformat(finish) - date.fromisoformat(target)).days if finish and target else None
        status = "done" if not left else "held" if blocked or waiting else "no_pace" if not pace else "late" if slip and slip > 0 else "ok"
        out.append({"id": p["id"], "name": p["name"], "tasks": total, "done": done, "open": left, "blocked": blocked, "waiting": waiting,
                    "pace": round(pace, 2), "days": days, "finish": finish if status != "held" else "",
                    "finishIfCleared": finish if status == "held" else "", "releaseId": release, "target": target, "slip": slip if status != "held" else None, "status": status})
    out.sort(key=lambda r: (ORDER[r["status"]], -r["open"]))
    return {"projects": out, "window": WINDOW, "basis": "tasks", "asOf": datetime.now().isoformat(timespec="seconds")}


COMMANDS = {("dhi", "forecast"): forecast}
