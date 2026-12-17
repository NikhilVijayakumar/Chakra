"""The knowledge map: one shared graph of documents, layered. Every node is a document and may hold its own graph below it.

Nodes are made on demand from what exists (company profile, product reports, workflows, role sheets, meetings), from notes added to any node,
and from folders of Markdown an app declares as a store (headers as the studio's notes write them: title, topics, ...). An employee has a view
of the same graph, not a copy: deep in their own work, summaries elsewhere. No model is used to build or search it.
"""
from __future__ import annotations

import copy
import re
import time
from pathlib import Path

from . import agents, orgmap, records, rolesheets, studio
from .errors import ChakraError

ROOT = "company"
MAX_BODY = 20_000
RECALL = 4  # nodes an employee opens for one question
WALK = 200  # nodes looked through for it
SECTIONS = {"functionality": ("Functionality", ("vision", "purpose", "users", "features", "how_it_works", "how_to_use", "stack")),
            "publishing": ("Publishing", ("readiness", "market", "risks")), "delivery": ("Delivery", ("done", "pending", "depends_on", "questions", "answers"))}
STOP = {"what", "when", "with", "this", "that", "from", "have", "will", "your", "about", "which", "should", "would", "there", "their", "does"}


class _Map:
    """The graph for one request: what is read once is kept while it lasts."""

    def __init__(self, ctx, s):
        self.ctx, self.s = ctx, copy.copy(s)
        self.s.memo = {}  # one request reads each studio table once
        self._ops = None
        self._subjects = None

    @property
    def ops(self) -> dict:
        self._ops = self._ops or orgmap.operations(self.ctx, self.s, {"CO001", "CO002"})
        return self._ops

    @property
    def subjects(self) -> dict:
        self._subjects = self._subjects or {x["id"]: x for x in rolesheets._subjects(self.ctx, self.s)}
        return self._subjects


def _node(title: str, body: str = "", children: list | None = None, topics: list | None = None, kind: str = "doc", state: str = "") -> dict:
    return {"title": title, "body": body[:MAX_BODY], "children": children or [], "topics": topics or [], "kind": kind, "state": state}


def _child(seg: str, title: str, kind: str = "doc", state: str = "", topics: list | None = None) -> dict:
    return {"seg": seg, "title": title, "kind": kind, "state": state, "topics": topics or []}


def _title(name: str) -> str:
    return name.replace("_", " ").capitalize()


def _report(m: _Map, product: str) -> dict:
    return next((r for r in records.rows(m.ctx, "products") if orgmap.key(r["name"]) == orgmap.key(product)), {})


def _sheets_of(m: _Map, subject: str) -> list[dict]:
    return [r for r in rolesheets._sheets(m.ctx) if r["subject"] == subject]


def front_matter(text: str) -> tuple[dict, str]:
    """`---` header of `key: value` and `key: [a, b]` lines, and the body after it."""
    found = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not found:
        return {}, text
    head: dict = {}
    for line in found.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and re.fullmatch(r"[\w-]+", key.strip()):
            value = value.strip()
            head[key.strip()] = [v.strip().strip("\"'") for v in value[1:-1].split(",") if v.strip()] if value.startswith("[") and value.endswith("]") else value.strip("\"'")
    return head, found.group(2)


def _app_stores(m: _Map) -> list[dict]:
    """`riddhi/knowledge/apps/<app>/`: what an app (or its agents) writes there shows under its product, with nothing to declare.
    An app with no product of that name gets a branch under the company."""
    root = studio.studio_root(m.ctx) / "knowledge" / "apps"
    if not root.is_dir():
        return []
    products = {orgmap.key(u["name"]): u["name"] for u in m.ops["software"]}
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        name = products.get(orgmap.key(folder.name))
        out.append({"id": f"app-{folder.name}", "under": f"{ROOT}/software/{name}" if name else ROOT,
                    "name": f"Written by {folder.name}" if name else folder.name, "folder": str(folder), "app": True})
    return out


def _stores(m: _Map, under: str) -> list[dict]:
    return [r for r in [*records.rows(m.ctx, "stores"), *_app_stores(m)] if r["under"] == under]


def _is_draft(path: Path) -> bool:
    return path.suffix == ".md" and front_matter(path.read_text(encoding="utf-8", errors="replace"))[0].get("status") == "draft"


def _folder(m: _Map, store: dict, rest: list[str], view: dict | None = None) -> dict:
    base = Path(store["folder"]).resolve()
    path = base.joinpath(*rest).resolve()
    if path != base and base not in path.parents:  # a node id never leads outside its store
        raise ChakraError("not_found", "no such node")
    if path.is_dir():
        kids = [_child(p.name, p.stem.replace("-", " "), "store" if p.is_dir() else "doc", "waiting" if p.is_file() and _is_draft(p) else "")
                for p in sorted(path.iterdir()) if p.is_dir() or (p.suffix == ".md" and not (view is not None and _is_draft(p)))]
        return _node(path.name if rest else store["name"], "" if rest else store.get("purpose", ""), kids, kind="store")
    if path.suffix != ".md" or not path.is_file():
        raise ChakraError("not_found", "no such node")
    head, body = front_matter(path.read_text(encoding="utf-8", errors="replace"))
    draft = head.get("status") == "draft"
    if draft and view is not None:  # no employee reads a draft
        raise ChakraError("not_found", "no such node")
    topics = head.get("topics") if isinstance(head.get("topics"), list) else []
    return _node(str(head.get("title") or path.stem), body, topics=topics, state="waiting" if draft else "")


def _workflow_children(m: _Map, subject: str) -> list[dict]:
    x = m.subjects.get(subject)
    return [_child(w["name"], w["name"], "workflow") for w in rolesheets._flows(m.s, x)] if x else []


def _workflow(m: _Map, subject: str, rest: list[str]) -> dict:
    x = m.subjects.get(subject)
    wf = next((w for w in rolesheets._flows(m.s, x) if w["name"] == rest[0]), None) if x else None
    if not wf:
        raise ChakraError("not_found", "no such workflow")
    flow = rolesheets._flow(m.s, x, wf)
    if len(rest) == 1:
        gaps = "".join(f"\n- {g}" for g in flow["gaps"]) or "\n- none found"
        return _node(flow["name"], f"{flow['purpose']}\n\n## Gaps{gaps}", [_child(st["key"], st["title"], "step", "" if st["personId"] else "blocked") for st in flow["steps"]], kind="workflow")
    step = next((st for st in flow["steps"] if st["key"] == rest[1]), None)
    if not step:
        raise ChakraError("not_found", "no such step")
    return _node(step["title"], f"{step['objective']}\n\n**Done by:** {step['person'] or 'nobody'} ({step['role']})\n\n**Waits for:** {', '.join(step['waitsFor']) or 'nothing'}\n\n"
                                f"**Good enough means:** {step['acceptance'] or 'not written'}", kind="step", topics=[step["role"]])


def _sheet_children(m: _Map, subject: str) -> list[dict]:
    return [_child(r["id"], f"{r.get('holder') or 'Director'} ({r['layer']})", "person", "blocked" if r.get("stale") else "") for r in _sheets_of(m, subject)]


def _sheet(m: _Map, subject: str, sid: str, view: dict | None) -> dict:
    row = next((r for r in _sheets_of(m, subject) if r["id"] == sid), None)
    fields = (tuple(row["fields"]) if view is None else rolesheets.readable(view, row)) if row else ()
    if not fields:
        raise ChakraError("not_found", "no such sheet")
    return _node(f"{row.get('holder') or 'Director'} ({row['layer']})", rolesheets._render(row, fields) or "Nothing written yet.", kind="person", topics=[row.get("role", "")])


def _minutes(m: _Map, product: str) -> list[dict]:
    projects = {p["id"] for st in (u for u in m.ops["software"] if u["name"] == product) for s in st["stages"] for p in s["projects"]}
    return [r for r in records.rows(m.ctx, "meetings") if r["projectId"] in projects and r.get("minutes")]


def _product(m: _Map, name: str, rest: list[str], view: dict | None) -> dict:
    report = _report(m, name)
    if not rest:
        kids = [_child(k, title, "topic") for k, (title, _f) in SECTIONS.items()]
        kids += [_child("workflows", "Workflows", "workflow"), _child("roles", "Roles and AI employees", "person"), _child("meetings", "Meetings and decisions", "topic")]
        return _node(name, report.get("purpose") or "No product report yet.", kids, topics=[name], kind="product", state="done" if report.get("readiness") == "ready" else "")
    head = rest[0]
    if head in SECTIONS:
        title, fields = SECTIONS[head]
        if len(rest) == 1:
            have = [f for f in fields if report.get(f)]
            return _node(f"{name}: {title}", "" if have else "No product report yet.", [_child(f, _title(f), "doc") for f in have], topics=[name, title], kind="topic")
        if rest[1] in fields:
            return _node(_title(rest[1]), report.get(rest[1], ""), topics=[name, title, _title(rest[1])])
    if head == "workflows":
        return _workflow(m, name, rest[1:]) if len(rest) > 1 else _node("Workflows", "", _workflow_children(m, name), kind="workflow")
    if head == "roles":
        return _sheet(m, name, rest[1], view) if len(rest) > 1 else _node("Roles and AI employees", "What each has written they need to know.", _sheet_children(m, name), kind="person")
    if head == "meetings":
        found = _minutes(m, name)
        if len(rest) == 1:
            return _node("Meetings and decisions", "" if found else "No meetings yet.", [_child(r["id"], f"{r['id']} {r['goal'][:60]}") for r in found], kind="topic")
        if row := next((r for r in found if r["id"] == rest[1]), None):
            return _node(row["goal"], row["minutes"], topics=[name, "decisions"])
    raise ChakraError("not_found", "no such node")


def _entertainment(m: _Map, rest: list[str], view: dict | None) -> dict:
    units = m.ops["entertainment"]
    groups = list(dict.fromkeys(u["group"] for u in units))
    if not rest:
        return _node("Entertainment", "Each product is made by divisions: a format in a genre.", [_child(g, g, "product") for g in groups], kind="company")
    mine = {u["name"]: u for u in units if u["group"] == rest[0]}
    if len(rest) == 1:
        return _node(rest[0], "", [_child(g, g, "product") for g in mine], topics=[rest[0]], kind="product")
    unit = mine.get(rest[1])
    if not unit:
        raise ChakraError("not_found", "no such division")
    subject, tail = f"{rest[0]} · {rest[1]}", rest[2:]
    stages = {st["stage"]: st for st in unit["stages"]}
    if not tail:
        body = "\n".join(f"- **{st['stage']}**: {st['owner'] or 'no owner'}, {st['done']}/{st['total']} tasks" for st in unit["stages"])
        kids = [*(_child(k, k, "workflow") for k in stages), _child("roles", "Roles and AI employees", "person")]
        return _node(subject, body, kids, topics=[rest[0], rest[1]], kind="product")
    if tail[0] == "roles":
        return _sheet(m, subject, tail[1], view) if len(tail) > 1 else _node("Roles and AI employees", "", _sheet_children(m, subject), kind="person")
    stage = stages.get(tail[0])
    if not stage:
        raise ChakraError("not_found", "no such stage")
    flows = {w["seg"] for w in _workflow_children(m, subject)}
    if len(tail) == 1:
        return _node(f"{tail[0]} of {subject}", f"Owner: {stage['owner'] or 'none'}. {stage['done']}/{stage['total']} tasks done.",
                     [_child(w, w, "workflow") for w in stage["workflows"] if w in flows], topics=[tail[0]], kind="workflow")
    return _workflow(m, subject, tail[1:])


def _build(m: _Map, parts: list[str], view: dict | None) -> dict:
    """The node at this path, before notes and folder stores are added."""
    head = parts[0] if parts else ""
    if not parts:
        return _node("Company", orgmap.company_text(m.ctx), [_child("vision", "Vision and goals", "topic"), _child("how", "How we work", "topic"),
                                                         _child("entertainment", "Entertainment", "company"), _child("software", "Software Solutions", "company"),
                                                         _child("operations", "Operations", "company")], kind="company")
    if head == "vision":
        return _node("Vision and goals", orgmap.company_text(m.ctx), topics=["vision", "goals"], kind="topic")
    if head == "how":
        return _node("How we work", f"{rolesheets.HOW_ALL}\n\n{rolesheets.HOW_LEAD}\n\n{rolesheets.HOW_FULL}", topics=["process", "meetings", "verification"], kind="topic")
    if head == "software":
        products = {u["name"]: u for u in m.ops["software"]}
        if len(parts) == 1:
            return _node("Software Solutions", "One product is one repository.", [_child(n, n, "product") for n in products], kind="company")
        if parts[1] in products:
            return _product(m, parts[1], parts[2:], view)
    if head == "entertainment":
        return _entertainment(m, parts[1:], view)
    if head == "operations":
        functions = {x["name"]: x for x in m.subjects.values() if x["kind"] == "function"}
        if len(parts) == 1:
            return _node("Operations", "One concern each, across all products.", [_child(n, n, "topic") for n in functions], kind="company")
        if parts[1] in functions:
            subject = functions[parts[1]]["id"]
            return _sheet(m, subject, parts[2], view) if len(parts) > 2 else _node(parts[1], "", _sheet_children(m, subject), topics=[parts[1]], kind="topic")
    raise ChakraError("not_found", "no such node")


def node_of(m: _Map, path: str, view: dict | None) -> dict:
    parts = path.split("/")
    if parts[0] != ROOT:
        raise ChakraError("not_found", "no such node")
    for i, seg in enumerate(parts):
        if seg.startswith("@"):  # inside a declared folder store
            store = next((r for r in _stores(m, "/".join(parts[:i])) if f"@{r['id']}" == seg), None)
            if not store:
                raise ChakraError("not_found", "no such store")
            return _with_notes(m, path, _folder(m, store, parts[i + 1:], view), view)
        if seg.startswith("+"):  # a note, which may hold notes and stores of its own: this is how an app grows its own branches
            note = None
            for j in range(i, len(parts)):
                if parts[j].startswith("@"):
                    store = next((r for r in _stores(m, "/".join(parts[:j])) if f"@{r['id']}" == parts[j]), None)
                    if not store:
                        raise ChakraError("not_found", "no such store")
                    return _with_notes(m, path, _folder(m, store, parts[j + 1:], view), view)
                note = next((r for r in records.rows(m.ctx, "notes") if parts[j] == f"+{r['id']}" and r["node"] == "/".join(parts[:j])), None)
                if not note or (view is not None and note["status"] != "confirmed"):
                    raise ChakraError("not_found", "no such note")
            built = _node(note["title"], note["body"], topics=note.get("topics", []), kind="note", state="" if note["status"] == "confirmed" else "waiting")
            built["children"] += [_child(f"@{r['id']}", r["name"], "store") for r in _stores(m, path)]
            return _with_notes(m, path, built, view)
    built = _build(m, parts[1:], view)
    built["children"] += [_child(f"@{r['id']}", r["name"], "store") for r in _stores(m, path)]
    return _with_notes(m, path, built, view)


def _with_notes(m: _Map, path: str, built: dict, view: dict | None) -> dict:
    built["children"] += [_child(f"+{r['id']}", r["title"], "note", "" if r["status"] == "confirmed" else "waiting", r.get("topics", []))
                          for r in records.rows(m.ctx, "notes") if r["node"] == path and (view is None or r["status"] == "confirmed")]
    return built


def depth(view: dict | None, path: str) -> str:
    """`full` or `title`: how much of a node this view reads. A person sees all."""
    if view is None:
        return "full"
    parts = path.split("/")
    if len(parts) < 3 or parts[1] in ("vision", "how"):
        return "full"
    wide = view["layer"] in ("ceo", "operations")
    if parts[1] == "operations":
        return "full" if wide else "title"
    if parts[1] == "software":
        subject, below = parts[2], len(parts) - 3
    elif len(parts) >= 4:
        subject, below = f"{parts[2]} · {parts[3]}", len(parts) - 4
    else:
        return "full"
    if subject in view["subjects"]:
        return "full"
    return "full" if wide and below <= 2 else "title"  # the whole, shallow


def _view(m: _Map, employee_id: str) -> dict | None:
    if not employee_id:
        return None
    e = next((e for e in agents.active(m.s) if e["id"] == employee_id), None)
    if not e:
        raise ChakraError("not_found", "no such employee")
    return rolesheets.reader(m.ctx, m.s, e)


def _links(node: dict, path: str) -> list[dict]:
    """Lines between the children that share a topic: the neighbours worth a look."""
    kids = [(f"{path}/{c['seg']}", {t.lower() for t in c["topics"]}) for c in node["children"] if c["topics"]]
    return [{"from": a, "to": b, "rel": ", ".join(sorted(ta & tb))} for i, (a, ta) in enumerate(kids) for b, tb in kids[i + 1:] if ta & tb][:100]


def _reader(req: dict) -> None:
    """The map is the suite's, not one app's: any app may read it for whoever is signed in there."""
    if req.get("appId") and req.get("actorId") is None:
        raise ChakraError("forbidden", "sign in to read the knowledge map")


def _writer(req: dict) -> str:
    """A person signed in to any app writes; agents and scripts do not."""
    if not (req.get("appId") or req.get("appName")) or req.get("actorId") is None:  # the Chakra window names itself, an app is given its id
        raise ChakraError("forbidden", "only a signed-in person may write knowledge")
    return str(req["actorId"])


def open_node(ctx, req: dict) -> dict:
    """`{id?, as?}`: one node with the graph under it, as a person or as an employee (`as`) sees it."""
    _reader(req)
    m = _Map(ctx, studio.studio_ctx(ctx))
    view = _view(m, str(req.get("as") or ""))
    path = str(req.get("id") or ROOT)
    node = node_of(m, path, view)
    full = depth(view, path) == "full"
    parts = path.split("/")
    crumbs = []
    for i in range(len(parts)):
        sub = "/".join(parts[: i + 1])
        crumbs.append({"id": sub, "title": node["title"] if sub == path else parts[i].lstrip("@+")})
    return {"id": path, "title": node["title"], "kind": node["kind"], "topics": node["topics"], "crumbs": crumbs,
            "confirmable": node["state"] == "waiting" and "/@app-" in path,
            "body": node["body"] if full else "Only the title is in this view. Ask whoever owns it.",
            "children": [{"id": f"{path}/{c['seg']}", "label": c["title"], "kind": c["kind"], "state": c["state"]} for c in node["children"]] if full else [],
            "links": _links(node, path) if full else []}


def confirm(ctx, req: dict) -> dict:
    """`{id}`: a person confirms a draft an app wrote, by taking `status: draft` out of its header. Folders a person connected are never changed."""
    _writer(req)
    m = _Map(ctx, studio.studio_ctx(ctx))
    parts = str(req.get("id") or "").split("/")
    at = next((i for i, p in enumerate(parts) if p.startswith("@app-")), 0)
    store = next((r for r in _app_stores(m) if at and f"@{r['id']}" == parts[at] and r["under"] == "/".join(parts[:at])), None)
    if not store:
        raise ChakraError("not_found", "not a draft of an app")
    _folder(m, store, parts[at + 1:])  # refuses anything outside the app's folder
    file = Path(store["folder"]).joinpath(*parts[at + 1:])
    if not file.is_file() or not _is_draft(file):
        raise ChakraError("validation_failed", "that is not a draft")
    text = file.read_text(encoding="utf-8")
    end = text.index("\n---", 3)
    head = re.sub(r"(?m)^status:[ \t]*[\"']?draft[\"']?[ \t]*\n?", "", text[:end + 1])
    file.write_text(head + text[end + 1:], encoding="utf-8")
    return {"confirmed": True}


def _roots(view: dict) -> list[str]:
    out = [f"{ROOT}/vision", f"{ROOT}/how"]
    for subject in sorted(view["subjects"]):
        if " · " in subject:
            out.append(f"{ROOT}/entertainment/{subject.replace(' · ', '/')}")
        elif ":" not in subject and not subject.startswith("CO"):
            out.append(f"{ROOT}/software/{subject}")
    return out


def recall(ctx, s, employee: dict, question: str, most: int = RECALL, size: int = 2500, written: bool = False) -> str:
    """The few documents of the employee's view that answer to the question's words, each under its path. No model picks them."""
    m = _Map(ctx, s)
    view = rolesheets.reader(ctx, s, employee)
    words = {w for w in re.findall(r"[a-z0-9]{4,}", question.lower())} - STOP
    queue, seen, found = _roots(view) + [f"{ROOT}/@{r['id']}" for r in _app_stores(m) if r["under"] == ROOT], 0, []
    while words and queue and seen < WALK:
        path = queue.pop(0)
        try:
            node = node_of(m, path, view)
        except ChakraError:
            continue
        seen += 1
        if depth(view, path) != "full":
            continue
        queue += [f"{path}/{c['seg']}" for c in node["children"]]
        head = f"{path} {node['title']} {' '.join(node['topics'])}".lower()
        score = sum(3 * (w in head) + (w in node["body"].lower()) for w in words)
        if written and (node["kind"] not in ("note", "doc", "topic", "person") or node["body"].startswith("No ")):
            score = 0  # for a task: only what someone wrote, not the workflow it is already running
        if score and node["body"]:
            found.append((score, path, node["body"]))
    found.sort(key=lambda x: (-x[0], x[1]))
    if not found:
        return ""
    return "FROM THE KNOWLEDGE MAP (say which path you used)\n\n" + "\n\n".join(f"[{p.replace('/', ' > ')}]\n{b[:size]}" for _s, p, b in found[:most])


def note_save(ctx, req: dict) -> dict:
    """`{node, title, body, topics?, id?, confirm?}`: a person writes on any node. Only confirmed notes reach an employee."""
    actor = _writer(req)
    m = _Map(ctx, studio.studio_ctx(ctx))
    path = records.text(req, "node", required=True)
    node_of(m, path, None)
    rid = str(req.get("id") or "") or records.next_id(ctx, "notes", "NTE")
    topics = [t.strip() for t in str(req.get("topics") or "").split(",") if t.strip()][:12]
    row = {"node": path, "title": records.text(req, "title", required=True)[:200], "body": records.text(req, "body", required=True), "topics": topics,
           "status": "confirmed" if req.get("confirm") else "draft", "by": actor, "updated": time.strftime("%Y-%m-%d %H:%M")}
    return {"note": records.save(ctx, "notes", rid, row, actor, "note")}


def store_declare(ctx, req: dict) -> dict:
    """`{node, name, folder, purpose?}`: show a folder of Markdown under a node. It is read where it lies, never copied or changed."""
    actor = _writer(req)
    m = _Map(ctx, studio.studio_ctx(ctx))
    path = records.text(req, "node", required=True)
    node_of(m, path, None)
    folder = records.text(req, "folder", required=True)
    if not Path(folder).is_dir():
        raise ChakraError("validation_failed", "that folder does not exist")
    row = {"under": path, "name": records.text(req, "name", required=True)[:80], "folder": folder, "purpose": records.text(req, "purpose")}
    return {"store": records.save(ctx, "stores", records.next_id(ctx, "stores", "STO"), row, actor, "store-declare")}


def people(ctx, req: dict) -> dict:
    """`{id?}`: the employees; for one, what they are told and where their view starts."""
    _reader(req)
    s = studio.studio_ctx(ctx)
    roles = agents.roles(s)
    everyone = agents.active(s)
    listed = [{"id": e["id"], "name": e["name"], "role": roles.get(e["role_template_id"], {}).get("name", ""), "app": e["app"]} for e in everyone]
    e = next((e for e in everyone if e["id"] == req.get("id")), None)
    if not e:
        return {"people": listed, "knows": "", "starts": []}
    view = rolesheets.reader(ctx, s, e)
    return {"people": listed, "knows": rolesheets.knowledge(ctx, s, e), "starts": _roots(view)}


COMMANDS = {("knowledge", "open"): open_node, ("knowledge", "note-save"): note_save, ("knowledge", "store-declare"): store_declare, ("knowledge", "people"): people, ("knowledge", "confirm"): confirm}
