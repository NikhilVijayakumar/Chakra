"""The first levels of a company's knowledge graph, from Samanvaya: `knowledge graph-build {company}`.

This is the skeleton the graph hangs on, not the knowledge: one small node for each bundle, app, division, workflow, role, skill, task and AI employee, each with a plain explanation, the place it
hangs under (an index per level, each saying what is below it) and its connections (a workflow runs in divisions and uses roles; a role has skills and does tasks; an employee holds a role and works in a
division). Every node names its Samanvaya record in `sources`, and none repeats a record's detail: that stays in Samanvaya. The knowledge workflow then adds the deeper nodes (what a role is for, how steps
connect, what is missing) under these. A node a person or an agent has changed since (`via` is not `script`) is left as it is when this runs again.

company
 |- bundles --- bundle.<suite>          (links: contains > app)
 |- apps ------ app.<app> -- app.<app>.divisions -- div.<id>
 |                       |-- app.<app>.workflows -- wf.<id>
 |                       '-- app.<app>.roles ------ role.<id> -- task.<id>
 |- skills ---- skill.<id>
 '- employees under their division: emp.<id>
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

from . import dhi, knowfiles, knowgraph, records, stores, studio
from .dhicompanies import SUITE_APPS
from .errors import ChakraError


def _slug(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(x).lower()).strip("-")


def _short(x: str, n: int = 240) -> str:
    x = " ".join(str(x or "").split())
    return x if len(x) <= n else x[: n - 1] + "…"


def build(ctx, req: dict) -> dict:
    by, _via = knowfiles._author(req)
    company = records.text(req, "company", required=True)
    folder = knowgraph._folder(ctx, company)
    s = studio.studio_ctx(ctx)
    apps = sorted(stores.apps_of(ctx, company))
    if not apps:
        raise ChakraError("not_found", "the company has no apps")
    try:
        name = dhi.get(ctx, "companies", company).get("name", company)
    except ChakraError:
        name = company
    names = studio.app_names(s)
    live = lambda r: r.get("status") not in ("retired", "inactive", "archived")  # noqa: E731
    divs = [d for d in studio._rows(s, "divisions") if d["app"] in apps and live(d)]
    flows = [w for w in studio._rows(s, "workflows") if w["app"] in apps and live(w)]
    roles = {r["id"]: r for r in studio._rows(s, "role_templates") if r["app"] in apps and live(r)}
    skills = {k["id"]: k for k in studio._rows(s, "skills") if live(k)}
    tasks = [t for t in studio._rows(s, "task_templates") if t["role_template_id"] in roles and live(t)]
    people = [e for e in studio._rows(s, "virtual_employees") if e["app"] in apps and e["status"] == "active"]
    stage = {x["id"]: x["name"] for x in studio._rows(s, "stages")}
    task_of = {t["id"]: t for t in tasks}
    div_of = {d["id"]: d for d in divs}
    unit = {d["id"]: stores.unit_of(d["app"], d["name"]) for d in divs}
    kept = {f.stem for f in folder.glob("*.md") if f.is_file() and not re.search(r"(?m)^via:\s*script\s*$", f.read_text(encoding="utf-8", errors="replace").split("\n---", 1)[0])}
    count = defaultdict(int)
    # who answers for it: the product owner of the division (the employee of level `owner`), else an owner of the app, else the CEO
    boss: dict[tuple[str, str], str] = {}
    for e in people:
        if e["level"] == "owner":
            r = roles.get(e["role_template_id"], {}).get("name", "")
            boss.setdefault((e["app"], unit.get(e["division_id"], "") or "shared"), r)
            boss.setdefault((e["app"], ""), r)
    owner_of = lambda app, sect="": boss.get((app, sect)) or boss.get((app, "")) or "Virtual CEO"  # noqa: E731

    def node(id_, title, kind, level, parent, summary, body="", links=(), app="", division="", owner="Virtual CEO", source="", tags=""):
        if id_ in kept:
            return
        knowgraph.put(folder, id_, _short(title, 160), kind, level, parent, summary, body, [x for x in links if x], tags=tags, app=app, division=division, owner=owner, sources=source, by=by, via="script")
        count[kind] += 1

    sid = lambda prefix, x: f"{prefix}.{_slug(x)}"  # noqa: E731
    suite_of = {a: [k for k, v in SUITE_APPS.items() if a in v] for a in apps}
    per_app = {a: {"div": [d for d in divs if d["app"] == a], "wf": [w for w in flows if w["app"] == a], "role": [r for r in roles.values() if r["app"] == a], "emp": [e for e in people if e["app"] == a]} for a in apps}
    node("company", name, "index", 0, "",
         f"{name}: {len(apps)} apps in {len({x for v in suite_of.values() for x in v})} bundles, {len(divs)} divisions, {len(flows)} workflows, {len(roles)} roles and {len(people)} AI employees. This is the way in: below it are the bundles, "
         "the apps, the skills, and under each app its divisions, workflows and roles.",
         f"# {name}\n\nStart here. **Bundles** say which tools an app belongs to (Dharma for people, Riddhi for AI employees, Karma for the products, Vyasa for software). **Apps** hold the work: each has divisions "
         "(who works on what), workflows (how it is done, step by step, and by which roles) and roles (what each kind of employee does, with its skills and tasks). **Skills** are shared by every role.",
         source="dhi:companies/" + company)
    node("bundles", "Bundles", "index", 1, "company", "The four tool bundles and the apps in each. An app may be in more than one: the same app serves people in Dharma and AI employees in Riddhi.",
         "Each bundle links to the apps it holds.")
    node("apps", "Apps", "index", 1, "company", f"The {len(apps)} apps of {name}. Open one for its divisions, workflows and roles.", "")
    node("skills", "Skills", "index", 1, "company", f"The {len(skills)} skills any role may have. A role names its skills; open a skill to see which roles have it.", "")
    for suite, members in SUITE_APPS.items():
        here = [a for a in members if a in apps]
        node(f"bundle.{suite}", suite.title(), "index", 2, "bundles", f"{suite.title()}: " + {"dharma": "tools for the company's people", "riddhi": "tools for its AI employees", "karma": "tools that make its products",
             "vyasa": "tools that make software"}[suite] + f". Apps here: {', '.join(here) or 'none of this company'}.", "", [f"contains>{sid('app', a)}" for a in here], tags="bundle")
    for k in skills.values():
        node(sid("skill", k["id"]), k["name"], "skill", 2, "skills", _short(k.get("description") or k["name"]), str(k.get("description") or ""), source=f"samanvaya:skills/{k['id']}")
    for a in apps:
        mine, label = per_app[a], names.get(a, a.title())
        app = sid("app", a)
        node(app, label, "app", 2, "apps", f"{label}: {len(mine['div'])} divisions, {len(mine['wf'])} workflows, {len(mine['role'])} roles, {len(mine['emp'])} AI employees. "
             f"In {', '.join(suite_of[a]) or 'no bundle'}.", f"Bundles: {', '.join(suite_of[a]) or 'none'}.", [f"in_bundle>bundle.{x}" for x in suite_of[a]], app=a, source=f"app:{a}")
        for part, title, what in (("divisions", "Divisions", "who works on what (a format such as Comics, in a genre)"), ("workflows", "Workflows", "how the work is done, step by step, and by which roles"),
                                  ("roles", "Roles", "what each kind of employee does, with its skills and tasks")):
            node(f"{app}.{part}", f"{label}: {title.lower()}", "index", 3, app, f"The {title.lower()} of {label}: {what}. {len(mine[{'divisions': 'div', 'workflows': 'wf', 'roles': 'role'}[part]])} in all.", "", app=a)
        for part, key in (("workflows", "wf"), ("roles", "role")):
            for sect in sorted({str(x.get("section") or "shared") for x in mine[key]}):
                n = sum(1 for x in mine[key] if str(x.get("section") or "shared") == sect)
                node(f"{app}.{part}.{_slug(sect)}", f"{label}: {sect} {part}", "index", 4, f"{app}.{part}", f"The {part} of {label}'s {sect} section ({n}). Open one to see how it connects.", "",
                     app=a, division=sect, owner=owner_of(a, sect))
        for d in mine["div"]:
            runs = [w for w in mine["wf"] if w["section"] == unit[d["id"]]]
            crew = [e for e in mine["emp"] if e["division_id"] == d["id"]]
            node(sid("div", d["id"]), d["name"], "division", 4, f"{app}.divisions", f"Division {d['name']} of {label}: {len(crew)} AI employees, runs {len(runs)} workflows ({unit[d['id']]}).",
                 "Workflows: " + (", ".join(w["name"] for w in runs[:30]) or "none") + ".", [f"runs>{sid('wf', w['id'])}" for w in runs] + [f"of_app>{app}"], app=a, division=d["name"],
                 owner=owner_of(a, unit[d["id"]]), source=f"samanvaya:divisions/{d['id']}")
        for w in mine["wf"]:
            steps = json.loads(w["steps"] or "[]")
            used = {task_of[x["taskTemplateId"]]["role_template_id"] for x in steps if x.get("taskTemplateId") in task_of}
            lines = [f"{n}. {task_of[x['taskTemplateId']]['title']} ({roles[task_of[x['taskTemplateId']]['role_template_id']]['name']}{', ' + stage[task_of[x['taskTemplateId']]['stage']] if task_of[x['taskTemplateId']].get('stage') in stage else ''})"
                     for n, x in enumerate(steps, 1) if x.get("taskTemplateId") in task_of and task_of[x["taskTemplateId"]]["role_template_id"] in roles]
            node(sid("wf", w["id"]), w["name"], "workflow", 5, f"{app}.workflows.{_slug(w['section'] or 'shared')}", _short(w.get("description") or f"Workflow {w['name']} of {label} ({w['section']}): {len(steps)} steps."),
                 "\n".join(lines), [f"in_division>{sid('div', d['id'])}" for d in mine["div"] if unit[d["id"]] == w["section"]] + [f"uses_role>{sid('role', r)}" for r in sorted(used) if r in roles],
                 app=a, division=w["section"], owner=owner_of(a, w["section"]), source=f"samanvaya:workflows/{w['id']}")
        for r in mine["role"]:
            mine_tasks = [t for t in tasks if t["role_template_id"] == r["id"]]
            node(sid("role", r["id"]), r["name"], "role", 5, f"{app}.roles.{_slug(r.get('section') or 'shared')}", _short(r.get("responsibility") or f"{r['name']} of {label}, level {r['level']}, {r.get('section') or 'shared'}."),
                 f"Level: {r['level']}. Section: {r.get('section') or 'shared'}. Department: {r.get('department') or '-'}.\n\n{r.get('responsibility') or ''}",
                 [f"has_skill>{sid('skill', k)}" for k in studio._split(r.get("skill_ids", "")) if k in skills] + [f"does>{sid('task', t['id'])}" for t in mine_tasks],
                 app=a, division=r.get("section") or "", owner=owner_of(a, r.get("section") or ""), source=f"samanvaya:role_templates/{r['id']}", tags=f"{r['level']},{r.get('category') or ''}")
        for e in mine["emp"]:
            d = div_of.get(e["division_id"])
            node(sid("emp", e["id"]), e["name"], "employee", 5 if d else 3, sid("div", d["id"]) if d else app,
                 f"{e['name']}, {roles.get(e['role_template_id'], {}).get('name', 'no role')} ({e['level']}) of {label}{' in ' + d['name'] if d else ', shared across the app'}.",
                 f"Goal: {_short(e.get('goal'), 400)}\n\n{_short(e.get('backstory'), 600)}", [f"holds>{sid('role', e['role_template_id'])}" if e["role_template_id"] in roles else "", f"works_in>{sid('div', d['id'])}" if d else ""],
                 app=a, division=d["name"] if d else "", owner=owner_of(a, unit.get(e["division_id"], "")), source=f"samanvaya:virtual_employees/{e['id']}")
    for t in tasks:
        r = roles[t["role_template_id"]]
        node(sid("task", t["id"]), t["title"], "task", 6, sid("role", r["id"]), _short(t.get("objective") or t["title"]), f"Acceptance: {t.get('acceptance') or '-'}\n\nObjective: {t.get('objective') or '-'}",
             [f"needs_skill>{sid('skill', k)}" for k in studio._split(t.get("skill_ids", "")) if k in skills] + ([f"reviewed_by>{sid('role', t['reviewer_role_id'])}"] if t.get("reviewer_role_id") in roles else []),
             app=r["app"], owner=owner_of(r["app"], r.get("section") or ""), source=f"samanvaya:task_templates/{t['id']}", tags=t.get("kind") or "")
    # products and their publishing come from Samanvaya's `products` and `releases` (read through the same `product` and `release` operations every app uses)
    prods = [p for p in dhi.rows(ctx, "portfolio") if p.get("company") == company]
    rels = [r for r in dhi.rows(ctx, "releases") if r.get("company") == company]
    off = [p["product"] for p in prods if p.get("publishing") == "no"]
    node("products", "Products", "index", 1, "company", f"The {len(prods)} products of {name}, with the apps that make each and what each needs. Open one for its readiness and publishing state.", "")
    node("publishing", "Publishing", "index", 1, "company", f"What is switched on for publishing and the release calendar: {len(rels)} releases; {len(off)} products switched off{' (' + ', '.join(off) + ')' if off else ''}.", "")
    names_ = {p["product"].lower() for p in prods}
    for p in prods:
        made = [a for a in str(p.get("apps") or "").split(",") if a in apps]
        needs = [n for n in str(p.get("needs") or "").split(",") if n.lower() in names_]
        parts = [d for d in divs if d["app"] in made and unit[d["id"]].lower() == p["product"].lower()]  # the divisions that make it: a format of the same name in one of its apps
        state = {"no": "not published (switched off)", "yes": "published"}.get(p.get("publishing", ""), "published unless switched off")
        node(sid("product", p["product"]), p["product"], "product", 2, "products", f"{p['product']}: {state}; status {p.get('status') or 'unknown'}; readiness {p.get('readiness') or 'not recorded'}; made in {', '.join(made) or 'no app yet'}; {len(parts)} divisions{'' if parts else ' (Samanvaya has none for it yet)'}.",
             f"Domain: {p.get('domain') or '-'}. Remaining hours: {p.get('remaining_hours') or '-'}.\n\n{p.get('notes') or ''}",
             [f"made_in>{sid('app', a)}" for a in made] + [f"has_division>{sid('div', d['id'])}" for d in parts] + [f"needs>{sid('product', n)}" for n in needs], app=made[0] if made else "", owner="Virtual CEO", source=f"samanvaya:products/{p['id']}")
    for r in rels:
        node(sid("release", r["id"]), f"{r['product']}: release", "release", 2, "publishing", f"{r['product']} is due {r.get('target_date') or 'on no date yet'} (estimated {r.get('estimated_date') or '-'}, actual {r.get('actual_date') or '-'}); {r.get('status') or 'proposed'}.",
             r.get("notes") or "", [f"of_product>{sid('product', r['product'])}"] if r["product"].lower() in names_ else [], owner="Virtual CEO", source=f"samanvaya:releases/{r['id']}", division=r.get("division") or "")
    knowgraph.sync(folder)
    return {"nodes": sum(count.values()), "byKind": dict(count), "kept": len(kept)}


COMMANDS = {("knowledge", "graph-build"): build}
