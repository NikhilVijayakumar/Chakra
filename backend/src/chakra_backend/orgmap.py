"""The two companies, their products and divisions, and where each stands: read from the studio, the same for every app."""
from __future__ import annotations

import re

from . import agents, records, studio, studioprojects

# Operations: entertainment is run by division (a format in a genre, passed from app to app until published); software by app (one repository).
FORMATS = ("Novel", "Comics", "Film", "Game", "Audio", "Audiobook")


FRAMEWORKS = ("Amsha", "Prati", "Adhara-Sutra", "Astra")  # ponytail: they have no product owner to be found by; give them one and drop this
# the standard document of every product, in reading order
FIELDS = ("vision", "purpose", "users", "features", "how_it_works", "how_to_use", "stack", "done", "pending", "depends_on", "readiness", "market", "risks", "questions")


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def company_text(ctx) -> str:
    lines = [f"- {r.get('attribute')}: {r.get('value')}" for r in records.rows(ctx, "profile") if r.get("value")]
    return "THE COMPANY\n" + ("\n".join(lines) or "- no vision written yet; ask a director")


def pipeline(fmt: str, genre: str) -> list[tuple[str, str]]:
    """(stage, division name) in order. Vani's divisions serve every genre, so its stage names no division."""
    made = {"Comics": "ChitraKathaSutra Comics", "Film": "ChitraKathaSutra Film", "Game": "ChitraKathaSutra Game"}.get(fmt)
    stages = [("Plot", f"KathaSutra Plot - {genre}"), ("Write", f"KathaSutra {'Novel' if fmt == 'Audiobook' else fmt} - {genre}")]
    if made:
        stages.append(("Produce", f"{made} - {genre}"))
    elif fmt in ("Audio", "Audiobook"):
        stages.append(("Voice", ""))
    return stages + [("Publish", f"Naradasutra {'Audio' if fmt == 'Audiobook' else fmt} - {genre}")]


def operations(ctx, s, allowed: set) -> dict:
    """Every unit of work of both companies, with where it stands."""
    roles = agents.roles(s)
    owners, products = {}, []
    for e in agents.active(s):
        role = roles.get(e["role_template_id"], {}).get("name", "")
        if role.endswith("Product Owner"):
            owners.setdefault(e["division_id"], e["name"])
            if e["app"] == "vyasa" and role != "General Product Owner":
                products.append((role.removesuffix(" Product Owner"), e["name"], e["division_id"]))
    divisions = {d["name"]: d for d in studio._rows(s, "divisions") if d.get("status", "active") == "active"}
    projects: dict[str, list[dict]] = {}
    for r in studio._rows(s, "studio_projects"):
        if r["status"] != "active":
            continue
        tasks = studioprojects.projects._rows(s, r["id"], "Backlog")
        count = lambda *st: sum(t["status"] in st for t in tasks)  # noqa: E731, B023
        projects.setdefault(r["division_id"], []).append({"id": r["id"], "name": r["name"], "total": len(tasks), "done": count("done"),
                                                          "doing": count("doing"), "blocked": count("blocked"), "waiting": count("waiting_on_human")})
    flows = [w for w in studio._rows(s, "workflows") if w["status"] == "active"]

    def stage(name: str, mine: list[dict], owner: str, names: list[str]) -> dict:
        best = max(mine, key=lambda p: (p["done"], p["total"]), default=None)  # the project that got furthest speaks for the stage
        state = "none" if not best or not best["total"] else "done" if best["done"] == best["total"] else "active"
        return {"stage": name, "owner": owner, "state": state, "projects": mine, "workflows": names,
                **{k: best[k] if best else 0 for k in ("done", "total", "doing", "blocked", "waiting")}}

    units = []
    genres = sorted({m.group(1) for n in divisions if (m := re.match(r"KathaSutra Plot - (.+)", n))})
    for fmt in FORMATS:
        for genre in genres:
            stages = []
            for name, division in pipeline(fmt, genre):
                if name == "Voice":
                    stages.append(stage(name, [], "", sorted({w["name"] for w in flows if w["app"] == "vani"})))
                    continue
                d = divisions.get(division)
                app, kind = (d["app"], division.split(" - ")[0].split(" ", 1)[1]) if d else ("", "")
                stages.append(stage(name, projects.get(d["id"], []) if d else [], owners.get(d["id"], "") if d else "",
                                    sorted(w["name"] for w in flows if w["app"] == app and w["section"] == kind and ("·" not in w["name"] or w["name"].endswith(genre)))))
            units.append({"group": fmt, "name": genre, "stages": stages})

    software = []
    for name, owner, division in sorted(products) + [(n, "", "") for n in FRAMEWORKS]:
        key = name.lower().replace("dristi", "drishti")
        mine = [p for p in projects.get(division, []) if p["name"].lower().replace("vyasa guidelines", "guidelines") == key]
        group = "Website" if key == "drishti" else "Frameworks" if name in FRAMEWORKS else "Products"
        software.append({"group": group, "name": "Drishti" if key == "drishti" else name, "stages": [stage("Build", mine, owner, [])]})
    return {"entertainment": units if "CO001" in allowed else [], "software": software if "CO002" in allowed else []}
