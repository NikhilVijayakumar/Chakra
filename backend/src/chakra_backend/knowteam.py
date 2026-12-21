"""A division's team and workflow as graph nodes that every member of the division can read: `knowledge team-build {company, divisionId, into?}`.

Built by code from Samanvaya's records, with no model, on top of the skeleton `knowledge graph-build` makes (it is not changed). For one division it writes:

    team.<division>   who is in it, by level, who reports to whom, the people of NaradaSutra's teams of the same genre that work with it, and the Virtual CEO
    flow.<division>   each workflow of the division: every step, who does it, what it waits for, and what the product owner accepts
    guide.<division>  which store to read for what

A node a person or an agent has changed (`via` is not `script`) is left as it is when this runs again. `into` writes to another folder (a scratch copy) and not to the company's graph.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import knowfiles, knowgraph, records, stores, studio
from .errors import ChakraError

LINKED = ("Direction", "Audience", "Publishing")  # the units of NaradaSutra whose teams work with a plot division: creative direction, and marketing (audience, publishing)
LINKED_APP = "naradasutra"
CEO = "Virtual CEO"
ORDER = ("owner", "director", "head", "lead", "specialist")


def _slug(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(x).lower()).strip("-")


def _kept(folder: Path, id_: str) -> bool:
    """A person or an agent changed this node: leave it."""
    file = folder / f"{id_}.md"
    if not file.is_file():
        return False
    head = file.read_text(encoding="utf-8", errors="replace").split("\n---", 1)[0]
    return not re.search(r"(?m)^via:\s*script\s*$", head)


def _rank(level: str) -> int:
    return ORDER.index(level) if level in ORDER else len(ORDER)


def build(ctx, req: dict) -> dict:
    by, _ = knowfiles._author(req)
    company = records.text(req, "company", required=True)
    division_id = records.text(req, "divisionId", required=True)
    s = studio.studio_ctx(ctx)
    folder = Path(req["into"]) if req.get("into") else knowgraph._folder(ctx, company)
    folder.mkdir(parents=True, exist_ok=True)
    live = lambda r: r.get("status") not in ("retired", "inactive", "archived")  # noqa: E731
    divs = {d["id"]: d for d in studio._rows(s, "divisions") if live(d)}
    div = divs.get(division_id)
    if not div:
        raise ChakraError("not_found", f"no active division '{division_id}'")
    packs = {p["id"]: p["name"] for p in studio._rows(s, "genre_packs")}
    genre = packs.get(div["genre_pack_id"], "")
    roles = {r["id"]: r for r in studio._rows(s, "role_templates")}
    people = [e for e in studio._rows(s, "virtual_employees") if e["status"] == "active"]
    who = {e["id"]: e for e in people}
    unit = lambda d: stores.unit_of(d["app"], d["name"])  # noqa: E731
    role_name = lambda e: roles.get(e["role_template_id"], {}).get("name", "no role")  # noqa: E731
    sid = lambda prefix, x: f"{prefix}.{_slug(x)}"  # noqa: E731
    made: dict[str, int] = {}

    def node(id_, title, kind, level, parent, summary, body, links, app, division, owner, source):
        if _kept(folder, id_):
            return
        knowgraph.put(folder, id_, title[:160], kind, level, parent, summary, body, [x for x in links if x], app=app, division=division, owner=owner, sources=source, by=by, via="script")
        made[kind] = made.get(kind, 0) + 1

    boss = next((role_name(e) for e in people if e["division_id"] == div["id"] and e["level"] == "owner"), CEO)

    def team(d: dict, extra: list[dict], ceo: list[dict]) -> str:
        """The team node of division `d`: its members, plus `extra` (people of other teams that work with it) and the Virtual CEO."""
        mine = [e for e in people if e["division_id"] == d["id"]]
        lines = [f"## {d['name']}", ""]
        for level in ORDER:
            group = sorted((e for e in mine if e["level"] == level), key=lambda e: (roles.get(e["role_template_id"], {}).get("department", ""), role_name(e), e["name"]))
            if group:
                lines.append(f"### {level.title()}")
                for e in group:
                    boss_of = who.get(e["reports_to"] or "")
                    lines.append(f"- {e['name']}: {role_name(e)} ({e['department'] or '-'}), reports to {boss_of['name'] + ', ' + role_name(boss_of) if boss_of else 'nobody in the division'}. {sid('emp', e['id'])}")
                lines.append("")
        if ceo:
            lines += ["### Company", *[f"- {e['name']}: {role_name(e)} (company level, {e['app']}). {sid('emp', e['id'])}" for e in ceo], ""]
        for other, members in extra:
            lines += [f"### Works with: {other['name']}", *[f"- {e['name']}: {role_name(e)} ({e['level']}). {sid('emp', e['id'])}" for e in sorted(members, key=lambda e: (_rank(e['level']), e['name']))], ""]
        links = [f"team_of>{sid('div', d['id'])}"] + [f"has_member>{sid('emp', e['id'])}" for e in mine + ceo] + [f"works_with>{sid('team', o['id'])}" for o, _ in extra]
        node(sid("team", d["id"]), f"Team of {d['name']}", "team", 5, sid("div", d["id"]), f"Who is in {d['name']}: {len(mine)} AI employees by level, who reports to whom"
             + (f", and {len(extra)} NaradaSutra teams that work with it" if extra else "") + ".", "\n".join(lines), links, d["app"], d["name"], boss, f"samanvaya:divisions/{d['id']}")
        return sid("team", d["id"])

    # the other teams of the same genre that work with this division: NaradaSutra's creative direction and marketing teams
    linked = [d for d in divs.values() if d["app"] == LINKED_APP and d["genre_pack_id"] == div["genre_pack_id"] and unit(d) in LINKED]
    extra = []
    for d in sorted(linked, key=lambda d: d["name"]):
        members = [e for e in people if e["division_id"] == d["id"]]
        team(d, [], [])
        extra.append((d, members))
    ceo = [e for e in people if role_name(e) == CEO]
    team(div, extra, ceo)

    # the workflows of the division's unit for its genre: every step, who does it, what it waits for
    tasks = {t["id"]: t for t in studio._rows(s, "task_templates")}
    stage = {x["id"]: x["name"] for x in studio._rows(s, "stages")}
    mine = [e for e in people if e["division_id"] == div["id"]]
    flows = [w for w in studio._rows(s, "workflows") if live(w) and w["app"] == div["app"] and w["section"] == unit(div) and genre and genre in w["name"]]
    links = []
    for w in sorted(flows, key=lambda w: w["name"]):  # one small node per workflow (a node is never one giant document)
        steps = json.loads(w["steps"] or "[]")
        body = [f"## {w['name']}" + (f" ({w['kind']})" if w.get("kind") else ""), w.get("description") or "", ""]
        for x in steps:
            t = tasks.get(x.get("taskTemplateId"))
            if not t:
                continue
            holders = [e["name"] for e in mine if e["role_template_id"] == t["role_template_id"]]
            after = ", ".join(x.get("dependsOn") or []) or "nothing (starts first)"
            mark = {"owner": " Accepts the work.", "head": " Final check.", "director": " Final check."}.get(roles.get(t["role_template_id"], {}).get("level", ""), "")
            body.append(f"- {x['key']}: {x.get('title') or t['title']}. Role: {roles.get(t['role_template_id'], {}).get('name', '-')} ({', '.join(holders[:3]) or 'not in this division'}"
                        f"{', and others' if len(holders) > 3 else ''}). Stage: {stage.get(x.get('stage') or t.get('stage'), '-')}. Waits for: {after}.{mark}")
        one = sid("flow", f"{div['id']}.{w['id']}")
        node(one, f"{w['name']}: steps", "workflow-view", 6, sid("flow", div["id"]), f"The {len(steps)} steps of {w['name']}, who does each and what it waits for.", "\n".join(body),
             [f"explains>{sid('wf', w['id'])}", f"flow_of>{sid('div', div['id'])}"], div["app"], div["name"], boss, f"samanvaya:workflows/{w['id']}")
        links.append(f"has_flow>{one}")
    node(sid("flow", div["id"]), f"Workflows of {div['name']}", "index", 5, sid("div", div["id"]), f"How {div['name']} works: {len(flows)} workflows. Open one for its steps, who does each and what it waits for.",
         "\n".join(f"- {w['name']}" for w in sorted(flows, key=lambda w: w["name"])) or "No workflow for this division.", links + [f"flow_of>{sid('div', div['id'])}"], div["app"], div["name"], boss,
         f"samanvaya:divisions/{div['id']}")

    node(sid("guide", div["id"]), f"Which store to read in {div['name']}", "guide", 5, sid("div", div["id"]), "Which knowledge to read for what, in this division.",
         "- Who is who, who reports to whom, who to ask: " + sid("team", div["id"]) + ".\n- How the work runs, step by step: " + sid("flow", div["id"]) + ".\n"
         "- What the Plot product is, and what this genre needs: not built yet (product and genre stores).\n- This project's own story knowledge: not built yet (project stores).",
         [f"reads>{sid('team', div['id'])}", f"reads>{sid('flow', div['id'])}"], div["app"], div["name"], boss, f"samanvaya:divisions/{div['id']}")
    knowgraph.sync(folder)
    return {"folder": str(folder), "division": div["name"], "genre": genre, "made": made, "linkedTeams": [d["name"] for d, _ in extra], "ceo": [e["name"] for e in ceo], "workflows": len(flows)}


COMMANDS = {("knowledge", "team-build"): build}
