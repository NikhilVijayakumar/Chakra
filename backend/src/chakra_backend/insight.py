"""Creative and market decisions per product division, and research on a project before it is built.

Products and their divisions (Film / Action-crime thriller ...) are Dhi's; other apps read only their names and status
here. A decision on a division is made by a person and counts for a while; after that it is due again. Research is an
ordinary NaradaSutra studio project (planning, backlog, sprint) made from the "Project research" workflow of the product,
linked to the project it is for, and its outputs are handed back to that project. The same, shorter, is the marketing and
creative advice on the options of a brainstorming, before one is chosen.

NaradaSutra's teams read the studio projects of the story and voice apps (read only; the one thing written back is the research
hand-over): the project's documents travel with every research on it. Platform and channel research is done once, by the
product's team and the genre's Publishing team, and carries the creative and market decisions so they stay aligned.
Periodic analysis of published works needs the platforms' APIs and waits until something is published.
"""
from __future__ import annotations

import dataclasses
from datetime import date, timedelta

from . import agents, appfeatures, brainstorming, dhi, story, studio, studioprojects, vfs, workflows
from .errors import ChakraError

APPS = ("naradasutra", "kathasutra", "chitrakathasutra", "vani", "dhi")  # who may ask (and the CLI on this machine)
SOURCE_APPS = ("kathasutra", "chitrakathasutra", "vani")  # whose projects NaradaSutra reads and researches
READERS = ("naradasutra",)  # who may read those projects' documents
KINDS = ("creative", "market")
VERDICTS = ("go", "hold", "stop")
WORKFLOW = "Project research: market and creative"
ADVICE = "Brainstorm advice: market and creative"
# done once: type -> (the team's section, or the product's own; what the workflow is called; the project's name)
ONCE = {"platform": ("", "platform requirements and guidelines", "Platform research {product} {division}"),
        "channels": ("Publishing", "Channel rules review", "Channel rules {division}")}
VALID_DAYS = 90
DIRECTION = "direction"  # a division's team writes its creative and marketing direction; repeatable, so it is not one of ONCE
WRITE = {"Plot": "Genre and product marketing direction"}  # a genre's direction (the plot division) is written by NaradaSutra's Direction team; a product's by its own team
WRITE_PRODUCT = "product definition and creative direction"
PLOT = "Plot"  # not a product anyone sells, but every product is built from it
TEAM_SECTION = {PLOT: "Direction"}  # NaradaSutra has no plot team: the genre's direction team does it
_TABLES = """
CREATE TABLE IF NOT EXISTS insight_decision (id INTEGER PRIMARY KEY, division_id TEXT NOT NULL, kind TEXT NOT NULL, decision TEXT NOT NULL,
    reason TEXT, decided_on TEXT NOT NULL, valid_until TEXT NOT NULL, decided_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS insight_research (project_id TEXT PRIMARY KEY, division_id TEXT NOT NULL, source_project_id TEXT, started_on TEXT NOT NULL, started_by TEXT NOT NULL);
"""


def _open(ctx, req: dict):
    """(studio context, actor): a signed-in person, from an app that works with products."""
    company = ctx.cdb or ctx.db
    base = dataclasses.replace(ctx, db=company, cdb=None)
    if req.get("dataSource") == "virtual":
        raise ChakraError("forbidden", "a person works with these decisions")
    if req.get("appId"):
        appfeatures.need_enabled(base, req)
        if studio.app_slug(dataclasses.replace(base, db=studio.studio_db(base), cdb=company), req["appId"]) not in APPS:
            raise ChakraError("forbidden", "this app does not work with product decisions")
    actor = str(req.get("actorId") or "")
    if actor not in dhi.employees(base):
        raise ChakraError("forbidden", "a signed-in employee does this")
    sctx = studio.studio_ctx(base)
    sctx.db.executescript(_TABLES)
    if "verdict" not in {r[1] for r in sctx.db.execute("PRAGMA table_info(insight_decision)")}:
        sctx.db.execute("ALTER TABLE insight_decision ADD COLUMN verdict TEXT NOT NULL DEFAULT ''")  # go, hold or stop; older decisions have none
    return sctx, actor


def _need_reader(sctx, req: dict) -> None:
    if req.get("appId") and studio.app_slug(sctx, req["appId"]) not in READERS:
        raise ChakraError("forbidden", "only NaradaSutra reads the other apps' project documents")


def _divisions(sctx, actor: str) -> list[dict]:
    """Dhi's product divisions the person may see: names, status and whether the product is published, nothing else of Dhi's."""
    base = dataclasses.replace(sctx, db=sctx.cdb, cdb=None)
    mine = dhi.allowed(base, actor)
    companies = {c["id"]: c["name"] for c in dhi.rows(base, "companies")}
    switch = {(r.get("company"), r.get("product")): r.get("publishing") for r in dhi.rows(base, "portfolio")}

    def publishing(r: dict) -> bool:
        """The rule of Dhi's Products screen: a product is published unless switched off, plot and software only when switched on; a division can switch itself off."""
        on = switch.get((r.get("company"), r.get("product")))
        listed = on == "yes" if r.get("product") == PLOT or r.get("company") == "CO002" else on != "no"
        return listed and r.get("publishing") != "no"

    found = [{"id": r["id"], "company": companies.get(r.get("company", ""), ""), "product": r.get("product", ""), "division": r.get("division", ""), "status": r.get("status", ""),
              "publishing": publishing(r)}
             for r in dhi.rows(base, "divisions") if r.get("company") in mine]
    return sorted(found, key=lambda d: d["product"] != PLOT)  # plot first


def _division(sctx, actor: str, division_id) -> dict:
    row = next((d for d in _divisions(sctx, actor) if d["id"] == division_id), None)
    if not row:
        raise ChakraError("not_found", "no such product division")
    return row


def _today() -> date:
    return date.today()


def _latest(sctx) -> dict[tuple[str, str], dict]:
    out = {}
    for r in sctx.db.execute("SELECT * FROM insight_decision ORDER BY id"):
        out[(r["division_id"], r["kind"])] = {"verdict": r["verdict"], "decision": r["decision"], "reason": r["reason"], "decidedOn": r["decided_on"], "validUntil": r["valid_until"],
                                              "expired": r["valid_until"] < _today().isoformat()}
    return out


def divisions(ctx, req: dict) -> dict:
    sctx, actor = _open(ctx, req)
    latest = _latest(sctx)
    items = [d | {k: latest.get((d["id"], k)) for k in KINDS} for d in _divisions(sctx, actor)]
    for d in items:
        d["due"] = [k for k in KINDS if not d[k] or d[k]["expired"]]
    return {"items": items}


def ceo(ctx, req: dict) -> dict:
    """Dhi's CEO, for the apps' chats: who to ask when a decision is the company's."""
    sctx, _ = _open(ctx, req)
    e = agents.ceo(sctx)
    return {"id": e["id"], "name": e["name"]}


def decision_save(ctx, req: dict) -> dict:
    """`{divisionId, kind, decision, verdict?, reason?, validDays?}`: verdict is go, hold or stop. Earlier decisions stay as history."""
    sctx, actor = _open(ctx, req)
    division = _division(sctx, actor, req.get("divisionId"))
    kind = req.get("kind")
    if kind not in KINDS:
        raise ChakraError("validation_failed", "kind is creative or market")
    days = req.get("validDays", VALID_DAYS)
    if type(days) is not int or not 1 <= days <= 730:
        raise ChakraError("validation_failed", "validDays is 1 to 730")
    verdict = str(req.get("verdict") or "")
    if verdict and verdict not in VERDICTS:
        raise ChakraError("validation_failed", f"verdict is one of: {', '.join(VERDICTS)}")
    sctx.db.execute("INSERT INTO insight_decision (division_id, kind, decision, reason, decided_on, valid_until, decided_by, verdict) VALUES (?,?,?,?,?,?,?,?)",
                    (division["id"], kind, studio._t(req, "decision", required=True, limit=8000), studio._t(req, "reason", limit=8000),
                     _today().isoformat(), (_today() + timedelta(days=days)).isoformat(), actor, verdict))
    sctx.db.commit()
    return {"saved": True}


def readiness(ctx, req: dict) -> dict:
    """What stands between each product division and building it: a current creative and market decision with a verdict of go, and the platform
    and channel research (done once) started. `ready` only when nothing is missing; `blocked` names a hold or stop."""
    sctx, actor = _open(ctx, req)
    latest = _latest(sctx)
    names = {p["id"]: p["name"] for p in studio._rows(sctx, "studio_projects")}
    started = {(l["division_id"], k) for l in sctx.db.execute("SELECT * FROM insight_research") if l["project_id"] in names
               for k, (_, _, title) in ONCE.items() if names[l["project_id"]].startswith(title.split("{")[0])}
    items = []
    for d in _divisions(sctx, actor):
        missing, blocked = [], []
        for k in KINDS:
            got = latest.get((d["id"], k))
            if not got:
                missing.append(f"{k} decision")
            elif got["expired"]:
                missing.append(f"{k} decision is out of date")
            elif got["verdict"] in ("hold", "stop"):
                blocked.append(f"{k} decision: {got['verdict']}")
            elif not got["verdict"]:
                missing.append(f"{k} decision has no verdict")
        if d["product"] != PLOT:
            missing += [f"{k} research" for k in ONCE if (d["id"], k) not in started]
        items.append(d | {"missing": missing, "blocked": blocked, "ready": not missing and not blocked})
    return {"items": items}


def decision_list(ctx, req: dict) -> dict:
    sctx, actor = _open(ctx, req)
    division = _division(sctx, actor, req.get("divisionId"))
    rows = sctx.db.execute("SELECT * FROM insight_decision WHERE division_id=? ORDER BY id DESC", (division["id"],))
    return {"items": [{"kind": r["kind"], "verdict": r["verdict"], "decision": r["decision"], "reason": r["reason"], "decidedOn": r["decided_on"], "validUntil": r["valid_until"]} for r in rows]}


def _projects_of(sctx, apps: tuple[str, ...]) -> list[dict]:
    divs = {d["id"]: d for d in studio._rows(sctx, "divisions") if d["app"] in apps}
    packs = {g["id"]: g["name"] for g in studio._rows(sctx, "genre_packs")}
    return [{"id": p["id"], "name": p["name"], "app": divs[p["division_id"]]["app"], "genre": packs.get(divs[p["division_id"]]["genre_pack_id"], "")}
            for p in studio._rows(sctx, "studio_projects") if p["division_id"] in divs and p["status"] == "active"]


def _brainstorms(sctx, actor: str, project_id: str) -> list[dict]:
    """Brainstormings of a project that wait for a decision, with their ranked options."""
    p = studioprojects._p(sctx, {"projectId": project_id, "actorId": actor}, write=False)
    found = []
    for path in vfs.listing(sctx, f"projects/{project_id}/brainstorming"):
        session = vfs.read_json(sctx, path)
        if session["decision"]:
            continue
        task = studioprojects._own_task(p, session["tasks"][-1]["taskId"])
        if task["status"] != "done" or not task.get("output_ref"):
            continue
        answer = studioprojects.artifact_read(sctx, {"projectId": project_id, "actorId": actor, "path": task["output_ref"]})["content"]
        try:
            options = brainstorming.recommendation(answer)["options"]
        except ChakraError:
            continue  # not a usable recommendation yet
        found.append({"id": session["id"], "objective": session["objective"], "options": options})
    return found


def source_projects(ctx, req: dict) -> dict:
    sctx, actor = _open(ctx, req)
    return {"items": [p | {"brainstorms": _brainstorms(sctx, actor, p["id"])} for p in _projects_of(sctx, SOURCE_APPS)]}


def _team(sctx, division: dict, workflow: str, team_section: str = "") -> tuple[dict, dict]:
    """The NaradaSutra team and workflow for a product division."""
    packs = {g["id"]: g["name"].lower() for g in studio._rows(sctx, "genre_packs")}
    section = (team_section or TEAM_SECTION.get(division["product"], division["product"])).lower()
    team = next((d for d in studio._rows(sctx, "divisions") if d["app"] == "naradasutra" and d["status"] == "active"
                 and packs.get(d["genre_pack_id"]) == division["division"].lower() and studio.division_section(sctx, d).lower() == section), None)
    flow = next((w for w in studio._rows(sctx, "workflows") if w["app"] == "naradasutra" and w["status"] == "active"
                 and w["section"].lower() == section and workflow in w["name"]), None)
    if not team or not flow:
        raise ChakraError("validation_failed", f"NaradaSutra has no research team or workflow for {division['product']} / {division['division']}")
    return team, flow


def _aligned(sctx, actor: str, division: dict) -> str:
    """The creative and market decisions that hold for this division: its own, and the plot's of the same genre."""
    latest = _latest(sctx)
    lines = [f"{d['product']} {kind}: {latest[(d['id'], kind)]['decision']}" for d in _divisions(sctx, actor)
             if d["division"] == division["division"] and d["product"] in (PLOT, division["product"]) for kind in KINDS if (d["id"], kind) in latest]
    return "\nDecisions to stay in line with:\n" + "\n".join(lines) if lines else ""


def _documents(sctx, actor: str, project_id: str) -> list[dict]:
    """The finished documents of a source project, the story record first; research handed back to it is left out."""
    p = studioprojects._p(sctx, {"projectId": project_id, "actorId": actor}, write=False)
    own = {t["id"]: t["output_ref"] for t in [*p.rows("Archive"), *p.rows("Backlog")] if t.get("output_ref")}
    found = [o for o in _outputs(sctx, p) if not own[o["taskId"]].startswith("research/")]
    return sorted(found, key=lambda o: o["title"] != story.RECORD_TASK)


def source_read(ctx, req: dict) -> dict:
    """`{sourceProjectId}`: a story or voice project's documents, for NaradaSutra to read."""
    sctx, actor = _open(ctx, req)
    _need_reader(sctx, req)
    if not any(p["id"] == req.get("sourceProjectId") for p in _projects_of(sctx, SOURCE_APPS)):
        raise ChakraError("not_found", "no such project")
    return {"items": _documents(sctx, actor, req["sourceProjectId"])}


def research_start(ctx, req: dict) -> dict:
    """`{divisionId, type?, sourceProjectId?, brainstormId?, title?, setting?, premise?, notes?}`. With a source project, its core
    idea (title, setting, premise) is needed, or the brainstorming whose options want advice. Without a project, it is the periodic
    research of the division itself. `type` platform or channels is the research done once; `direction` has the division's team write its creative and marketing direction (`notes`: the direction now in force)."""
    sctx, actor = _open(ctx, req)
    division = _division(sctx, actor, req.get("divisionId"))
    once, writing = req.get("type"), req.get("type") == DIRECTION
    if once and not writing and (once not in ONCE or not division["publishing"]):
        raise ChakraError("validation_failed", "type is platform, channels or direction, for a product that is published")
    if writing:
        once = None
        section, wanted, title = "", WRITE.get(division["product"], WRITE_PRODUCT), ""
    else:
        section, wanted, title = ONCE[once] if once else ("", ADVICE if req.get("brainstormId") else WORKFLOW, "")
    team, flow = _team(sctx, division, wanted, section)
    source = None
    if req.get("sourceProjectId"):
        source = next((p for p in _projects_of(sctx, SOURCE_APPS) if p["id"] == req["sourceProjectId"]), None)
        if not source:
            raise ChakraError("not_found", "no such project to research")
    if once:
        name = title.format(**division)
        brief = f"{flow['name']}: {division['product']}, {division['division']}. Done once: platforms, their rules, formats and the APIs they offer."
    elif writing:
        brief = (f"Write the creative and marketing direction: {division['product']}, {division['division']}.\n"
                 "Say audience, promise, hook, tone, what to include and leave out, content warnings and the marketing angle. "
                 "Tie each choice to evidence, or mark it a hypothesis. Keep it in line with the decisions below and the direction now in force, which you may improve but not contradict without saying why.")
        name = f"Direction {division['product']} {division['division']} {_today().isoformat()}"
        again = sum(r["name"].startswith(name) for r in studio._rows(sctx, "studio_projects"))  # written again the same day
        name += f" ({again + 1})" if again else ""
    elif req.get("brainstormId"):
        session = next((b for b in _brainstorms(sctx, actor, source["id"]) if b["id"] == req["brainstormId"]), None) if source else None
        if not session:
            raise ChakraError("not_found", "no brainstorming of that project is waiting for a decision")
        options = "\n".join(f"{o['id']}. {o['approach']} (trade-offs: {o['tradeoffs']})" for o in session["options"])
        brief = (f"Advise which option to choose: {division['product']}, {division['division']}.\nProject: {source['name']}\nObjective: {session['objective']}\n"
                 f"Options:\n{options}\n\nSay which you would choose from your own expertise, and why. The product owner decides.")
        name = f"Advice {source['name']} {session['id'][3:9]}"
    elif source:
        idea = {k: studio._t(req, k, required=True, limit=4000) for k in ("title", "setting", "premise")}
        brief = (f"Research before building: {division['product']}, {division['division']}.\nProject: {source['name']}\nStory name: {idea['title']}\nSetting: {idea['setting']}\n"
                 f"Core idea: {idea['premise']}\n\nSay what the market and the creative direction support, and suggest changes to the idea with reasons.")
        name = f"Research {idea['title']}"
    else:
        brief = (f"Periodic research of the product division {division['product']}, {division['division']}: audience, trends, comparable works and the creative direction. "
                 "No single story: say what has changed and what should be decided again.")
        name = f"Research {division['product']} {division['division']} {_today().isoformat()}"
    notes = studio._t(req, "notes", limit=4000)
    brief += (f"\nOwner's notes: {notes}" if notes else "") + _aligned(sctx, actor, division)
    if source:
        # ponytail: the documents are cut to what a task can carry; hand them over as files when stories outgrow it
        brief += "".join(f"\n\n--- {source['name']}: {d['title']} ---\n{d['content']}" for d in _documents(sctx, actor, source["id"]))
    link = (division["id"], source["id"] if source else "", _today().isoformat(), actor)
    caller = {k: req[k] for k in ("appId", "dataSource", "company") if k in req}
    made = workflows.project_start(sctx, caller | {"actorId": actor, "divisionId": team["id"], "workflowId": flow["id"],
                                                   "name": name[:80], "inputs": brief[:workflows.MAX_INPUT]}, research_link=link)
    if "approval" in made:
        return made
    sctx.db.execute("INSERT INTO insight_research VALUES (?,?,?,?,?)", (made["projectId"], *link))
    sctx.db.commit()
    return {"projectId": made["projectId"]}


def _link(sctx, project_id) -> dict:
    row = sctx.db.execute("SELECT * FROM insight_research WHERE project_id=?", (str(project_id),)).fetchone()
    if not row:
        raise ChakraError("not_found", "no such research")
    return dict(row)


def _outputs(sctx, p) -> list[dict]:
    out = []
    for t in [*p.rows("Archive"), *p.rows("Backlog")]:
        if t.get("output_ref"):
            row = sctx.db.execute("SELECT body FROM artifact_versions WHERE project_id=? AND path=? ORDER BY version DESC LIMIT 1", (p.id, t["output_ref"])).fetchone()
            if row:
                out.append({"taskId": t["id"], "title": t["title"], "content": row["body"]})
    return out


def research_list(ctx, req: dict) -> dict:
    """`{sourceProjectId?}`: each research with its sprints, epics, stories, tasks and outputs."""
    sctx, actor = _open(ctx, req)
    seen = {d["id"]: d for d in _divisions(sctx, actor)}
    names = {p["id"]: p["name"] for p in studio._rows(sctx, "studio_projects")}
    people = {e["id"]: e["name"] for e in studio._rows(sctx, "virtual_employees")}
    wanted = str(req.get("sourceProjectId") or "")
    items = []
    for link in sctx.db.execute("SELECT * FROM insight_research ORDER BY started_on DESC, project_id DESC").fetchall():
        if link["division_id"] not in seen or (wanted and link["source_project_id"] != wanted) or link["project_id"] not in names:
            continue
        p = studioprojects._p(sctx, {"projectId": link["project_id"], "actorId": actor}, write=False)
        items.append({
            "projectId": p.id, "name": names[p.id], "startedOn": link["started_on"], "division": seen[link["division_id"]],
            "sourceProjectId": link["source_project_id"], "sourceProject": names.get(link["source_project_id"], ""),
            "sprints": [{"name": s["name"], "status": s["status"]} for s in p.rows("Sprints")],
            "epics": [e["title"] for e in p.rows("Epics")],
            "stories": [{"title": i["title"], "status": i["status"]} for i in p.rows("Items")],
            "tasks": [{"id": t["id"], "title": t["title"], "status": t["status"], "assignee": people.get(t["assignee_id"], ""), "sprint": bool(t.get("sprint_id"))}
                      for t in [*p.rows("Backlog"), *p.rows("Archive")]],
            "outputs": _outputs(sctx, p)})
    return {"items": items}


def research_share(ctx, req: dict) -> dict:
    """`{projectId}`: hand the research outputs back to the project they are for, as a versioned document of that project."""
    sctx, actor = _open(ctx, req)
    link = _link(sctx, req.get("projectId"))
    division = _division(sctx, actor, link["division_id"])
    if not link["source_project_id"]:
        raise ChakraError("validation_failed", "this research is not for a project")
    p = studioprojects._p(sctx, {"projectId": link["project_id"], "actorId": actor}, write=False)
    outputs = _outputs(sctx, p)
    if not outputs:
        raise ChakraError("validation_failed", "the research has no result yet")
    text = f"# Market and creative research: {division['product']}, {division['division']}\n\n" + "\n\n".join(f"## {o['title']}\n\n{o['content']}" for o in outputs)
    there = {"projectId": link["source_project_id"], "actorId": actor}
    saved = studioprojects.artifact_save(sctx, there | {"path": f"research/{link['project_id']}.md", "content": text, "reason": "research handed back by NaradaSutra"})
    # the project shows documents by their task: one backlog task, for its product owner to take into a sprint
    source = studioprojects._p(sctx, there, manager=True)
    task = next((t for t in [*source.rows("Backlog"), *source.rows("Archive")] if t.get("output_ref") == saved["path"]), None)
    if not task:
        owner = next((m["employee_id"] for m in source.pm if str(m["is_product_owner"]).upper() == "TRUE"), "")
        task = studioprojects.task_add(sctx, there | {"record": {"title": f"Review research: {division['product']}, {division['division']}"[:200], "assignee_id": owner,
                                                                "objective": "Read the market and creative research and say which suggested changes to make, with reasons.",
                                                                "inputs": text[:studioprojects.MAX_FIELD]}})["task"]
        source.put("Backlog", task | {"output_ref": saved["path"]})
    return {"path": saved["path"], "version": saved["version"], "taskId": task["id"]}


COMMANDS = {("insight", "divisions"): divisions, ("insight", "ceo"): ceo, ("insight", "decision-save"): decision_save, ("insight", "decision-list"): decision_list, ("insight", "readiness"): readiness,
            ("insight", "source-projects"): source_projects, ("insight", "source-read"): source_read, ("insight", "research-start"): research_start, ("insight", "research-list"): research_list,
            ("insight", "research-share"): research_share}
