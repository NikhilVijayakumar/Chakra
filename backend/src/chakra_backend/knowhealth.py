"""How good a company's knowledge is, and where it falls short: `knowledge.health`. Read only; it changes nothing and runs no model.

It looks at each level the company keeps knowledge at: the organization (company stores), teams, products, projects, and each individual employee. For every store and every person it gives one
status, with the reasons, so a lead can see at once what is good, what is weak and what is missing:

    missing       no data at all, or an employee with nothing of their own
    weak          data but no knowledge, or the last story failed verification or stopped
    thin          the data does not cover what the store says it needs, or the data check said so
    conflicting   a story ended with open conflicts
    stale         the data is newer than the knowledge made from it, or nothing was refreshed for 180 days
    unused        knowledge nobody has read for 30 days
    healthy       none of the above

Besides the statuses it returns what the screen draws: a **network** of every store, document, employee and memory, with the links between them (belongs to, cites, wrote, read lately)
and the links that are broken; a **data** list of every data document with how much knowledge uses it; and each employee's **memory** (their short-term reads, in order, and what they wrote).

Every number comes from what Riddhi holds (store folders, run records, reads) and what Yojana recorded (each story's tasks); nothing here is guessed by a model. The coverage of a store's needs is an
estimate: a need counts as covered when most of its words appear in the data.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from . import knowanalyse, knowaudit, knowdata, knowflow, records, stores, studio

LEVEL = {"company": "organization", "team": "team", "app": "product", "project": "project"}
ORDER = ("missing", "weak", "thin", "conflicting", "stale", "unused", "healthy")
STALE_DAYS, UNUSED_DAYS, MEMORY_DAYS = 180, 30, 14
WORD = re.compile(r"[a-z0-9]{4,}")
EXCERPT = 400


def _age(path: Path) -> float:
    return (time.time() - path.stat().st_mtime) / 86400


def _newest(folder: Path) -> float:
    return max((f.stat().st_mtime for f in folder.glob("**/*.md")), default=0.0)


def _days(seconds: float) -> int | None:
    return int((time.time() - seconds) / 86400) if seconds else None


def _covered(need: str, text: str, share: float) -> bool:
    words = set(WORD.findall(need.lower()))
    return not words or sum(w in text for w in words) >= share * len(words)


def _rules(req: dict) -> dict:
    """The thresholds, each overridable by the app that asks (`rules`): days before knowledge is stale or unused, days before a memory is stale, and the share of a need's words the data must contain."""
    given = req.get("rules") if isinstance(req.get("rules"), dict) else {}
    num = lambda k, d: float(given[k]) if isinstance(given.get(k), (int, float)) and given[k] > 0 else d  # noqa: E731
    return {"stale": num("staleDays", STALE_DAYS), "unused": num("unusedDays", UNUSED_DAYS), "memory": num("memoryDays", MEMORY_DAYS), "share": min(1.0, num("coverage", 0.5))}


def _doc(folder: Path, area: str, d: dict, kind: str, owner: str = "") -> dict:
    """One document as a node: where it is, how big, how old, what it cites."""
    path = folder / area / d["file"]
    return {"id": f"{folder.name}/{area}/{d['file']}", "store": folder.name, "kind": kind, "title": d["title"], "from": d["from"], "body": d["body"], "chars": len(d["body"]),
            "excerpt": d["body"][:EXCERPT], "age": _days(path.stat().st_mtime), "owner": owner, "status": "healthy", "reads": 0, "reasons": [], "look": d.get("look") or {}, "keeper": d.get("keeper", ""), "checked": d.get("checked", ""), "tier": d.get("tier", "")}


def _network(nodes: list[dict], people: list[dict], recent: dict[str, list[str]]) -> dict:
    """The links between a company's documents and its people, and the ones that are broken. Documents belong to a store; knowledge cites the data it came from (`from`) and may mention other stores;
    an employee wrote their own documents and read others lately. A citation or a read that points at nothing is drawn as a missing document."""
    by_id = {n["id"]: n for n in nodes}
    edges: list[dict] = []
    broken: list[dict] = []
    ghosts: dict[str, dict] = {}

    def ghost(label: str, store: str) -> str:
        gid = f"missing:{store}:{label.lower()}"
        ghosts.setdefault(gid, {"id": gid, "store": store, "kind": "missing", "title": label, "status": "missing", "reads": 0, "chars": 0, "age": None, "excerpt": "", "reasons": ["Cited or read, but no such document exists."]})
        return gid

    for n in nodes:
        if n["kind"] == "store":
            continue
        edges.append({"from": n["id"], "to": n["store"], "kind": "in"})
        for cited in n["from"]:
            hit = next((d for d in nodes if d["store"] == n["store"] and d["kind"] == "data" and d["title"].lower() == cited.lower()), None)
            if hit:
                edges.append({"from": n["id"], "to": hit["id"], "kind": "cites"})
            elif n["kind"] in ("common", "private", "own", "memory"):
                edges.append({"from": n["id"], "to": ghost(cited, n["store"]), "kind": "broken"})
                broken.append({"kind": "cites-missing", "from": n["title"], "store": n["store"], "text": f"“{n['title']}” cites “{cited}”, which is not in the store's data."})
        if n["kind"] in ("own", "memory") and n["owner"]:
            edges.append({"from": f"person:{n['owner']}", "to": n["id"], "kind": "wrote"})
    for p in people:
        for path in recent.get(p["id"], []):
            nid = path.removeprefix("company/")
            if nid in by_id:
                edges.append({"from": f"person:{p['id']}", "to": nid, "kind": "read"})
            else:
                edges.append({"from": f"person:{p['id']}", "to": ghost(nid.rsplit("/", 1)[-1], nid.split("/", 1)[0]), "kind": "broken"})
                broken.append({"kind": "read-missing", "from": p["name"], "store": nid.split("/", 1)[0], "text": f"{p['name']} read {nid}, which no longer exists: their short-term memory points at nothing."})
    cited = {e["to"] for e in edges if e["kind"] == "cites"}
    has_knowledge = {n["store"] for n in nodes if n["kind"] in ("common", "private")}
    for n in nodes:
        if n["kind"] == "data" and n["id"] not in cited and n["store"] in has_knowledge:
            n["status"] = "unused" if n["status"] == "healthy" else n["status"]
            n["reasons"].append("No knowledge cites this data.")
            broken.append({"kind": "data-unused", "from": n["title"], "store": n["store"], "text": f"Data “{n['title']}” is not used by any knowledge."})
        if n["kind"] in ("common", "private") and not any(e["from"] == n["id"] and e["kind"] == "cites" for e in edges):
            n["status"] = "weak" if n["status"] == "healthy" else n["status"]
            n["reasons"].append("Cites no data: nothing shows where it came from.")
            broken.append({"kind": "no-source", "from": n["title"], "store": n["store"], "text": f"Knowledge “{n['title']}” cites no data."})
    out = {"nodes": [*nodes, *ghosts.values()], "edges": edges, "broken": broken, "components": None, "central": []}
    try:
        import networkx as nx
    except ImportError:
        return out | {"note": "NetworkX is not installed: only the counts are measured"}
    g = nx.Graph()
    g.add_nodes_from(n["id"] for n in out["nodes"])
    g.add_edges_from((e["from"], e["to"]) for e in edges if e["from"] in g or e["to"] in g)
    out["components"] = nx.number_connected_components(g)
    title = {n["id"]: n["title"] for n in out["nodes"]}
    out["central"] = [{"title": title.get(n, n), "links": g.degree(n)} for n, _ in sorted(nx.degree_centrality(g).items(), key=lambda x: -x[1])[:5]]
    return out


def _store(folder: Path, reads: dict, runs: list[dict], rules: dict) -> tuple[dict, list[dict], dict]:
    define = knowdata._define(folder)
    data, common, private = (knowdata._docs(folder / x) for x in ("data", "common", "private"))
    people = {p.name: knowdata._docs(p) for p in sorted((folder / "employees").iterdir()) if p.is_dir()} if (folder / "employees").is_dir() else {}
    issues: list[dict] = []
    add = lambda kind, text: issues.append({"kind": kind, "text": text})  # noqa: E731
    text = " ".join(d["body"].lower() for d in data)
    uncovered = [n for n in define["needs"] if not _covered(n, text, rules['share'])]
    knowledge = len(common) + len(private)
    if not data:
        add("missing", "No data. It needs: " + ("; ".join(define["needs"]) or "not written") + ".")
    else:
        if uncovered and len(uncovered) * 2 >= len(define["needs"]):
            add("thin", "The data seems not to cover: " + "; ".join(uncovered[:6]) + ".")
        if not knowledge:
            add("weak", "There is data but no knowledge made from it.")
        elif _newest(folder / "data") > max(_newest(folder / "common"), _newest(folder / "private")) + 1:
            add("stale", "The data is newer than the knowledge made from it. Make it again.")
    mine = [r for r in runs if r["store"] == folder.name]
    if mine and mine[0]["status"] in ("failed", "stopped"):
        add("weak", f"The last story ({mine[0]['title']}) {mine[0]['status']}: {mine[0]['note'] or 'no reason recorded'}")
    conflicts = [x for r in mine for x in r.get("open", [])]
    if conflicts:
        add("conflicting", f"{len(conflicts)} conflict(s) left open: " + "; ".join(conflicts[:4]))
    if knowledge and _age(max(folder.glob("**/*.md"), key=lambda f: f.stat().st_mtime)) > rules['stale']:
        add("stale", f"Nothing in this store changed for {int(rules['stale'])} days.")
    docs = [(d, "common") for d in common] + [(d, "private") for d in private]
    unread = [d["title"] for d, area in docs if reads.get(f"company/{folder.name}/{area}/{d['file']}", [0])[0] == 0]
    if docs and len(unread) == len(docs) and _age(folder / "store.md") > rules['unused']:
        add("unused", "No one has read its knowledge.")
    if people and not common:
        add("weak", "Only individuals hold knowledge of this store; nothing is common.")
    status = next((k for k in ORDER if any(i["kind"] == k for i in issues)), "healthy")
    data_new, know_new = _newest(folder / "data"), max(_newest(folder / "common"), _newest(folder / "private"))
    row = {"id": folder.name, "title": define["title"], "scope": define["scope"], "level": LEVEL.get(define["scope"], "organization"), "owners": define["owners"], "memberRoles": define["roles"], "archived": define["archived"],
           "status": status, "issues": issues, "counts": {"data": len(data), "common": len(common), "private": len(private), "individual": sum(len(v) for v in people.values())},
           "needs": len(define["needs"]), "uncovered": uncovered, "unread": unread[:10], "reads": sum(v[0] for k, v in reads.items() if k.startswith(f"company/{folder.name}/")),
           "dataAge": _days(data_new), "knowledgeAge": _days(know_new), "group": define["group"], "color": define["color"], "suite": "", "unchecked": sum(1 for d in data if not d.get("checked"))}
    nodes = [{"id": folder.name, "store": folder.name, "kind": "store", "title": define["title"], "from": [], "body": define["purpose"], "chars": len(define["purpose"]), "excerpt": define["purpose"][:EXCERPT],
              "age": None, "owner": "", "status": status, "reads": row["reads"], "reasons": [i["text"] for i in issues]}]
    for area, ds, kind in (("data", data, "data"), ("common", common, "common"), ("private", private, "private")):
        for d in ds:
            n = _doc(folder, area, d, kind)
            n["reads"] = reads.get(f"company/{folder.name}/{area}/{d['file']}", [0])[0]
            if kind != "data" and n["reads"] == 0 and (n["age"] or 0) > rules['unused']:
                n["status"] = "unused"
                n["reasons"].append("Nobody has read it.")
            if kind == "data" and know_new and data_new > know_new + 1 and (data_new - (folder / area / d["file"]).stat().st_mtime) < 86400:
                n["status"] = "stale"
                n["reasons"].append("Newer than the knowledge made from the data.")
            nodes.append(n)
    for eid, ds in people.items():
        for d in ds:
            n = _doc(folder, f"employees/{eid}", d, "memory" if d["file"] == "memory.md" else "own", eid)
            if n["kind"] == "memory" and (n["age"] or 0) > rules["memory"]:
                n["status"] = "stale"
                n["reasons"].append(f"Memory is {n['age']} days old.")
            nodes.append(n)
    for n in nodes:
        n["archived"] = define["archived"]
    return row, nodes, {"data": data, "store": define}


def _people(ctx, s, app: str, nodes: list[dict], rules: dict) -> tuple[list[dict], dict[str, list[str]]]:
    held = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    titles = {n["id"]: n["title"] for n in nodes}
    divisions = {d["id"]: d["name"] for d in studio._rows(s, "divisions")}
    cfg = next((r for r in records.rows(ctx, knowflow.CONFIG) if r["app"] == app), None)
    div = next((d for d in studio._rows(s, "divisions") if cfg and d["id"] == cfg["division_id"]), None)
    apps = stores.apps_of(ctx, app)
    team = {e["id"] for e in studio.team_of(s, div)} if div else set()  # who can be given a story: the team of the division that makes this company's knowledge
    out, recent = [], {}
    for e in studio._rows(s, "virtual_employees"):
        if e["app"] not in apps or e["status"] != "active":
            continue
        own = [n for n in nodes if n["owner"] == e["id"]]
        memory = next((n for n in own if n["kind"] == "memory"), None)
        reads = stores._recent(ctx, e["id"])
        recent[e["id"]] = reads
        issues = []
        if not own:
            issues.append({"kind": "missing", "text": "Private knowledge not there: no knowledge of their own and no memory yet (a new employee has none until it is made; they still read everything their company's stores give their role)."})
        elif not memory:
            issues.append({"kind": "weak", "text": "Has their own knowledge but no memory yet."})
        elif (memory["age"] or 0) > rules["memory"]:
            issues.append({"kind": "stale", "text": f"Memory is {memory['age']} days old."})
        if not reads:
            issues.append({"kind": "unused", "text": "Has read nothing lately (no short-term knowledge)."})
        if div and e["id"] not in team:
            issues.append({"kind": "weak", "text": f"Not in the team of {div['name']}, the division that makes this company's knowledge: no story can be given to them, so their own knowledge cannot be made."})
        elif not div:
            issues.append({"kind": "weak", "text": "The company has no division chosen to make knowledge yet, so no story can be given to them."})
        status = next((k for k in ORDER if any(i["kind"] == k for i in issues)), "healthy")
        out.append({"id": e["id"], "name": e["name"], "role": held.get(e["role_template_id"], ""), "status": status, "issues": issues, "division": divisions.get(e["division_id"], "") or "shared", "app": e["app"], "color": stores.group_color(e["app"]), "suite": stores.suite_of(e["app"]),
                    "divisionLook": stores.division_look(e["app"], stores.unit_of(e["app"], divisions.get(e["division_id"], "")) or "shared"),
                    "own": len([n for n in own if n["kind"] == "own"]), "memory": bool(memory), "recent": len(reads),
                    "memoryDoc": {"title": memory["title"], "age": memory["age"], "chars": memory["chars"], "excerpt": memory["excerpt"]} if memory else None,
                    "shortTerm": [{"path": p, "title": titles.get(p.removeprefix("company/"), p.rsplit("/", 1)[-1]), "store": p.split("/")[1] if "/" in p else "", "exists": p.removeprefix("company/") in titles} for p in reads],
                    "ownDocs": [{"title": n["title"], "store": n["store"], "age": n["age"]} for n in own if n["kind"] == "own"]})
    return out, recent


def _gaps(ctx, s, app: str, rows: list[dict]) -> list[dict]:
    """Employees that cannot be found: a role a store or the knowledge workflow names that nobody active holds. The people of the company are Samanvaya's; this only checks that the knowledge points at them."""
    roles = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    ours = stores.apps_of(ctx, app)
    held = {roles.get(e["role_template_id"], "") for e in studio._rows(s, "virtual_employees") if e["app"] in ours and e["status"] == "active"}
    out = []
    for r in rows:
        define = knowdata._define(stores_folder(ctx, r["id"]))
        for kind, names in (("owner", define["owners"]), ("member", [x for x in define["roles"] if x != "all"])):
            for name in names:
                if name not in held:
                    out.append({"scope": "store", "store": r["id"], "title": r["title"], "role": name, "text": f"Employee not found: nobody holds the {kind} role {name}, so no one answers for this store as {kind}."})
    cfg = next((x for x in records.rows(ctx, knowflow.CONFIG) if x["app"] == app), None)
    for k in ("owner",):
        if cfg and cfg.get(k) and cfg[k] not in held:
            out.append({"scope": "workflow", "store": "", "title": "Knowledge workflow", "role": cfg[k], "text": f"Employee not found: nobody holds the {k} role {cfg[k]} that the knowledge workflow names."})
    return out


def stores_folder(ctx, store: str) -> Path:
    return knowdata._folder(ctx, store)


def health(ctx, req: dict) -> dict:
    """`{app, stores?, rules?, links?}`: the company's knowledge, level by level: each store and employee with a status and reasons; the network of documents, people and memory with its broken links;
    every data document with how much knowledge uses it; each employee's memory."""
    stores._reader(req)
    s = studio.studio_ctx(ctx)
    app = records.text(req, "app", required=True)
    only = [str(x) for x in req.get("stores") or []]  # an app's page shows only its own stores
    folders = [f for f in stores.store_dirs(ctx, app) if not only or any(f.name == n or f.name.endswith(f"-{n}") or (n.endswith("*") and f"-{n[:-1]}" in f.name) for n in only)]
    reads: dict = {}
    for r in records.rows(ctx, "knowreads"):
        reads.update(r.get("paths", {}))
    runs = sorted((r for r in records.rows(ctx, knowflow.RUN) if r["app"] == app), key=lambda r: r["at"], reverse=True)
    rules = _rules(req)
    ai = knowanalyse.latest(ctx)
    audits = knowaudit.latest(ctx)
    rows, nodes = [], []
    for folder in folders:
        row, n, _ = _store(folder, reads, runs, rules)
        row["ai"] = ai.get(folder.name)
        row["audit"] = audits.get(folder.name)
        row["roleAudits"] = {k.split("|", 1)[1]: v for k, v in audits.items() if k.startswith(folder.name + "|")}
        rows.append(row)
        nodes += n
    seen: dict[str, int] = {}
    for r in sorted(rows, key=lambda r: r["id"]):  # a store with no group or colour yet (made before them) is shown with the ones it would get
        r["group"] = r["group"] or ("Common" if "all" in r["memberRoles"] else str(knowdata._define(next(f for f in folders if f.name == r["id"]))["app"]).title())
        r["color"] = r["color"] or stores.group_color(r["group"], seen.get(r["group"], 0))
        r["suite"] = stores.suite_of(r["group"])
        seen[r["group"]] = seen.get(r["group"], 0) + 1
    people, recent = _people(ctx, s, app, nodes, rules)
    gaps = _gaps(ctx, s, app, rows)
    cfg = next((x for x in records.rows(ctx, knowflow.CONFIG) if x["app"] == app), None)
    held = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    ours = stores.apps_of(ctx, app)
    holder = next((e["name"] for e in studio._rows(s, "virtual_employees") if cfg and cfg.get("admin") and e["app"] in ours and e["status"] == "active" and held.get(e["role_template_id"]) == cfg["admin"]), "")
    admin = {"role": (cfg or {}).get("admin", ""), "holder": holder, "roles": sorted({p["role"] for p in people if p["role"]})}
    if admin["role"] and not holder:
        gaps.append({"scope": "workflow", "store": "", "title": "Knowledge admin", "role": admin["role"], "text": f"Employee not found: nobody holds the knowledge admin role {admin['role']}."})
    for g in gaps:
        for r in rows:
            if r["id"] == g["store"]:
                r["issues"].append({"kind": "missing", "text": g["text"]})
                if r["status"] == "healthy":
                    r["status"] = "missing"
    for p in people:
        nodes.append({"id": f"person:{p['id']}", "store": "", "kind": "person", "title": p["name"], "from": [], "body": "", "chars": 0, "excerpt": p["role"], "age": None, "owner": "", "status": p["status"],
                      "reads": p["recent"], "reasons": [i["text"] for i in p["issues"]]})
    net = _network(nodes, people, recent)
    ids = {n["id"] for n in net["nodes"]}
    for x in req.get("links") or []:  # links the asking app knows and Chakra does not: {from, to, kind?}
        if isinstance(x, dict) and x.get("from") in ids and x.get("to") in ids:
            net["edges"].append({"from": x["from"], "to": x["to"], "kind": str(x.get("kind") or "extra")})
    cited_by: dict[str, int] = {}
    for e in net["edges"]:
        if e["kind"] == "cites":
            cited_by[e["to"]] = cited_by.get(e["to"], 0) + 1
    data = [{"store": n["store"], "storeTitle": next((r["title"] for r in rows if r["id"] == n["store"]), n["store"]), "title": n["title"], "chars": n["chars"], "age": n["age"], "citedBy": cited_by.get(n["id"], 0),
             "status": n["status"], "id": n["id"]} for n in net["nodes"] if n["kind"] == "data"]
    summary: dict = {}
    for level, items in {**{lv: [r for r in rows if r["level"] == lv] for lv in set(LEVEL.values())}, "individual": people}.items():
        summary[level] = {k: sum(1 for i in items if i["status"] == k) for k in ORDER} | {"total": len(items)}
    slim = [{k: v for k, v in n.items() if k not in ("body", "from")} for n in net["nodes"]]
    view = str(req.get("view") or "")
    if view == "people":  # the people alone: the Memory and Health tabs ask for them when opened
        return {"app": app, "people": people}
    edges = net["edges"]
    if view == "lite":  # the lists (stores, data, knowledge) without the people: some 3 MB less, asked for once and kept
        slim = [n for n in slim if n["kind"] != "person"]
        keep = {n["id"] for n in slim}
        edges, people = [e for e in edges if e["from"] in keep and e["to"] in keep], []
    return {"app": app, "summary": summary, "admin": admin, "gaps": gaps, "stores": rows, "people": people, "data": data,
            "network": {"nodes": slim, "edges": edges, "broken": net["broken"], "components": net["components"], "central": net["central"], "note": net.get("note", "")},
            "rules": rules, "limits": ["Coverage of a store's needs is estimated by matching words, not understood.", "Reads are counted when recall returns a document; they say nothing about whether it helped.",
                       "Knowledge made before reads were counted shows as unread.", "A link is only drawn where a document names its source (`from`), or a person wrote or read it."]}


COMMANDS = {("knowledge", "health"): health}
