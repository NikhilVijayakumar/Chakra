"""Who knows what: each role's sheet, which parts of which sheets an employee is told, and the workflows of a subject (docs/knowledge-templates.md in Dhi)."""
from __future__ import annotations

import json

from . import agents, orgmap, records, studio, workflows

# the app whose divisions are the company's operations functions, as the studio data names it
OPERATIONS_APP = "dhi"
KIND = "sheets"
COMPANIES = {"CO001": "Entertainment", "CO002": "Software Solutions"}
# why the work matters, on every sheet
LINE = ("company_vision", "product_vision", "importance", "earns", "team_gives", "team_without", "my_gives", "my_without")


FIELDS = {
    "director": ("part_in_vision", "product_vision", "importance", "earns", "cost", "decision_due"),  # written by a person only
    "ceo": ("portfolio", "top_risks", "decisions_waiting", "who_to_ask"),
    "operations": ("concern_status", "risks", "needs_from", "cross_product", "advice", "who_to_ask"),
    "owner": (*LINE, "problem", "users", "capabilities", "workflows", "gaps", "dependencies", "ready_when", "risks", "questions", "who_to_ask"),
    "owner_entertainment": (*LINE, "audience", "offer", "pipeline", "quality_bar", "tool_limits", "price_channel", "gaps", "risks", "questions", "who_to_ask"),
    "managing": (*LINE, "goal_date", "work", "handovers", "flow_problems", "escalate", "who_to_ask"),
    "lead": (*LINE, "standards", "workflows", "common_failures", "strengths", "lessons", "who_to_ask"),
    "implementer": (*LINE, "problem", "receives", "does", "produces", "good_enough", "gaps", "who_to_ask"),
}
SUMMARY = ("company_vision", "product_vision", "importance", "earns", "team_gives", "team_without", "gaps", "risks", "ready_when", "questions")
WHY = ("company_vision", "product_vision", "importance", "earns", "team_gives", "team_without")
# How we work (Dhi docs/operating-model.md), at the depth each layer needs
HOW_ALL = ("HOW WE WORK\nWe plan, write it down in Yojana, build it, check it against the plan, then verify it against the plan. Nobody works alone, and whoever did the work "
           "does not verify it. Every discussion, planning included, is minuted on its task, naming who said what, so it can be traced and improved later. "
           "You are asked into planning because you will do or check part of the work: say what is unclear, what you need, how hard it looks and what could go wrong.")


HOW_LEAD = ("You start your team's planning (stories into tasks: each with one owner, input, output and acceptance check) and take part in epic and story planning with management. "
            "A task comes from written minutes; a failed check or verification goes back to the implementer, a wrong plan back to planning.")
HOW_FULL = ("Suites: Dharma is people managing the company; Riddhi manages the AI employees (their data, Yojana for tasks, Samanvaya for teams, workflows, templates and skills, and Dhi); "
            "Karma holds our products; Vyasa is our application development engine. Flow: management plans epics and stories with team leads; leads break stories into tasks with their team; "
            "each task is planned, implemented, checked against the plan by someone else, verified by QA, and audited once complete. Every step is recorded in Yojana.")


def how_we_work(layer: str) -> str:
    more = {"ceo": (HOW_FULL, HOW_LEAD), "operations": (HOW_FULL, HOW_LEAD), "owner": (HOW_FULL, HOW_LEAD), "managing": (HOW_FULL, HOW_LEAD), "lead": (HOW_LEAD,)}
    return "\n".join((HOW_ALL, *more.get(layer, ())))


def _title(name: str) -> str:
    return name.replace("_", " ").capitalize()


def readable(reader: dict, sheet: dict) -> tuple:
    """The fields of one sheet an employee is told. `reader`: {id, layer (ceo|operations|owner|managing|lead|implementer), subjects}."""
    fields = tuple(sheet["fields"])
    if sheet.get("holder_id") == reader["id"]:
        return fields
    layer, mine = reader["layer"], sheet["subject"] in reader["subjects"]
    if layer in ("ceo", "operations"):  # the whole, shallow: never how a team does its work
        if sheet["layer"] in ("director", "ceo") or (layer == "ceo" and sheet["layer"] == "operations"):
            return fields
        return tuple(f for f in fields if f in SUMMARY) if sheet["layer"] == "owner" else ()
    if not mine:
        return ()
    if layer in ("owner", "managing"):
        return fields if sheet["layer"] in ("director", "owner", "managing") else tuple(f for f in fields if f in ("team_gives", "my_gives", "gaps"))
    if layer == "lead" and sheet["layer"] == "implementer":
        return fields
    return tuple(f for f in fields if f in WHY)


def _sheets(ctx) -> list[dict]:
    return records.rows(ctx, KIND)


def _layer(e: dict, role: str) -> str:
    if e["app"] == OPERATIONS_APP:
        return "ceo" if role == "Virtual CEO" else "operations"
    if role.endswith("Product Owner"):
        return "owner"
    if "Scrum Master" in role or role in ("App Director", "Business Analyst") or e["level"] == "head":
        return "managing"
    return "lead" if e["level"] == "lead" else "implementer"


def _subjects(ctx, s) -> list[dict]:
    """Every subject that can hold sheets: the two companies, the operations functions, software products and entertainment divisions."""
    ops = orgmap.operations(ctx, s, {"CO001", "CO002"})
    divisions = {d["name"]: d for d in studio._rows(s, "divisions") if d.get("status", "active") == "active"}
    out: list[dict] = [{"id": c, "kind": "company", "name": n, "company": c} for c, n in COMPANIES.items()]
    out += [{"id": f"function:{d['name']}", "kind": "function", "name": d["name"], "company": "", "division": d}
            for d in divisions.values() if d["app"] == OPERATIONS_APP]
    vyasa = next((d for d in divisions.values() if d["app"] == "vyasa"), None)
    out += [{"id": p["name"], "kind": "software", "name": p["name"], "company": "CO002", "division": vyasa} for p in ops["software"]]
    for u in ops["entertainment"]:
        fmt = "Novel" if u["group"] == "Audiobook" else u["group"]
        if d := divisions.get(f"KathaSutra {fmt} - {u['name']}"):
            out.append({"id": f"{u['group']} · {u['name']}", "kind": "division", "name": f"{u['group']} · {u['name']}", "company": "CO001",
                        "division": d, "workflows": sorted({w for st in u["stages"] if st["stage"] in ("Plot", "Write") for w in st["workflows"]})})
    return out


def _flows(s, subject: dict) -> list[dict]:
    if subject["kind"] not in ("software", "division"):
        return []
    app = subject["division"]["app"]
    want = subject.get("workflows")
    return [w for w in studio._rows(s, "workflows") if w["status"] == "active" and w["app"] == app and (want is None or w["name"] in want)]


def _flow(s, subject: dict, wf: dict) -> dict:
    """A workflow as the team lives it: who does each step, what it waits for, and where the flow has holes."""
    templates = {t["id"]: t for t in studio._rows(s, "task_templates")}
    roles = agents.roles(s)
    team = studio.team_of(s, subject["division"])
    steps = json.loads(wf["steps"] or "[]")
    out, gaps = [], []
    used = {d for x in steps for d in x.get("dependsOn", [])}
    for x in steps:
        t = templates.get(x["taskTemplateId"], {})
        who = workflows.step_assignee(x, t, team)
        role = roles.get(t.get("role_template_id"), {}).get("name", "")
        out.append({"key": x["key"], "title": t.get("title", x["key"]), "objective": t.get("objective", ""), "role": role, "personId": who["id"] if who else "",
                    "person": who["name"] if who else "", "waitsFor": [d for d in x.get("dependsOn", [])], "acceptance": t.get("acceptance", ""), "kind": t.get("kind", "")})
        if not who:
            gaps.append(f"Nobody can do the step '{x['key']}' ({role or 'no role'}).")
    ends = [x["key"] for x in steps if x["key"] not in used]
    if len(ends) > 1:
        gaps.append(f"Several steps end the flow, so some output may be used by nobody: {', '.join(ends)}.")
    if not any(x["kind"] in ("review", "audit") for x in out):
        gaps.append("No step reviews the work.")
    return {"name": wf["name"], "purpose": wf.get("description", ""), "steps": out, "gaps": gaps}


def _render(sheet: dict, fields: tuple) -> str:
    body = "".join(f"\n### {_title(f)}\n{sheet['fields'][f]}\n" for f in fields if sheet["fields"].get(f))
    head = f"## {sheet['subject']}: {sheet['layer']} sheet of {sheet.get('holder') or 'the directors'} ({sheet.get('status', 'draft')})"
    return head + body if body else ""


def reader(ctx, s, e: dict) -> dict:
    """Who is reading: their layer and the subjects that are theirs."""
    role = agents.roles(s).get(e["role_template_id"], {}).get("name", "")
    sheets = _sheets(ctx)
    subjects = {r["subject"] for r in sheets if r.get("holder_id") == e["id"]}
    for x in _subjects(ctx, s):  # an owner or a team member belongs to their subject before any sheet of theirs exists
        if x["kind"] == "software" and role.removesuffix(" Product Owner").replace("Dristi", "Drishti") == x["name"]:
            subjects.add(x["id"])
        if x["kind"] == "division" and x["division"]["id"] == e.get("division_id"):
            subjects.add(x["id"])
    return {"id": e["id"], "layer": _layer(e, role), "subjects": subjects}


def knowledge(ctx, s, e: dict) -> str:
    """What one employee is told: the company vision, their part of the sheets, and whom to ask for the rest."""
    role = agents.roles(s).get(e["role_template_id"], {}).get("name", "")
    sheets = _sheets(ctx)
    view = reader(ctx, s, e)
    subjects = view["subjects"]
    told = [t for r in sheets if (t := _render(r, readable(view, r)))]
    wide = view["layer"] in ("ceo", "operations")
    ask = sorted({f"- {r['holder']}: {r['layer']} of {r['subject']}" for r in sheets
                  if r.get("holder") and r.get("holder_id") != e["id"] and (wide or r["subject"] in subjects)})
    return "\n\n".join(x for x in (
        how_we_work(view["layer"]), orgmap.company_text(ctx), "\n\n".join(told)[:24_000] or "No sheet has been written for your part yet.",
        "WHO KNOWS MORE (ask them, do not guess)\n" + "\n".join(ask[:60]) if ask else "") if x)
