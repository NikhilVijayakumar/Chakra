"""Knowledge is made through Yojana. Each company (a Samanvaya app) has ONE knowledge project, owned by the CEO. Companies never share knowledge.

    Epic   one per area: a division (its product owner owns it) or the company (the CEO owns it).
    Story  one per node of the knowledge graph (an app, a division...), or one employee's own knowledge and memory.
    Tasks  made from the task templates of the owner's own team, each given to a person of that team: plan, check the data, discuss, resolve, write nodes.

No role is made for this: the owner, the people who check and write, and those who add points are the AI employees a division already has. The writer answers with graph nodes, which are
knowledge as soon as they are written; nobody verifies them. The wording of each task is its task template in Samanvaya, which an owner may edit. Yojana keeps who did what.
This module names no app, company or role: the division that holds the project is chosen once (`knowledge.flowSetup`).
"""
from __future__ import annotations

import copy
import json
import re
import time
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

from . import delivery, harness, knowchunks, knowdata, knowtemplate, projects, records, reviewpoints, stores, studio, studioprojects, workflows
from .errors import ChakraError

CONFIG, RUN, PICK = "knowflow", "knowrun", "knowpick"
HARNESS_KEYS = ("harness", "model", "reviewHarness", "reviewModel")
NAME = "Create knowledge"
CHUNK = 20  # tasks one press of Run may carry out
STAGES = (("Planning", "Say what is to be made and what the data lacks."), ("Discussion", "Each role adds its points; conflicts are set out."),
          ("Implementation", "Write the document."), ("Verification", "Check every claim against the data."))
VERDICT = re.compile(r"VERDICT:\s*(PASS|FAIL)\b:?\s*(.*)", re.I)
KINDS = ("common", "private", "employee", "memory")
OPEN = ("ready", "running")
FIELD = 12_000  # characters of data one task reads directly; a task field holds 20,000 and the model's context is about 100,000
MAX_CHUNKS = 8  # so a store's data may be about 96,000 characters; beyond that it must be split


def project_ids(ctx) -> set[str]:
    """The Yojana projects that make knowledge. They are worked and watched in the Knowledge menu: nothing about them goes to Telegram or mail, and no director is asked to decide them."""
    return {r["project_id"] for r in records.rows(ctx, CONFIG) if r.get("project_id")}


def _base(req: dict) -> dict:
    return {k: req[k] for k in ("appId", "actorId") if k in req}


def _picks(ctx, req: dict) -> dict[str, dict]:
    """The harness and model the calling app chose for each company (every app chooses its own; Dhi's choice is the company's). company -> the choice; empty for Dhi and Chakra's own windows."""
    mine = stores.viewer(ctx, req)
    return {r["id"].split("|")[0]: r for r in records.rows(ctx, PICK) if mine and r["id"].endswith(f"|{mine}")}


def _config(ctx, app: str) -> dict:
    row = next((r for r in records.rows(ctx, CONFIG) if r["app"] == app), None)
    if not row:
        raise ChakraError("validation_failed", f"choose the division that makes knowledge for {app or 'this company'} first (Stores tab > Workflow)")
    return row


def _roles(s, app: str) -> dict[str, dict]:
    return {r["name"]: r for r in studio._rows(s, "role_templates") if r["app"] == app and r["status"] == "active"}


def options(ctx, req: dict) -> dict:
    """The divisions that could make knowledge, with the roles their teams hold; each company's current choice; the Yojana projects a store could be made from."""
    stores._reader(req)
    s = copy.copy(studio.studio_ctx(ctx))
    s.memo = {}  # each studio table is read once for this request, not once per division
    held = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    out = [{"id": d["id"], "name": d["name"], "app": d["app"], "roles": sorted({held.get(e["role_template_id"], "") for e in studio.team_of(s, d)} - {""})}
           for d in studio._rows(s, "divisions") if d.get("status", "active") == "active"]
    knowledge = {r["project_id"] for r in records.rows(ctx, CONFIG)}
    divs = {d["id"]: d["app"] for d in studio._rows(s, "divisions")}
    projs = [{"id": p["id"], "name": p["name"], "app": divs.get(p["division_id"], "")} for p in studio._rows(s, "studio_projects") if p["status"] == "active" and p["id"] not in knowledge]
    picks = _picks(ctx, req)
    configs = [c | {k: picks[c["app"]].get(k, "") for k in HARNESS_KEYS} if c["app"] in picks else c for c in records.rows(ctx, CONFIG)]  # what this app chose, else the company's
    return {"divisions": [x for x in out if x["roles"]], "configs": configs, "projects": projs}


def _template(s, req: dict, app: str, role: str, title: str, objective: str, kind: str = "work", stage: str = "", schema: str = "", reviewer: str = "", runtimes: list[str] | None = None,
              *, skill: str = "", skills: tuple[str, ...] = ()) -> str:
    """A task template for a role, made once."""
    roles = _roles(s, app)
    if role not in roles:
        raise ChakraError("not_found", f"the app has no role {role}")
    old = next((t for t in studio._rows(s, "task_templates") if t["role_template_id"] == roles[role]["id"] and t["title"] == title), None)
    if old:
        return old["id"]
    made = studio._simple_add("task_templates")(s, req | {"roleTemplateId": roles[role]["id"], "title": title, "objective": objective, "kind": kind, "stage": [stage] if stage else [],
                                                          "outputSchema": schema, "retryMax": "1", **({"reviewerRoleId": roles[reviewer]["id"]} if reviewer in roles else {}), **({"runtimes": runtimes} if runtimes else {}),
                                                          **({"skillIds": list(skills)} if skills else {"skillIds": [skill]} if skill and any(x["id"] == skill for x in studio._rows(s, "skills")) else {})})
    return made["task_template"]["id"]


def setup(ctx, req: dict) -> dict:
    """`{divisionId, owner}`: make the company's one knowledge project in Yojana (with a milestone and a sprint). `owner` is the CEO's role in the division's team. Nothing else is set up:
    each story takes its epic, its owner and its people from the node it is about, and its task templates are made from the roles of those people."""
    actor = stores._writer(req)
    s, base = studio.studio_ctx(ctx), _base(req)
    div = studio._get(s, "divisions", req.get("divisionId"), "division")
    app, section = div["app"], studio.division_section(s, div)
    key = str(req.get("company") or app)  # the knowledge company: a Dhi company (several apps) or, by default, the division's own app
    owner = records.text(req, "owner", required=True)
    roles = _roles(s, app)
    if owner not in roles or roles[owner]["id"] not in {e["role_template_id"] for e in studio.team_of(s, div)}:
        raise ChakraError("validation_failed", f"the division's team holds no {owner}")
    old = next((r for r in records.rows(ctx, CONFIG) if r["app"] == key), None)
    row = {"app": key, "division_id": div["id"], "owner": owner, "section": section,
           "project_id": (old or {}).get("project_id", ""), "milestone_id": (old or {}).get("milestone_id", ""), "sprint_id": (old or {}).get("sprint_id", ""),
           **{k: (old or {}).get(k, "") for k in ("harness", "model", "reviewHarness", "reviewModel", "admin")}}
    if not row["project_id"]:  # the company's one knowledge project, made by the CEO (one that an earlier, unfinished setup made is used again, not duplicated)
        title = f"Knowledge: {req.get('companyName') or key}"[:80]
        made = next((p for p in studio._rows(s, "studio_projects") if p["name"] == title and p["division_id"] == div["id"]), None)
        row["project_id"] = made["id"] if made else studioprojects.project_create(s, base | {"name": title, "divisionId": div["id"]})["projectId"]
    pbase = base | {"projectId": row["project_id"]}
    if not row["milestone_id"]:
        row["milestone_id"] = studioprojects.milestone_save(studioprojects._sctx(s), pbase | {"name": "Knowledge"})["milestone"]["id"]
    if not row["sprint_id"]:
        today = date.today()
        sprint = studioprojects._via(projects.sprint_create)(s, pbase | {"name": "Knowledge", "start": today.isoformat(), "end": (today + timedelta(days=365)).isoformat(),
                                                                       "goal": "Make and keep the company's knowledge"})["sprint"]
        studioprojects._via(projects.sprint_start)(s, pbase | {"sprintId": sprint["id"]})
        row["sprint_id"] = sprint["id"]
    return {"config": records.save(ctx, CONFIG, old["id"] if old else records.next_id(ctx, CONFIG, "KFW"), row, actor, "flow-setup")}


def _own_text(ctx, s, employee_id: str, store) -> str:
    """What this employee read lately (short-term) and what they already wrote for themselves: the material of their memory."""
    m = stores._Map(ctx, s)
    parts = []
    for path in stores._recent(ctx, employee_id):
        try:
            node = stores.node_of(m, path, None)
        except ChakraError:
            continue
        if node["body"]:
            parts.append(f"## {node['title']} ({path.replace('/', ' > ')})\n{node['body'][:1500]}")
    mine = store / "employees" / employee_id
    if mine.is_dir():
        parts += [f"## {d['title']} (written by them)\n{d['body'][:1500]}" for d in knowdata._docs(mine) if d["file"] != "memory.md"]
    return "\n\n".join(parts)


GUIDE = {
    "plan": "Plan the knowledge to be made: what it should say, for whom, from which data, and which roles must add their points. If the data is given as digests, plan from them.",
    "check": "Compare the data with what the node or store needs. List what is missing and any two sources that disagree. Do not fill gaps from your own knowledge.",
    "points": ("Read the data and what has been said. Add the points your role makes: what matters, what is wrong, what is missing. "
               "If you disagree with an earlier point, say which and why. Speak for your role only."),
    "resolve": ("Set out each conflict between the points and sources: who said what, and what is agreed. Do not rule. "
                "End with a section `## Open` listing, one `- ` line each, every conflict still unresolved; write `- none` if there is none."),
    "digest": ("Write down every fact, name, number, date and decision in this piece of data, each with the title of the document it came from. "
               "Interpret nothing and leave nothing out that may matter."),
    "extract": ("Return one JSON object with facts, entities, relationships and uncertainties. Identify named products and other entities, their aliases, terms and relationships. "
                "Use an existing graph ID if the input identifies it. Record literal quotes with the labeled source reference for important claims. "
                "Preserve exact names and quantities in a compact result so later tasks can use it."),
    "reconcile": ("Reconcile the facts and entity candidates from the extraction tasks. Prefer explicit existing graph IDs, keep aliases and literal evidence, and keep different meanings separate. "
                  "Account for earlier team points and list conflicts under `## Open`, one `- ` line each, or `- none`."),
    "graph": "Add the nodes the writer answered with to the graph, under the node the brief names. Plain code does it; it stops if the answer is not a JSON list of nodes, and the writer answers again.",
    "write": ("Write the knowledge as small linked nodes of a graph, not as one document. Answer with ONLY a JSON array (no other text), each item "
              '{"id": "lower.case.id", "title": "...", "kind": "concept|index|decision|memory|workflow|role|skill|task|team|product|tool", "parent": "<id of the index it hangs under>", '
              '"summary": "one or two sentences that explain it", "body": "the detail in short Markdown", "tier": "short|normal|deep", "tags": ["..."], "links": [{"rel": "...", "to": "<id>"}]}. '
              "Hang new nodes under the node the brief names (or under an index you create in the same answer, which says what is below it and how its parts connect). Keep every node small: one idea. "
              "Connect it: name what it depends on, belongs to, uses or contradicts, by the ids of existing nodes (given to you) or of your own. Put detail you would only need when digging in at tier deep. "
              "Only the data, the points and the agreed resolutions go in; say nothing the data does not support."),
}
ENTITY_WRITE = GUIDE["write"].replace("ONLY a JSON array (no other text)", "ONLY a JSON object with a `nodes` array") + (
    " Use kind `term` for glossary terms. Each node may include `aliases` (strings), `canonical_id` (an existing graph ID if known), and `evidence` (objects with `ref` and exact `quote`). "
    "Cite labeled source refs and exact quotes from the inputs. Give distinct entities with the same title different descriptive IDs. "
    "Connect to existing catalogue entities by their IDs and write a separate node for new explanatory knowledge.")


def _graph_context(ctx, company: str, parent: str) -> str:
    """The node the new knowledge hangs under, and its neighbours with their ids, so the writer connects to what exists."""
    from . import knowgraph

    try:
        db = knowgraph.sync(knowgraph._folder(ctx, company))
    except ChakraError:
        return "GRAPH: none yet. Create the top index first."
    row = db.execute("SELECT id, title, summary FROM node WHERE id=?", (parent,)).fetchone()
    kids = db.execute("SELECT id, title, kind FROM node WHERE parent=? ORDER BY title LIMIT 60", (parent,)).fetchall()
    if not row:
        return f"GRAPH: there is no node '{parent}'; hang your nodes under an index you create."
    return (f"GRAPH: new nodes hang under `{row['id']}` ({row['title']}): {row['summary']}\nNodes already under it (id: title, kind): "
            + "; ".join(f"{k['id']}: {k['title']} ({k['kind']})" for k in kids) + ("" if kids else "none yet"))


def _graph_data(ctx, company: str, node: str) -> list[dict]:
    """The input of a story about one node of the graph: the node, what is directly below it, what it links to and what links to it, each with its explanation, links and the start of its detail,
    as many as fit (the nearest first). A cohort is chosen by its node: an app, a division, a workflow."""
    from . import knowgraph

    db = knowgraph.sync(knowgraph._folder(ctx, company))
    if not db.execute("SELECT 1 FROM node WHERE id=?", (node,)).fetchone():
        raise ChakraError("not_found", f"no node '{node}' in the graph")
    near = [node]
    near += [r["id"] for r in db.execute("SELECT id FROM node WHERE parent=? ORDER BY (kind='index') DESC, kind, title", (node,))]
    near += [r["dst"] for r in db.execute("SELECT dst FROM link WHERE src=?", (node,))] + [r["src"] for r in db.execute("SELECT src FROM link WHERE dst=?", (node,))]
    out, size = [], 0
    for id_ in dict.fromkeys(near):
        r = db.execute("SELECT * FROM node WHERE id=?", (id_,)).fetchone()
        if not r:
            continue
        links = "; ".join(f"{x['rel']}>{x['dst']}" for x in db.execute("SELECT rel, dst FROM link WHERE src=? LIMIT 12", (id_,)))
        text = f"[{r['kind']}] id={id_}{' (this is the node the story is about)' if id_ == node else ''}\n{r['summary']}\n{('links: ' + links) if links else ''}"
        body = knowgraph._parse(knowgraph._folder(ctx, company) / f"{id_}.md")["body"][:500 if id_ != node else 2500]
        text += ("\n" + body) if body.strip() else ""
        if size + len(text) > MAX_CHUNKS * FIELD - 6000:
            out.append({"title": "More nodes", "body": f"There are {len(near) - len(out)} more nodes near it; make knowledge for a child node to cover them."})
            break
        out.append({"title": r["title"], "body": text, "source": f"graph:{id_}", "look": {"division": r["division"]}})
        size += len(text)
    return out


def _material(ctx, s, folder, define: dict, kind: str, who: dict | None, title: str, focus: str, division: str = "", parent: str = "company", node: str = "",
              *, chunk_limit: int = knowchunks.CHUNK_CHARS) -> tuple[str, list[dict], dict]:
    """Assemble the shared instructions and source pieces for the run."""
    data = _graph_data(ctx, define["app"], node) if node else knowdata._docs(folder / "data")
    if division:  # one division's part of a store too large to read at once
        data = [d for d in data if (d.get("look", {}).get("division") or "general") == division]
    if kind == "memory":
        text = _own_text(ctx, s, who["id"], folder)
        if not text:
            raise ChakraError("validation_failed", f"{who['name']} has read nothing of {define['title']} lately and has written nothing, so there is no memory to make yet")
        data = [{"title": "What was read lately, and their own knowledge", "body": text}]
    if not data:
        raise ChakraError("validation_failed", f"{define['title']} has no data yet: add some first")
    what = {"common": "common knowledge", "private": "private knowledge of the store (for its members and owners only)",
            "employee": f"the knowledge {who['name']} needs of this store, written for them" if who else "",
            "memory": f"the memory of {who['name']}: a short digest of what they read lately and know of this store, for quick recall" if who else ""}[kind]
    head = [f"MAKE: {what} called '{title}'. STORE: {define['title']}. {define['purpose']}", f"THE STORE NEEDS: {'; '.join(define['needs']) or 'not written'}", *([f"FOCUS: {focus}"] if focus else [])]
    head.append(_graph_context(ctx, define["app"], parent))  # what is already known around the place the new nodes hang: build on it, do not start again
    if kind in ("private", "employee"):
        common = "\n\n".join(f"## {d['title']}\n{d['body'][:2500]}" for d in knowdata._docs(folder / "common"))[:4000]
        head.append("COMMON KNOWLEDGE\n" + (common or "none yet"))
    if kind in ("common", "private"):
        chunks, spans = knowchunks.prepare(data, folder.name, chunk_limit)
        if not spans:
            raise ChakraError("validation_failed", f"{define['title']} has no source text to extract")
        return "\n\n".join(head), chunks, spans
    chunks = [""]
    for d in data:
        body = d["body"]
        for offset in range(0, max(len(body), 1), FIELD - 200):
            block = f"## {d['title'][:160]}\n{body[offset:offset + FIELD - 200]}"
            if chunks[-1] and len(chunks[-1]) + len(block) + 2 > FIELD:
                chunks.append("")
            chunks[-1] += ("\n\n" if chunks[-1] else "") + block
    if len(chunks) > MAX_CHUNKS:
        raise ChakraError("validation_failed", f"{define['title']} has about {sum(map(len, chunks)):,} characters of data; one story reads at most {MAX_CHUNKS * FIELD:,}. Split the store")
    return "\n\n".join(head), [{"text": chunk} for chunk in chunks], {}


def _epic(s, base: dict, cfg: dict, title: str, goal: str) -> str:
    """The area's epic in the company's project: made once, its goal naming who owns it."""
    p = studioprojects._p(s, base | {"projectId": cfg["project_id"]}, manager=True)
    found = next((e for e in p.rows("Epics") if e["title"] == title[:80]), None)
    if found:
        return found["id"]
    return studioprojects.epic_save(studioprojects._sctx(s), base | {"projectId": cfg["project_id"], "milestoneId": cfg["milestone_id"], "title": title[:80], "goal": goal})["epic"]["id"]


def _join(s, pid: str, person: dict, role: str) -> None:
    """Add a person to the project when a task is given to them (a task can only go to a member), as `project_create` adds a team."""
    sctx = studioprojects._sctx(s)
    p = studioprojects._p(s, {"projectId": pid}, manager=True)
    if any(m["employee_id"] == person["id"] for m in p.pm):
        return
    have = next((r for r in p.rows("Roles") if r["name"] == role), None)
    if not have:
        have = {"id": f"R{len(p.rows('Roles')) + 1:03d}", "name": role}
        projects._put(sctx, pid, "Roles", have)
    projects._store_member(sctx, {"project_id": pid, "employee_id": person["id"], "is_product_owner": "FALSE", "allocation": str(projects.ALLOCATION[0]), "status": "active"})
    projects._put(sctx, pid, "Members", {"employee_id": person["id"], "role_id": have["id"]})


def _area(ctx, s, cfg: dict, node: str) -> dict:
    """The division a story about this node belongs to: a division node's own, else the division that holds the knowledge project (the CEO's)."""
    from . import knowgraph

    if node:
        row = knowgraph.sync(knowgraph._folder(ctx, cfg["app"])).execute("SELECT sources FROM node WHERE id=?", (node,)).fetchone()
        found = re.search(r"divisions/(DIV\d+)", row["sources"] if row else "")
        if found:
            return studio._get(s, "divisions", found.group(1), "division")
    return studio._get(s, "divisions", cfg["division_id"], "division")


def start(ctx, req: dict, *, assigned: dict | None = None) -> dict:
    """`{store, kind: common|private|employee|memory, node?, parent?, employeeId?, title?, focus?, contributors?: [role]}`: add the story to its area's epic in the company's project, with its tasks.
    The area is the division of the node: its product owner owns the epic and plans, and its own people check, discuss and write. A node of no division (an app, the company) belongs to the CEO.
    Nothing runs until Run."""
    actor = stores._writer(req)
    s, base = studio.studio_ctx(ctx), _base(req)
    folder = knowdata._folder(ctx, str(req.get("store") or ""))
    define = knowdata._define(folder)
    cfg = _config(ctx, define["app"])
    kind = str(req.get("kind") or "common")
    if kind not in KINDS:
        raise ChakraError("validation_failed", f"kind is one of {', '.join(KINDS)}")
    if assigned is None and kind in ("common", "private"):
        from . import knowdelivery

        profile = knowdelivery.profile(ctx, define["app"])
        if profile:
            return knowdelivery.start(ctx, req, cfg, profile)
    if assigned:
        existing = next((r for r in records.rows(ctx, RUN) if r.get("deliveryKey") == assigned["key"]), None)
        if existing:
            return {"run": existing}
    node = str(req.get("node") or "")  # the node of the graph this story is about: its input is that node and its neighbours, not the store's data
    docs = [] if node else knowdata._docs(folder / "data")
    if assigned is None and kind in ("common", "private") and not node and not req.get("division") and sum(len(d["body"]) for d in docs) > MAX_CHUNKS * FIELD:
        # a store too large for one story is made division by division: each story reads that division's data only
        parts = sorted({d["look"]["division"] or "general" for d in docs})
        title0 = records.text(req, "title")[:100] or define["title"]
        return {"runs": [start(ctx, req | {"division": g, "title": f"{title0}: {g}"})["run"] for g in parts]}
    div = studio._get(s, "divisions", assigned["division"], "delivery division") if assigned else _area(ctx, s, cfg, node)
    team = studio.team_of(s, div)
    held = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    app = div["app"]
    who = None
    if kind in ("employee", "memory"):
        who = next((e for e in team if e["id"] == str(req.get("employeeId") or "")), None)
        if not who:
            raise ChakraError("validation_failed", "that employee is not in the team of the division that owns this knowledge")
    title = records.text(req, "title")[:120] or ("Memory" if kind == "memory" else who["name"] if who else "")
    if not title:
        raise ChakraError("validation_failed", "title is required")
    focus = records.text(req, "focus")
    # who answers for it: a division's product owner (else a team lead); the CEO for what no division owns. Who does it: the owner's own people, a lead first.
    if assigned:
        owner = next((e for e in team if e["id"] == assigned["lead"]), None)
    elif div["id"] != cfg["division_id"]:
        owner = next((e for e in team if e["level"] == "owner"), None) or next((e for e in team if e["level"] == "lead"), None)
    else:
        owner = next((e for e in team if held.get(e["role_template_id"]) == cfg["owner"]), None)
    if not owner:
        raise ChakraError("validation_failed", f"{div['name']} has no product owner or team lead to own this")
    maker = (next((e for e in team if e["id"] != owner["id"] and e["level"] == "lead"), None) or next((e for e in team if e["id"] != owner["id"]), None) or owner)
    if assigned:
        maker = next((e for e in team if e["id"] == assigned["maker"]), None)
        if not maker:
            raise ChakraError("validation_failed", "the designated knowledge writer is no longer on the delivery team")
    wanted = [r for r in dict.fromkeys(str(x) for x in req.get("contributors") or []) if r]
    roles, on_team = _roles(s, app), {e["role_template_id"] for e in team}
    for r in wanted:
        if r not in roles or roles[r]["id"] not in on_team:
            raise ChakraError("validation_failed", f"{div['name']}'s team holds no {r}")
    parent = str(req.get("parent") or "") or node or ("emp." + stores.slug(who["id"]) if who else "company")
    selected = req.get("harness") or _picks(ctx, req).get(define["app"], {}).get("harness") or cfg.get("harness")
    chunk_limit = FIELD if selected == "agy" else knowchunks.CHUNK_CHARS
    header, chunks, spans = _material(ctx, s, folder, define, kind, who, title, focus, str(req.get("division") or ""), parent, node, chunk_limit=chunk_limit)
    snapshot = knowchunks.manifest(s, cfg["project_id"], assigned["story"]) if assigned else None
    if isinstance(snapshot, dict):
        chunks, spans = snapshot["chunks"], snapshot["spans"]
    header += knowtemplate.brief(knowtemplate.current(ctx, folder.name, kind))  # the owner's template for this kind of document, kept in Samanvaya
    small = not spans and len(chunks) == 1
    brief = header + ("\n\nDATA\n" + chunks[0]["text"] if small else "\n\nRead the earlier source summaries and evidence to complete this task.")
    task = lambda e, key, name: _template(s, base, e["app"], held[e["role_template_id"]], name, GUIDE[key])  # noqa: E731  made once per role, then it is the owner's to edit in Samanvaya
    roster = {e["id"]: e for e in team}
    extractor = roster[assigned["crew"]["extract"]] if assigned else maker
    resolver = roster[assigned["crew"]["resolve"]] if assigned else owner
    skill_ids = assigned["skills"] if assigned else {}
    extract = _template(s, base, app, held[extractor["role_template_id"]], "Knowledge: extract a source window", GUIDE["extract"] +
                        " Focus on the current chunk. Use previous and next to clarify cross-boundary meaning.",
                        kind="knowledge_extract", schema="JSON", skill="JN-Extract-Evidence", skills=skill_ids.get("extract", ())) if spans else ""
    digests = [{"key": f"digest:{i + 1}", "taskTemplateId": extract or task(maker, "digest", "Knowledge: digest the data"), "dependsOn": ["plan"] if assigned else [], "assigneeId": extractor["id"],
                "title": f"{'Extract source' if spans else 'Digest'} {i + 1} of {len(chunks)}"} for i in range(len(chunks)) if spans or not small]
    write = _template(s, base, app, held[maker["role_template_id"]], "Knowledge: write tracked entities and nodes", ENTITY_WRITE, schema="JSON", skill="JN-Write-Graph", skills=skill_ids.get("write", ())) if spans else task(who or maker, "write", "Knowledge: write nodes for myself" if who else "Knowledge: write nodes")
    resolve = _template(s, base, app, held[resolver["role_template_id"]], "Knowledge: reconcile entity evidence", GUIDE["reconcile"], skill="JN-Resolve-Entities", skills=skill_ids.get("resolve", ())) if spans else task(owner, "resolve", "Knowledge: resolve")
    plan = _template(s, base, app, held[owner["role_template_id"]], "Knowledge: plan source coverage", GUIDE["plan"], skills=skill_ids.get("plan", ())) if assigned else task(owner, "plan", "Knowledge: plan")
    keys = [x["key"] for x in digests]
    points, last = [], "check"
    for r in wanted:  # one after another: each reads what the others said, which is the discussion
        key = "points:" + stores.slug(r)
        points.append({"key": key, "taskTemplateId": _template(s, base, app, r, "Knowledge: add points", GUIDE["points"]), "dependsOn": [last, *keys], "title": f"Points: {r}"})
        last = key
    steps = [{"key": "plan", "taskTemplateId": plan, "dependsOn": [] if assigned else keys, "assigneeId": owner["id"]},
             {"key": "check", "taskTemplateId": task(maker, "check", "Knowledge: check the data"), "dependsOn": ["plan", *keys], "assigneeId": maker["id"]}, *points,
             {"key": "resolve", "taskTemplateId": resolve, "dependsOn": [last, *keys], "assigneeId": resolver["id"]},
             {"key": "write", "taskTemplateId": write, "dependsOn": ["resolve", *keys],
              "assigneeId": (who or maker)["id"], **({"title": f"Write: {who['name']}"} if who else {})},
             {"key": "graph", "taskTemplateId": _template(s, base, (who or maker)["app"], held[(who or maker)["role_template_id"]], "Knowledge: add the nodes to the graph", GUIDE["graph"], kind="knowledge_write", runtimes=["deterministic"]),
              "dependsOn": ["write"], "assigneeId": (who or maker)["id"]}]
    run_steps = [steps[0], *digests, *steps[1:]] if assigned else digests + steps
    templates = {t["id"]: t for t in studio._rows(s, "task_templates")}
    doing = workflows.assign_steps(run_steps, templates, team)
    pbase = base | {"projectId": cfg["project_id"]}
    for e in {d["id"]: d for d in [owner, *doing.values()]}.values():
        _join(s, cfg["project_id"], e, held[e["role_template_id"]])
    area = div["name"] if div["id"] != cfg["division_id"] else "Company"
    epic = _epic(s, base, cfg, area, f"Knowledge of {area}. Owner: {held[owner['role_template_id']]} ({owner['name']})")
    label = {"common": "Common", "private": "Private", "employee": "Own knowledge", "memory": "Memory"}[kind]
    story = assigned["story"] if assigned else studioprojects.item_save(studioprojects._sctx(s), pbase | {"title": f"{label}: {title}"[:80], "description": brief[:600], "epicId": epic})["item"]["id"]

    def reads(x: dict) -> tuple[str, ...]:
        slot = "extract" if x["key"].startswith("digest:") else x["key"]
        task_note = (assigned or {}).get("workplan", {}).get(slot, "")
        if x["key"].startswith("digest:"):
            n = int(x["key"][7:])
            if spans:
                return (f"{header}\n\n[Knowledge window {story} {n}]", task_note)
            return (f"{header}\n\nDATA (piece {n} of {len(chunks)})\n{chunks[n - 1]['text']}",)
        return (brief, task_note)

    ids, made = workflows._make_tasks(s, pbase, run_steps, templates, doing, team, {}, brief, reads,
                                     {"item_id": story, "reviewer_id": assigned["reviewer"]} if assigned else {"item_id": story},
                                     earlier=assigned["before"] if assigned else (), plans_later=True, resume_key="knowledge-delivery" if assigned else "")
    if spans and not snapshot:
        studioprojects.artifact_save(s, pbase | {"actorId": extractor["id"], "taskId": ids["digest:1"], "path": knowchunks.artifact_path(story),
                                                 "content": json.dumps({"chunks": chunks, "spans": spans}, ensure_ascii=False), "reason": "knowledge source windows at story creation"})
    studioprojects._via(projects.task_plan)(s, pbase | {"sprintId": cfg["sprint_id"], "taskIds": made})
    row = {"app": cfg["app"], "store": folder.name, "kind": kind, "employee": who["id"] if who else "", "title": title, "story_id": story, "tasks": ids, "status": "ready", "note": "",
           "owners": [held[owner["role_template_id"]]], "parent": parent, "at": time.strftime("%Y-%m-%d %H:%M"), "by": actor}
    if spans:
        row["source_spans"] = spans
        row["chunk_snapshot"] = True
    if assigned:
        row["deliveryKey"] = assigned["key"]
        row["dispatchId"] = assigned["dispatch"]
    return {"run": records.save(ctx, RUN, records.next_id(ctx, RUN, "KRN"), row, actor, "flow-start")}


def _tasks(s, pid: str) -> list[dict]:
    return [json.loads(r[0]) for r in s.db.execute("SELECT data FROM project_rows WHERE project_id=? AND tab='Backlog' AND is_deleted=0", (pid,))]


def _mine(rows: list[dict], run: dict) -> list[dict]:
    ids = set(run["tasks"].values())
    return [t for t in rows if t["id"] in ids]


def _answer(s, base: dict, pid: str, task: dict) -> str:
    ref = str(task.get("output_ref") or "")
    if not ref:
        return ""
    try:
        return str(studioprojects.artifact_read(s, base | {"projectId": pid, "path": ref})["content"])
    except ChakraError:
        return ""


def _handed(target: Path, title: str) -> bool:
    """Whether the knowledge document of this title is still the draft handed over from the data: the verified one replaces it."""
    f = target / (re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] + ".md")
    return f.is_file() and bool(re.search(r"(?m)^handover:\s*yes\s*$", f.read_text(encoding="utf-8", errors="replace").split("\n---", 1)[0]))


def _evidence(refs, manifests: dict, inputs: dict) -> list[dict]:
    out = []
    for cite in refs[:24] if isinstance(refs, list) else []:
        if not isinstance(cite, dict):
            continue
        ref, quote = str(cite.get("ref") or ""), str(cite.get("quote") or "").strip()[:600]
        span = manifests.get(ref)
        if not span or not quote:
            continue
        task_id, text = inputs[span["piece"]]
        mark = f"[Source {ref}]\n"
        start = text.find(mark)
        if start < 0:
            continue
        passage = text[start + len(mark):start + len(mark) + span["size"]]
        offset = passage.find(quote)
        if offset >= 0:
            out.append({"source": span["source"], "title": span["title"], "revision": span["revision"],
                        "start": span["offset"] + offset, "quote": quote, "taskId": task_id})
    return out


def _tracked_nodes(ctx, cfg: dict, run: dict, rows: dict, artifact: dict, items: list, actor: str) -> tuple[int, str]:
    from . import knowgraph

    folder = knowgraph._folder(ctx, run["app"])
    db = knowgraph.sync(folder)
    parent = run.get("parent") or "company"
    existing = {r["id"]: r for r in db.execute("SELECT id, kind, level, app, division FROM node")}
    if parent not in existing:
        raise ChakraError("not_found", f"knowledge parent '{parent}' is missing")
    app, division = existing[parent]["app"], existing[parent]["division"]
    if run["kind"] == "private" and "-app-" in run["store"]:
        app = app or run["store"].split("-app-", 1)[1]
    inputs = {int(key.split(":", 1)[1]): (tid, rows[tid].get("inputs", ""))
              for key, tid in run["tasks"].items() if key.startswith("digest:")}
    if run.get("chunk_snapshot"):
        chunks = knowchunks.load(ctx, cfg["project_id"], run["story_id"])
        inputs = {piece: (ref[0], chunks[piece - 1]["text"]) for piece, ref in inputs.items()}
    origin = {"projectId": cfg["project_id"], "storyId": run["story_id"], "runId": run["id"], "taskId": run["tasks"]["write"],
              "publishTaskId": run["tasks"]["graph"], "artifact": artifact["path"], "version": artifact["version"], "store": run["store"], "dispatchId": run.get("dispatchId", "")}
    redirects, pending = {}, {}
    for item in items:
        if not isinstance(item, dict) or not str(item.get("title") or "").strip():
            raise ChakraError("validation_failed", "every tracked node needs a title")
        kind = item.get("kind") if item.get("kind") in knowgraph.KINDS else "concept"
        title = str(item["title"]).strip()[:160]
        key = str(item.get("id") or title)
        if key in redirects:
            raise ChakraError("validation_failed", f"duplicate node key '{key}'")
        canonical = str(item.get("canonical_id") or "")
        if canonical and canonical not in existing:
            raise ChakraError("validation_failed", f"unknown canonical node '{canonical}'")
        # Company folders isolate companies. The app and store distinguish matching labels across scopes.
        digest = sha256(f"{run['store']}\n{app}\n{parent}\n{kind}\n{' '.join(key.casefold().split())}".encode()).hexdigest()[:24]
        id_ = canonical or f"entity.{kind}.{digest}"
        redirects[key] = id_
        if canonical:
            tracked = knowgraph._parse(folder / f"{canonical}.md")["tracking"].get("work")
            if not isinstance(tracked, dict) or tracked.get("store") != run["store"] or existing[canonical]["app"] != app:
                continue  # catalogue nodes and entities in other stores remain link targets
            if existing[canonical]["kind"] != kind:
                raise ChakraError("validation_failed", f"canonical node '{canonical}' has a different type")
        if id_ in pending:
            raise ChakraError("validation_failed", f"multiple outputs name the same entity '{title}'")
        pending[id_] = (item, kind, title)

    levels = {id_: row["level"] for id_, row in existing.items() if id_ not in pending}
    writes = []
    for id_, (item, kind, title) in pending.items():
        up = str(item.get("parent") or parent)
        up = redirects.get(up, up)
        if up not in levels or up == id_:
            raise ChakraError("validation_failed", f"list the parent of '{title}' before the node and use a valid parent ID")
        levels[id_] = levels[up] + 1
        links = []
        for link in item.get("links") or []:
            if not isinstance(link, dict):
                continue
            to = str(link.get("to") or "")
            to = redirects.get(to, to)
            if to in existing or to in pending:
                rel = re.sub(r"[^a-z0-9_ -]", "", str(link.get("rel") or "related").lower())[:30] or "related"
                links.append(f"{rel}>{to}")
        aliases = item.get("aliases")
        prior_tracking = knowgraph._parse(folder / f"{id_}.md")["tracking"] if id_ in existing else {}
        tracking = prior_tracking | {"work": origin, "aliases": list(dict.fromkeys(str(a).strip()[:160] for a in aliases[:24] if str(a).strip())) if isinstance(aliases, list) else [],
                                     "evidence": _evidence(item.get("evidence"), run["source_spans"], inputs)}
        tier = item["tier"] if item.get("tier") in knowgraph.TIERS else "normal"
        writes.append((id_, title, kind, levels[id_], up, str(item.get("summary") or ""), str(item.get("body") or "")[:knowgraph.LIMIT], list(dict.fromkeys(links)), tier, tracking))

    for id_, title, kind, level, up, summary, body, links, tier, tracking in writes:
        knowgraph.put(folder, id_, title, kind, level, up, summary, body, links, tier, app=app, division=division,
                      owner=next(iter(run.get("owners") or []), ""), by=actor, via="workflow", sources=f"story:{run['story_id']}", keep_old=True, tracking=tracking)
    knowgraph.sync(folder)
    return len(writes), parent


def _nodes(ctx, s, base: dict, cfg: dict, run: dict, actor: str) -> tuple[int, str]:
    """The nodes the writer answered with are added to the company's graph, under the place the story names. There is no verification: it is knowledge once written. Returns (nodes, parent)."""
    from . import knowgraph

    pid = cfg["project_id"]
    rows = {t["id"]: t for t in _tasks(s, pid)}
    task = rows[run["tasks"]["write"]]
    if run.get("source_spans"):
        artifact = studioprojects.artifact_read(s, base | {"projectId": pid, "path": task["output_ref"]}, include_version=True)
        try:
            answer = json.loads(re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", artifact["content"].strip()))
            items = answer.get("nodes") if isinstance(answer, dict) else None
            if not isinstance(items, list) or not items:
                raise ValueError
        except ValueError:
            raise ChakraError("validation_failed", "the writer must return a JSON object with a nonempty nodes list") from None
        return _tracked_nodes(ctx, cfg, run, rows, artifact, items, actor)
    text = _answer(s, base, pid, task).strip()
    if not text:
        raise ChakraError("validation_failed", "the writer's answer is empty: run the writing task again")
    try:
        got = json.loads(re.search(r"(?s)\[.*\]", text).group(0))
        if not isinstance(got, list) or not got:
            raise ValueError
    except (AttributeError, ValueError):
        raise ChakraError("validation_failed", "the writer did not answer with a JSON list of nodes: run the writing task again") from None
    folder = knowgraph._folder(ctx, run["app"])
    parent, made = run.get("parent") or "company", 0
    db = knowgraph.sync(folder)
    store = db.execute("SELECT level FROM node WHERE id=?", (parent,)).fetchone()
    levels = {parent: store["level"] if store else 0}
    for n in got:  # an index before its children: sort by how deep its parent chain is in this answer
        if not isinstance(n, dict) or not n.get("title"):
            continue
        id_ = re.sub(r"[^a-z0-9._:-]+", "-", str(n.get("id") or n["title"]).lower()).strip("-.")[:100] or f"node-{made}"
        up = str(n.get("parent") or parent)
        level = levels.get(up, levels[parent]) + 1
        levels[id_] = level
        links = [f"{re.sub(r'[^a-z0-9_ -]', '', str(x.get('rel') or 'related').lower())[:30] or 'related'}>{x['to']}" for x in n.get("links") or [] if isinstance(x, dict) and knowgraph.ID.match(str(x.get("to") or ""))]
        tier = n.get("tier") if n.get("tier") in knowgraph.TIERS else "normal"
        knowgraph.put(folder, id_, str(n["title"])[:160], n.get("kind") if n.get("kind") in knowgraph.KINDS else "concept", level, up, str(n.get("summary") or ""), str(n.get("body") or "")[:knowgraph.LIMIT],
                      links, tier, ",".join(str(t) for t in n.get("tags") or []), by=actor, via="workflow", sources=f"story:{run['story_id']}")
        made += 1
    knowgraph.sync(folder)
    return made, parent


def write_report(ctx, p, task: dict, me: dict) -> dict:
    """The graph task of a story (kind `knowledge_write`), done by the employee it is given to: the writer's answer is added to the graph, and the task's output says what was added."""
    run = next((r for r in records.rows(ctx, RUN) if task["id"] in (r.get("tasks") or {}).values()), None)
    if not run:
        raise ChakraError("not_found", f"task {task['id']} belongs to no knowledge story")
    emp = studio._get(ctx, "virtual_employees", task["assignee_id"], "employee")
    made, parent = _nodes(ctx, ctx, {k: me[k] for k in ("appId", "actorId") if k in me}, _config(ctx, run["app"]), run, emp["name"])
    return {"score": 100, "failures": 0, "checked": made, "failed": [], "summary": f"{emp['name']} added {made} nodes under {parent}", "parent": parent, "nodes": made}


def _collect(ctx, s, base: dict, cfg: dict, run: dict) -> dict:
    """Every task of the story is done, the graph task included: the story is live, with what that task said it added."""
    rows = {t["id"]: t for t in _tasks(s, cfg["project_id"])}
    try:
        graph = rows.get(run["tasks"].get("graph", ""))  # a story made by an older flow has no graph task
        said = json.loads(_answer(s, base, cfg["project_id"], graph) or "{}") if graph else {}
    except ValueError:
        said = {}
    return run | {"status": "live", "note": said.get("summary") or "done"}


def _open(s, base: dict, cfg: dict, mine: list[dict], run: dict) -> list[str]:
    """The conflicts the resolve step left open (its `## Open` list), for the health report."""
    task = next((t for t in mine if t["id"] == run["tasks"].get("resolve")), None)
    if not task or task["status"] != "done":
        return run.get("open", [])
    got = re.search(r"(?is)##\s*Open\s*\n(.*)", _answer(s, base, cfg["project_id"], task))
    items = [x[2:].strip() for x in (got.group(1) if got else "").splitlines() if x.startswith("- ")]
    return [x for x in items if x and x.lower().strip(". ") != "none"]


def choose(ctx, req: dict) -> dict:
    """`{app, harness?, model?, reviewHarness?, reviewModel?}`: which harness and model make the company's knowledge, and which review it. An empty value clears it (the sprint's own setting applies).
    Kept with the company's knowledge setup, so every later run (checking, writing, an update) uses it."""
    stores._writer(req)
    app = records.text(req, "app", required=True)
    cfg = _config(ctx, app)
    mine = stores.viewer(ctx, req)
    if mine:  # another app: its own choice, kept apart; the company's (Dhi's) is not changed
        got = {k: str(req.get(k) or "") for k in HARNESS_KEYS}
        for k in ("harness", "reviewHarness"):
            if got[k] and got[k] not in (*harness.HARNESSES, "lmstudio"):
                raise ChakraError("validation_failed", f"{k} is one of lmstudio, {', '.join(harness.HARNESSES)}")
        return {"config": cfg | got | {"id": cfg["id"]} | {"picked": records.save(ctx, PICK, f"{app}|{mine}", got, stores._writer(req), "flow-choose")["id"]}}
    new = cfg | {k: str(req[k]) for k in ("harness", "model", "reviewHarness", "reviewModel", "admin") if k in req}
    for k in ("harness", "reviewHarness"):
        if new.get(k) and new[k] not in (*harness.HARNESSES, "lmstudio"):
            raise ChakraError("validation_failed", f"{k} is one of lmstudio, {', '.join(harness.HARNESSES)}")
    if "admin" in req:  # written into every store of the company, so the map and chat let that role read all of them
        for folder in stores.store_dirs(ctx, app):
            knowdata.put_head(folder, "admin", str(req["admin"]))
    return {"config": records.save(ctx, CONFIG, cfg["id"], {k: v for k, v in new.items() if k != "id"}, stores._writer(req), "flow-choose")}


def _settle(ctx, s, base: dict, cfg: dict, r: dict, all_rows: list[dict], failed: str, actor: str) -> dict:
    """Bring a story's status up to what its tasks say, and save it: live when every task is done, stopped when one is blocked (or the run failed), else running."""
    mine = _mine(all_rows, r)
    r = r | {"open": _open(s, base, cfg, mine, r)}
    if mine and all(t["status"] == "done" for t in mine):
        r = _collect(ctx, s, base, cfg, r)
    elif any(t["status"] == "blocked" for t in mine) or failed:
        blocker = next((t for t in mine if t["status"] == "blocked"), None)
        note = (blocker or {}).get("blocker_reason") or (blocker or {}).get("blocker_kind") or failed
        r |= {"status": "stopped", "note": str(note or f"Task {blocker['id']} is blocked in Yojana")[:300]}
    else:
        r |= {"status": "running", "note": ""}
    return records.save(ctx, RUN, r["id"], r, actor, "flow-run")


def run(ctx, req: dict) -> dict:
    """`{runId}`: carry out the company's knowledge project, one task at a time (a model runs, so never from the background service).
    No task waits for a person: a review point the handover policy would hand to a human is passed. A story whose tasks are all done writes its nodes into the graph."""
    actor = stores._writer(req)
    if harness.background():
        raise ChakraError("forbidden", "the background service runs no model")
    row = next((r for r in records.rows(ctx, RUN) if r["id"] == str(req.get("runId") or "")), None)
    if not row:
        raise ChakraError("not_found", "no such knowledge story")
    if row.get("dispatch"):
        from . import knowdelivery

        return knowdelivery.run(ctx, req, row)
    if row["kind"] in ("common", "private") and not row.get("dispatchId"):
        from . import knowdelivery

        configured = knowdelivery.profile(ctx, row["app"])
        if configured:
            target = {"store": row["store"], "kind": row["kind"], "node": row.get("parent") or "company", "title": row["title"]}
            migrated = knowdelivery.start(ctx, _base(req) | target, _config(ctx, row["app"]), configured)["run"]
            return knowdelivery.run(ctx, req, migrated)
    if row["status"] not in (*OPEN, "stopped", "failed"):  # a stopped story may be run again: its tasks that stopped it are the ones still to do
        return {"run": row}
    s, base = studio.studio_ctx(ctx), _base(req)
    cfg = _config(ctx, row["app"])
    pid = cfg["project_id"]
    p = studioprojects._p(s, base | {"projectId": pid}, manager=True)
    own = _picks(ctx, req).get(cfg["app"], {})  # the calling app's own choice comes before the company's
    pick = {k: str(req.get(k) or own.get(k) or cfg.get(k) or "") for k in HARNESS_KEYS}  # who runs the work, who runs the review: this call's choice, else the company's
    if any(pick.values()):
        delivery.sprint_limits(s, base | {"projectId": pid, "sprintId": cfg["sprint_id"], **pick})
    failed = ""
    if row["status"] != "running":
        row = records.save(ctx, RUN, row["id"], row | {"status": "running", "note": ""}, actor, "flow-run")
    for _ in range(1 if row.get("dispatchId") else CHUNK):
        out = delivery.sprint_run(s, base | {"projectId": pid, "sprintId": cfg["sprint_id"], "max": 1, "taskIds": list(row["tasks"].values()),
                                             "streamModel": bool(row.get("dispatchId")),
                                             **{key: req[key] for key in ("baseUrl",) if key in req}})
        all_rows = _tasks(s, pid)
        if out["failed"]:
            failed = str(out["failed"][0])[:300]
            break
        if out["ran"]:  # after every task: the story's status, its open conflicts and, when its last task is done, live, so what a screen asks for is always true
            row = _settle(ctx, s, base, cfg, row, all_rows, "", actor)
        held = [t for t in _mine(all_rows, row) if t["status"] == "waiting_on_human"]
        for t in held:  # knowledge is not handed to a person: the review point is passed
            reviewpoints.decide_task(s, p, t, "approved", "passed: knowledge is never handed to a person", actor)
        if not out["ran"] and not held:
            if row.get("dispatchId"):
                remaining = [task for task in _mine(all_rows, row) if task["status"] != "done"]
                if remaining:
                    failed = str(out.get("stoppedBy") or "no assigned delivery task is ready; inspect the dependencies and blockers in Yojana")
            break
    all_rows = _tasks(s, pid)
    _settle(ctx, s, base, cfg, row, all_rows, failed, actor)
    return {"run": next(r for r in records.rows(ctx, RUN) if r["id"] == row["id"])}


def people_data(ctx, req: dict) -> dict:
    """`{store}`: the people of the store's company, as the store's data (name, role, division, level): the common knowledge every employee shares. Also, in the stores of the company's apps
    and Dhi (`<company>-app-<app>`, `<company>-dhi`): each employee's in-depth profile (persona, goal, responsibility, skills, tasks) as a draft in their own folder, and each app's workflows with
    the roles that do each step, so the knowledge made later starts from who can do what and which team each workflow involves."""
    actor = stores._writer(req)
    s = studio.studio_ctx(ctx)
    folder = knowdata._folder(ctx, str(req.get("store") or ""))
    key = knowdata._define(folder)["app"]
    apps = stores.apps_of(ctx, key)
    roles, skills, stage = ({r["id"]: r for r in studio._rows(s, name)} for name in ("role_templates", "skills", "stages"))
    divs = {d["id"]: d["name"] for d in studio._rows(s, "divisions")}
    mine = [e for e in studio._rows(s, "virtual_employees") if e["app"] in apps and e["status"] == "active"]
    lines = [f"- {e['name']}: {roles.get(e['role_template_id'], {}).get('name', '')}, {divs.get(e['division_id'], 'shared across the company')}, {e['level']}" for e in mine]
    knowdata._write(folder / "data", "People", "Everyone who works here: name, role, division and level.\n\n" + ("\n".join(lines) or "Nobody yet."), actor, overwrite=True)

    def home(app: str) -> Path | None:
        return knowdata._find(ctx, f"{stores.slug(key)}-" + ("dhi" if app == "dhi" else f"app-{stores.slug(app)}"))

    # who answers for each division's data: the product owner of the division (the employee of level `owner`), else any owner of the app, else the CEO
    boss: dict[tuple[str, str], str] = {}
    for e in studio._rows(s, "virtual_employees"):
        if e["level"] == "owner" and e["status"] == "active":
            r = roles.get(e["role_template_id"], {}).get("name", "")
            boss.setdefault((e["app"], stores.unit_of(e["app"], divs.get(e["division_id"], "")) or "shared"), r)
            boss.setdefault((e["app"], ""), r)

    def owner_of(app: str, unit: str = "") -> str:
        return boss.get((app, unit)) or boss.get((app, "")) or "Virtual CEO"

    for app in {e["app"] for e in mine}:  # an app's store is owned by its product owners: not by the CEO
        store = home(app)
        rs = sorted({r for (a, _u), r in boss.items() if a == app})
        if store and rs:
            knowdata.put_head(store, "owner", rs[0])
            knowdata.put_head(store, "owners", "[" + ", ".join(rs) + "]")

    tasks: dict[str, list[dict]] = {}
    for t in studio._rows(s, "task_templates"):
        if t["status"] != "retired":
            tasks.setdefault(t["role_template_id"], []).append(t)
    by_id = {t["id"]: t for r in tasks.values() for t in r}
    named = lambda ids: [skills[i]["name"] + (f": {skills[i]['description']}" if skills[i].get("description") else "") for i in studio._split(ids) if i in skills]  # noqa: E731
    profiled = 0
    for e in mine:
        store = home(e["app"])
        if not store:
            continue
        role, own = roles.get(e["role_template_id"], {}), tasks.get(e["role_template_id"], [])
        ids = ";".join(dict.fromkeys(i for src in [role, *own] for i in studio._split(src.get("skill_ids", "")) if i))
        text = "\n".join([
            f"# {e['name']}: {role.get('name', '')}",
            f"{e['app']}, {divs.get(e['division_id'], 'shared across the app')}, section {e['section']}, level {e['level']}.",
            "## Persona\n" + (e.get("backstory") or "none written"), "## Goal\n" + (e.get("goal") or "none written"),
            "## Responsibility\n" + (role.get("responsibility") or "none written"),
            "## Skills\n" + ("\n".join(f"- {x}" for x in named(ids)) or "none recorded"),
            "## Tasks\n" + ("\n".join(f"- {t['title']}" + (f" [{', '.join(stage[i]['name'] for i in studio._split(t['stage']) if i in stage)}]" if t["stage"] else "") + f": {t['objective']}" + (f" Done when: {t['acceptance']}" if t["acceptance"] else "") for t in own) or "none recorded")])
        knowdata._write(store / "employees" / e["id"], "Profile", text, actor, draft=True, keep=True,
                        extra=stores.look(e["app"], stores.unit_of(e["app"], divs.get(e["division_id"], ""))) | {"owner": owner_of(e["app"], stores.unit_of(e["app"], divs.get(e["division_id"], "")) or "shared")})  # an existing profile is a person's to correct: never overwritten
        profiled += 1

    flows = 0
    for app in sorted(apps):
        store = home(app)
        if not store:
            continue
        old = store / "data" / f"{stores.slug(app + ': workflows and their teams')}.md"
        if old.exists():  # the one document of all of the app's workflows is now one document each, so each can carry its own division
            old.unlink()
        units: dict[str, list[str]] = {}
        for w in (w for w in studio._rows(s, "workflows") if w["app"] == app and w["status"] != "retired"):
            units.setdefault(w["section"], []).append(w["name"])
            steps = json.loads(w["steps"] or "[]") if isinstance(w["steps"], str) else (w["steps"] or [])
            rows = []
            for st in steps:
                t = by_id.get(st.get("taskTemplateId"))
                if t:
                    rows.append((", ".join(stage[i]["name"] for i in studio._split(t["stage"]) if i in stage) or "-", t["title"], roles.get(t["role_template_id"], {}).get("name", "")))
            planned = any(re.search(r"plan|brainstorm|idea|pitch", title, re.I) for _, title, _r in rows)
            text = (f"# {w['name']}\n{app}, {w['section']}.\n{(w.get('description') or '')[:400]}\n\nTeam: {', '.join(sorted({r for _, _t, r in rows if r})) or 'none named'}"
                    + ("" if planned else "\nNo planning step: nobody is named to plan it.") + "\n\n" + "\n".join(f"- {a}: {b} ({c})" for a, b, c in rows))
            knowdata._write(store / "data", f"Workflow: {w['name']} ({w['section']})", text, actor, overwrite=True, extra=stores.look(app, w["section"]) | {"owner": owner_of(app, w["section"])})
            flows += 1
        # a division (the unit a workflow section names) with the genres it is made in, the people in it and the workflows it runs
        genres: dict[str, list[str]] = {}
        for d in (d for d in studio._rows(s, "divisions") if d["app"] == app):
            genres.setdefault(stores.unit_of(app, d["name"]), []).append(d["name"].partition(" - ")[2] or d["name"])
        people_in: dict[str, dict[str, int]] = {}
        names_in: dict[str, dict[str, list[str]]] = {}
        for e in (e for e in mine if e["app"] == app):
            u = stores.unit_of(app, divs.get(e["division_id"], "")) or "shared"
            r = roles.get(e["role_template_id"], {}).get("name", "")
            people_in.setdefault(u, {})[r] = people_in.get(u, {}).get(r, 0) + 1
            names_in.setdefault(u, {}).setdefault(r, []).append(e["name"])
        for u in sorted(set(units) | set(genres) | set(people_in)):
            lines = [f"# {app}: {u}", f"A division of {app}. Its workflows and people are below; the colour, bundle and division border are the same on every document of it."]
            lines.append("## Made in\n" + ("\n".join(f"- {g}" for g in sorted(genres.get(u, []))) or "no genre-specific divisions"))
            lines.append("## Workflows it runs\n" + ("\n".join(f"- {n}" for n in sorted(units.get(u, []))) or "none named for it"))
            lines.append("## People (by role)\n" + ("\n".join(f"- {r or 'no role'}: {n}" for r, n in sorted(people_in.get(u, {}).items())) or "none"))
            knowdata._write(store / "data", f"Division: {app} {u}", "\n\n".join(lines), actor, overwrite=True, extra=stores.look(app, u) | {"owner": owner_of(app, u)})
        if names_in:  # the app's common team, as Samanvaya has it: each division with its roles and the people who hold them
            parts = [f"# Team of {app}", f"The people of {app} by division and role, from Samanvaya. The division's owner is {', '.join(sorted({owner_of(app, u) for u in names_in}))}."]
            for u in sorted(names_in):
                parts.append(f"## {u} (owner: {owner_of(app, u)})\n" + "\n".join(f"- {r or 'no role'}: {', '.join(n[:12])}" + (f" and {len(n) - 12} more" if len(n) > 12 else "") for r, n in sorted(names_in[u].items())))
            knowdata._write(store / "data", f"Team of {app}", "\n\n".join(parts), actor, overwrite=True, extra=stores.look(app) | {"owner": owner_of(app)})
    return {"people": len(mine), "profiles": profiled, "workflows": flows}


def project_store(ctx, req: dict) -> dict:
    """`{projectId}`: the knowledge store of a Yojana project (scope `project`) of the project's company, made if new, with its data taken from Yojana: the project, its tasks, what finished tasks
    produced. Run it again to refresh the data. When the project is no longer active the store is archived, and active again with it."""
    actor = stores._writer(req)
    s, base = studio.studio_ctx(ctx), _base(req)
    pid = records.text(req, "projectId", required=True)
    proj = next((p for p in studio._rows(s, "studio_projects") if p["id"] == pid), None)
    if not proj:
        raise ChakraError("not_found", "no such project")
    app = next((d["app"] for d in studio._rows(s, "divisions") if d["id"] == proj["division_id"]), "")
    company = str(req.get("company") or app)  # the knowledge belongs to the company (a group of apps), not to the one app the project is in
    cfg = _config(ctx, company)
    sid = f"{stores.slug(company)}-project-" + stores.slug(proj["name"])[:50]
    knowdata.define(ctx, req | {"stores": [{"id": sid, "app": company, "title": f"Project: {proj['name']}", "scope": "project", "owners": [cfg["owner"]],
                                            "purpose": f"What the project {proj['name']} is doing, has produced and has decided.", "needs": ["The project and its tasks", "What its finished tasks produced"]}]})
    knowdata.put_head(knowdata._folder(ctx, sid), "project", pid)
    rows = sorted(_tasks(s, pid), key=lambda t: int(re.sub(r"\D", "", t["id"]) or 0))
    data = knowdata._folder(ctx, sid) / "data"
    done = [t for t in rows if t["status"] == "done" and t.get("output_ref")]
    knowdata._write(data, "Project", f"Name: {proj['name']}\nStatus: {proj['status']}\nTasks: {len(rows)}, done {sum(t['status'] == 'done' for t in rows)}", actor, overwrite=True)
    knowdata._write(data, "Tasks", "\n".join(f"- {t['id']} {t['title']}: {t['status']}. {str(t.get('objective') or '')[:200]}" for t in rows) or "No tasks yet.", actor, overwrite=True)
    knowdata._write(data, "What the finished tasks produced", "\n\n".join(f"## {t['title']}\n{_answer(s, base, pid, t)[:1500]}" for t in done[:30]) or "Nothing finished yet.", actor, overwrite=True)
    knowdata.sync_archive(ctx, s)
    return {"store": sid}


def listing(ctx, req: dict) -> dict:
    """`{store?, app?}`: the knowledge stories, with how far each has got."""
    stores._reader(req)
    s = studio.studio_ctx(ctx)
    out, cfgs = [], {r["app"]: r for r in records.rows(ctx, CONFIG)}
    cache: dict[str, list[dict]] = {}
    for r in records.rows(ctx, RUN):
        if r.get("dispatchId") or (req.get("store") and r["store"] != req["store"]) or (req.get("app") and r["app"] != req["app"]):
            continue
        cfg = cfgs.get(r["app"])
        if r["app"] not in cache:
            cache[r["app"]] = _tasks(s, cfg["project_id"]) if cfg else []
        ids = set(r["tasks"].values())
        if r.get("dispatch"):
            for child in r.get("stories", []):
                for key in ("discussion", "deliveryTasks", "qaTasks"):
                    ids.update(child.get(key, {}).values())
                if child.get("qaPlan"):
                    ids.add(child["qaPlan"])
        rows = [task for task in cache[r["app"]] if task["id"] in ids]
        out.append(r | {"done": sum(t["status"] == "done" for t in rows), "total": len(rows),
                        "steps": [{"title": t["title"], "status": t["status"], "who": t.get("assignee_id", "")} for t in sorted(rows, key=lambda t: int(re.sub(r"\D", "", t["id"]) or 0))]})
    return {"runs": sorted(out, key=lambda r: r["at"], reverse=True)}


SOURCES = ("graph",)


def repo_for_task(ctx, task_id: str, project_id: str = "") -> str:
    """The repository the model of a knowledge task may read: the app's, when the task belongs to a story that makes knowledge of that app's own store ('' otherwise).
    Task ids repeat in every project, so the task must be of a knowledge project: a plot's T001 is not the knowledge run's T001."""
    from . import apprepos

    if project_id and project_id not in set(project_ids(ctx)):
        return ""
    run = next((r for r in records.rows(ctx, RUN) if task_id in (r.get("tasks") or {}).values()), None)
    if not run:
        return ""
    _company, _, rest = run["store"].partition("-")
    app = "dhi" if rest == "dhi" else rest.removeprefix("app-") if rest.startswith("app-") else ""
    return apprepos.repo_path(ctx, app) if app else ""


def update(ctx, req: dict) -> dict:
    """`{app, sources?, store?}`: bring a company's (or app's) knowledge data up to date from what it is made of, for any app. `sources` picks which, all by default:
    `samanvaya` the people, profiles, workflows, divisions and teams (into `store`, else the company's `-team` or `-common` store); `projects` the data of each Yojana project of the app's stores;
    `graph` the first levels of the knowledge graph (apps, divisions, workflows, roles, skills, tasks, employees, each a small linked node); `handover` the data not yet knowledge, handed over as the draft knowledge to build on. What an app itself knows is saved by the app with `knowledge data-save` before it calls this.
    One source failing does not stop the others: each answers for itself."""
    stores._writer(req)
    app = records.text(req, "app", required=True)
    want = [x for x in (req.get("sources") or SOURCES) if x in ("samanvaya", "graph", "projects", "handover")]
    out: dict[str, object] = {}

    def run(name: str, fn) -> None:
        try:
            out[name] = fn()
        except ChakraError as e:
            out[name] = {"error": str(e)}

    if "samanvaya" in want:
        sid = str(req.get("store") or "") or next((f for f in (f"{stores.slug(app)}-team", f"{stores.slug(app)}-common") if knowdata._find(ctx, f)), "")
        run("samanvaya", (lambda: people_data(ctx, req | {"store": sid})) if sid else (lambda: {"skipped": "the company has no team or common store"}))
    if "graph" in want:
        from . import knowgraphbuild

        run("graph", lambda: knowgraphbuild.build(ctx, req | {"company": app}))
    if "projects" in want:
        s = studio.studio_ctx(ctx)
        apps = stores.apps_of(ctx, app)
        divs = {d["id"] for d in studio._rows(s, "divisions") if d["app"] in apps}
        mine = [p for p in studio._rows(s, "studio_projects") if p["division_id"] in divs and p["status"] != "archived" and not p["name"].startswith("Knowledge:")]
        run("projects", lambda: {"projects": [project_store(ctx, req | {"projectId": p["id"], "company": app})["store"] for p in mine]} if mine else {"projects": []})
    if "handover" in want:
        from . import knowfiles

        run("handover", lambda: knowfiles.handover(ctx, req | {"company": app}))
    return {"sources": out}


def delivery_configure(ctx, req: dict) -> dict:
    from . import knowdelivery

    return knowdelivery.configure(ctx, req)


def legacy_preview(ctx, req: dict) -> dict:
    from . import knowlegacy

    return knowlegacy.preview(ctx, req)


COMMANDS = {("knowledge", "update"): update, ("knowledge", "flow-choose"): choose, ("knowledge", "flow-options"): options, ("knowledge", "flow-setup"): setup, ("knowledge", "start"): start, ("knowledge", "flow-run"): run, ("knowledge", "flow-list"): listing,
            ("knowledge", "project-store"): project_store, ("knowledge", "people-data"): people_data, ("knowledge", "storage-migrate"): stores.migrate_storage,
            ("knowledge", "delivery-configure"): delivery_configure, ("knowledge", "legacy-preview"): legacy_preview}
