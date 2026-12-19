"""What is being published, division by division: the products, their progress and dates, and the director's priority.

A product is either agreed in the publishing chat, or a project a team made in its own product app, listed here by itself. Dhi neither plans
nor approves either. There is no priority until the director sets one, and they change it whenever demand or their vision does.
"""
from __future__ import annotations

import re
import time

from . import dhi, orders, studio
from .errors import ChakraError

APPS = ("kathasutra", "chitrakathasutra")  # where teams make products of a format and genre
DATES = {"initial": "target_date", "estimated": "estimated_date", "actual": "actual_date"}


def _units(ctx) -> list[dict]:
    """The divisions that publish: each format and genre switched on, and each software app switched on."""
    portfolio = dhi.rows(ctx, "portfolio")
    off = {r.get("product") for r in portfolio if r.get("company") == "CO001" and r.get("publishing") == "no"}
    out = [{"name": f"{d['product']} - {d['division']}", "company": "CO001"} for d in dhi.rows(ctx, "divisions")
           if d.get("company") == "CO001" and d.get("publishing") != "no" and d.get("product") not in off]
    return out + [{"name": r["product"], "company": "CO002"} for r in portfolio if r.get("company") == "CO002" and r.get("publishing") == "yes"]


def _priority(ctx) -> list[str]:
    row = next(iter(dhi.rows(ctx, "pubpriority")), {})
    return [n for n in row.get("order", "").split(";") if n]


def _projects(s) -> list[dict]:
    """The products the teams have made in their apps, with the division and its product owner."""
    divisions = {d["id"]: d for d in studio._rows(s, "divisions")}
    out = []
    for p in studio._rows(s, "studio_projects"):
        d = divisions.get(p["division_id"])
        if d and d["app"] in APPS and p["status"] == "active":
            out.append({"projectId": p["id"], "name": p["name"], "division": d["name"].split(" ", 1)[-1], "divisionId": d["id"]})
    return out


def _owners(s) -> dict[str, str]:
    """Division -> the KathaSutra product owner of it."""
    roles = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    divisions = {d["id"]: d["name"] for d in studio._rows(s, "divisions") if d["app"] == "kathasutra"}
    return {divisions[e["division_id"]].split(" ", 1)[-1]: e["name"] for e in studio._rows(s, "virtual_employees")
            if e["status"] == "active" and e["division_id"] in divisions and roles.get(e["role_template_id"], "").endswith("Product Owner")}


def view(ctx) -> list[dict]:
    """The units, the ranked ones first in the director's order, each with its products."""
    s = studio.studio_ctx(ctx)
    releases, projects, owners, order = dhi.rows(ctx, "releases"), _projects(s), _owners(s), _priority(ctx)
    known = {r.get("project_id") for r in releases if r.get("project_id")}
    out = []
    for u in _units(ctx):
        mine = [r for r in releases if r.get("division") == u["name"] and not r.get("hidden")]
        products = [{"name": r["product"], "projectId": r.get("project_id", ""), **{k: r.get(f, "") for k, f in DATES.items()}} for r in mine]
        products += [{"name": p["name"], "projectId": p["projectId"], "initial": "", "estimated": "", "actual": ""} for p in projects
                     if p["division"] == u["name"] and p["projectId"] not in known]
        for x in products:
            x |= orders._progress(s, x["projectId"]) if x["projectId"] else {"done": 0, "total": 0}
        rank = order.index(u["name"]) + 1 if u["name"] in order else 0
        out.append(u | {"rank": rank, "owner": owners.get(u["name"], ""), "products": products})
    return sorted(out, key=lambda u: (u["rank"] or 10_000, u["name"]))


def listing(ctx, req: dict) -> dict:
    dhi.actor_of(ctx, req, human=True)
    return {"units": view(ctx)}


def _record(ctx, division: str, name: str) -> tuple[str, dict]:
    """The release record of a product, or a new one (not yet saved), linked to the team's project of that name."""
    unit = next((u for u in _units(ctx) if u["name"] == division), None)
    if not unit:
        raise ChakraError("validation_failed", f"'{division}' is not a division that publishes")
    for r in dhi.rows(ctx, "releases"):
        if r.get("division") == division and r.get("product", "").lower() == name.lower():
            return r["id"], r
    project = next((p for p in _projects(studio.studio_ctx(ctx)) if p["division"] == division and p["name"].lower() == name.lower()), {})
    return dhi.next_id(ctx, "releases", "REL"), {"product": name[:200], "division": division, "company": unit["company"], "project_id": project.get("projectId", ""), "status": "proposed"}


def hide(ctx, req: dict) -> dict:
    """`{division, name}`: a project that is not a product (a test run) leaves the list. Nothing is deleted."""
    actor = dhi.actor_of(ctx, req, human=True)
    rid, row = _record(ctx, dhi._text(req, "division", required=True), dhi._text(req, "name", required=True))
    dhi.save(ctx, "releases", rid, row | {"hidden": "yes"}, actor, "publish-hide")
    return {"hidden": rid}


def apply(ctx, actor: str, action: dict) -> None:
    """What the director confirmed on a card from the publishing chat."""
    kind = action.get("kind")
    if kind == "priority":
        names = {u["name"] for u in _units(ctx)}
        order = [n for n in action["order"] if n in names]
        if not order:
            raise ChakraError("validation_failed", "none of those divisions publishes")
        dhi.save(ctx, "pubpriority", "PRIORITY", {"order": ";".join(order)}, actor, "publish-priority")
        return
    rid, row = _record(ctx, action["division"], action["name"])
    row |= {"hidden": ""}
    if kind == "release":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", action["date"]) or action["which"] not in DATES:
            raise ChakraError("validation_failed", "give initial, estimated or actual and a date as YYYY-MM-DD")
        row[DATES[action["which"]]] = action["date"]
        if action["which"] == "actual":
            row |= {"status": "published", "recorded_at": time.strftime("%Y-%m-%d")}
    dhi.save(ctx, "releases", rid, row, actor, f"publish-{kind}")


def watch(ctx) -> None:
    """Tell the director of a product a team has started, and of one whose work is done. No model; the first look only notes what is there."""
    units = {u["name"] for u in _units(ctx)}
    s = studio.studio_ctx(ctx)
    now = {}
    for p in _projects(s):
        if p["division"] in units:
            got = orders._progress(s, p["projectId"])
            now[p["projectId"]] = ("done" if got["total"] and got["done"] == got["total"] else "started", p)
    seen = {r["id"]: r["state"] for r in dhi.rows(ctx, "pubseen")}
    first = not seen
    for pid, (state, p) in now.items():
        if seen.get(pid) == state:
            continue
        dhi.save(ctx, "pubseen", pid, {"state": state}, "service", "publish-seen")
        if not first:
            word = "is done" if state == "done" else "was started"
            dhi.notify_all(ctx, f"publish:{pid}:{state}", f"Dhi CEO: {p['name']} ({p['division']}) {word}. See Publishing.", [])


COMMANDS = {("dhi", "publishing"): listing, ("dhi", "publishing-hide"): hide}
