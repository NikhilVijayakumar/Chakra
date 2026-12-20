"""Knowledge as a graph of small documents: `<Jnanasagara>/<Company>/graph/<id>.md`.

Every node is one small Markdown file: a title, a one-paragraph explanation (`summary`), its place (`parent`: the index it hangs under, `level`: 0 is the company's index), what it is (`kind`),
how deep it is (`tier`: short, normal, deep), who answers for it, what it is about (`app`, `division`) and its connections (`links: rel>id; rel>id`), then the detail as the body. An index is a
node like any other, whose explanation says what is below it and how the branches connect; its children are the nodes that name it as `parent`. Nothing is one giant document.

The files are the truth (people may edit them). `<company>/graph/index.sqlite` is only an index over them (nodes, links, full-text), refreshed from the files that changed, so lists, filters, search,
neighbourhoods and analysis read the index and never scan the files. There is no verification step: a node is knowledge once written; who wrote it, how and when is kept.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import knowfiles, records, stores
from .errors import ChakraError

KINDS = ("index", "app", "division", "workflow", "step", "role", "skill", "task", "employee", "team", "product", "release", "term", "concept", "tool", "decision", "memory")
ENTITY_VIEWS = {
    "organization": ("app", "division", "team", "role", "employee", "product", "release"),
    "delivery": ("workflow", "step", "task", "skill", "tool", "decision"),
    "terminology": ("term", "concept", "memory"),
    "semantic": ("term", "concept", "product", "workflow", "decision", "memory"),
}
TOPIC_KINDS = ("term", "concept", "product")
TOPIC_LINKS = ("about", "applies_to", "defines", "describes", "explains", "related", "related_to", "uses", "part_of", "supports", "contradicts")
TIERS = ("short", "normal", "deep")
LINK = re.compile(r"^\s*([a-z_][a-z0-9_ -]{0,30})\s*>\s*([A-Za-z0-9._:-]{1,120})\s*$")
ID = re.compile(r"^[a-z0-9][a-z0-9._:-]{0,118}$")
LIMIT = 100_000


def _folder(ctx, company: str) -> Path:
    """The company's graph folder (made on first use), beside its stores."""
    first = next(iter(stores.store_dirs(ctx, company)), None)
    if not first:
        raise ChakraError("not_found", "the company has no knowledge stores yet")
    folder = first.parent / "graph"
    folder.mkdir(exist_ok=True)
    return folder


def _db(folder: Path) -> sqlite3.Connection:
    db = sqlite3.connect(folder / "index.sqlite")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS node (id TEXT PRIMARY KEY, title TEXT, kind TEXT, level INTEGER, parent TEXT, summary TEXT, tier TEXT, tags TEXT, app TEXT, division TEXT, owner TEXT,
            sources TEXT, look TEXT, by TEXT, updated TEXT, chars INTEGER, mtime REAL);
        CREATE TABLE IF NOT EXISTS link (src TEXT, rel TEXT, dst TEXT, PRIMARY KEY (src, rel, dst));
        CREATE INDEX IF NOT EXISTS link_dst ON link (dst);
        CREATE INDEX IF NOT EXISTS node_parent ON node (parent);
        CREATE INDEX IF NOT EXISTS node_kind ON node (kind, app, division);
        CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(id UNINDEXED, title, summary, body, tags);
    """)
    return db


def _parse(file: Path) -> dict:
    head, body = stores.front_matter(file.read_text(encoding="utf-8", errors="replace"))
    try:
        tracking = json.loads(str(head.get("tracking") or "{}"))
    except ValueError:
        tracking = {}
    links = [m.groups() for x in str(head.get("links") or "").split(";") if (m := LINK.match(x))]
    return {"id": file.stem, "title": str(head.get("title") or file.stem), "kind": str(head.get("kind") or "concept"), "level": int(re.sub(r"\D", "", str(head.get("level") or "1")) or 1),
            "parent": str(head.get("parent") or ""), "summary": str(head.get("summary") or ""), "tier": str(head.get("tier") or "normal"), "tags": str(head.get("tags") or ""),
            "app": str(head.get("app") or ""), "division": str(head.get("division") or ""), "owner": str(head.get("owner") or ""), "sources": str(head.get("sources") or ""),
            "by": str(head.get("by") or ""), "updated": str(head.get("updated") or ""), "body": body, "links": links, "head": head,
            "tracking": tracking if isinstance(tracking, dict) else {}}


def sync(folder: Path) -> sqlite3.Connection:
    """Bring the index up to date with the files: only files that changed are read."""
    db = _db(folder)
    have = {r["id"]: r["mtime"] for r in db.execute("SELECT id, mtime FROM node")}
    files = {f.stem: f for f in folder.glob("*.md")}
    for gone in set(have) - set(files):
        for t, c in (("node", "id"), ("link", "src"), ("fts", "id")):
            db.execute(f"DELETE FROM {t} WHERE {c}=?", (gone,))
    for id_, f in files.items():
        m = f.stat().st_mtime
        if have.get(id_) == m:
            continue
        n = _parse(f)
        look = stores.look(n["app"], n["division"]) if n["app"] else {}
        for t, c in (("link", "src"), ("fts", "id")):
            db.execute(f"DELETE FROM {t} WHERE {c}=?", (id_,))
        db.execute("INSERT OR REPLACE INTO node VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (id_, n["title"], n["kind"], n["level"], n["parent"], n["summary"], n["tier"], n["tags"], n["app"], n["division"],
                   n["owner"], n["sources"], json.dumps(look), n["by"], n["updated"], len(n["body"]), m))
        db.executemany("INSERT OR IGNORE INTO link VALUES (?,?,?)", [(id_, rel.strip(), dst) for rel, dst in n["links"]])
        aliases = n["tracking"].get("aliases")
        searchable = " ".join([n["tags"], id_, *(str(alias) for alias in aliases if alias)]) if isinstance(aliases, list) else n["tags"]
        db.execute("INSERT INTO fts (id, title, summary, body, tags) VALUES (?,?,?,?,?)", (id_, n["title"], n["summary"], n["body"], searchable))
    db.commit()
    return db


def _card(r) -> dict:
    return {"id": r["id"], "title": r["title"], "kind": r["kind"], "level": r["level"], "parent": r["parent"], "summary": r["summary"], "tier": r["tier"], "tags": [x for x in r["tags"].split(",") if x.strip()],
            "app": r["app"], "division": r["division"], "owner": r["owner"], "look": json.loads(r["look"] or "{}"), "chars": r["chars"], "updated": r["updated"]}


def recall_nodes(ctx, scope: list[Path], employee: dict, role: str, words: set[str], deep: bool) -> list:
    """Read the same graph revisions seen by the inspector, using the employee's store view."""
    if not scope or not words:
        return []
    store_ids = {p.name for p in scope}
    runs = {r.get("story_id"): r for r in records.rows(ctx, "knowrun") if r.get("story_id") and r["store"] in store_ids and not r.get("dispatch")}
    query = " OR ".join(f'"{word}"' for word in sorted(words)[:24])
    out = []
    for home in sorted({p.parent for p in scope}):
        folder = home / "graph"
        if not folder.is_dir():
            continue
        allowed = {p.name: p for p in scope if p.parent == home}
        db = _db(folder) if (folder / "index.sqlite").is_file() else sync(folder)
        try:
            rows = db.execute("SELECT n.* FROM fts JOIN node n ON fts.id=n.id WHERE fts MATCH ? ORDER BY rank LIMIT 120", (query,)).fetchall()
        finally:
            db.close()
        for row in rows:
            if row["kind"] == "index" or (row["tier"] == "deep" and not deep):
                continue
            run = next((runs.get(src.removeprefix("story:")) for src in row["sources"].split(",") if src.startswith("story:")), None)
            if not run:
                continue
            store = allowed.get(run["store"])
            if not store or (row["app"] and row["app"] != employee["app"]):
                continue
            if run["kind"] in ("employee", "memory") and run.get("employee") != employee["id"]:
                continue
            if run["kind"] == "private":
                if not stores.reads_private(store, role):
                    continue
            elif "all" not in stores.members(store) and role not in stores.members(store):
                continue
            path = folder / f"{row['id']}.md"
            if not path.is_file():
                continue
            node = _parse(path)
            body = node["body"] or node["summary"]
            heading = f"{node['title']} {node['tags']} {' '.join(node['tracking'].get('aliases') or [])}".lower()
            score = sum(3 * (word in heading) + (word in body.lower()) for word in words)
            if body and score:
                revision = sha256(json.dumps({"head": node["head"], "body": node["body"]}, sort_keys=True).encode()).hexdigest()
                label = f"graph:{home.name}/{row['id']}@{revision[:12]} {node['title']}"
                ref = {"company": run["app"], "store": run["store"], "nodeId": row["id"], "revision": revision, "work": node["tracking"].get("work", {})}
                out.append(((score + 1, label, body), ref))
    return out


def _open(ctx, req: dict) -> tuple[Path, sqlite3.Connection]:
    stores._reader(req)
    folder = _folder(ctx, records.text(req, "company", required=True))
    db = sync(folder)
    mine = stores.viewer(ctx, req)
    if mine and re.fullmatch(r"[a-z0-9]+", mine):  # another app sees the common nodes, its own, and every employee: the rest is hidden by views that shadow the tables for this connection
        seen = f"app='' OR app='{mine}' OR kind IN ('employee', 'product', 'release')"
        db.execute(f"CREATE TEMP VIEW node AS SELECT * FROM main.node WHERE {seen}")
        db.execute(f"CREATE TEMP VIEW link AS SELECT * FROM main.link WHERE src IN (SELECT id FROM main.node WHERE {seen}) AND dst IN (SELECT id FROM main.node WHERE {seen})")
    return folder, db


def save(ctx, req: dict) -> dict:
    """`{company, title, kind, parent?, level?, summary, body?, links?: [{rel, to}], tier?, tags?, app?, division?, owner?, sources?, id?}`: add or change one node. A node whose `parent` is
    given sits under that index (its level is the parent's plus one); a node with no parent is the company's top index. An id already there is replaced (the old text is kept under `overrides/`)."""
    by, via = knowfiles._author(req)
    folder = _folder(ctx, records.text(req, "company", required=True))
    title = records.text(req, "title", required=True)[:160]
    kind, tier = str(req.get("kind") or "concept"), str(req.get("tier") or "normal")
    if kind not in KINDS or tier not in TIERS:
        raise ChakraError("validation_failed", f"kind is one of {', '.join(KINDS)}; tier is one of {', '.join(TIERS)}")
    id_ = str(req.get("id") or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80])
    if not ID.match(id_):
        raise ChakraError("validation_failed", "id is lower case letters, digits and . _ : -")
    parent = str(req.get("parent") or "")
    db = sync(folder)
    if not parent and req.get("store"):  # a document of a store: it hangs under that store's index of written knowledge
        parent = docs_index(folder, db, str(req["store"]))
    if req.get("keep") and (folder / f"{id_}.md").is_file():  # written once, then left to the people and apps that correct it
        return {"id": id_, "kept": True}
    up = db.execute("SELECT level FROM node WHERE id=?", (parent,)).fetchone() if parent else None
    if parent and not up:
        raise ChakraError("not_found", f"no such parent node '{parent}'")
    if parent == id_:
        raise ChakraError("validation_failed", "a node cannot be its own parent")
    body = str(req.get("body") or "")
    if len(body) > LIMIT:
        raise ChakraError("validation_failed", f"the detail is at most {LIMIT:,} characters: split it into nodes")
    links = []
    for x in req.get("links") or []:
        rel, to = re.sub(r"[^a-z0-9_ -]", "", str((x or {}).get("rel") or "related").lower())[:30] or "related", str((x or {}).get("to") or "")
        if not ID.match(to):
            raise ChakraError("validation_failed", f"link target '{to}' is not a node id")
        links.append(f"{rel}>{to}")
    tags = ",".join(str(t).strip() for t in (req.get("tags") or []) if str(t).strip()) if isinstance(req.get("tags"), list) else str(req.get("tags") or "")
    existing = folder / f"{id_}.md"
    tracking = _parse(existing)["tracking"] if existing.is_file() else {}
    put(folder, id_, title, kind, (up["level"] + 1) if up else 0, parent, str(req.get("summary") or ""), body, links, tier, tags, str(req.get("app") or ""), str(req.get("division") or ""),
        str(req.get("owner") or ""), str(req.get("sources") or ""), by, via, keep_old=True, tracking=tracking)
    sync(folder)
    return {"id": id_}


DOCS = {"company": "About the company and the tools it uses: what the bundles are for, the internal tools, the product development tools, how things are built and run.",
        "common": "What every employee reads first.", "operations": "How Dhi's operations work: its workflows and how planning teams are made.", "team": "Teams, divisions and designations.",
        "products": "The company's products, their apps, workflows and readiness.", "publishing": "What is switched on for publishing, and the releases.", "dhi": "Dhi's own knowledge: how decisions are made and how this knowledge is kept.",
        "review": "What the directors decided on reviews."}


def docs_index(folder: Path, db: sqlite3.Connection, store: str) -> str:
    """The index of the documents of one store (made when first needed), under the index of all written knowledge, under the company. Returns its id."""
    suffix = re.sub(r"^co\d+-", "", store.lower())
    if suffix.startswith("app-"):  # an app's own documents hang under the app
        return "app." + suffix[4:]
    top = db.execute("SELECT id FROM node WHERE parent='' ORDER BY level LIMIT 1").fetchone()
    root = top["id"] if top else "company"
    if not db.execute("SELECT 1 FROM node WHERE id='know'").fetchone():
        put(folder, "know", "Written knowledge", "index", 1, root, "What the company, Dhi and the apps wrote down as short documents, under the store each came from. The first levels (apps, divisions, workflows, roles, skills, tasks, "
            "employees) are made from Samanvaya; this is what people and apps added.", "", [], tier="normal", by="script", via="script", owner="Virtual CEO")
    kid = f"know.{suffix}"
    if not db.execute("SELECT 1 FROM node WHERE id=?", (kid,)).fetchone():
        put(folder, kid, f"Written knowledge: {suffix}", "index", 2, "know", DOCS.get(suffix, f"The documents of the {suffix} store."), "", [], owner="Virtual CEO", by="script", via="script")
        sync(folder)
    return kid


def put(folder: Path, id_: str, title: str, kind: str, level: int, parent: str, summary: str, body: str, links: list[str], tier: str = "normal", tags: str = "", app: str = "", division: str = "",
        owner: str = "", sources: str = "", by: str = "", via: str = "script", keep_old: bool = False, *, tracking: dict | None = None) -> None:
    """Write one node's file (the index is brought up to date by `sync`). `links` are `rel>id`."""
    file = folder / f"{id_}.md"
    lines = [f"title: {title}", f"kind: {kind}", f"level: {level}", f"parent: {parent}", f"summary: {' '.join(summary.split())[:600]}", f"tier: {tier}", f"tags: {tags}", f"app: {app}",
             f"division: {division}", f"owner: {owner}", f"sources: {sources}", f"links: {'; '.join(links)}", f"by: {by}", f"via: {via}", f"updated: {time.strftime('%Y-%m-%d %H:%M')}"]
    if tracking:
        lines.append(f"tracking: {json.dumps(tracking, ensure_ascii=False)}")
    text = "---\n" + "\n".join(l.replace("\n", " ") for l in lines) + "\n---\n" + body.strip() + "\n"
    if file.is_file():  # unchanged apart from its time stamp: leave the file (and the index) alone, so a rebuild is quick
        old = file.read_text(encoding="utf-8", errors="replace")
        if re.sub(r"(?m)^updated: .*$", "", old) == re.sub(r"(?m)^updated: .*$", "", text):
            return
        if keep_old:
            overrides = folder / "overrides"
            overrides.mkdir(exist_ok=True)
            stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()}"
            (overrides / f"{stamp}-{file.name}").write_text(old, encoding="utf-8")
    with NamedTemporaryFile(dir=folder, suffix=".tmp", mode="w", encoding="utf-8", delete=False) as pending:
        temp = Path(pending.name)
        try:
            pending.write(text)
            pending.close()
            temp.replace(file)
        finally:
            temp.unlink(missing_ok=True)


def delete(ctx, req: dict) -> dict:
    """`{company, id}`: remove a node. Its children keep their `parent` and show up as orphans in the analysis until someone moves them."""
    knowfiles._author(req)
    folder = _folder(ctx, records.text(req, "company", required=True))
    file = folder / f"{str(req.get('id') or '')}.md"
    if not file.is_file() or file.parent != folder:
        raise ChakraError("not_found", "no such node")
    file.unlink()
    sync(folder)
    return {"deleted": file.stem}


def get(ctx, req: dict) -> dict:
    """`{company, id}`: a node with its detail, the path from the top, its children (the next level), what it connects to and what connects to it."""
    folder, db = _open(ctx, req)
    id_ = str(req.get("id") or "")
    row = db.execute("SELECT * FROM node WHERE id=?", (id_,)).fetchone()
    if not row:
        raise ChakraError("not_found", "no such node")
    path, seen, at = [], {id_}, row["parent"]
    while at and at not in seen and len(path) < 20:
        seen.add(at)
        p = db.execute("SELECT id, title, kind FROM node WHERE id=?", (at,)).fetchone()
        if not p:
            break
        path.insert(0, dict(p))
        at = db.execute("SELECT parent FROM node WHERE id=?", (at,)).fetchone()["parent"]
    node = _parse(folder / f"{id_}.md")
    title = lambda i: (db.execute("SELECT title, kind FROM node WHERE id=?", (i,)).fetchone() or {"title": i, "kind": ""})  # noqa: E731
    return _card(row) | {"body": node["body"], "by": node["by"], "sources": [x for x in node["sources"].split(",") if x.strip()], "path": path, "tracking": node["tracking"],
                         "children": [_card(r) for r in db.execute("SELECT * FROM node WHERE parent=? ORDER BY kind, title", (id_,))],
                         "links": [{"rel": r["rel"], "to": r["dst"], "title": title(r["dst"])["title"], "missing": not db.execute("SELECT 1 FROM node WHERE id=?", (r["dst"],)).fetchone()}
                                   for r in db.execute("SELECT rel, dst FROM link WHERE src=? ORDER BY rel", (id_,))],
                         "linkedFrom": [{"rel": r["rel"], "from": r["src"], "title": title(r["src"])["title"]} for r in db.execute("SELECT rel, src FROM link WHERE dst=? ORDER BY rel", (id_,))]}


def tree(ctx, req: dict) -> dict:
    """`{company, id?}`: one level: the nodes under `id`, or the company's top nodes (no parent). A list only: open a node with `graph-get`."""
    _, db = _open(ctx, req)
    id_ = str(req.get("id") or "")
    rows = db.execute("SELECT n.*, (SELECT COUNT(*) FROM node c WHERE c.parent=n.id) AS kids FROM node n WHERE n.parent=? ORDER BY n.kind, n.title", (id_,)).fetchall()
    return {"nodes": [_card(r) | {"children": r["kids"]} for r in rows]}


FILTERS = ("kind", "tier", "app", "division", "owner", "level", "parent")


def _topics(db: sqlite3.Connection) -> dict:
    """Group visible entities around named terms, concepts and products connected by semantic links."""
    types = ",".join("?" for _ in ENTITY_VIEWS["semantic"])
    verbs = ",".join("?" for _ in TOPIC_LINKS)
    visible = {row["id"]: row for row in db.execute(f"SELECT id, kind, title FROM node WHERE kind IN ({types})", ENTITY_VIEWS["semantic"])}
    scores: dict[str, dict[str, int]] = {}
    anchors: set[str] = set()
    for row in db.execute(f"SELECT src, rel, dst FROM link WHERE replace(replace(rel, ' ', '_'), '-', '_') IN ({verbs})", TOPIC_LINKS):
        a, b = row["src"], row["dst"]
        if a == b or a not in visible or b not in visible:
            continue
        for subject, topic, direction in ((a, b, 2), (b, a, 1)):
            kind = visible[topic]["kind"]
            if kind in TOPIC_KINDS:
                weights = scores.setdefault(subject, {})
                weights[topic] = weights.get(topic, 0) + direction * (len(TOPIC_KINDS) - TOPIC_KINDS.index(kind))
                if direction == 2:
                    anchors.add(topic)
    groups = {}
    for id_, candidates in scores.items():
        # Prefer an outgoing topic and keep its anchor in the same group.
        target = id_ if id_ in anchors else min(candidates, key=lambda key: (-candidates[key], key))
        groups[id_] = {"id": target, "label": visible[target]["title"]}
    for anchor in anchors:
        groups[anchor] = {"id": anchor, "label": visible[anchor]["title"]}
    return groups


def search(ctx, req: dict) -> dict:
    """`{company, q?, kind?, tier?, app?, division?, owner?, level?, parent?, tag?, limit?}`: nodes matching the words (title, explanation, detail, tags) and every filter given. A list of cards; open one with `graph-get`."""
    _, db = _open(ctx, req)
    where, args = [], []
    view = str(req.get("view") or "")
    if view:
        kinds = ENTITY_VIEWS.get(view)
        if not kinds:
            raise ChakraError("validation_failed", "unknown entity view")
        where.append(f"n.kind IN ({','.join('?' for _ in kinds)})")
        args.extend(kinds)
    for k in FILTERS:
        if req.get(k) not in (None, ""):
            where.append(f"n.{k}=?")
            args.append(req[k])
    if req.get("tag"):
        where.append("(',' || n.tags || ',') LIKE ?")
        args.append(f"%,{req['tag']},%")
    q = re.sub(r"[^\w\s]", " ", str(req.get("q") or "")).split()
    limit = max(1, min(int(req.get("limit") or 50), 200))
    if q:
        match = " ".join(f'"{w}"*' for w in q)
        rows = db.execute(f"SELECT n.*, snippet(fts, 3, '[', ']', '…', 12) AS hit FROM fts JOIN node n ON n.id=fts.id WHERE fts MATCH ? {'AND ' + ' AND '.join(where) if where else ''} ORDER BY rank LIMIT ?",
                          [match, *args, limit]).fetchall()
    else:
        rows = db.execute(f"SELECT n.*, '' AS hit FROM node n {'WHERE ' + ' AND '.join(where) if where else ''} ORDER BY n.level, n.title LIMIT ?", [*args, limit]).fetchall()
    topics = _topics(db) if view == "semantic" else {}
    return {"nodes": [_card(r) | {"hit": r["hit"], "topic": topics.get(r["id"])} for r in rows]}


def map_(ctx, req: dict) -> dict:
    """`{company, id?, hops?, kind?}`: the neighbourhood of a node (what it connects to, what connects to it, its parent and children) out to `hops` (1 to 3) as nodes and edges to draw. Without `id`, the
    top of the graph: the top nodes and the first level under them. At most 150 nodes."""
    _, db = _open(ctx, req)
    start = str(req.get("id") or "")
    hops = max(1, min(int(req.get("hops") or 1), 3))
    only = str(req.get("kind") or "")
    view = str(req.get("view") or "")
    kinds = ENTITY_VIEWS.get(view, ())
    if view and not kinds:
        raise ChakraError("validation_failed", "unknown entity view")
    allowed = {r[0] for r in db.execute(f"SELECT id FROM node WHERE kind IN ({','.join('?' for _ in kinds)})", kinds)} if kinds else None
    limit = 40 if allowed is not None else 150
    seen: dict[str, int] = {}
    edges: dict[tuple[str, str, str], None] = {}
    frontier = [start] if start else [r["id"] for r in db.execute("SELECT id FROM node WHERE parent=''")] + [r["id"] for r in db.execute("SELECT id FROM node WHERE parent IN (SELECT id FROM node WHERE parent='')")]
    for i in frontier:
        seen[i] = 0
    for depth in range(1, hops + 1 if start else 1):
        nxt = []
        for i in frontier:
            for r in db.execute("SELECT src, rel, dst FROM link WHERE src=? OR dst=?", (i, i)):
                edges[(r["src"], r["dst"], r["rel"])] = None
                nxt += [x for x in (r["src"], r["dst"]) if x not in seen]
            for r in db.execute("SELECT id, parent FROM node WHERE parent=? OR id=?", (i, i)):
                if r["parent"]:
                    edges[(r["parent"], r["id"], "contains")] = None
                    nxt += [x for x in (r["parent"], r["id"]) if x not in seen]
        frontier = []
        for x in sorted(set(nxt)):
            if len(seen) < limit and x not in seen and (allowed is None or x in allowed):
                seen[x] = depth
                frontier.append(x)
    if not start:
        for r in db.execute("SELECT id, parent FROM node WHERE parent!=''"):
            if r["id"] in seen and r["parent"] in seen:
                edges[(r["parent"], r["id"], "contains")] = None
    cards = {r["id"]: _card(r) for r in db.execute(f"SELECT * FROM node WHERE id IN ({','.join('?' * len(seen))})", list(seen))} if seen else {}
    topics = _topics(db) if view == "semantic" else {}
    nodes = [c | {"hops": seen[i], "topic": topics.get(i)} for i, c in cards.items() if not only or c["kind"] == only or seen[i] == 0]
    keep = {n["id"] for n in nodes}
    return {"nodes": nodes, "edges": [{"from": a, "to": b, "kind": k} for (a, b, k) in edges if a in keep and b in keep], "centre": start}


def analyse(ctx, req: dict) -> dict:
    """`{company}`: what the graph says about itself: how much there is by level, kind, tier, app and division; the hubs (most connected); and what is wrong or thin: orphans (a parent that is not there),
    nodes nothing connects to, links to nothing, indexes with no children, nodes with no explanation or no owner, over-wide indexes, and the sizes of the connected parts."""
    return analysis(_open(ctx, req)[1])


def analysis(db: sqlite3.Connection) -> dict:
    """The graph's own numbers (see `analyse`), from its index."""
    one = lambda sql, *a: [dict(r) for r in db.execute(sql, a)]  # noqa: E731
    by = lambda col: {(str(r[col]) if r[col] not in (None, "") else "none"): r["n"] for r in db.execute(f"SELECT {col}, COUNT(*) AS n FROM node GROUP BY {col} ORDER BY n DESC")}  # noqa: E731
    total = db.execute("SELECT COUNT(*) FROM node").fetchone()[0]
    deg = {r["id"]: r["d"] for r in db.execute("SELECT id, (SELECT COUNT(*) FROM link WHERE src=n.id) + (SELECT COUNT(*) FROM link WHERE dst=n.id) + (SELECT COUNT(*) FROM node c WHERE c.parent=n.id) AS d FROM node n")}
    comps, seen = [], set()
    adj: dict[str, set] = {}
    for r in db.execute("SELECT src, dst FROM link UNION SELECT parent, id FROM node WHERE parent!=''"):
        adj.setdefault(r[0], set()).add(r[1])
        adj.setdefault(r[1], set()).add(r[0])
    for i in deg:
        if i in seen:
            continue
        stack, size = [i], 0
        while stack:
            x = stack.pop()
            if x in seen:
                continue
            seen.add(x)
            size += 1
            stack += [y for y in adj.get(x, ()) if y not in seen and y in deg]
        comps.append(size)
    title = lambda i: (db.execute("SELECT title FROM node WHERE id=?", (i,)).fetchone() or [i])[0]  # noqa: E731
    return {"total": total, "links": db.execute("SELECT COUNT(*) FROM link").fetchone()[0], "byLevel": by("level"), "byKind": by("kind"), "byTier": by("tier"), "byApp": by("app"), "byDivision": by("division"),
            "hubs": [{"id": i, "title": title(i), "connections": d} for i, d in sorted(deg.items(), key=lambda x: -x[1])[:15]],
            "orphans": one("SELECT id, title, parent FROM node WHERE parent!='' AND parent NOT IN (SELECT id FROM node) LIMIT 100"),
            "unconnected": one("SELECT id, title, kind FROM node n WHERE parent='' AND NOT EXISTS (SELECT 1 FROM node c WHERE c.parent=n.id) AND NOT EXISTS (SELECT 1 FROM link WHERE src=n.id OR dst=n.id) LIMIT 100"),
            "brokenLinks": one("SELECT src, rel, dst FROM link WHERE dst NOT IN (SELECT id FROM node) LIMIT 100"),
            "emptyIndexes": one("SELECT id, title FROM node n WHERE kind='index' AND NOT EXISTS (SELECT 1 FROM node c WHERE c.parent=n.id) LIMIT 100"),
            "noExplanation": one("SELECT id, title FROM node WHERE length(summary) < 20 LIMIT 100"), "noOwner": db.execute("SELECT COUNT(*) FROM node WHERE owner=''").fetchone()[0],
            "wideIndexes": one("SELECT p.id, p.title, COUNT(*) AS children FROM node c JOIN node p ON p.id=c.parent GROUP BY p.id HAVING COUNT(*) > 30 ORDER BY children DESC LIMIT 20"),
            "matrix": one("SELECT app, kind, COUNT(*) AS n FROM node WHERE app!='' GROUP BY app, kind ORDER BY app, kind"),
            "parts": {"count": len(comps), "largest": max(comps, default=0), "sizes": sorted(comps, reverse=True)[:10]}}


DERIVED = {"people", "workflows", "teams-divisions-and-designations", "dhi-divisions-and-roles", "index"}


def _lead(body: str) -> str:
    """The first sentence-like line of a document, as its explanation."""
    for line in body.splitlines():
        line = line.strip().lstrip("-* ").strip()
        if line and not line.startswith("#"):
            return " ".join(line.split())[:240]
    return ""


def migrate(ctx, req: dict) -> dict:
    """`{company}`: clean up the old document stores into the graph. What Samanvaya now makes nodes for (division, workflow and team documents, people, profile drafts, the handed-over copies) is deleted. Any other
    document of a store (written by a person, an app or the knowledge workflow) becomes a node under its store's index first, and then its file is removed. Nothing is lost that is not in the graph."""
    by, _ = knowfiles._author(req)
    company = records.text(req, "company", required=True)
    folder = _folder(ctx, company)
    db = sync(folder)
    gone = moved = 0
    for store in stores.store_dirs(ctx, company):
        suffix = re.sub(r"^co\d+-", "", store.name)
        app = suffix[4:] if suffix.startswith("app-") else ""
        files = [(a, f) for a in ("data", "common") for f in sorted((store / a).glob("*.md"))] + [("own", f) for f in sorted((store / "employees").glob("*/*.md"))]
        for area, f in files:
            head, body = stores.front_matter(f.read_text(encoding="utf-8", errors="replace"))
            stem = f.stem
            derived = (stem.startswith(("division-", "workflow-", "team-of-")) or stem in DERIVED or str(head.get("handover")) == "yes" or (area == "own" and stem == "profile")
                       or str(head.get("app") or "") == "dhi" and stem.startswith(("division", "workflow")))
            if not derived and body.strip():
                id_ = ("emp." + stores.slug(f.parent.name) + "." + stem) if area == "own" else "doc." + stem
                if not db.execute("SELECT 1 FROM node WHERE id=?", (id_,)).fetchone():
                    parent = ("emp." + stores.slug(f.parent.name)) if area == "own" else docs_index(folder, db, store.name)
                    up = db.execute("SELECT level FROM node WHERE id=?", (parent,)).fetchone()
                    put(folder, id_, str(head.get("title") or stem)[:160], "memory" if stem == "memory" else "concept", (up["level"] + 1) if up else 3, parent, _lead(body), body,
                        [f"part_of>app.{app}"] if app else [], tags="migrated", app=app or str(head.get("app") or ""), owner=str(head.get("owner") or "Virtual CEO"),
                        sources=f"migrated:{store.name}/{area}/{f.name}", by=str(head.get("by") or by), via="migrated")
                    moved += 1
            f.unlink()
            gone += 1
        for d in list((store / "employees").glob("*")):  # an employee's folder goes when nothing is left in it
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        sync(folder)
    return {"removed": gone, "movedToGraph": moved}


COMMANDS = {("knowledge", "graph-migrate"): migrate, ("knowledge", "graph-save"): save, ("knowledge", "graph-delete"): delete, ("knowledge", "graph-get"): get, ("knowledge", "graph-tree"): tree, ("knowledge", "graph-search"): search,
            ("knowledge", "graph-map"): map_, ("knowledge", "graph-analyse"): analyse}
