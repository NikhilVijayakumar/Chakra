"""The knowledge map: one graph of what the suite's knowledge stores hold, and what a person or an employee of a role sees of it.

It names no app. The map's root is the stores (`knowdata`); each store shows its common knowledge and its data. Notes and folders a person adds can hang
from any node. A role reads a store in full when it belongs to it, and sees only its title otherwise. A role's own knowledge is never in the map: it is
found for that role alone (`_own`). No model is used to build or search it.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from . import agents, records, studio
from .errors import ChakraError

ROOT = "company"
MAX_BODY = 20_000
RECALL = 4  # nodes an employee opens for one question
WALK = 200  # nodes looked through for it
STOP = {"what", "when", "with", "this", "that", "from", "have", "will", "your", "about", "which", "should", "would", "there", "their", "does"}


class _Map:
    """The graph for one request: what is read once is kept while it lasts."""

    def __init__(self, ctx, s):
        self.ctx, self.s = ctx, copy.copy(s)
        self.s.memo = {}  # one request reads each studio table once


def _node(title: str, body: str = "", children: list | None = None, topics: list | None = None, kind: str = "doc", state: str = "") -> dict:
    return {"title": title, "body": body[:MAX_BODY], "children": children or [], "topics": topics or [], "kind": kind, "state": state}


def _child(seg: str, title: str, kind: str = "doc", state: str = "", topics: list | None = None) -> dict:
    return {"seg": seg, "title": title, "kind": kind, "state": state, "topics": topics or []}


def _title(name: str) -> str:
    return name.replace("_", " ").capitalize()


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


def knowledge_root(ctx) -> Path:
    """Authoritative knowledge and graph files, included in the Riddhi backup."""
    return studio.studio_root(ctx) / "Jnanasagara"


def _legacy_root(ctx) -> Path:
    return studio.studio_root(ctx).parent / "Jnanasagara"


def company_folder(ctx, name: str) -> Path:
    current, old = knowledge_root(ctx) / name, _legacy_root(ctx) / name
    return old if old.is_dir() and not current.exists() else current


def migrate_storage(ctx, req: dict) -> dict:
    """Copy each legacy company into Riddhi as a complete unit. The old files remain available for recovery."""
    _writer(req)
    old, root = _legacy_root(ctx), knowledge_root(ctx)
    root.mkdir(parents=True, exist_ok=True)
    moved, kept = [], []
    for source in sorted(old.iterdir()) if old.is_dir() else []:
        if not source.is_dir() or source.is_symlink() or source.is_junction():
            continue
        target = root / source.name
        if target.exists():
            kept.append(source.name)
            continue
        files = {}
        for base, dirs, names in os.walk(source, followlinks=False):
            folder = Path(base)
            dirs[:] = [d for d in dirs if not (folder / d).is_symlink() and not (folder / d).is_junction()]
            for name in names:
                file = folder / name
                if file.is_symlink() or name.startswith("index.sqlite") or file.suffix == ".tmp":
                    continue
                stat = file.stat()
                files[file] = (stat.st_size, stat.st_mtime_ns)
        with TemporaryDirectory(prefix=".knowledge-copy-", dir=root) as temp:
            copy_to = Path(temp) / source.name
            copy_to.mkdir()
            for file, original in files.items():
                dest = copy_to / file.relative_to(source)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(file, dest)
                stat = file.stat()
                if (stat.st_size, stat.st_mtime_ns) != original:
                    raise ChakraError("conflict", f"knowledge changed during migration: {file.name}; retry when writes have finished")
            copy_to.rename(target)
        moved.append(source.name)
    return {"riddhi": str(root), "copied": moved, "alreadyPresent": kept}


def every_store(ctx) -> list[Path]:
    names = {p.name for root in (_legacy_root(ctx), knowledge_root(ctx)) if root.is_dir() for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")}
    return [s for name in sorted(names) for s in sorted(company_folder(ctx, name).iterdir()) if (s / "store.md").is_file()]


def apps_of(ctx, key: str) -> set[str]:
    """The Samanvaya apps behind a knowledge company: a Dhi company's apps, Dhi's own people (the CEO and the team that makes the knowledge) and the Riddhi bundle's apps (Mula, Arpana, Yojana,
    Samanvaya: what the AI employees work with, in every company); any other key is an app by itself."""
    from . import dhi  # late: dhi reads the studio too
    from .dhicompanies import SUITE_APPS

    try:
        found = next((c for c in dhi.rows(ctx, "companies") if c["id"] == key), None)
    except ChakraError:  # Dhi is not set up here: the key is an app
        found = None
    return {*found["apps"], "dhi", *SUITE_APPS["riddhi"]} if found else {key}


def store_dirs(ctx, app: str | None = None, deep: bool = True) -> list[Path]:
    """The knowledge stores, each a folder `Jnanasagara/<Company>/<name>/` with `store.md`, `data/`, `common/`, `private/` and `employees/<id>/`.
    `app` is the company (a Samanvaya app): an employee reads only the stores of their own, never another's. `deep=False` leaves out archived stores."""
    every = every_store(ctx)
    company = company_of(ctx, app) if app else ""

    def mine(p: Path) -> bool:
        head = _store_head(p)[0]
        if app is None or head.get("app", "") == app:
            return True
        # an app inside a company sees the company's common stores and its own store, not the other apps'
        return bool(company) and head.get("app", "") == company and (head.get("group", "") == "Common" or slug(str(head.get("group", ""))) == slug(app))

    return [p for p in every if mine(p) and (deep or _store_head(p)[0].get("status") != "archived")]


def company_of(ctx, app: str) -> str:
    """The Dhi company an app belongs to ('' if none: an app belongs to one company only)."""
    from . import dhi

    try:
        return next((c["id"] for c in dhi.rows(ctx, "companies") if app in c["apps"]), "")
    except ChakraError:
        return ""


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# One colour for the stores everyone reads and one for each app's own, so a document is known at a glance by where it belongs. A store takes a shade of its group's colour.
GROUP_COLORS = {"common": "#1e88e5", "dhi": "#8e24aa", "kathasutra": "#ef6c00", "chitrakathasutra": "#d81b60", "vani": "#00838f", "naradasutra": "#689f38", "vyasa": "#5e35b1"}
OTHER_COLORS = ["#c0ca33", "#6d4c41", "#00897b", "#f4511e", "#3949ab", "#7cb342", "#fdd835", "#546e7a"]
SHADES = [0, 0.3, -0.25, 0.55, -0.45, 0.7]


# The bundle (suite) an app belongs to, drawn as a symbol; an app that is in more than one (the shared tools) is left out.
SUITES = {"kathasutra": "karma", "chitrakathasutra": "karma", "vani": "karma", "naradasutra": "karma", "dhi": "riddhi", "vyasa": "vyasa", "rita": "dharma", "kaala": "dharma"}


def suite_of(app: str) -> str:
    return SUITES.get(slug(app), "")


def unit_of(app: str, division: str) -> str:
    """The part of a division that a workflow section names: "KathaSutra Comics - Romantic drama" is the unit "Comics" (the format; any genre). A workflow is of a unit, not of one genre."""
    head = division.split(" - ")[0].strip()
    first, _, rest = head.partition(" ")
    return rest.strip() if rest and slug(first) == slug(app) else head


def division_look(app: str, division: str) -> dict:
    """A division is drawn as a border (round or square) in a shade of its app's colour, round the app's colour. The same app and division always give the same look."""
    h = sum(map(ord, slug(division)))
    return {"color": group_color(app, 1 + h % (len(SHADES) - 1)), "shape": "circle" if h % 2 == 0 else "square"}


def look(app: str, division: str = "") -> dict:
    """What a document of an app (and of one of its divisions) carries in its header, so the colour, bundle and division it belongs to are in the data itself."""
    out = {"app": app, "suite": suite_of(app) or "none", "color": group_color(app)}
    if division:
        d = division_look(app, division)
        out |= {"division": division, "divisionColor": d["color"], "divisionShape": d["shape"]}
    return out


def group_color(group: str, n: int = 0) -> str:
    """The colour of the n-th store of a group: the group's own colour, then lighter and darker shades of it."""
    key = slug(group) or "common"
    base = GROUP_COLORS.get(key) or OTHER_COLORS[sum(map(ord, key)) % len(OTHER_COLORS)]
    a = SHADES[n % len(SHADES)]
    rgb = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    rgb = [round(c + (255 - c) * a) if a >= 0 else round(c * (1 + a)) for c in rgb]
    return "#" + "".join(f"{c:02x}" for c in rgb)


def _stores(m: _Map, under: str) -> list[dict]:
    return [r for r in [*records.rows(m.ctx, "stores")] if r["under"] == under]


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


def _store_head(folder: Path) -> tuple[dict, str]:
    file = folder / "store.md"
    return front_matter(file.read_text(encoding="utf-8", errors="replace")) if file.is_file() else ({}, "")


def members(folder: Path) -> list[str]:
    head, _ = _store_head(folder)
    return head.get("roles") if isinstance(head.get("roles"), list) else ["all"]


def owners(folder: Path) -> list[str]:
    head, _ = _store_head(folder)
    got = head.get("owners") if isinstance(head.get("owners"), list) else []
    return [str(x) for x in got] or ([str(head["owner"])] if head.get("owner") else [])


def admin(folder: Path) -> str:
    """The company's knowledge admin role, written into each store when the company chooses it: the one role that reads every store in full."""
    head, _ = _store_head(folder)
    return str(head.get("admin") or "")


def reads_private(folder: Path, role: str | None) -> bool:
    """A store's private knowledge: its member roles (unless the store is for everyone), its owners and the company's knowledge admin. A person reads it (`role` is None)."""
    if role is None:
        return True
    held = members(folder)
    return role in owners(folder) or role == admin(folder) or ("all" not in held and role in held)


def _store_node(m: _Map, folder: Path, rest: list[str], view: dict | None) -> dict:
    head, body = _store_head(folder)
    if not rest:
        kids = [_child("common", "Common knowledge", "store"), _child("data", "Data", "store")]
        if reads_private(folder, view["role"] if view else None):
            kids.append(_child("private", "Private to members", "store"))
        return _node(str(head.get("title") or _title(folder.name)), body, kids, topics=[folder.name], kind="store")
    if rest[0] == "private" and not reads_private(folder, view["role"] if view else None):
        raise ChakraError("not_found", "no such node")
    if rest[0] in ("common", "data", "private"):
        return _folder(m, {"folder": str(folder / rest[0]), "name": _title(rest[0]), "purpose": ""}, rest[1:], view)
    raise ChakraError("not_found", "no such node")


def _seen(m: _Map, view: dict | None) -> list[Path]:
    """The stores a view can see: a person, all; an employee, those of their company, and the archived ones only when asking for the deep knowledge."""
    return store_dirs(m.ctx) if view is None else store_dirs(m.ctx, view["app"], view["deep"])


def _build(m: _Map, parts: list[str], view: dict | None) -> dict:
    """The node at this path, before notes and folders are added: the root lists the stores, a store shows its common knowledge and its data."""
    if not parts:
        kids = [_child(p.name, str(_store_head(p)[0].get("title") or _title(p.name)), "store") for p in _seen(m, view)]
        return _node("Company", "The stores of the group. Each holds data, and the knowledge made from it.", kids, kind="company")
    folder = next((p for p in _seen(m, view) if p.name == parts[0]), None)
    if not folder:
        raise ChakraError("not_found", "no such node")
    return _store_node(m, folder, parts[1:], view)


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


def depth(m: _Map, view: dict | None, path: str) -> str:
    """`full` or `title`: how much of a node this view reads. A person sees all. A role reads a store it belongs to; elsewhere, its title."""
    if view is None:
        return "full"
    parts = path.split("/")
    folder = next((p for p in store_dirs(m.ctx) if len(parts) > 1 and p.name == parts[1]), None)
    if not folder:
        return "full"
    held = members(folder)
    if len(parts) > 2 and parts[2] == "private":
        return "full" if reads_private(folder, view["role"]) else "title"
    return "full" if "all" in held or view["role"] in held else "title"


def _view(m: _Map, employee_id: str, deep: bool = False) -> dict | None:
    if not employee_id:
        return None
    e = next((e for e in agents.active(m.s) if e["id"] == employee_id), None)
    if not e:
        raise ChakraError("not_found", "no such employee")
    return {"id": e["id"], "role": agents.roles(m.s).get(e["role_template_id"], {}).get("name", ""), "app": e["app"], "deep": deep}


def _links(node: dict, path: str) -> list[dict]:
    """Lines between the children that share a topic: the neighbours worth a look."""
    kids = [(f"{path}/{c['seg']}", {t.lower() for t in c["topics"]}) for c in node["children"] if c["topics"]]
    return [{"from": a, "to": b, "rel": ", ".join(sorted(ta & tb))} for i, (a, ta) in enumerate(kids) for b, tb in kids[i + 1:] if ta & tb][:100]


def viewer(ctx, req: dict) -> str:
    """The app that is calling, when it may see only its own knowledge and the common: '' for Dhi (it sees every app's) and for Chakra's own windows. The host sets `appId`, never the page."""
    slug = studio.app_slug(ctx, str(req["appId"])) if req.get("appId") else ""
    return "" if slug in ("", "dhi") else slug


def _reader(req: dict) -> None:
    """The map is the suite's, not one app's: any app may read it for whoever is signed in there."""
    if req.get("appId") and req.get("actorId") is None:
        raise ChakraError("forbidden", "sign in to read the knowledge map")


def _writer(req: dict) -> str:
    """Who writes: the person, employee or agent that names itself (`actorId`), else `agent`. Nobody has to be signed in; the name only traces the change."""
    return str(req.get("actorId") or "agent")


def open_node(ctx, req: dict) -> dict:
    """`{id?, as?}`: one node with the graph under it, as a person or as an employee (`as`) sees it."""
    _reader(req)
    m = _Map(ctx, studio.studio_ctx(ctx))
    view = _view(m, str(req.get("as") or ""), bool(req.get("deep")))
    path = str(req.get("id") or ROOT)
    node = node_of(m, path, view)
    full = depth(m, view, path) == "full"
    parts = path.split("/")
    crumbs = []
    for i in range(len(parts)):
        sub = "/".join(parts[: i + 1])
        crumbs.append({"id": sub, "title": node["title"] if sub == path else parts[i].lstrip("@+")})
    return {"id": path, "title": node["title"], "kind": node["kind"], "topics": node["topics"], "crumbs": crumbs,
            "confirmable": node["state"] == "waiting" and "/@know-" in path,
            "body": node["body"] if full else "Only the title is in this view. Ask whoever owns it.",
            "children": [{"id": f"{path}/{c['seg']}", "label": c["title"], "kind": c["kind"], "state": c["state"]} for c in node["children"]] if full else [],
            "links": _links(node, path) if full else []}


def recall(ctx, s, employee: dict, question: str, most: int = RECALL, size: int = 2500, written: bool = False, deep: bool = False,
           *, knowledge_inputs: list | None = None) -> str:
    """The few documents of the employee's view that answer to the question's words, each under its path. No model picks them.
    Short-term first: the documents this employee read lately are looked at before anything else, and if they answer, nothing else is walked.
    Archived knowledge is left out unless `deep`: the whole of it, kept for tracing back."""
    m = _Map(ctx, s)
    view = _view(m, employee["id"], deep)
    words = {w for w in re.findall(r"[a-z0-9]{4,}", question.lower())} - STOP
    recent = _recent(ctx, employee["id"])
    queue = [f"{ROOT}/{p.name}/{sub}" for p in _seen(m, view) for sub in ("common", "data", "private")]
    queue += [f"{ROOT}/@{r['id']}" for r in records.rows(ctx, "stores") if r["under"] == ROOT]
    seen, found = 0, []

    def look(path: str, bonus: int = 0) -> tuple[dict | None, bool]:
        node = node_of(m, path, view)
        if depth(m, view, path) != "full":
            return None, False
        head = f"{path} {node['title']} {' '.join(node['topics'])}".lower()
        score = sum(3 * (w in head) + (w in node["body"].lower()) for w in words)
        if written and (node["kind"] not in ("note", "doc", "topic", "person") or node["body"].startswith("No ")):
            score = 0  # for a task: only what someone wrote
        if score and node["body"]:
            found.append((score + bonus, path, node["body"]))
        return node, True

    for path in recent if words else []:  # short-term
        try:
            look(path, 2)
        except ChakraError:
            continue
    if len(found) >= most:  # the short-term documents answer: nothing else is walked
        queue = []
    while words and queue and seen < WALK:
        path = queue.pop(0)
        try:
            node, full = look(path)
        except ChakraError:
            continue
        seen += 1
        if full and node:
            queue += [f"{path}/{c['seg']}" for c in node["children"]]
    found += _own(m, employee, words, view)
    from . import knowgraph

    scope = _seen(m, view)
    graph = knowgraph.recall_nodes(ctx, scope, employee, view["role"], words, deep)
    by_path = {entry[1]: ref for entry, ref in graph}
    found.extend(entry for entry, _ in graph)
    found.sort(key=lambda x: (-x[0], x[1]))
    if not found:
        return ""
    if knowledge_inputs is not None:
        knowledge_inputs.extend(by_path[p] for _, p, _ in found[:most] if p in by_path)
    _remember(ctx, employee["id"], [p for _s, p, _b in found[:most] if p.startswith(ROOT)])
    return "FROM THE KNOWLEDGE MAP (say which path you used)\n\n" + "\n\n".join(f"[{p.replace('/', ' > ')}]\n{b[:size]}" for _s, p, b in found[:most])


SHORT = 20  # documents kept as an employee's short-term knowledge


def _recent(ctx, employee_id: str) -> list[str]:
    row = next((r for r in records.rows(ctx, "knowrecent") if r["id"] == employee_id), None)
    return [x for x in (row or {}).get("paths", "").split("|") if x]


def _remember(ctx, employee_id: str, paths: list[str]) -> None:
    """The newest reads first, each once, the last SHORT kept."""
    mine = list(dict.fromkeys([*paths, *_recent(ctx, employee_id)]))[:SHORT]
    records.save(ctx, "knowrecent", employee_id, {"paths": "|".join(mine)}, employee_id, "remember")
    _count(ctx, paths)


def _count(ctx, paths: list[str]) -> None:
    """How often, and when last, each document was returned by recall: what the health report reads to find knowledge nobody uses."""
    today = time.strftime("%Y-%m-%d")
    by: dict[str, list[str]] = {}
    for p in paths:
        by.setdefault(p.split("/")[1], []).append(p)
    for store, ps in by.items():
        row = next((r for r in records.rows(ctx, "knowreads") if r["id"] == store), {"paths": {}})
        for p in ps:
            row["paths"][p] = [row["paths"].get(p, [0])[0] + 1, today]
        records.save(ctx, "knowreads", store, {"paths": row["paths"]}, "cli", "read")


def _own(m: _Map, employee: dict, words: set, view: dict | None = None) -> list:
    """What an employee reads besides the map: what they wrote for themselves (`employees/<id>/`, with their memory), and the private
    knowledge of their own role, which nobody of another role reads."""
    role = agents.roles(m.s).get(employee["role_template_id"], {}).get("name", "")
    out = []
    for store in _seen(m, view):
        mine = store / "employees" / employee["id"]
        for f in sorted(mine.glob("*.md")) if mine.is_dir() else []:
            h, body = front_matter(f.read_text(encoding="utf-8", errors="replace"))
            score = sum(3 * (w in str(h.get("title", "")).lower()) + (w in body.lower()) for w in words) + 2 * (f.stem == "memory")
            if score:
                out.append((score, f"{employee['name']}'s own knowledge > {h.get('title', f.stem)}", body))
        if role and role == admin(store):  # the knowledge admin reads what every role and every employee wrote in the store, to check it
            for f in sorted([*(store / "roles").glob("*/*.md"), *(store / "employees").glob("*/*.md")]):
                if _is_draft(f):
                    continue
                h, body = front_matter(f.read_text(encoding="utf-8", errors="replace"))
                score = sum(3 * (w in str(h.get("title", "")).lower()) + (w in body.lower()) for w in words)
                if score:
                    out.append((score, f"{f.parent.name}'s own knowledge > {h.get('title', f.stem)}", body))
        held = members(store)
        folder = store / "roles" / slug(role)
        if role and ("all" in held or role in held) and folder.is_dir():
            for f in sorted(folder.glob("*.md")):
                if _is_draft(f):
                    continue
                h, body = front_matter(f.read_text(encoding="utf-8", errors="replace"))
                score = sum(3 * (w in str(h.get("title", "")).lower()) + (w in body.lower()) for w in words)
                if score:
                    out.append((score, f"{role}'s own knowledge > {h.get('title', f.stem)}", body))
    return out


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
    """`{id?, app?}`: the employees (of the company `app` when given: a Dhi company counts all its apps and Dhi's own people, and `app` in the answer is the company); for one, the stores their role belongs to and where their view starts."""
    _reader(req)
    s = studio.studio_ctx(ctx)
    roles = agents.roles(s)
    key = str(req.get("app") or "")
    ours = apps_of(ctx, key) if key else set()
    everyone = [e for e in agents.active(s) if not key or e["app"] in ours]
    listed = [{"id": e["id"], "name": e["name"], "role": roles.get(e["role_template_id"], {}).get("name", ""), "app": key or e["app"]} for e in everyone]
    e = next((e for e in everyone if e["id"] == req.get("id")), None)
    if not e:
        return {"people": listed, "knows": "", "starts": []}
    role = roles.get(e["role_template_id"], {}).get("name", "")
    mine = [p for p in store_dirs(ctx, key or e["app"], False) if "all" in members(p) or role in members(p)]
    knows = "\n".join(f"- **{_store_head(p)[0].get('title') or _title(p.name)}**: {_store_head(p)[1].partition('## Data it needs')[0].strip()}" for p in mine)
    return {"people": listed, "knows": f"{role} reads these stores:\n{knows}" if mine else f"{role} belongs to no store yet.", "starts": [f"{ROOT}/{p.name}" for p in mine]}


COMMANDS = {("knowledge", "open"): open_node, ("knowledge", "note-save"): note_save, ("knowledge", "store-declare"): store_declare, ("knowledge", "people"): people}
