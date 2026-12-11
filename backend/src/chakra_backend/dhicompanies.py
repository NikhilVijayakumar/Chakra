"""The group and its companies: names, product lines, who may see each, and moving them between installs.

The access rule itself is in dhi.py (`allowed`). Everything that changes here is done by a person.
"""
from __future__ import annotations

from collections import Counter

from . import dhi, studio
from .errors import ChakraError

FORMAT = "dhi-export"
_REC = ("title", "summary", "evidence", "assumptions", "alternatives", "risks", "decision_maker", "advisor", "status", "review", "decided_by", "decision_note", "outcome", "at")
_EXPORTED = [k for k in dhi.KINDS if k != "schedules"] + ["recommendations"]


def _group(ctx) -> str:
    row = dhi.db(ctx).execute("SELECT v FROM kv WHERE k='group'").fetchone()
    return row["v"] if row else dhi.named(ctx, dhi.GROUP)


def _app_choices(s) -> list[str]:
    """Apps a company can take: those with a studio (Dhi's own advisors serve the whole group)."""
    return sorted({*studio.known_apps(s), *(e["app"] for e in studio._rows(s, "virtual_employees"))} - {"dhi"})


def companies(ctx, req: dict) -> dict:
    actor = dhi.actor_of(ctx, req)
    ok = dhi.allowed(ctx, actor)
    s = studio.studio_ctx(ctx)
    working = Counter(e["app"] for e in studio._rows(s, "virtual_employees") if e["status"] == "active")
    return {"group": _group(ctx), "companies": [{**c, "virtualEmployees": sum(working[a] for a in c["apps"])} for c in dhi.rows(ctx, "companies") if c["id"] in ok], "domains": dhi.DOMAINS,
            "apps": _app_choices(s),
            "people": [{"id": i, "name": n} for i, n in dhi.employees(ctx).items()],
            "teams": [{"id": t["id"], "name": t["name"]} for t in studio._rows(ctx, "teams") if str(t["status"]).strip().lower() == "active"]}


def group_save(ctx, req: dict) -> dict:
    actor = dhi.actor_of(ctx, req, human=True)
    name = studio._t(req, "name", required=True, limit=120)
    if name == dhi.named(ctx, dhi.GROUP):  # the default again: keep following the setting
        dhi.db(ctx).execute("DELETE FROM kv WHERE k='group'")
    else:
        dhi.db(ctx).execute("INSERT INTO kv VALUES ('group', ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (name,))
    dhi.log(ctx, actor, "group-rename", name)
    dhi.db(ctx).commit()
    return {"group": name}


def _list(record: dict, key: str, known) -> list[str]:
    got = record.get(key) or []
    if not isinstance(got, list) or any(x not in known for x in got):
        raise ChakraError("validation_failed", f"unknown {key}")
    return sorted(set(got))


def company_save(ctx, req: dict) -> dict:
    """`{id?, record: {name, description?, domains?, employees?, teams?}}`. Nobody listed: everyone with Dhi sees it."""
    actor = dhi.actor_of(ctx, req, human=True)
    rid, record = req.get("id"), req.get("record")
    if not isinstance(record, dict):
        raise ChakraError("invalid_request", "record must be an object")
    if rid and rid not in dhi.allowed(ctx, actor):
        raise ChakraError("not_found", f"no company '{rid}'")
    record = {**(dhi.get(ctx, "companies", rid) if rid else {}), **record}
    name = studio._t(record, "name", required=True, limit=120)
    if any(c["name"].lower() == name.lower() and c["id"] != rid for c in dhi.rows(ctx, "companies")):
        raise ChakraError("validation_failed", f"there is already a company '{name}'")
    data = {"name": name, "description": studio._t(record, "description", limit=dhi.MAX_TEXT), "domains": _list(record, "domains", dhi.DOMAINS),
            "apps": _list(record, "apps", _app_choices(studio.studio_ctx(ctx))),
            "employees": _list(record, "employees", dhi.employees(ctx)), "teams": _list(record, "teams", {t["id"] for t in studio._rows(ctx, "teams")})}
    if (data["employees"] or data["teams"]) and actor not in data["employees"] and not dhi.teams_of(ctx, actor) & set(data["teams"]):
        raise ChakraError("validation_failed", "keep yourself (or a team of yours) in the list, or you lose this company")
    if taken := next((c for c in dhi.rows(ctx, "companies") if c["id"] != rid and set(c["apps"]) & set(data["apps"])), None):
        raise ChakraError("validation_failed", f"an app can belong to one company only; {taken['name']} already has one of these")
    old = next((c["name"] for c in dhi.stored(ctx, "companies") if c["id"] == rid), "")
    if name == dhi.named(ctx, old):  # not renamed: keep following the setting
        data["name"] = old
    return {"company": dhi.save(ctx, "companies", rid or dhi.next_id(ctx, "companies", "CO"), data, actor, "company-save")}


def company_delete(ctx, req: dict) -> dict:
    """Only an empty company: its records are removed one by one first, on purpose."""
    actor = dhi.actor_of(ctx, req, human=True)
    rid = req.get("id")
    if rid not in dhi.allowed(ctx, actor):
        raise ChakraError("not_found", f"no company '{rid}'")
    if any(rid in dhi.scope_of(r) for kind in [*_EXPORTED, "conversations"] for r in dhi.rows(ctx, kind)):
        raise ChakraError("validation_failed", "this company still has records")
    dhi.db(ctx).execute("UPDATE records SET is_deleted=1 WHERE kind='companies' AND id=?", (rid,))
    dhi.log(ctx, actor, "company-delete", rid)
    dhi.db(ctx).commit()
    return {"deleted": True}


def export(ctx, req: dict) -> dict:
    """`{company?}`: one company, or the whole group as far as you may see it. No access lists, Telegram links, tokens or audit."""
    actor = dhi.actor_of(ctx, req, human=True)
    company = dhi.company_of(ctx, req, actor)
    ok = {company} if company else dhi.allowed(ctx, actor)

    def records(scope: list[str]) -> dict:
        got = {k: [{f: v for f, v in r.items() if f not in ("id", "company", "scope", "last_run")} for r in dhi.rows(ctx, k) if dhi.scope_of(r) == scope] for k in _EXPORTED}
        return {k: v for k, v in got.items() if v}

    data = {"format": FORMAT, "version": 1, "group": _group(ctx),
            "companies": [{"name": c["name"], "description": c["description"], "domains": c["domains"], "records": records([c["id"]])} for c in dhi.rows(ctx, "companies") if c["id"] in ok],
            "groupRecords": {} if company else records([])}
    dhi.log(ctx, actor, "export", company or "group")
    dhi.db(ctx).commit()
    return {"data": data}


def _checked(records) -> list[tuple[str, dict]]:
    if not isinstance(records, dict) or any(k not in _EXPORTED or not isinstance(v, list) for k, v in records.items()):
        raise ChakraError("validation_failed", "the file has records Dhi does not know")
    out = []
    for kind, items in records.items():
        for r in items:
            if not isinstance(r, dict):
                raise ChakraError("validation_failed", "a record in the file is not an object")
            out.append((kind, {f: str(r.get(f) or "")[:dhi.MAX_TEXT] for f in _REC} if kind == "recommendations" else dhi._clean(kind, r)))
    return out


def import_(ctx, req: dict) -> dict:
    """`{data}`: add the file's companies. A name already taken gets "(imported)"; nothing that is here is changed."""
    actor = dhi.actor_of(ctx, req, human=True)
    data = req.get("data")
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("companies"), list):
        raise ChakraError("validation_failed", "this is not a Dhi export")
    taken = {c["name"].lower() for c in dhi.rows(ctx, "companies")}
    plan = []  # everything is checked before anything is written
    for c in data["companies"]:
        if not isinstance(c, dict):
            raise ChakraError("validation_failed", "a company in the file is not an object")
        name = studio._t(c, "name", required=True, limit=120)
        while name.lower() in taken:
            name += " (imported)"
        taken.add(name.lower())
        about = {"name": name, "description": studio._t(c, "description", limit=dhi.MAX_TEXT), "domains": _list(c, "domains", dhi.DOMAINS), "apps": [], "employees": [], "teams": []}
        plan.append((about, _checked(c.get("records") or {})))
    shared = _checked(data.get("groupRecords") or {})

    def put(kind: str, record: dict, company: str) -> None:
        if kind == "recommendations":
            record = {**record, "scope": [company] if company else []}
        elif company:
            record = {**record, "company": company}
        dhi.save(ctx, kind, dhi.next_id(ctx, kind, kind[:3].upper()), record, actor, "import")

    for about, items in plan:
        company = dhi.save(ctx, "companies", dhi.next_id(ctx, "companies", "CO"), about, actor, "import")["id"]
        for kind, record in items:
            put(kind, record, company)
    for kind, record in shared:
        put(kind, record, "")
    return {"companies": [about["name"] for about, _ in plan], "records": sum(len(i) for _, i in plan) + len(shared)}


COMMANDS = {
    ("dhi", "companies"): companies, ("dhi", "group-save"): group_save, ("dhi", "company-save"): company_save,
    ("dhi", "company-delete"): company_delete, ("dhi", "export"): export, ("dhi", "import"): import_,
}
