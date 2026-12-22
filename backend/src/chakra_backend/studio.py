"""Virtual studio: role templates, task templates, genre packs, divisions and virtual employees.

All of it is stored in local contents (`store: local` in contents.json) in the studio's own SQLite database (`riddhi.sqlite`, see db.connect_studio),
and never touches Google. Virtual employees are a content of their own: they cannot sign in and are not company employees.
"""
from __future__ import annotations

import re
import dataclasses
import json
import random
from importlib import resources
from pathlib import Path

from . import appfeatures, migrate, settings, validate, vfs, writes
from . import db as dbm
from .errors import ChakraError

APPS = ("kathasutra", "chitrakathasutra", "vani", "naradasutra")
ALL_APPS = ("dharma", "riddhi", "samanvaya")  # the apps that manage every studio app's people and workflows (riddhi: AI employees, samanvaya: workflows; dharma: the internal-tools variant); a product app sees only its own
# director: one per app, above every division (App, Creative, Marketing Director); head: one per section, above that section's divisions;
# owner: one per division (a genre in a section); lead and specialist: the division's departments
# the organisation's own apps (and the host): used by people, so they have no AI studio. A new Dharma app is added here
DHARMA_APPS = ("chakra", "rita", "mula", "arpana", "yojana", "kaala", "samanvaya")
LEVELS = ("director", "head", "owner", "lead", "specialist")
SHARED = ("director", "head")  # not in any division: they take part in every division's flow of their app (heads: of their section)
RUNTIMES = ("lmstudio", "claude", "codex", "agy", "opencode", "human", "deterministic")  # deterministic: plain code, no model (the QA checks)
TASK_KINDS = ("work", "review", "qa_check", "qa_review", "qa_signoff", "audit", "audit_report", "fix", "hr_evidence", "hr_report",
              "vani_dialogue_submit", "vani_dialogue_verify", "vani_evidence", "vani_repair_evidence", "knowledge_write",
              "knowledge_audit", "knowledge_analyse", "knowledge_fix", "knowledge_close", "knowledge_extract", "knowledge_migrate", "sources_collect", "sources_read", "sources_check", "brainstorm_rank", "plot_analyse", "plot_roster_expand", "plot_audit", "plot_semantic", "plot_patch_apply", "plot_enrich")  # planning tasks (planning.KINDS, consult_up) have no template
REVIEW_STATUSES = ("none", "pending", "approved", "rejected")


def runtimes_of(listed: str) -> list[str]:
    """A task's allowed runtimes. A list naming every other CLI harness was written before agy (Antigravity CLI) ran here: it allows agy too."""
    names = [r for r in listed.split(";") if r]
    return [*names, "agy"] if {"claude", "codex", "opencode"} <= set(names) and "agy" not in names else names


# ---- where things live
def company(ctx):
    """The company database: `ctx.db` in a company command, `ctx.cdb` inside a studio command (where `ctx.db` is the studio database)."""
    return ctx.cdb or ctx.db


_OPEN: dict = {}


def studio_db(ctx):
    """The studio's own database (`riddhi.sqlite` in the studio folder), opened once per file."""
    path = studio_root(ctx) / "riddhi.sqlite"
    old = path.parent.parent / "studio" / "dharma.sqlite"
    if not path.exists() and old.is_file():  # never start an empty workforce beside the real one
        raise ChakraError("config_missing", f"The AI employees are still at {old}: move that folder's contents to {path.parent} and rename the database to {path.name}.")
    if path not in _OPEN:
        fresh = not path.exists()
        _OPEN[path] = dbm.connect_studio(path, ctx.registry, company(ctx))
        if fresh:  # the first time: take over what the studio kept as files before it had its own database
            migrate.files(_OPEN[path], path.parent)
    return _OPEN[path]


def images_root(ctx) -> Path:
    """Where the studio's images (portraits) are kept; rows store the path relative to this folder."""
    return studio_root(ctx) / "images"


def studio_ctx(ctx):
    """A company context turned into a studio one (what `scoped` does for a command): `db` is the studio database, `cdb` the company one."""
    return ctx if ctx.cdb is not None else dataclasses.replace(ctx, db=studio_db(ctx), cdb=ctx.db)


def studio_root(ctx) -> Path:
    """The `riddhi` folder (AI employees and their work) of the data folder (the app registry's data root), else of Chakra's own home."""
    env = settings.data_root_env()  # the environment decides first, so every system names its own folder; then the app registry's choice, then Chakra's home
    r = None if env else company(ctx).execute("SELECT path FROM data_root WHERE id=1").fetchone()
    return (Path(env) if env else Path(r["path"]) if r and r["path"] else ctx.settings.home) / "riddhi"


def _rows(ctx, cid: str, **where) -> list[dict]:
    memo = getattr(ctx, "memo", None)  # set only on a read-only copy of the context (stores.py)
    key = (cid, repr(sorted(where.items())))
    if memo is not None and key in memo:
        return list(memo[key])
    c = ctx.registry.get(cid)
    rows = _visible(ctx, cid, dbm.effective_rows(ctx.db if c.store == "local" else company(ctx), c, where or None))
    if memo is not None:
        memo[key] = list(rows)
    return rows


# ---- each app owns its own studio: a call from an app sees and changes only that app's data
APP_OWNED = ("role_templates", "stages", "feedback", "divisions", "virtual_employees", "workflows", "port_map")  # rows carrying an `app` column


def known_apps(ctx) -> tuple[str, ...]:
    """Every app a studio can be defined for: the four product apps and every app registered in the app master data (its name without spaces, lower case).
    The apps that manage all studios (`ALL_APPS`) and the organisation's own (`DHARMA_APPS`) are not among them: they have no studio."""
    c = ctx.registry.apps
    rows = dbm.effective_rows(company(ctx), ctx.registry.get(c["app_content"]))
    slugs = [str(r[c["app_name"]]).replace(" ", "").lower() for r in rows if r[c["app_status"]] == c["active_value"]]
    from .dhicompanies import SUITE_APPS  # late: it reads the studio too

    riddhi = [a for a in SUITE_APPS["riddhi"] if a != "dhi"]  # the Riddhi bundle's tools have a studio of their own: what the AI employees work with
    return tuple(a for a in dict.fromkeys([*APPS, *slugs, *riddhi]) if a and a not in ALL_APPS and (a not in DHARMA_APPS or a in riddhi))


def app_names(ctx) -> dict[str, str]:
    """slug -> the app's name as the App tab spells it (KathaSutra, not kathasutra), for screens."""
    c = ctx.registry.apps
    rows = dbm.effective_rows(company(ctx), ctx.registry.get(c["app_content"]))
    return {str(r[c["app_name"]]).replace(" ", "").lower(): str(r[c["app_name"]]).strip() for r in rows if r[c["app_status"]] == c["active_value"]}


def app_slug(ctx, app_id: str) -> str:
    """The studio app of a calling app: its name in the App tab without spaces, lower case ('' when it is not one of the studio apps)."""
    c = ctx.registry.apps
    row = next((r for r in dbm.effective_rows(company(ctx), ctx.registry.get(c["app_content"])) if r[c["app_id"]] == app_id), None)
    slug = str(row[c["app_name"]]).replace(" ", "").lower() if row else ""
    return slug if slug in (*known_apps(ctx), *ALL_APPS) else ""


def _visible(ctx, cid: str, rows: list[dict]) -> list[dict]:
    scope = getattr(ctx, "scope", None)
    if scope is None:
        return rows
    if cid in APP_OWNED:
        return [r for r in rows if r["app"] == scope]
    if cid == "task_templates":
        mine = {r["id"] for r in dbm.effective_rows(ctx.db, ctx.registry.get("role_templates")) if r["app"] == scope}
        return [r for r in rows if r["role_template_id"] in mine]
    if cid == "studio_projects":
        mine = {r["id"] for r in dbm.effective_rows(ctx.db, ctx.registry.get("divisions")) if r["app"] == scope}
        return [r for r in rows if r["division_id"] in mine]
    return rows  # skills and genre packs are shared; the project's own tabs are reached only through a visible project


def scoped(fn):
    """A studio command run for a calling app: confined to that app's data, and `app` defaults to it."""
    def run(ctx, req: dict):
        if ctx.cdb is None:  # from here on `db` is the studio database; the company one stays reachable as `cdb`
            ctx = dataclasses.replace(ctx, db=studio_db(ctx), cdb=ctx.db)
        if not req.get("appId") or req.get("dataSource") == "virtual":  # a tool inside Riddhi works on every studio
            return fn(ctx, req)
        scope = app_slug(ctx, req["appId"])
        if scope == "samanvaya":  # outside Riddhi it is Dharma's tool, for people: no AI employee is shown there
            raise ChakraError("forbidden", "AI employees and their workflows are in Riddhi")
        if scope in ALL_APPS:  # sees every app's studio; `app` in the request picks one
            return fn(ctx, req)
        if req.get("app") not in (None, "", scope):
            raise ChakraError("forbidden", f"this app may only work on its own studio ('{scope or 'none'}')")
        return fn(dataclasses.replace(ctx, scope=scope), {**req, "app": scope})
    return run


def _get(ctx, cid: str, rid, what: str) -> dict:
    row = next((r for r in _rows(ctx, cid) if r["id"] == rid), None)
    if not row:
        raise ChakraError("not_found", f"no {what} '{rid}'")
    return row


# ---- who is asking
def _gate(ctx, req: dict) -> tuple[str, str]:
    """(actor id, 'owner' | 'virtual'). The owner is an active company employee; a virtual employee acts for its own work only."""
    if not req.get("appId"):  # called without an app (the CLI on this machine): the caller is the owner
        who = str(req.get("actorId") or "owner")  # an agent acting as a virtual employee still has only that employee's limits
        return who, "virtual" if any(r["id"] == who and r["status"] == "active" for r in _rows(ctx, "virtual_employees")) else "owner"
    appfeatures.need_enabled(dataclasses.replace(ctx, db=company(ctx), cdb=None), req)
    actor = req.get("actorId")
    if not isinstance(actor, str) or not actor:
        raise ChakraError("invalid_request", "actorId is required")
    if any(r["id"] == actor and str(r["status"]).strip().lower() == "active" for r in _rows(ctx, "employees")):
        return actor, "owner"
    if any(r["id"] == actor and r["status"] == "active" for r in _rows(ctx, "virtual_employees")):
        return actor, "virtual"
    raise ChakraError("forbidden", f"'{actor}' is not an active employee")


def _owner(ctx, req: dict) -> str:
    """Owner-only operations are not checked yet: approval by a signed-in person comes with the app flow."""
    return str(req.get("actorId") or "owner")


# ---- request helpers
def _t(req: dict, key: str, *, required: bool = False, limit: int = 4000) -> str:
    v = req.get(key)
    v = v.strip() if isinstance(v, str) else ("" if v is None else str(v).strip())
    if required and not v:
        raise ChakraError("validation_failed", f"{key} is required")
    if len(v) > limit:
        raise ChakraError("validation_failed", f"{key} is too long")
    return v


def _ids(req: dict, key: str) -> list[str]:
    v = req.get(key)
    if v is None or v == "":
        return []
    if isinstance(v, str):
        v = v.split(";")
    if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
        raise ChakraError("validation_failed", f"{key} must be a list of ids")
    return [x.strip() for x in v if x.strip()]


def _join(items: list[str]) -> str:
    return ";".join(items)


def _one_of(value: str, allowed: tuple[str, ...], what: str) -> str:
    if value not in allowed:
        raise ChakraError("validation_failed", f"{what} must be one of: {', '.join(allowed)}")
    return value


def _save(ctx, cid: str, rec: dict) -> dict:
    content = ctx.registry.get(cid)
    bad = validate.check(ctx.db, ctx.registry, content, rec)
    if bad:
        raise ChakraError("validation_failed", bad[1])
    writes.store(ctx, content, rec)
    return {c: rec.get(c, "") for c in content.columns}


# ---- simple contents: role templates, task templates, genre packs
def _check_role(rec: dict, ctx=None) -> None:
    _one_of(rec["app"], known_apps(ctx) if ctx else APPS, "app")
    _one_of(rec["level"], LEVELS, "level")
    if rec["reports_to_level"]:
        _one_of(rec["reports_to_level"], LEVELS, "reportsToLevel")


def _check_task(rec: dict, _ctx=None) -> None:
    if rec["kind"]:
        _one_of(rec["kind"], TASK_KINDS, "kind")
    for r in (x for x in rec["runtimes"].split(";") if x):
        _one_of(r, RUNTIMES, "runtime")
    if rec["retry_max"] and int(rec["retry_max"]) < 0:
        raise ChakraError("validation_failed", "retryMax cannot be negative")


def _check_app(rec: dict, ctx=None) -> None:
    _one_of(rec["app"], known_apps(ctx) if ctx else APPS, "app")


def _no_check(_rec: dict, _ctx=None) -> None:
    return None


# content id -> (writable fields as (column, request key, list?), required columns, extra check, label)
SIMPLE = {
    "role_templates": ([("name", "name", 0), ("app", "app", 0), ("section", "section", 0), ("category", "category", 0), ("department", "department", 0),
                        ("level", "level", 0), ("reports_to_level", "reportsToLevel", 0), ("goal_template", "goalTemplate", 0), ("responsibility", "responsibility", 0), ("genres", "genres", 1),
                        ("skill_ids", "skillIds", 1), ("rubric", "rubric", 0), ("source", "source", 0)], _check_role, "role template"),
    "task_templates": ([("role_template_id", "roleTemplateId", 0), ("title", "title", 0), ("objective", "objective", 0), ("skill_ids", "skillIds", 1),
                        ("tools", "tools", 1), ("input_spec", "inputSpec", 0), ("output_schema", "outputSchema", 0), ("acceptance", "acceptance", 0),
                        ("validation_rules", "validationRules", 0), ("runtimes", "runtimes", 1), ("retry_max", "retryMax", 0),
                        ("reviewer_role_id", "reviewerRoleId", 0), ("source", "source", 0), ("needs_decomposition", "needsDecomposition", 0),
                        ("stage", "stage", 1), ("genres", "genres", 1), ("kind", "kind", 0), ("reviews", "reviews", 1)],
                       _check_task, "task template"),
    "stages": ([("app", "app", 0), ("section", "section", 0), ("position", "position", 0), ("name", "name", 0), ("description", "description", 0),
                ("output", "output", 0)], _check_app, "stage"),
    "doc_templates": ([("app", "app", 0), ("store", "store", 0), ("kind", "kind", 0), ("name", "name", 0), ("sections", "sections", 0), ("guidance", "guidance", 0)], _check_app, "document template"),
    "genre_packs": ([("name", "name", 0), ("description", "description", 0), ("knowledge_path", "knowledgePath", 0), ("parameters", "parameters", 0)],
                    _no_check, "genre pack"),
}


def _fields(cid: str, req: dict, base: dict) -> dict:
    rec = dict(base)
    for col, key, many in SIMPLE[cid][0]:
        if key in req:
            rec[col] = _join(_ids(req, key)) if many else _t(req, key)
    return rec


def _simple_add(cid: str):
    def add(ctx, req: dict) -> dict:
        _owner(ctx, req)
        content = ctx.registry.get(cid)
        rec = {c: "" for c in content.columns} | {"status": "active"}
        rec = _fields(cid, req, rec)
        for col in content.required:
            if not rec[col]:
                raise ChakraError("validation_failed", f"{col} is required")
        SIMPLE[cid][1](rec, ctx)
        rec["id"] = writes.next_id(ctx.db, content)
        return {SIMPLE[cid][2].replace(" ", "_"): _save(ctx, cid, rec)}
    return add


def _simple_update(cid: str):
    def update(ctx, req: dict) -> dict:
        _owner(ctx, req)
        cur = _get(ctx, cid, req.get("id"), SIMPLE[cid][2])
        rec = _fields(cid, req, cur)
        if "status" in req:
            rec["status"] = _one_of(_t(req, "status"), ("active", "inactive"), "status")
        SIMPLE[cid][1](rec, ctx)
        return {SIMPLE[cid][2].replace(" ", "_"): _save(ctx, cid, rec)}
    return update


def _simple_list(cid: str, filters: tuple[tuple[str, str], ...] = ()):
    def list_(ctx, req: dict) -> dict:
        _gate(ctx, req)
        rows = _rows(ctx, cid)
        for col, key in filters:
            if req.get(key):
                rows = [r for r in rows if r[col] == req[key]]
        return {"items": rows}
    return list_


# ---- names
def _name_pool(ctx) -> dict:
    """The owner's name list (studio/names.json); the shipped list is written there the first time."""
    if not vfs.exists(ctx, "names.json"):
        vfs.write(ctx, "names.json", resources.files("chakra_backend").joinpath("studio_names.json").read_text("utf-8"))
    try:
        data = json.loads(vfs.read(ctx, "names.json"))
        pool = {"first": [str(x) for x in data["first"]], "last": [str(x) for x in data["last"]]}
        bad = [n for k in pool.values() for n in k if not n.isascii() or not n.isalpha()]
        if bad:
            raise ValueError(bad)
        return pool
    except Exception:
        raise ChakraError("validation_failed", f"names.json is not a valid name list ({{\"first\": [...], \"last\": [...]}}; letters a-z only, no spaces or special characters)") from None


def _pick_names(ctx, count: int, seed: str) -> list[str]:
    pool = _name_pool(ctx)
    used = {r["name"].lower() for r in _rows(ctx, "virtual_employees")}
    used_first = {n.split()[0].lower() for n in used}
    pairs = [(f, la) for f in pool["first"] for la in pool["last"] if f"{f} {la}".lower() not in used]
    random.Random(seed).shuffle(pairs)
    pairs.sort(key=lambda p: p[0].lower() in used_first)  # fresh first names before reused ones (stable, so still shuffled)
    out, firsts = [], set()
    for f, la in pairs:  # distinct first names inside one division
        if f not in firsts:
            firsts.add(f)
            out.append(f"{f} {la}")
        if len(out) == count:
            return out
    raise ChakraError("validation_failed", f"the name list has {len(out)} usable names for {count} employees; add {count - len(out)} more first names to names.json")


# ---- shared people (directors and section heads)
def division_section(ctx, div: dict) -> str:
    owner = next((e for e in _rows(ctx, "virtual_employees", division_id=div["id"]) if e["level"] == "owner"), None)
    return owner["section"] if owner else ""


def shared_team(ctx, app: str, section: str) -> list[dict]:
    """The app's directors and the head of `section`: they review and advise in every division's work, whatever the genre."""
    return [e for e in _rows(ctx, "virtual_employees") if e["app"] == app and e["status"] == "active" and not e["division_id"]
            and (e["level"] == "director" or (e["level"] == "head" and e["section"].lower() == section.lower()))]


def team_of(ctx, div: dict) -> list[dict]:
    """Everyone who works on a division's projects: its own people plus the shared ones."""
    own = [e for e in _rows(ctx, "virtual_employees", division_id=div["id"]) if e["status"] == "active"]
    return own + shared_team(ctx, div["app"], division_section(ctx, div))


def _shared_rows(ctx, app: str) -> list[dict]:
    return [e for e in _rows(ctx, "virtual_employees") if e["app"] == app and e["status"] == "active" and not e["division_id"]]


def _top_director(ctx, app: str) -> str:
    return next((e["id"] for e in _shared_rows(ctx, app) if e["level"] == "director" and not e["reports_to"]), "")


def _boss_of_owner(ctx, app: str, section: str) -> str:
    """The head of the section, else the app's top director, else nobody (not created yet)."""
    head = next((e["id"] for e in _shared_rows(ctx, app) if e["level"] == "head" and e["section"].lower() == section.lower()), "")
    return head or _top_director(ctx, app)


def app_team_create(ctx, req: dict) -> dict:
    """Create the shared people of an app from role templates of level director or head: one person per role.
    The top director (a director role with no reportsToLevel) is the boss of the other directors and of the heads; the owner of every
    division then reports to the head of its section, else to the top director. Roles that already have a person are skipped."""
    _owner(ctx, req)
    app = _one_of(_t(req, "app", required=True), known_apps(ctx), "app")
    ids = _ids(req, "roleTemplateIds")
    roles = [_get(ctx, "role_templates", i, "role template") for i in ids]
    bad = [r["id"] for r in roles if r["app"] != app or r["level"] not in SHARED]
    if not ids or bad:
        raise ChakraError("validation_failed", "roleTemplateIds must name role templates of this app with level director or head" + (f" (not: {', '.join(bad)})" if bad else ""))
    have = {e["role_template_id"] for e in _shared_rows(ctx, app)}
    new = [r for r in roles if r["id"] not in have]
    emp_content = ctx.registry.get("virtual_employees")
    names = _pick_names(ctx, len(new), f"{app}-shared") if new else []
    created: list[dict] = []
    try:
        top = _top_director(ctx, app)
        for role, person in sorted(zip(new, names), key=lambda x: (x[0]["level"] != "director", bool(x[0]["reports_to_level"]))):  # the top director first
            emp_id = writes.next_id(ctx.db, emp_content)
            is_top = role["level"] == "director" and not role["reports_to_level"]
            rec = {c: "" for c in emp_content.columns} | {
                "id": emp_id, "name": person, "division_id": "", "role_template_id": role["id"], "app": app, "section": role["section"], "department": role["department"],
                "level": role["level"], "reports_to": "" if is_top else top, "status": "active",
                "goal": _fill(role["goal_template"] or "Do the work of {role} well.", genre="every genre", role=role["name"], department=role["department"]),
                "backstory": (f"{person} is a virtual {role['name'].lower()} of {app}. Professional perspective: {role['rubric'] or role['category'] or role['department']}. "
                              "This is a configured working perspective, not the history of a real person."),
                "knowledge_path": f"employees/{emp_id}/knowledge"}
            if is_top:
                top = emp_id
            _store_no_commit(ctx, emp_content, rec)
            created.append(rec)
        ctx.db.commit()
        for d in (d for d in _rows(ctx, "divisions") if d["app"] == app and d["status"] == "active"):  # hang each division owner under its section head
            owner = next((e for e in _rows(ctx, "virtual_employees", division_id=d["id"]) if e["level"] == "owner" and e["status"] == "active"), None)
            boss = _boss_of_owner(ctx, app, owner["section"]) if owner else ""
            if owner and boss and boss != owner["reports_to"]:
                _store_no_commit(ctx, emp_content, dict(owner) | {"reports_to": boss})
        ctx.db.commit()
    except BaseException:
        ctx.db.rollback()
        raise
    return {"employees": [_emp(e) for e in created]}

# What planning needs in every app: a manager and an analyst for every division, and an audit lead where the app has no audit people.
PLANNING_ROLES = (("Project Manager / Scrum Master", "Delivery",
                   "Turn milestones into epics and epics into stories, order them by dependency, keep teams unblocked and hand work from one team to the next."),
                  ("Business Analyst", "Analysis",
                   "Expand each story with behaviour, edge cases, constraints and acceptance criteria, and give it to the right team lead."),
                  ("Audit Lead", "Audit",
                   "Plan, independently of those who made and checked the work, how to judge whether the deliverable and the process can be trusted."))


def planning_team(ctx, req: dict) -> dict:
    """`{app}`: give the app the shared people planning needs (see PLANNING_ROLES). What already exists is left alone, so it is safe to run again."""
    _owner(ctx, req)
    app = _one_of(_t(req, "app", required=True), known_apps(ctx), "app")
    roles = [r for r in _rows(ctx, "role_templates") if r["app"] == app and r["status"] == "active"]
    has_audit = any(re.search(r"audit", f"{r['name']} {r['department']}", re.I) and r["name"] != PLANNING_ROLES[2][0] and r["level"] != "specialist" for r in roles)
    ids = []
    for name, department, duty in PLANNING_ROLES[:2] + (() if has_audit else PLANNING_ROLES[2:]):
        row = next((r for r in roles if r["name"] == name), None) or _simple_add("role_templates")(ctx, {
            "name": name, "app": app, "section": "App", "department": department, "level": "director", "reportsToLevel": "director",
            "responsibility": duty, "goalTemplate": duty[:-1] + ".", "source": "planning"})["role_template"]
        ids.append(row["id"])
    return {"roleTemplateIds": ids, "employees": app_team_create(ctx, {"app": app, "roleTemplateIds": ids}).get("employees", [])}



# ---- divisions
def _fill(text: str, **kw) -> str:
    for k, v in kw.items():
        text = text.replace("{" + k + "}", v)
    return text


def _plan(ctx, req: dict) -> tuple[dict, list[dict]]:
    name, app = _t(req, "name", required=True, limit=120), _one_of(_t(req, "app", required=True), known_apps(ctx), "app")
    pack = _get(ctx, "genre_packs", _t(req, "genrePackId", required=True), "genre pack")
    if pack["knowledge_path"]:
        kp = Path(pack["knowledge_path"])
        kp = kp if kp.is_absolute() else studio_root(ctx) / kp
        if not kp.is_dir():
            raise ChakraError("validation_failed", f"the genre pack's knowledge folder does not exist: {kp}")
    if any(d["name"].lower() == name.lower() and d["status"] == "active" for d in _rows(ctx, "divisions")):  # a retired division frees its name
        raise ChakraError("validation_failed", f"a division named '{name}' already exists")
    ids = _ids(req, "roleTemplateIds")
    if not ids or len(set(ids)) != len(ids):
        raise ChakraError("validation_failed", "roleTemplateIds must name at least one distinct role template")
    roles = [_get(ctx, "role_templates", i, "role template") for i in ids]
    wrong = [r["id"] for r in roles if r["app"] != app]
    if wrong:
        raise ChakraError("validation_failed", f"role templates {', '.join(wrong)} belong to another app than '{app}'")
    shared = [r["name"] for r in roles if r["level"] in SHARED]
    if shared:
        raise ChakraError("validation_failed", f"{', '.join(shared)} are shared by every division: create them with app-team-create, not in a division")
    owners = [r for r in roles if r["level"] == "owner"]
    if len(owners) != 1:
        raise ChakraError("validation_failed", "a division needs exactly one owner role")
    leads = {r["department"]: r for r in reversed([r for r in roles if r["level"] == "lead"])}
    lacking = sorted({r["department"] for r in roles if r["level"] == "specialist" and r["department"] not in leads})
    if lacking:
        raise ChakraError("validation_failed", f"no lead role for department {', '.join(lacking)}")
    return pack, roles


def _person(emp_content, emp_id: str, person: str, div: dict, role: dict, pack: dict, reports: str) -> dict:
    """The row of one new virtual employee of `div` in `role`."""
    return {c: "" for c in emp_content.columns} | {
        "id": emp_id, "name": person, "division_id": div["id"], "role_template_id": role["id"], "app": div["app"], "section": role["section"],
        "department": role["department"], "level": role["level"], "reports_to": reports, "status": "active",
        "goal": _fill(role["goal_template"] or "Do the work of {role} well for {genre} projects.", genre=pack["name"], role=role["name"], department=role["department"]),
        "backstory": (f"{person} is a virtual {role['name'].lower()} in the {div['name']} division ({pack['name']}). "
                      f"Professional perspective: {role['rubric'] or role['category'] or role['department']}. "
                      "This is a configured working perspective, not the history of a real person."),
        "knowledge_path": f"employees/{emp_id}/knowledge"}


def division_create(ctx, req: dict) -> dict:
    _owner(ctx, req)
    pack, roles = _plan(ctx, req)
    name, app = _t(req, "name", required=True, limit=120), _t(req, "app", required=True)
    names = _pick_names(ctx, len(roles), name)
    order = {"owner": 0, "lead": 1, "specialist": 2}
    boss = next((_boss_of_owner(ctx, app, r["section"]) for r in roles if r["level"] == "owner"), "")  # the owner reports to the section head, else the top director
    roles = sorted(roles, key=lambda r: (order[r["level"]], r["department"], r["name"]))
    div_content, emp_content = ctx.registry.get("divisions"), ctx.registry.get("virtual_employees")
    try:
        div = {"id": writes.next_id(ctx.db, div_content), "name": name, "app": app, "genre_pack_id": pack["id"], "status": "active"}
        _store_no_commit(ctx, div_content, div)
        owner_id, lead_of, employees = "", {}, []
        for role, person in zip(roles, names):
            emp_id = writes.next_id(ctx.db, emp_content)
            reports = boss if role["level"] == "owner" else (owner_id if role["level"] == "lead" else lead_of[role["department"]])
            rec = _person(emp_content, emp_id, person, div, role, pack, reports)
            if role["level"] == "owner":
                owner_id = emp_id
            elif role["level"] == "lead":
                lead_of.setdefault(role["department"], emp_id)
            _store_no_commit(ctx, emp_content, rec)
            employees.append(rec)
        ctx.db.commit()
    except BaseException:
        ctx.db.rollback()
        raise
    return {"divisionId": div["id"], "employees": [_emp(e) for e in employees]}


def app_owner(ctx, req: dict) -> dict:
    """`{app}`: give a Riddhi bundle app (Mula, Arpana, Yojana, Samanvaya) a division and a product owner, once: a role template *Product Owner* of its own, a division named after the app in the
    *Company management* genre pack, and one active AI employee in it. These apps are worked through their CLI and have no workflows for AI employees yet, so nothing else is made.
    Anything that already exists is kept; the answer says what was made."""
    from .dhicompanies import SUITE_APPS

    _owner(ctx, req)
    app = _t(req, "app", required=True)
    if app == "dhi" or app not in SUITE_APPS["riddhi"]:
        raise ChakraError("validation_failed", f"{app} is not an app of the Riddhi bundle: {', '.join(a for a in SUITE_APPS['riddhi'] if a != 'dhi')}")
    label = app_names(ctx).get(app, app.title())
    pack = next((p for p in _rows(ctx, "genre_packs") if p["name"] == "Company management"), None)
    if not pack:
        raise ChakraError("not_found", "the genre pack 'Company management' is missing")
    role_c, div_c, emp_c = ctx.registry.get("role_templates"), ctx.registry.get("divisions"), ctx.registry.get("virtual_employees")
    made: dict[str, str] = {}
    try:
        role = next((r for r in _rows(ctx, "role_templates") if r["app"] == app and r["level"] == "owner" and r["status"] == "active"), None)
        if not role:
            role = {c: "" for c in role_c.columns} | {"id": writes.next_id(ctx.db, role_c), "name": "Product Owner", "app": app, "section": "Product", "category": "Product", "department": "Product", "level": "owner",
                    "goal_template": f"Own {label} for the AI employees: what it is for, how it is used through its CLI and its data, and what it needs next, so that they use it well.",
                    "responsibility": f"Answers for {label}: keeps what it is for, its commands and its data clear for every AI employee, decides what it needs next, and is the one the others ask.",
                    "rubric": f"what {label} is for, its CLI, its data, and what the AI employees need from it", "source": "app-owner", "status": "active"}
            _store_no_commit(ctx, role_c, role)
            made["role"] = role["id"]
        div = next((d for d in _rows(ctx, "divisions") if d["app"] == app and d["status"] == "active"), None)
        if not div:
            div = {"id": writes.next_id(ctx.db, div_c), "name": label, "app": app, "genre_pack_id": pack["id"], "status": "active"}
            _store_no_commit(ctx, div_c, div)
            made["division"] = div["id"]
        if not any(e["division_id"] == div["id"] and e["level"] == "owner" and e["status"] == "active" for e in _rows(ctx, "virtual_employees")):
            emp = _person(emp_c, writes.next_id(ctx.db, emp_c), _pick_names(ctx, 1, label)[0], div, role, pack, _boss_of_owner(ctx, app, role["section"]))
            _store_no_commit(ctx, emp_c, emp)
            made["employee"] = emp["id"]
        ctx.db.commit()
    except BaseException:
        ctx.db.rollback()
        raise
    return {"app": app, "made": made}


def division_grow(ctx, req: dict) -> dict:
    """Give a division the people of role templates it lacks: every active role of its section that suits its genre (a role with genres
    only suits those) and has no person in the division yet. Leads report to the owner, specialists to the lead of their department."""
    _owner(ctx, req)
    div = _get(ctx, "divisions", _t(req, "divisionId", required=True), "division")
    if div["status"] != "active":
        raise ChakraError("validation_failed", "the division is retired")
    pack = _get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")
    people = [e for e in _rows(ctx, "virtual_employees") if e["division_id"] == div["id"] and e["status"] == "active"]
    owner = next((e for e in people if e["level"] == "owner"), None)
    if not owner:
        raise ChakraError("validation_failed", "the division has no owner")
    have = {e["role_template_id"] for e in people}
    new = [r for r in _rows(ctx, "role_templates") if r["app"] == div["app"] and r["section"] == owner["section"] and r["status"] == "active"
           and r["level"] in ("lead", "specialist") and r["id"] not in have and (not _split(r["genres"]) or pack["id"] in _split(r["genres"]))]
    lead_of = {e["department"]: e["id"] for e in reversed(people) if e["level"] == "lead"}
    lacking = sorted({r["department"] for r in new if r["level"] == "specialist"} - lead_of.keys() - {r["department"] for r in new if r["level"] == "lead"})
    if lacking:
        raise ChakraError("validation_failed", f"no lead role for department {', '.join(lacking)}")
    if not new:
        return {"divisionId": div["id"], "employees": []}
    new.sort(key=lambda r: (r["level"] != "lead", r["department"], r["name"]))
    emp_content, made, out = ctx.registry.get("virtual_employees"), [], []
    names = _pick_names(ctx, len(new), f"{div['name']}{len(people)}")
    try:
        for role, person in zip(new, names):
            emp_id = writes.next_id(ctx.db, emp_content)
            reports = owner["id"] if role["level"] == "lead" else lead_of[role["department"]]
            rec = _person(emp_content, emp_id, person, div, role, pack, reports)
            if role["level"] == "lead":
                lead_of.setdefault(role["department"], emp_id)
            _store_no_commit(ctx, emp_content, rec)
            out.append(rec)
        ctx.db.commit()
    except BaseException:
        ctx.db.rollback()
        raise
    return {"divisionId": div["id"], "employees": [_emp(e) for e in out]}


def employee_hire(ctx, req: dict) -> dict:
    """`{divisionId, roleTemplateId, name?}`: one more person in a division, in a lead or specialist role of its section (a second person in a role is fine: that is
    how a team scales). A lead reports to the owner, a specialist to the lead of the role's department (else the owner)."""
    _owner(ctx, req)
    div = _get(ctx, "divisions", _t(req, "divisionId", required=True), "division")
    if div["status"] != "active":
        raise ChakraError("validation_failed", "the division is retired")
    role = _get(ctx, "role_templates", _t(req, "roleTemplateId", required=True), "role template")
    people = [e for e in _rows(ctx, "virtual_employees") if e["division_id"] == div["id"] and e["status"] == "active"]
    owner = next((e for e in people if e["level"] == "owner"), None)
    if not owner:
        raise ChakraError("validation_failed", "the division has no owner")
    pack = _get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")
    if role["app"] != div["app"] or role["section"] != owner["section"] or role["status"] != "active" or role["level"] not in ("lead", "specialist"):
        raise ChakraError("validation_failed", "that role is not an active lead or specialist role of this division's section")
    if _split(role["genres"]) and pack["id"] not in _split(role["genres"]):
        raise ChakraError("validation_failed", f"that role does not suit {pack['name']}")
    lead = next((e for e in people if e["level"] == "lead" and e["department"] == role["department"]), None)
    reports = owner["id"] if role["level"] == "lead" or not lead else lead["id"]
    name = _t(req, "name", limit=80) or _pick_names(ctx, 1, f"{div['name']}{len(people)}")[0]
    content = ctx.registry.get("virtual_employees")
    rec = _person(content, writes.next_id(ctx.db, content), name, div, role, pack, reports)
    _store_no_commit(ctx, content, rec)
    ctx.db.commit()
    return {"employee": _emp(rec)}


def genre_onboard(ctx, req: dict) -> dict:
    """A new genre for an app: register its genre pack (or reuse the one with that name) and build a division for it from the app's
    existing role templates, with its own people. `section` limits the roles; `roleTemplateIds` picks them exactly."""
    app, label = _one_of(_t(req, "app", required=True), known_apps(ctx), "app"), _t(req, "name", required=True, limit=120)
    pack = next((p for p in _rows(ctx, "genre_packs") if p["name"].lower() == label.lower()), None)
    if pack is None:
        pack = _simple_add("genre_packs")(ctx, {k: v for k, v in req.items() if k in ("name", "description", "knowledgePath", "parameters")})["genre_pack"]
    ids = _ids(req, "roleTemplateIds")
    if not ids:
        section = _t(req, "section").lower()
        ids = [r["id"] for r in _rows(ctx, "role_templates") if r["app"] == app and r["status"] == "active" and r["level"] not in SHARED and (not section or r["section"].lower() == section)]
    return division_create(ctx, {"name": _t(req, "divisionName") or f"{app} {label}", "app": app, "genrePackId": pack["id"], "roleTemplateIds": ids}) | {"genrePackId": pack["id"]}


def _store_no_commit(ctx, content, rec: dict) -> None:
    cols = [*content.columns, "sync", "is_dirty", "is_deleted"]
    vals = [rec.get(c, "") for c in content.columns] + [int(ctx.now()), 1, 0]
    ctx.db.execute(f"INSERT OR REPLACE INTO c_{content.id} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)


def _emp(r: dict, roles: dict | None = None) -> dict:
    """An employee as callers see it; `roles` (template id -> template) adds the role's name."""
    extra = {"role_name": roles.get(r["role_template_id"], {}).get("name", "")} if roles is not None else {}
    return extra | {k: r[k] for k in ("id", "name", "division_id", "role_template_id", "app", "section", "department", "level",
                              "reports_to", "goal", "backstory", "status", "knowledge_path", "portrait_path", "portrait_seed", "portrait_prompt")}


def _hierarchy(rows: list[dict]) -> list[dict]:
    kids: dict[str, list[dict]] = {}
    for r in rows:
        kids.setdefault(r["reports_to"], []).append(r)
    out: list[dict] = []

    def walk(rid: str) -> None:
        for r in sorted(kids.get(rid, []), key=lambda x: (x["department"], x["name"])):
            out.append(r)
            walk(r["id"])

    walk("")
    out += [r for r in rows if r not in out]  # anything detached still shows
    return out


def division_list(ctx, req: dict) -> dict:
    _gate(ctx, req)
    emps = _rows(ctx, "virtual_employees")
    section = {e["division_id"]: e["section"] for e in emps if e["level"] == "owner"}  # the medium a division works in, from its owner's role
    return {"items": [d | {"section": section.get(d["id"], ""), "employees": sum(1 for e in emps if e["division_id"] == d["id"] and e["status"] == "active")} for d in _rows(ctx, "divisions")]}


def division_show(ctx, req: dict) -> dict:
    _gate(ctx, req)
    div = _get(ctx, "divisions", req.get("divisionId"), "division")
    rows = [e for e in _rows(ctx, "virtual_employees", division_id=div["id"]) if req.get("includeRetired") or e["status"] != "retired"]
    count = {}
    for e in rows:
        count[e["reports_to"]] = count.get(e["reports_to"], 0) + 1
    roles = {r["id"]: r for r in _rows(ctx, "role_templates")}
    section = division_section(ctx, div)
    shared = [e for e in _shared_rows(ctx, div["app"]) if e["level"] == "director" or e["section"].lower() == section.lower()]
    for e in shared:
        count[e["reports_to"]] = count.get(e["reports_to"], 0) + 1
    return {"division": div, "employees": [_emp(e, roles) | {"directReports": count.get(e["id"], 0)} for e in _hierarchy(rows)],
            "shared": [_emp(e, roles) | {"directReports": count.get(e["id"], 0)} for e in shared]}


# ---- employees
def employee_list(ctx, req: dict) -> dict:
    _gate(ctx, req)
    rows = [e for e in _rows(ctx, "virtual_employees") if req.get("includeRetired") or e["status"] != "retired"]
    for col, key in (("app", "app"), ("section", "section"), ("division_id", "divisionId"), ("department", "department")):
        if req.get(key):
            rows = [e for e in rows if e[col] == req[key]]
    roles = {r["id"]: r for r in _rows(ctx, "role_templates")}
    return {"items": [_emp(e, roles) for e in rows]}


def _split(v: object) -> list[str]:
    return [x for x in str(v or "").split(";") if x]


def employee_get(ctx, req: dict) -> dict:
    """One person's profile: the core responsibility of the role, the stages they work in, and their tasks, each in its stage.
    A task with genres is shown only to people of those genres (a person with no division, a director or head, sees all). Active = status active."""
    _gate(ctx, req)
    roles = {r["id"]: r for r in _rows(ctx, "role_templates")}
    emp = _get(ctx, "virtual_employees", req.get("employeeId"), "employee")
    role = roles.get(emp["role_template_id"], {})
    skills = {s["id"]: s["name"] for s in _rows(ctx, "skills")}
    div = next((d for d in _rows(ctx, "divisions") if d["id"] == emp["division_id"]), None)
    mine = [t for t in _rows(ctx, "task_templates") if t["role_template_id"] == emp["role_template_id"] and t["status"] != "retired"
            and (not div or not _split(t["genres"]) or div["genre_pack_id"] in _split(t["genres"]))]
    stages = {s["id"]: s for s in _rows(ctx, "stages") if s["app"] == emp["app"] and s["status"] != "retired"}
    used = {i for t in mine for i in _split(t["stage"]) if i in stages}
    sections = {stages[i]["section"] for i in used} | {emp["section"]}
    order = lambda s: (s["section"], int(s["position"] or 0))  # noqa: E731
    ids = list(dict.fromkeys(i for src in [role, *mine] for i in _split(src.get("skill_ids", "")) if i))
    on = emp["status"] == "active"
    # each task is atomic, with the input it needs and the output it must give, and sits in the stage(s) where it is done; skills are shared, tasks are not
    tasks = [{k: t[k] for k in ("id", "title", "objective", "input_spec", "output_schema", "acceptance")}
             | {"skills": [skills[i] for i in _split(t["skill_ids"]) if i in skills], "stages": [i for i in _split(t["stage"]) if i in stages],
                "genres": _split(t["genres"]), "active": on and t["status"] == "active"} for t in mine]
    return {"employee": _emp(emp, roles) | {
        "responsibility": role.get("responsibility", ""), "active": on, "tasks": tasks,
        "stages": [{"id": s["id"], "section": s["section"], "position": int(s["position"] or 0), "name": s["name"], "description": s["description"], "output": s["output"],
                    "active": on and s["id"] in used, "tasks": sum(s["id"] in t["stages"] and t["active"] for t in tasks)}
                   for s in sorted(stages.values(), key=order) if s["section"] in sections],
        "skills": [skills[i] for i in ids if i in skills], "skillRefs": [{"id": i, "name": skills[i]} for i in ids if i in skills]}}


def _cycle(rows: dict[str, dict], emp_id: str, boss: str) -> bool:
    seen = set()
    while boss:
        if boss == emp_id or boss in seen:
            return True
        seen.add(boss)
        boss = rows.get(boss, {}).get("reports_to", "")
    return False


def employee_update(ctx, req: dict) -> dict:
    _owner(ctx, req)
    cur = _get(ctx, "virtual_employees", req.get("employeeId"), "employee")
    rec = dict(cur)
    for col, key in (("goal", "goal"), ("backstory", "backstory")):
        if key in req:
            rec[col] = _t(req, key, required=True)
    if "reportsTo" in req:
        boss = _t(req, "reportsTo")
        if boss:
            b = _get(ctx, "virtual_employees", boss, "employee")
            if b["status"] != "active" or (b["division_id"] != cur["division_id"] and b["level"] not in SHARED):
                raise ChakraError("validation_failed", "reportsTo must be an active employee of the same division, or a director or section head")
            if _cycle({r["id"]: r for r in _rows(ctx, "virtual_employees")}, cur["id"], boss):
                raise ChakraError("validation_failed", "that reporting line would make a cycle")
        rec["reports_to"] = boss
    return {"employee": _emp(_save(ctx, "virtual_employees", rec))}


def division_retire(ctx, req: dict) -> dict:
    """Retire a division and all its people (shared directors and heads are not touched); its projects and work log stay readable."""
    _owner(ctx, req)
    div = _get(ctx, "divisions", req.get("divisionId"), "division")
    for e in _rows(ctx, "virtual_employees", division_id=div["id"]):
        if e["status"] != "retired":
            _save(ctx, "virtual_employees", e | {"status": "retired"})
    return {"division": _save(ctx, "divisions", div | {"status": "retired"})}


def employee_retire(ctx, req: dict) -> dict:
    _owner(ctx, req)
    cur = _get(ctx, "virtual_employees", req.get("employeeId"), "employee")
    return {"employee": _emp(_save(ctx, "virtual_employees", cur | {"status": "retired"}))}


def active_employee(ctx, emp_id: str) -> dict:
    """A virtual employee that may be given work; retired ones may not."""
    e = _get(ctx, "virtual_employees", emp_id, "employee")
    if e["status"] != "active":
        raise ChakraError("validation_failed", f"employee '{emp_id}' is {e['status']}")
    return e


# ---- shared skills
def _skill_file(ctx, skill_id: str) -> str:
    return f"skills/{skill_id}.md"


def skill_add(ctx, req: dict) -> dict:
    """A shared skill: a row (name, description) and its text, the instructions an employee follows, kept as a file under the studio folder."""
    _owner(ctx, req)
    content = ctx.registry.get("skills")
    rec = {c: "" for c in content.columns} | {"id": writes.next_id(ctx.db, content), "status": "active", "name": _t(req, "name", required=True, limit=120),
                                              "description": _t(req, "description", limit=400)}
    text = _t(req, "text", required=True, limit=20000)
    rec["source_path"] = f"studio:skills/{rec['id']}.md"
    out = _save(ctx, "skills", rec)
    vfs.write(ctx, _skill_file(ctx, rec["id"]), text.strip() + "\n")
    return {"skill": out}


def skill_update(ctx, req: dict) -> dict:
    _owner(ctx, req)
    rec = dict(_get(ctx, "skills", req.get("skillId"), "skill"))
    for col in ("name", "description"):
        if col in req:
            rec[col] = _t(req, col, required=col == "name", limit=400)
    if "status" in req:
        rec["status"] = _one_of(_t(req, "status"), ("active", "inactive"), "status")
    out = _save(ctx, "skills", rec)
    if "text" in req:
        vfs.write(ctx, _skill_file(ctx, rec["id"]), _t(req, "text", required=True, limit=20000).strip() + "\n")
    return {"skill": out}


def skill_list(ctx, req: dict) -> dict:
    _gate(ctx, req)
    ids = set(_ids(req, "ids"))
    return {"items": [s for s in _rows(ctx, "skills") if not ids or s["id"] in ids]}


# ---- sync and status
def sync(ctx, req: dict) -> dict:
    """The studio database is the source of truth and has no remote yet: nothing to push or pull. Rows keep their `is_dirty`
    flag (1 = not yet in a remote), so a later sync can start from them."""
    _owner(ctx, req)
    return {"results": [], "pushed": 0, "pendingLeft": status(ctx, req)["dirty"], "synced": False, "note": "local only; no remote is configured"}


def status(ctx, req: dict) -> dict:
    _owner(ctx, req)
    root = studio_root(ctx)
    return {"folder": str(root), "database": str(root / "riddhi.sqlite"), "imagesFolder": str(images_root(ctx)),
            "dirty": dbm.dirty_count(ctx.db, ctx.registry, local=True) + ctx.db.execute("SELECT COUNT(*) FROM project_rows WHERE is_dirty=1").fetchone()[0]}


COMMANDS = {
    ("studio", "template-add"): _simple_add("role_templates"), ("studio", "template-update"): _simple_update("role_templates"),
    ("studio", "template-list"): _simple_list("role_templates", (("app", "app"), ("section", "section"), ("department", "department"))),
    ("studio", "tasktemplate-add"): _simple_add("task_templates"), ("studio", "tasktemplate-update"): _simple_update("task_templates"),
    ("studio", "tasktemplate-list"): _simple_list("task_templates", (("role_template_id", "roleTemplateId"),)),
    ("studio", "stage-add"): _simple_add("stages"), ("studio", "stage-update"): _simple_update("stages"),
    ("studio", "stage-list"): _simple_list("stages", (("app", "app"), ("section", "section"))),
    ("studio", "genre-add"): _simple_add("genre_packs"), ("studio", "genre-update"): _simple_update("genre_packs"),
    ("studio", "genre-list"): _simple_list("genre_packs"),
    ("studio", "division-create"): division_create, ("studio", "app-owner"): app_owner, ("studio", "division-grow"): division_grow, ("studio", "genre-onboard"): genre_onboard, ("studio", "division-list"): division_list, ("studio", "division-show"): division_show,
    ("studio", "app-team-create"): app_team_create, ("studio", "planning-team"): planning_team, ("studio", "employee-list"): employee_list, ("studio", "employee-hire"): employee_hire, ("studio", "employee-get"): employee_get,
    ("studio", "employee-update"): employee_update, ("studio", "employee-retire"): employee_retire,
    ("studio", "skill-add"): skill_add, ("studio", "skill-update"): skill_update, ("studio", "division-retire"): division_retire, ("studio", "skill-list"): skill_list, ("studio", "sync"): sync, ("studio", "status"): status,
}
