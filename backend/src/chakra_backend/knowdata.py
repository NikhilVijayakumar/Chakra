"""Knowledge stores. An app defines its stores once (`knowledge.storeDefine`); Chakra holds no list of its own. Each store is a folder under no app's name:

    Jnanasagara/<Company>/<store>/store.md        what it is for, the data it needs, and the roles that belong to it
                                    data/           raw Markdown: what people and apps put in
                                    common/         knowledge derived from the data, for everyone in the store (also shown in the map)
                                    roles/<role>/   knowledge only that role reads, derived from the data and the common knowledge

Knowledge is written by employees through the workflow in `knowflow` and published when it passes verification. A person adds data and tests the result in the chat. The chat answers
from the map as an employee sees it, and what is said there can be saved as data of a store."""
from __future__ import annotations

import re
import time
from pathlib import Path

from . import agents, records, stores, studio
from .errors import ChakraError

SCOPES = ("company", "team", "app", "project")  # what a store is common to
THREAD = "knowledge"
HISTORY = 10


def root(ctx) -> Path:
    """Jnanasagara: the knowledge of every company, one folder per company (see `stores.knowledge_root`)."""
    return stores.knowledge_root(ctx)


def _find(ctx, name: str) -> Path | None:
    return next((p for p in stores.every_store(ctx) if p.name == name), None)


def define(ctx, req: dict) -> dict:
    """`{stores: [{id, app, title, purpose, needs: [..], roles?: [..], owners?: [..]}]}`: `app` is the company (a Samanvaya app) the store belongs to; two companies never share a store. An app, or the owner of a team or product, says what a store is. A store that exists is left as
    it is, so a person's edits are never lost. `owners` are the roles accountable for the store's data and knowledge; the first is the one named `owner`. Owners read the store's
    private knowledge too (an app names the CEO among them so the CEO sees everything)."""
    stores._writer(req)
    made = []
    for x in req.get("stores") or []:
        name = stores.slug(str(x.get("id") or ""))
        if not name:
            raise ChakraError("validation_failed", "a store needs an id")
        company = re.sub(r'[\\/:*?"<>|]+', "", str(x.get("company") or x.get("app") or "")).strip() or "Group"
        folder = _find(ctx, name) or stores.company_folder(ctx, company) / name
        for sub in ("data", "common", "private", "roles", "employees"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        group = str(x.get("group") or "").strip() or ("Common" if not x.get("roles") or "all" in x.get("roles") else str(x.get("app") or "").title())
        if (folder / "store.md").exists():
            head, _ = stores.front_matter((folder / "store.md").read_text(encoding="utf-8", errors="replace"))
            if not head.get("group"):  # a store made before colours: given its group and colour once, never changed after
                put_head(folder, "group", group)
                put_head(folder, "color", stores.group_color(group, len([f for f in stores.every_store(ctx) if f != folder and stores.front_matter((f / "store.md").read_text(encoding="utf-8", errors="replace"))[0].get("group") == group])))
            continue
        roles = [str(r) for r in x.get("roles") or []] or ["all"]
        mates = len([f for f in stores.every_store(ctx) if stores.front_matter((f / "store.md").read_text(encoding="utf-8", errors="replace"))[0].get("group") == group])
        needs = "\n".join(f"- {n}" for n in x.get("needs") or [])
        title = records.text(x, "title", required=True)
        scope = x.get("scope") if x.get("scope") in SCOPES else "company"
        owners = [str(r) for r in x.get("owners") or [x["owner"]] if str(r).strip()] if (x.get("owners") or x.get("owner")) else []
        (folder / "store.md").write_text(f"---\ntitle: {title}\nscope: {scope}\nroles: [{', '.join(roles)}]\nowner: {owners[0] if owners else ''}\nowners: [{', '.join(owners)}]\napp: {x.get('app', '')}\ncompany: {x.get('company', '')}\ngroup: {group}\ncolor: {stores.group_color(group, mates)}\n---\n{x.get('purpose', '')}\n\n## Data it needs\n{needs}\n", encoding="utf-8")
        adm = next((r.get("admin", "") for r in records.rows(ctx, "knowflow") if r["app"] == x.get("app")), "")  # the company's knowledge admin reads every store in full
        if adm:
            put_head(folder, "admin", adm)
        made.append(name)
    return {"made": made}


def _define(folder: Path) -> dict:
    head, body = stores.front_matter((folder / "store.md").read_text(encoding="utf-8", errors="replace"))
    purpose, _, needs = body.partition("## Data it needs")
    members = head.get("roles") if isinstance(head.get("roles"), list) else ["all"]
    return {"id": folder.name, "title": head.get("title") or folder.name, "purpose": purpose.strip(), "owner": str(head.get("owner") or ""), "owners": stores.owners(folder), "app": str(head.get("app") or ""), "company": str(head.get("company") or ""), "archived": head.get("status") == "archived", "scope": str(head.get("scope") or "company"), "group": str(head.get("group") or ""), "color": str(head.get("color") or ""),
            "needs": [x[2:].strip() for x in needs.splitlines() if x.startswith("- ")], "roles": members}


def _docs(folder: Path) -> list[dict]:
    out = []
    for f in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        head, body = stores.front_matter(f.read_text(encoding="utf-8", errors="replace"))
        out.append({"file": f.name, "title": head.get("title") or f.stem, "status": head.get("status") or "confirmed", "by": head.get("by", ""),
                    "from": head.get("from") if isinstance(head.get("from"), list) else [], "updated": head.get("updated", ""), "body": body,
                    "look": {k: str(head.get(k) or "") for k in ("app", "suite", "color", "division", "divisionColor", "divisionShape")},
                    "keeper": str(head.get("owner") or ""), "checked": str(head.get("checked") or ""), "tier": str(head.get("tier") or "")})
    return out


def _folder(ctx, store: str) -> Path:
    folder = _find(ctx, Path(store).name)
    if not folder:
        raise ChakraError("not_found", "no such knowledge store")
    return folder


def listing(ctx, req: dict) -> dict:
    """Every store with its definition, its roles, and what has been written: data, common knowledge, and each role's own."""
    stores._reader(req)
    s = studio.studio_ctx(ctx)
    role_of = {i: r.get("name", "") for i, r in agents.roles(s).items()}
    team = agents.active(s)
    held = sorted({role_of.get(e["role_template_id"], "") for e in team} - {""})
    light, one = bool(req.get("light")), str(req.get("store") or "")
    out = []
    for folder in (stores.store_dirs(ctx, str(req["app"])) if req.get("app") else stores.every_store(ctx)):
        if one and folder.name != one:
            continue
        if light:  # the settings of the store and how much it holds: documents are read when a store is opened
            n = lambda sub: sum(1 for _ in (folder / sub).glob("*.md"))  # noqa: E731
            out.append(_define(folder) | {"stale": False, "data": [], "common": [], "internal": [], "people": {}, "private": {}, "counts": {"data": n("data"), "common": n("common")}})
            continue
        subs = sorted(p for p in (folder / "roles").iterdir() if p.is_dir()) if (folder / "roles").is_dir() else []
        newest = lambda sub: max((f.stat().st_mtime for f in (folder / sub).glob("**/*.md")), default=0)  # noqa: E731
        out.append(_define(folder) | {"stale": bool(newest("data") and newest("data") > max(newest("common"), newest("roles"))),
                                      "data": _docs(folder / "data"), "common": _docs(folder / "common"), "internal": _docs(folder / "private"),
                                      "people": {p.name: _docs(p) for p in sorted((folder / "employees").iterdir()) if p.is_dir()} if (folder / "employees").is_dir() else {},
                                      "private": {p.name: _docs(p) for p in subs}})
    sync_archive(ctx, s)
    mine = [] if light else [{"id": e["id"], "name": e["name"], "role": role_of.get(e["role_template_id"], ""), "app": e["app"]} for e in team if not req.get("app") or e["app"] in stores.apps_of(ctx, str(req["app"]))]
    return {"stores": out, "roles": held, "employees": mine}


def doc(ctx, req: dict) -> dict:
    """`{id}`: one document of a store, by its node id `<store>/<area>/<file>` (the area is data, common, private, roles/<role> or employees/<id>): its text and header."""
    stores._reader(req)
    parts = str(req.get("id") or "").removeprefix("company/").split("/")
    if len(parts) < 3:
        raise ChakraError("invalid_request", "id is <store>/<area>/<file>")
    folder = _folder(ctx, parts[0])
    path = folder.joinpath(*parts[1:]).resolve()
    if not path.is_relative_to(folder.resolve()) or path.suffix != ".md" or not path.is_file():
        raise ChakraError("not_found", "no such document")
    head, body = stores.front_matter(path.read_text(encoding="utf-8", errors="replace"))
    return {"id": "/".join(parts), "title": head.get("title") or path.stem, "body": body, "status": head.get("status") or "confirmed", "by": head.get("by", ""), "updated": head.get("updated", ""),
            "from": head.get("from") if isinstance(head.get("from"), list) else [], "look": {k: str(head.get(k) or "") for k in ("app", "suite", "color", "division", "divisionColor", "divisionShape")},
            "owner": str(head.get("owner") or ""), "checked": str(head.get("checked") or ""), "tier": str(head.get("tier") or ""), "via": str(head.get("via") or "")}


def store_save(ctx, req: dict) -> dict:
    """`{store, roles?: [..], owners?: [..]}`: which roles belong to a store (`all` for everyone), and which roles own it. Owners can be added; the first is the main owner."""
    stores._writer(req)
    folder = _folder(ctx, str(req.get("store") or ""))
    path = folder / "store.md"
    text = path.read_text(encoding="utf-8")

    def put(key: str, values: list[str]) -> None:
        nonlocal text
        line = f"{key}: [{', '.join(values)}]"
        text = re.sub(rf"(?m)^{key}:.*$", lambda _m: line, text, count=1) if re.search(rf"(?m)^{key}:", text) else text.replace("\n---", f"\n{line}\n---", 1)

    if "roles" in req:
        put("roles", [str(r).strip() for r in req["roles"] if str(r).strip()] or ["all"])
    if "app" in req:
        path.write_text(text, encoding="utf-8")
        put_head(folder, "app", str(req["app"]))
        text = path.read_text(encoding="utf-8")
    if "owners" in req:
        owners = [str(r).strip() for r in req["owners"] if str(r).strip()]
        put("owners", owners)
        text = re.sub(r"(?m)^owner:.*$", lambda _m: f"owner: {owners[0] if owners else ''}", text, count=1)
    path.write_text(text, encoding="utf-8")
    return {"roles": stores.members(folder), "owners": stores.owners(folder)}


def put_head(folder: Path, key: str, value: str) -> None:
    """Set one line of a store's `store.md` header."""
    path = folder / "store.md"
    text = path.read_text(encoding="utf-8")
    line = f"{key}: {value}"
    text = re.sub(rf"(?m)^{key}:.*$", lambda _m: line, text, count=1) if re.search(rf"(?m)^{key}:", text) else text.replace("\n---", f"\n{line}\n---", 1)
    path.write_text(text, encoding="utf-8")


def sync_archive(ctx, s) -> None:
    """Archive follows status, like a project's or a workflow's: a store made from a Yojana project (`project:` in `store.md`) is archived when that project is no longer
    active, and active again if it is. Archived knowledge is kept for tracing back; it is left out of recall unless the deep knowledge is asked for."""
    live = {p["id"]: p["status"] for p in studio._rows(s, "studio_projects")}
    for folder in stores.every_store(ctx):
        file = folder / "store.md"
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8")
        head, _ = stores.front_matter(text)
        pid = str(head.get("project") or "")
        if not pid or pid not in live:
            continue
        want = "archived" if live[pid] != "active" else "active"
        if (head.get("status") or "active") != want:
            text = re.sub(r"(?m)^status:.*\n", "", text, count=1).replace("\n---", f"\nstatus: {want}\n---", 1)
            file.write_text(text, encoding="utf-8")


def override(ctx, req: dict) -> dict:
    """`{store, area: data|common|private|roles/<role>, file, reason, text?}`: replace a document, or remove it when `text` is empty. A reason is required. The old text is
    kept under the store's `overrides/` and a line is added to `overrides.md`, so who changed what, when and why can be audited."""
    actor = stores._writer(req)
    folder, reason = _folder(ctx, str(req.get("store") or "")), records.text(req, "reason", required=True)
    area = str(req.get("area") or "")
    if not re.fullmatch(r"(data|common|private|roles/[a-z0-9-]+|employees/[A-Za-z0-9_-]+)", area) or "/" in str(req.get("file") or "") or str(req.get("file") or "").startswith("."):
        raise ChakraError("validation_failed", "no such document")
    file = folder / area / str(req["file"])
    if not file.is_file():
        raise ChakraError("not_found", "no such document")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (folder / "overrides").mkdir(exist_ok=True)
    (folder / "overrides" / f"{stamp}-{area.replace('/', '-')}-{file.name}").write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    text = str(req.get("text") or "").strip()
    if text:
        head, _ = stores.front_matter(file.read_text(encoding="utf-8"))
        lines = [f"title: {head.get('title') or file.stem}", f"overridden: {reason.replace(chr(10), ' ')}", f"by: {actor}", f"updated: {time.strftime('%Y-%m-%d %H:%M')}"]
        file.write_text("---\n" + "\n".join(lines) + "\n---\n" + text + "\n", encoding="utf-8")
    else:
        file.unlink()
    with (folder / "overrides.md").open("a", encoding="utf-8") as f:
        f.write(f"- {time.strftime('%Y-%m-%d %H:%M')} {actor} {'replaced' if text else 'removed'} {area}/{file.name}: {reason}\n")
    return {"overridden": True}


def _write(folder: Path, title: str, text: str, actor: str, draft: bool = False, sources: list[str] | None = None, extra: dict | None = None, overwrite: bool = False, keep: bool = False) -> str:
    """`keep`: a document that is already there is left as a person edited it."""
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "doc"
    file, n = folder / f"{name}.md", 2
    if keep and file.exists():
        text0 = file.read_text(encoding="utf-8", errors="replace")
        add = [f"{k}: {v}" for k, v in (extra or {}).items() if not re.search(rf"(?m)^{k}:", text0.split("\n---", 1)[0])]
        if add and text0.startswith("---"):  # a document made before the colours gets them, its text untouched
            file.write_text(text0.replace("\n---", "\n" + "\n".join(add) + "\n---", 1), encoding="utf-8")
        return file.name
    while file.exists() and not overwrite:
        file, n = folder / f"{name}-{n}.md", n + 1
    lines = [f"title: {title}"]
    if draft:
        lines.append("status: draft")
    if sources:
        lines.append(f"from: [{', '.join(sources)}]")
    lines += [f"{k}: {v}" for k, v in (extra or {}).items()]
    lines += [f"by: {actor}", f"updated: {time.strftime('%Y-%m-%d %H:%M')}"]
    head = "\n".join(lines)
    file.write_text(f"---\n{head}\n---\n{text.strip()}\n", encoding="utf-8")
    return file.name


def data_save(ctx, req: dict) -> dict:
    """`{store, title, text}`: a person puts data into a store. It is what the store's knowledge is derived from."""
    actor = stores._writer(req)
    folder = _folder(ctx, str(req.get("store") or ""))
    file = _write(folder / "data", records.text(req, "title", required=True)[:200], records.text(req, "text", required=True), actor, overwrite=bool(req.get("replace")), keep=bool(req.get("keep")),
                  extra={"owner": records.text(req, "owner")} if req.get("owner") else None)  # the role that answers for this data: it checks it and keeps it right
    from . import knowtemplate  # here, not at the top: it reads this module

    gaps = knowtemplate.missing(knowtemplate.current(ctx, folder.name, "data"), records.text(req, "text", required=True))  # the owner's template: a warning, never a refusal
    return {"saved": f"{folder.name}/{file}", "missing": gaps}


def _said(ctx) -> list[dict]:
    return sorted((r for r in records.rows(ctx, "talk") if r["thread"] == THREAD), key=lambda r: r["n"])


def _say(ctx, actor: str, who: str, text: str) -> None:
    rid = records.next_id(ctx, "talk", "TLK")
    records.save(ctx, "talk", rid, {"thread": THREAD, "n": int(rid[3:]), "who": who, "text": text[:records.MAX_TEXT], "at": time.strftime("%Y-%m-%d %H:%M")}, actor, "talk")


def messages(ctx, req: dict) -> dict:
    stores._reader(req)
    return {"messages": [{"who": r["who"], "text": r["text"], "at": r["at"]} for r in _said(ctx)[-60:]]}


def _planning_team(ctx, s, actor: str, key: str, apps: set[str], reply: str) -> str:
    """A planning team for one workflow, asked for in the chat: a document in the workflow app's store naming the workflow, what the team plans and the people who hold the roles. It is knowledge only:
    nothing in Samanvaya changes, and it is not a division's team. Returns a line for the director, or '' when the answer asked for none."""
    asked = re.search(r"^TEAM:[ \t]*(.+)$", reply, re.M)
    if not asked:
        return ""
    name = asked.group(1).strip(" `*")
    flows = [w for w in studio._rows(s, "workflows") if w["app"] in apps and w["status"] != "retired"]
    wf = next((w for w in flows if w["name"].lower() == name.lower()), None) or next((w for w in flows if name.lower() in w["name"].lower()), None)
    if not wf:
        return f"No planning team made: no workflow called '{name}'."
    store = _find(ctx, f"{stores.slug(key)}-" + ("dhi" if wf["app"] == "dhi" else f"app-{stores.slug(wf['app'])}"))
    if not store:
        return f"No planning team made: the store of {wf['app']} does not exist yet."
    why = re.search(r"^PURPOSE:[ \t]*(.+)$", reply, re.M)
    roles = [r.strip(" `*") for r in (re.search(r"^MEMBERS:[ \t]*(.+)$", reply, re.M) or [None, ""])[1].split(",") if r.strip(" `*")]
    held = agents.roles(s)
    lines, missing = [], []

    def hold(role: str, app: str | None) -> list[dict]:
        return [e for e in agents.active(s) if (app is None or e["app"] == app) and held.get(e["role_template_id"], {}).get("name", "").lower() == role.lower()]

    for role in roles:  # the app's own team, as Samanvaya has it
        people = hold(role, wf["app"])
        if not people:
            missing.append(role)
        lines += [f"- {role}: {e['name']} (profile: employees/{e['id']}/profile.md)" for e in people[:3]]
    for out in re.findall(r"^OUTSIDE:[ \t]*(.+)$", reply, re.M):  # someone from outside the app: the line says what they do in this workflow
        role, _, does = out.partition(" - ")
        role = re.sub(r"\s*\(.*?\)\s*$", "", role).strip(" `*")
        people = hold(role, None)
        if not people:
            missing.append(role)
        lines += [f"- {role} (from outside {wf['app']}): {e['name']} ({e['app']}); in this workflow: {does.strip() or 'not stated'}" for e in people[:1]]
    text = (f"This team plans one workflow, {wf['name']} ({wf['app']}, {wf['id']}), and nothing else. It is not a division's team; the workflow and the divisions are unchanged.\n\n"
            f"Purpose: {why.group(1).strip() if why else 'not stated'}\n\n## Members\n{chr(10).join(lines) or 'none found'}"
            + (f"\n\n## Roles nobody holds\n{', '.join(missing)}" if missing else "")
            + f"\n\n## Knowledge they share\nThe workflow's document, '{wf['app']}: workflows and their teams', and each member's own profile and knowledge.")
    file = _write(store / "data", f"Planning team: {wf['name']}", text, actor, extra={"workflow": wf["id"], "kind": "planning-team"}, overwrite=True)
    return f"Planning team saved: {store.name}/data/{file}" + (f" (no one holds: {', '.join(missing)})" if missing else "")


def chat(ctx, req: dict) -> dict:
    """`{text, as?}`: ask the map. The employee `as`, or the holder of `role`, answers; they know only their own view from the documents that fit the question."""
    actor = stores._writer(req)
    s = studio.studio_ctx(ctx)
    text = records.text(req, "text", required=True)
    who = str(req.get("as") or "")
    app = str(req.get("app") or "")
    ours = stores.apps_of(ctx, app) if app else set()  # a company's people are those of all its apps (and Dhi's)
    held = agents.roles(s)
    employee = next((e for e in agents.active(s) if e["id"] == who), None) if who else next(
        (e for e in agents.active(s) if held.get(e["role_template_id"], {}).get("name", "") == str(req.get("role") or "") and (not app or e["app"] in ours)), None)
    if not who and not employee:
        raise ChakraError("validation_failed", "say who answers: pick a person or a role")
    if not employee:
        raise ChakraError("not_found", "no such employee")
    past = "\n".join(f"{'Director' if r['who'] == 'person' else 'You'}: {r['text']}" for r in _said(ctx)[-HISTORY:])
    found = stores.recall(ctx, s, employee, text, deep=bool(req.get("deep"))) or "Nothing in the map fits this question."
    _say(ctx, actor, "person", text)
    names = sorted({w["name"] for w in studio._rows(s, "workflows") if w["app"] in ours and w["status"] != "retired"}) if app and re.search(r"\bteam\b", text, re.I) else []
    asking = (f"\n\nIf the director asks you to make a planning team for a workflow (a team for that one workflow only; it is not a division team and changes nothing in Samanvaya), "
              "answer briefly and end with exactly these lines: `TEAM: <the workflow's name, from the list>`, `PURPOSE: <what the team plans>`, `MEMBERS: <role names of the workflow's own app, comma separated>`. "
              "Only if someone from another app is truly needed, add one line each: `OUTSIDE: <role> - <what they do in this workflow>`. "
              f"Workflows: {'; '.join(names)[:6000]}") if names else ""
    reply = agents.ask(ctx, s, req, employee, f"{found}\n\nTHE CHAT SO FAR:\n{past or 'none'}\n\nThe director asks: {text}\n\n"
                       "Answer from the documents above and say which path you used. If they do not answer it, say what is missing. "
                       f"Anything from your own general knowledge must be called a suggestion.{asking}")
    if names and (made := _planning_team(ctx, s, actor, app, ours, reply)):
        reply = f"{reply}\n\n{made}"
    _say(ctx, "cli", "employee", reply)
    return messages(ctx, req)


COMMANDS = {("knowledge", "store-define"): define, ("knowledge", "store-list"): listing, ("knowledge", "doc"): doc, ("knowledge", "store-save"): store_save, ("knowledge", "override"): override, ("knowledge", "data-save"): data_save,
            ("knowledge", "chat"): chat, ("knowledge", "chat-list"): messages}
