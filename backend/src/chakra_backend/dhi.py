"""Dhi: executive advisory and company operations. AI researches and recommends; humans decide.

Its own database, ``<data folder>/dhi/dhi.sqlite``. Registers are one table of JSON records described by ``KINDS``
(the UI draws its screens from ``dhi schema``).
The virtual employees are not here: they are studio employees of the app ``dhi``, shared with every app (see dhipeople.py). The rule that only a person decides is enforced here, not in a prompt:
anything that approves needs a signed-in employee who has access to the Dhi app, or their linked Telegram account.
The CLI called without an app (an agent, a script, the scheduler) can record and propose, never approve.
"""
from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import time
from datetime import date
from pathlib import Path

from . import appfeatures, harness, lmstudio, modellist, policy, records, studio, studioprojects
from .agents import Answer, model_answer  # noqa: F401 -- used across Dhi
from .errors import ChakraError

APP_NAME = "Dhi"
MAX_TEXT = records.MAX_TEXT
DECISIONS = ("approved", "modified", "deferred", "rejected")
APPROVED = "approved"  # a register record with this status was approved by a person

DOMAINS = ["plot", "novels", "comics", "audio", "audiobooks", "films", "games", "developer_tools", "company"]
# Default names hold "{company}", filled from CHAKRA_COMPANY_NAME (setting `company_name`). A name a person types is kept as typed.
BRAND = "Bavans"
GROUP = "{company} Group of Companies"
_APPS = {"CO002": ["chakra", "arpana", "dhi", "kaala", "mula", "rita", "samanvaya", "smrithi", "vyasa", "yojana", "dristi", "vani", "naradasutra", "kathasutra", "chitrakathasutra"]}  # whose virtual employees and projects each starts with
_COMPANIES = (  # what a new database starts with: name, description, product lines
    ("{company} Entertainment", "Stories and entertainment: novels, films, comics, games, audio and audiobooks.", (("Novel", "novels"), ("Film", "films"), ("Comics", "comics"), ("Game", "games"), ("Audio", "audio"), ("Audiobook", "audiobooks"))),
    ("{company} Software Solution", "Software products and developer tools.", (("Developer tools", "developer_tools"),)),
)


def _f(name: str, kind: str = "text", options: list[str] | None = None) -> dict:
    return {"name": name, "type": "select" if options else kind, **({"options": options} if options else {})}


def _s(*options: str) -> dict:
    return _f("status", options=list(options))


# kind -> (area, label, fields). The first field is required. Areas decide what an advisor may read and which workbook a mirror goes to.
KINDS: dict[str, tuple[str, str, list[dict]]] = {
    "profile": ("company", "Company profile", [_f("attribute"), _f("value", "long")]),
    "objectives": ("company", "Business objectives", [_f("title"), _f("period", options=["annual", "quarterly", "monthly"]), _f("target"), _f("due_date", "date"), _f("progress", "number"), _s("proposed", APPROVED, "achieved", "missed")]),
    "portfolio": ("strategy", "Product portfolio", [_f("product"), _f("domain", options=DOMAINS), _f("readiness", "number"), _f("remaining_hours", "number"), _f("notes", "long"), _f("publishing"), _f("apps"), _f("needs"), _s("proposed", "active", "supporting", "research", "deferred", "published")]),
    "products": ("strategy", "Product reports", [_f("name"), _f("owner"), _f("repository"), _f("commit"), _f("commit_date"), _f("synced_at"), _f("vision", "long"), _f("purpose", "long"), _f("users", "long"), _f("features", "long"), _f("how_it_works", "long"), _f("how_to_use", "long"), _f("stack", "long"), _f("done", "long"), _f("pending", "long"), _f("depends_on"), _f("readiness", options=["unknown", "not_ready", "ready"]), _f("market", "long"), _f("risks", "long"), _f("questions", "long"), _f("answers", "long"), _s("draft", "confirmed")]),
    "divisions": ("strategy", "Product divisions", [_f("division"), _f("product"), _f("domain", options=DOMAINS), _f("readiness", "number"), _f("notes", "long"), _f("publishing"), _f("hold_reason", "long"), _s("proposed", "active", "research", "deferred")]),
    "opdivisions": ("operations", "Operations divisions by company", [_f("name"), _f("off")]),  # `off`: the companies that do without this division
    "monthly_plans": ("strategy", "Monthly plans", [_f("month"), _f("product", "number"), _f("rnd", "number"), _f("marketing", "number"), _f("operations", "number"), _f("notes", "long"), _s("proposed", APPROVED, "closed")]),
    "capacity": ("operations", "Human capacity", [_f("person"), _f("week"), _f("hours", "number"), _f("commitments", "long"), _f("skills")]),
    # work a person did outside our tools for a division's workflow step: it still counts toward progress and hours (hours reach Kaala later)
    "external_work": ("operations", "External work", [_f("what", "long"), _f("person"), _f("date", "date"), _f("division"), _f("workflow_step"), _f("project_id"),
                                                     _f("tool", options=["assistant", "spreadsheet", "document", "design_tool", "manual", "other"]), _f("tool_name"),
                                                     _f("hours", "number"), _f("output"), _s("in_progress", "done", "needs_review", "handed_to_ai"),
                                                     _f("why_outside", options=["tool_lacks_feature", "tool_failed", "faster_elsewhere", "no_tool_yet", "other"]),
                                                     _f("brought_back", options=["no", "yes"]), _f("kaala")]),  # kaala: set by Dhi when the hours are put in Kaala, never typed

    "releases": ("operations", "Release calendar", [_f("product"), _f("project_id"), _f("budget_id"), _f("licence_ids"), _f("narada_work_id"), _f("target_date", "date"), _f("actual_date", "date"), _f("notes", "long"), _f("division"), _f("estimated_date", "date"), _f("hidden"), _s("proposed", APPROVED, "at_risk", "published")]),
    "rnd": ("strategy", "R&D portfolio", [_f("experiment"), _f("hours_limit", "number"), _f("outcome", "long"), _f("business_value", "long"), _s("proposed", APPROVED, "running", "done", "dropped")]),
    "operations_log": ("operations", "Operations log", [_f("entry", "long"), _f("type", options=["progress", "blocker", "intervention"]), _f("person"), _f("date", "date"), _s("open", "closed")]),
    "budgets": ("finance", "Budgets", [_f("item"), _f("month"), _f("amount", "number"), _f("notes", "long"), _s("proposed", APPROVED, "closed")]),
    "finance": ("finance", "Revenue and expenses", [_f("description"), _f("type", options=["revenue", "expense"]), _f("category"), _f("amount", "number"), _f("date", "date"), _f("product")]),
    "metrics": ("intelligence", "Business metrics", [_f("metric"), _f("value", "number"), _f("date", "date"), _f("product"), _f("notes", "long")]),
    "obligations": ("legal", "Compliance obligations", [_f("title"), _f("authority"), _f("applicability", options=["unverified", "applies", "not_applicable"]), _f("due_date", "date"), _f("person"), _f("evidence", "long"), _s("open", "done")]),
    "licences": ("licensing", "Licensing register", [_f("name"), _f("category", options=["software", "language_model", "image_model", "video_model", "audio_model", "extension", "dependency", "asset", "distribution", "training_data"]), _f("licence"), _f("assessment", options=["insufficient_evidence", "recommended", "conditional", "avoid"]), _f("conditions", "long"), _f("evidence", "long"), _s("proposed", APPROVED, "refused")]),
    "funding": ("funding", "Funding opportunities", [_f("opportunity"), _f("organization"), _f("type", options=["grant", "loan", "seed", "incubator", "competition", "partnership"]), _f("eligibility", options=["unverified", "eligible", "not_eligible"]), _f("closes", "date"), _f("url"), _f("notes", "long"), _s("found", "investigating", APPROVED, "applied", "closed")]),
    "maturity": ("company", "Company maturity", [_f("area"), _f("level", options=["1", "2", "3", "4", "5"]), _f("evidence", "long")]),
    "schedules": ("company", "Monitoring schedules", [_f("name"), _f("frequency", options=["daily", "weekly", "monthly", "quarterly", "annually"]), _f("action", options=["remind", "advise", "product_work"]), _f("workflow"), _f("project_id"), _f("business_company_id"), _f("web", options=["no", "yes"]), _f("message", "long"), _s("off", "on")]),
}

# What is about a product and its publishing is Samanvaya's data (master data every app reads through the CLI: `product` and `release`), not Dhi's. Dhi's screens and advisors still read and write
# these kinds through `rows`, `get`, `save` and `record_*`; only where they are kept differs: kind -> Samanvaya table, and the Dhi field that has another column name there.
TABLE = {"portfolio": "products", "products": "product_reports", "releases": "releases"}
RENAME = {"portfolio": {"product": "name"}, "products": {"commit": "commit_sha"}}  # "commit" is an SQL word

_OPEN: dict[Path, sqlite3.Connection] = {}


def root(ctx) -> Path:
    return studio.studio_root(ctx) / "dhi"


def db(ctx) -> sqlite3.Connection:
    path = root(ctx) / "dhi.sqlite"
    if path not in _OPEN:
        path.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(path, timeout=30)  # the bot and the app write at the same time
        c.row_factory = sqlite3.Row
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, updated_at REAL, updated_by TEXT,
                is_deleted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (kind, id));
            CREATE TABLE IF NOT EXISTS audit (n INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, actor TEXT, action TEXT, ref TEXT, detail TEXT);
            CREATE TABLE IF NOT EXISTS links (person TEXT PRIMARY KEY, chat_id TEXT UNIQUE, code TEXT, code_expires REAL);
            CREATE TABLE IF NOT EXISTS outbox (n INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, person TEXT, text TEXT, at REAL, status TEXT NOT NULL DEFAULT 'pending', tries INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS inbox (update_id INTEGER PRIMARY KEY, person TEXT, text TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
            """
        )
        if not c.execute("SELECT 1 FROM kv WHERE k='seeded'").fetchone():
            for i, r in enumerate(policy.rows(studio.studio_db(ctx), "schedule"), 1):  # the schedules are defined in Samanvaya (Policy); all start off: a person turns each one on
                d = r["data"]
                _put(c, "schedules", f"SCH{i:03d}", {"name": r["name"], "frequency": d["frequency"], "action": d["action"], "workflow": d.get("workflow", ""), "project_id": d.get("projectId", ""), "business_company_id": d.get("company", ""), "web": "no", "message": d.get("message", ""), "status": "off"}, "dhi")
            c.execute("INSERT INTO kv VALUES ('seeded', '1')")
        if not c.execute("SELECT 1 FROM kv WHERE k='companies'").fetchone():
            n = 0
            for i, (name, about, lines) in enumerate(_COMPANIES, 1):
                _put(c, "companies", f"CO{i:03d}", {"name": name, "description": about, "domains": [d for _, d in lines], "apps": _APPS.get(f"CO{i:03d}", []), "employees": [], "teams": []}, "dhi")
                for product, domain in lines:
                    n += 1
                    _put(c, "portfolio", f"POR-{n}", {"product": product, "domain": domain, "readiness": "", "remaining_hours": "", "notes": "", "status": "proposed", "company": f"CO{i:03d}"}, "dhi")
            c.execute("INSERT INTO kv VALUES ('companies', '1')")
        for r in c.execute("SELECT id, data FROM records WHERE kind='companies'").fetchall():  # companies made before they had apps
            data = json.loads(r["data"])
            if "apps" not in data:
                c.execute("UPDATE records SET data=? WHERE kind='companies' AND id=?", (json.dumps({**data, "apps": _APPS.get(r["id"], [])}), r["id"]))
        if not c.execute("SELECT 1 FROM kv WHERE k='brand'").fetchone():  # once: companies seeded with the brand written out follow the setting now
            old = {name.replace("{company}", BRAND): name for name, _, _ in _COMPANIES}
            for r in c.execute("SELECT id, data FROM records WHERE kind='companies'").fetchall():
                data = json.loads(r["data"])
                if data["name"] in old:
                    c.execute("UPDATE records SET data=? WHERE kind='companies' AND id=?", (json.dumps({**data, "name": old[data["name"]]}), r["id"]))
            c.execute("INSERT INTO kv VALUES ('brand', '1')")
        if "scope" not in [r["name"] for r in c.execute("PRAGMA table_info(outbox)")]:
            c.execute("ALTER TABLE outbox ADD COLUMN scope TEXT NOT NULL DEFAULT ''")
        c.commit()
        _OPEN[path] = c
    return _OPEN[path]


def home(ctx, kind: str) -> sqlite3.Connection:
    """The database a kind of record lives in: the shared store, or Dhi's own for what is confidential. (What Samanvaya keeps has only its audit here.)"""
    if kind not in records.SHARED or kind in TABLE:
        return db(ctx)
    db(ctx).commit()  # seeds the companies on a new machine, before they are copied over
    return records.connection(ctx)


def _put(c, kind: str, rid: str, data: dict, by: str) -> None:
    c.execute("INSERT INTO records (kind, id, data, updated_at, updated_by) VALUES (?,?,?,?,?) ON CONFLICT(kind, id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at, updated_by=excluded.updated_by, is_deleted=0",
              (kind, rid, json.dumps(data), time.time(), by))


def named(ctx, text: str) -> str:
    return text.replace("{company}", str(ctx.settings.get("company_name") or "").strip() or BRAND)


def _table_put(ctx, kind: str, rid: str, data: dict) -> None:
    sctx = studio.studio_ctx(ctx)
    content = sctx.registry.get(TABLE[kind])
    rename = RENAME.get(kind, {})
    rec = {c: str(next((data[f] for f in (c, *(k for k, v in rename.items() if v == c)) if data.get(f) is not None), "") or "") for c in content.columns}
    studio._store_no_commit(sctx, content, rec | {"id": rid})
    sctx.db.commit()


def _moved(ctx, kind: str) -> None:
    """Once: what an earlier version kept in Dhi's or the shared database goes into Samanvaya's table, and the old rows are retired."""
    c = db(ctx)
    if c.execute("SELECT 1 FROM kv WHERE k=?", (f"moved:{kind}",)).fetchone():
        return
    for old in {id(x): x for x in (c, records.connection(ctx))}.values():
        for r in old.execute("SELECT id, data FROM records WHERE kind=? AND is_deleted=0", (kind,)).fetchall():
            _table_put(ctx, kind, r["id"], json.loads(r["data"]))
        old.execute("UPDATE records SET is_deleted=1 WHERE kind=?", (kind,))
        old.commit()
    c.execute("INSERT INTO kv VALUES (?, '1')", (f"moved:{kind}",))
    c.commit()


def _table_rows(ctx, kind: str) -> list[dict]:
    _moved(ctx, kind)
    sctx = studio.studio_ctx(ctx)
    rename = RENAME.get(kind, {})
    back = {v: k for k, v in rename.items()}
    cols = [c for c in sctx.registry.get(TABLE[kind]).columns if c != "id"]
    return sorted(({"id": r["id"], **{back.get(c, c): str(r[c] or "") for c in cols}} for r in studio._rows(sctx, TABLE[kind])), key=lambda r: r["id"])


def stored(ctx, kind: str) -> list[dict]:
    if kind in TABLE:
        return _table_rows(ctx, kind)
    return [{"id": r["id"], **json.loads(r["data"])} for r in home(ctx, kind).execute("SELECT id, data FROM records WHERE kind=? AND is_deleted=0 ORDER BY id", (kind,))]


def rows(ctx, kind: str) -> list[dict]:
    """The records as read: company names carry the company name of this setup."""
    got = stored(ctx, kind)
    return [{**r, "name": named(ctx, r["name"])} for r in got] if kind == "companies" else got


def get(ctx, kind: str, rid) -> dict:
    row = next((r for r in rows(ctx, kind) if r["id"] == rid), None)
    if not row:
        raise ChakraError("not_found", f"no {kind} record '{rid}'")
    return row


def log(ctx, actor: str, action: str, ref: str, detail: str = "", kind: str = "") -> None:
    home(ctx, kind).execute("INSERT INTO audit (at, actor, action, ref, detail) VALUES (?,?,?,?,?)", (time.time(), actor, action, ref, detail[:2000]))


def save(ctx, kind: str, rid: str, data: dict, actor: str, action: str) -> dict:
    data = {k: v for k, v in data.items() if k != "id"}
    if kind in TABLE:
        _moved(ctx, kind)
        _table_put(ctx, kind, rid, data)
    else:
        _put(home(ctx, kind), kind, rid, data, actor)
    log(ctx, actor, action, f"{kind}/{rid}", json.dumps(data), kind)
    home(ctx, kind).commit()
    return {"id": rid, **data}


def next_id(ctx, kind: str, prefix: str) -> str:
    if kind in TABLE:  # deleted rows stay in the table: an id is never reused
        _moved(ctx, kind)
        sctx = studio.studio_ctx(ctx)
        last = max((int(m.group()) for (i,) in sctx.db.execute(f"SELECT id FROM c_{TABLE[kind]}") if (m := re.search(r"\d+$", str(i)))), default=0)
        return f"{prefix}{last + 1:03d}"
    n = home(ctx, kind).execute("SELECT COUNT(*) FROM records WHERE kind=?", (kind,)).fetchone()[0]  # deleted rows still count: an id is never reused
    return f"{prefix}{n + 1:03d}"


# ---- who is asking
def employees(ctx) -> dict[str, str]:
    """Active people: id -> name."""
    return {r["id"]: r["name"] for r in studio._rows(ctx, "employees") if str(r["status"]).strip().lower() == "active"}


def me(ctx, actor: str) -> list[dict]:
    """The only person any screen is told about: the one signed in. Dhi shows AI employees; people are never listed."""
    return [{"id": i, "name": n} for i, n in employees(ctx).items() if i == actor]


def actor_of(ctx, req: dict, *, human: bool = False) -> str:
    """From an app: an active employee with access to it. Without an app (agent, script, scheduler): 'cli', never for a human-only act."""
    if not req.get("appId"):
        if human:
            raise ChakraError("forbidden", "only a person signed in to Dhi may do this")
        return "cli"
    who = req.get("actorId")
    # Dhi sits with the AI employees in Riddhi (virtual); no other tool there may reach its data
    if req.get("dataSource") == "virtual" and req["appId"] != appfeatures.resolve_app(ctx, {"appName": APP_NAME})["appId"]:
        raise ChakraError("forbidden", "Dhi's data is read in Dhi only")
    if who not in employees(ctx):
        raise ChakraError("forbidden", "an active company employee is required")
    appfeatures.require_user_access(ctx, req, who)
    return who


# ---- companies of the group
def allowed(ctx, actor: str) -> set[str]:
    """Whoever has Dhi sees every company: the data is this machine's, and the permission on Dhi is the only gate."""
    return {c["id"] for c in rows(ctx, "companies")}


def apps_of(ctx, companies) -> set[str]:
    """The apps whose virtual employees and projects belong to these companies."""
    return {a for c in rows(ctx, "companies") if c["id"] in companies for a in c["apps"]}


def scope_of(row: dict) -> list[str]:
    """The companies whose data a row holds. None: it belongs to the whole group."""
    return row.get("scope") or ([row["company"]] if row.get("company") else [])


def company_of(ctx, req: dict, actor: str) -> str:
    company = str(req.get("company") or "")
    if company and company not in allowed(ctx, actor):
        raise ChakraError("forbidden", "you do not have access to this company")
    return company


def visible(ctx, actor: str, kind: str, company: str = "", group: bool = False) -> list[dict]:
    """Rows the actor may see; with `company`, only that company's (and the group's own when `group`)."""
    ok = allowed(ctx, actor)
    return [r for r in rows(ctx, kind) if set(scope_of(r)) <= ok and (not company or company in scope_of(r) or (group and not scope_of(r)))]


def get_for(ctx, actor: str, kind: str, rid) -> dict:
    row = get(ctx, kind, rid)
    if not set(scope_of(row)) <= allowed(ctx, actor):
        raise ChakraError("not_found", f"no {kind} record '{rid}'")
    return row


# ---- registers
def _clean(kind: str, record: dict) -> dict:
    fields = KINDS[kind][2]
    unknown = set(record) - {f["name"] for f in fields} - {"id"}
    if unknown:
        raise ChakraError("validation_failed", f"unknown field(s): {', '.join(sorted(unknown))}")
    out = {}
    for f in fields:
        name = f["name"]
        v = str(record.get(name) if record.get(name) is not None else "").strip()
        if len(v) > MAX_TEXT:
            raise ChakraError("validation_failed", f"{name} is too long")
        if v and f["type"] == "select" and v not in f["options"]:
            raise ChakraError("validation_failed", f"{name} must be one of: {', '.join(f['options'])}")
        try:
            if v and f["type"] == "number":
                float(v)
            if v and f["type"] == "date":
                date.fromisoformat(v)
        except ValueError:
            raise ChakraError("validation_failed", f"{name} is not a valid {f['type']}") from None
        if not v and f["type"] == "select":
            v = f["options"][0]
        out[name] = v
    if not out[fields[0]["name"]]:
        raise ChakraError("validation_failed", f"{fields[0]['name']} is required")
    if kind == "monthly_plans" and sum(float(out[k] or 0) for k in ("product", "rnd", "marketing", "operations")) > 100:
        raise ChakraError("validation_failed", "the allocation is more than 100%")
    return out


def _kind(req: dict) -> str:
    kind = req.get("kind")
    if kind not in KINDS:
        raise ChakraError("invalid_request", "unknown kind")
    return kind


def schema(ctx, req: dict) -> dict:
    actor_of(ctx, req)
    from . import dhiexternal
    kinds = [{"kind": k, "area": a, "label": label, "fields": f} for k, (a, label, f) in KINDS.items()]
    for k in kinds:  # the divisions come from Riddhi; a pick-list, not typed
        if k["kind"] == "external_work":
            k["fields"] = [{**f, "type": "select", "options": ["", *dhiexternal.divisions(ctx)]} if f["name"] == "division" else f for f in k["fields"]]
    return {"kinds": kinds, "people": me(ctx, req.get("actorId", ""))}


def record_list(ctx, req: dict) -> dict:
    actor, kind = actor_of(ctx, req), _kind(req)
    return {"rows": visible(ctx, actor, kind, "" if kind == "schedules" else company_of(ctx, req, actor))}


def record_save(ctx, req: dict) -> dict:
    """`{kind, id?, record}`. A record that is or becomes approved needs a person; so does changing a schedule."""
    kind, rid, record = _kind(req), req.get("id"), req.get("record")
    if not isinstance(record, dict):
        raise ChakraError("invalid_request", "record must be an object")
    who = actor_of(ctx, req)
    old = get_for(ctx, who, kind, rid) if rid else {}
    if not rid and not record.get("person") and any(f["name"] == "person" for f in KINDS[kind][2]):
        record = {**record, "person": employees(ctx).get(who, "")}  # what a person adds is theirs
    if kind == "external_work":  # whose work it was comes from who is signed in, never from what is typed; it cannot be moved to someone else later
        record = {**record, "person": old.get("person") or employees(ctx).get(who, "")}
    data = _clean(kind, {**{f["name"]: old[f["name"]] for f in KINDS[kind][2] if f["name"] in old}, **record})  # last_run and the like are not fields
    if kind == "schedules" and data.get("action") == "product_work" and data.get("status") == "on":
        if not data.get("workflow") or not data.get("project_id") or data.get("web") == "yes":
            raise ChakraError("validation_failed", "Scheduled product work needs an existing studio project and a workflow ID. Its tools come from the approved workflow.")
    human = APPROVED in (old.get("status"), data.get("status")) or kind == "schedules"
    actor = actor_of(ctx, req, human=human)
    if kind == "external_work":
        from . import dhiexternal
        data = dhiexternal.finish(ctx, req, who, data, old)
    company = old.get("company", "") if rid else company_of(ctx, req, actor)
    if company and kind != "schedules":  # a record stays with the company it was made in
        data["company"] = company
    rid = rid or next_id(ctx, kind, kind[:3].upper())
    if kind == "schedules" and old.get("last_run"):
        data["last_run"] = old["last_run"]
    return {"row": save(ctx, kind, rid, data, actor, "save")}


def record_delete(ctx, req: dict) -> dict:
    kind = _kind(req)
    old = get_for(ctx, actor_of(ctx, req), kind, req.get("id"))
    actor = actor_of(ctx, req, human=old.get("status") == APPROVED or kind == "schedules")
    if kind in TABLE:
        sctx = studio.studio_ctx(ctx)
        sctx.db.execute(f"UPDATE c_{TABLE[kind]} SET is_deleted=1, is_dirty=1 WHERE id=?", (old["id"],))
        sctx.db.commit()
    else:
        home(ctx, kind).execute("UPDATE records SET is_deleted=1 WHERE kind=? AND id=?", (kind, old["id"]))
    log(ctx, actor, "delete", f"{kind}/{old['id']}", kind=kind)
    home(ctx, kind).commit()
    return {"deleted": True}


# ---- recommendations: research, analysis, independent review, recommendation, human decision, outcome
_PARTS = ("title", "summary", "evidence", "assumptions", "alternatives", "risks")


def _text(req: dict, key: str, required: bool = False) -> str:
    return studio._t(req, key, required=required, limit=MAX_TEXT)


def propose(ctx, req: dict, *, advisor: str = "", scope: list[str] | None = None) -> dict:
    actor = actor_of(ctx, req)
    if scope is None:
        scope = [c] if (c := company_of(ctx, req, actor)) else []
    data = {k: _text(req, k, required=k in ("title", "summary")) for k in _PARTS}
    data |= {"decision_maker": _text(req, "decisionMaker"), "advisor": advisor, "status": "proposed", "review": "", "decided_by": "", "decision_note": "", "outcome": "", "at": time.strftime("%Y-%m-%d"), "scope": scope}
    row = save(ctx, "recommendations", next_id(ctx, "recommendations", "REC"), data, advisor or actor, "propose")
    notify_all(ctx, f"rec:{row['id']}", f"{advisor or employees(ctx).get(actor, actor)} recommends {row['id']}: {row['title']}\n\n{row['summary'][:1500]}\n\nA person decides it in Dhi.", scope)
    return {"recommendation": row}


def recommendation_list(ctx, req: dict) -> dict:
    actor = actor_of(ctx, req)
    return {"recommendations": visible(ctx, actor, "recommendations", company_of(ctx, req, actor))[::-1]}


def decide(ctx, req: dict) -> dict:
    """`{id, decision, note?}`: a person only."""
    return {"recommendation": decide_as(ctx, actor_of(ctx, req, human=True), req.get("id"), req.get("decision"), _text(req, "note"))}


def decide_as(ctx, actor: str, rid, decision, note: str) -> dict:
    if decision not in DECISIONS:
        raise ChakraError("validation_failed", f"decision must be one of: {', '.join(DECISIONS)}")
    rec = get_for(ctx, actor, "recommendations", rid)
    if rec["status"] not in ("proposed", "deferred"):
        raise ChakraError("validation_failed", f"{rid} is already {rec['status']}")
    if rec["decision_maker"] and rec["decision_maker"] != actor:
        raise ChakraError("forbidden", f"{rid} is for another person to decide")
    if decision == "modified" and not note:
        raise ChakraError("validation_failed", "say what was modified")
    return save(ctx, "recommendations", rid, {**rec, "status": decision, "decided_by": actor, "decision_note": note}, actor, f"decide:{decision}")


def outcome(ctx, req: dict) -> dict:
    actor = actor_of(ctx, req, human=True)
    rec = get_for(ctx, actor, "recommendations", req.get("id"))
    if rec["status"] not in ("approved", "modified"):
        raise ChakraError("validation_failed", "only an approved recommendation has an outcome")
    return {"recommendation": save(ctx, "recommendations", rec["id"], {**rec, "outcome": _text(req, "outcome", required=True)}, actor, "outcome")}


def delegate(ctx, req: dict) -> dict:
    """`{id, projectId}`: put approved work in an AI-employee project's backlog (Dharma runs it from there)."""
    actor = actor_of(ctx, req, human=True)
    rec = get_for(ctx, actor, "recommendations", req.get("id"))
    if rec["status"] not in ("approved", "modified"):
        raise ChakraError("validation_failed", "only approved work is delegated")
    objective = f"{rec['summary']}\n\nDecision: {rec['decision_note'] or rec['status']}"[:4000]
    made = studio.scoped(studioprojects.task_add)(ctx, {"projectId": _text(req, "projectId", required=True), "record": {"title": rec["title"][:200], "objective": objective}})
    log(ctx, actor, "delegate", f"recommendations/{rec['id']}", str(req["projectId"]))
    db(ctx).commit()
    return {"delegated": made}


# ---- what the virtual employees are given (dhipeople.py runs them)
def work_progress(ctx, apps: set[str] | None = None, *, companies: set[str] | None = None, actor: str = "cli") -> list[dict]:
    """Observe the AI-employee projects: task counts by status. `apps`: only projects of those apps' divisions."""
    sdb = studio.studio_db(ctx)
    app_of = {d["id"]: d["app"] for d in studio._rows(studio.studio_ctx(ctx), "divisions")}
    owners = {}
    if companies is not None:
        records = db(ctx).execute("""SELECT data FROM records WHERE kind='product_dispatches' AND is_deleted=0
            AND json_extract(data,'$.operation')='project-start' ORDER BY updated_at,id""")
        owners = {row["project_id"]: row for row in (json.loads(r["data"]) for r in records)}
    permitted = allowed(ctx, actor) if companies is not None else set()
    out = []
    for p in sdb.execute("SELECT id, name, division_id FROM c_studio_projects WHERE is_deleted=0").fetchall():
        if receipt := owners.get(p["id"]):
            if receipt["company"] not in companies or not set(receipt["scope"]) <= permitted:
                continue
        elif apps is not None and app_of.get(p["division_id"]) not in apps:
            continue
        counts: dict[str, int] = {}
        for r in sdb.execute("SELECT data FROM project_rows WHERE project_id=? AND tab IN ('Backlog','Archive') AND is_deleted=0", (p["id"],)):
            status = json.loads(r["data"]).get("status") or "todo"
            counts[status] = counts.get(status, 0) + 1
        out.append({"id": p["id"], "name": p["name"], "tasks": counts})
    return out


def _snapshot(ctx, areas: set[str], companies: set[str]) -> str:
    """Only the areas this advisor may read, of these companies and the group; each record names its company."""
    names = {c["id"]: c["name"] for c in rows(ctx, "companies")}
    mine = lambda kind: [{**r, "company": names.get(r.get("company"), "group")} for r in rows(ctx, kind) if set(scope_of(r)) <= companies]  # noqa: E731
    parts = [f"## Companies\n{json.dumps([{k: c[k] for k in ('name', 'description', 'domains')} for c in rows(ctx, 'companies') if c['id'] in companies])}"]
    parts += [f"## {label}\n{json.dumps(data[-40:], ensure_ascii=False)}" for k, (a, label, _) in KINDS.items()
              if a in areas and k != "schedules" and (data := mine(k))]
    if "operations" in areas:
        parts.append(f"## AI employee projects\n{json.dumps(work_progress(ctx, apps_of(ctx, companies), companies=companies))}")
    if recs := [{k: r[k] for k in ("id", "title", "status", "outcome")} for r in mine("recommendations")[-20:]]:
        parts.append(f"## Earlier recommendations\n{json.dumps(recs)}")
    return "\n\n".join(parts)[:60000]


def _parse(answer: str) -> dict:
    m = re.search(r"\{.*\}", answer, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    flat = lambda v: "\n".join(f"- {x}" for x in v) if isinstance(v, list) else str(v or "")  # noqa: E731
    return {k: flat(data.get(k))[:MAX_TEXT] for k in _PARTS}


# ---- notifications: queued here, sent by dhitelegram
MAIL = "mail:"  # kv `mail:<person>`: they want mail too; an outbox row for `mail:<person>` goes by mail


def mailed(ctx) -> set[str]:
    return {r["k"][len(MAIL):] for r in db(ctx).execute("SELECT k FROM kv WHERE k LIKE 'mail:%'")}


def linked(ctx) -> set[str]:
    return {r["person"] for r in db(ctx).execute("SELECT person FROM links WHERE chat_id IS NOT NULL")}


def say(ctx, event: str, **kw) -> str:
    """The text of one of Dhi's messages: a `notice` row of Samanvaya's Policy named `event`, filled with the values."""
    row = next((r for r in policy.rows(studio.studio_db(ctx), "notice") if r["name"] == event), None)
    if not row:
        raise ChakraError("not_found", f"Samanvaya has no '{event}' message (Policy, kind notice)")
    return row["data"]["text"].format(**kw)


def notify(ctx, person: str, text: str, key: str | None = None, scope=()) -> None:
    """Queue one message for one person: Telegram, and mail if they asked. `key` makes it go out once however often it is asked for."""
    by_mail = person in mailed(ctx)
    to = [(person, key)] if person in linked(ctx) or not by_mail else []
    if by_mail:
        to.append((MAIL + person, f"{key}:mail" if key else None))
    for who, once in to:
        db(ctx).execute("INSERT OR IGNORE INTO outbox (key, person, text, at, scope) VALUES (?,?,?,?,?)", (once, who, text[:4000], time.time(), ",".join(sorted(scope))))
    db(ctx).commit()


def notify_all(ctx, key: str, text: str, scope=()) -> int:
    """Everyone who linked Telegram or asked for mail."""
    people = sorted(linked(ctx) | mailed(ctx))
    for person in people:
        notify(ctx, person, text, f"{key}:{person}", scope)
    return len(people)


# ---- views
def dashboard(ctx, req: dict) -> dict:
    actor = actor_of(ctx, req)
    company = company_of(ctx, req, actor)
    mine = lambda kind: visible(ctx, actor, kind, company, group=True)  # noqa: E731
    today = date.today()
    soon = lambda kind, field, done: sorted((r for r in mine(kind) if r.get(field) and r["status"] not in done  # noqa: E731
                                             and (date.fromisoformat(r[field]) - today).days <= 30), key=lambda r: r[field])
    total = lambda t: sum(float(r["amount"] or 0) for r in mine("finance") if r["type"] == t)  # noqa: E731
    return {
        "pending": [r for r in mine("recommendations") if r["status"] == "proposed"][::-1],
        "objectives": [r for r in mine("objectives") if r["status"] not in ("achieved", "missed")],
        "releases": soon("releases", "target_date", ("published",)),
        "obligations": soon("obligations", "due_date", ("done",)),
        "blockers": [r for r in mine("operations_log") if r["type"] == "blocker" and r["status"] == "open"],
        "maturity": mine("maturity"),
        "revenue": total("revenue"), "expense": total("expense"),
        "projects": work_progress(ctx, apps_of(ctx, {company}) if company else None, companies={company} if company else None, actor=actor),
    }


def audit_list(ctx, req: dict) -> dict:
    actor_of(ctx, req)
    return {"entries": [dict(r) for r in db(ctx).execute("SELECT at, actor, action, ref FROM audit ORDER BY n DESC LIMIT 200")]}


def sheets_push(ctx, req: dict) -> dict:
    """Mirror the registers to Google Sheets, one way. `dhi_workbooks` maps an area (or 'default') to a spreadsheet id shared with the service account."""
    actor = actor_of(ctx, req)
    books = ctx.settings.get("dhi_workbooks")
    books = json.loads(books) if isinstance(books, str) and books else books
    if not isinstance(books, dict) or not books:
        raise ChakraError("validation_failed", "no workbook is set for Dhi")
    names = {c["id"]: c["name"] for c in rows(ctx, "companies")}
    tables = [(a, label, k, [f["name"] for f in fields]) for k, (a, label, fields) in KINDS.items() if k != "schedules"]
    tables.append(("governance", "Recommendations", "recommendations", [*_PARTS, "advisor", "status", "decided_by", "decision_note", "review", "outcome", "at"]))
    pushed = []
    for area, label, kind, cols in tables:
        sid = books.get(area) or books.get("default")
        if not sid:
            continue
        header = ["id", "company", *cols]
        ctx.sheets.ensure_tab(sid, label, header)
        ctx.sheets.delete_rows(sid, label, list(range(1, len(ctx.sheets.read(sid, label)))))
        ctx.sheets.append_rows(sid, label, [[str(v) for v in (r["id"], ", ".join(names.get(c, c) for c in scope_of(r)), *(r.get(c, "") for c in cols))] for r in rows(ctx, kind)])
        pushed.append(label)
    log(ctx, actor, "sheets-push", ",".join(pushed))
    db(ctx).commit()
    return {"pushed": pushed}


COMMANDS = {
    ("dhi", "schema"): schema, ("dhi", "dashboard"): dashboard, ("dhi", "audit-list"): audit_list, ("dhi", "sheets-push"): sheets_push,
    ("dhi", "record-list"): record_list, ("dhi", "record-save"): record_save, ("dhi", "record-delete"): record_delete,
    ("dhi", "propose"): propose, ("dhi", "recommendation-list"): recommendation_list, ("dhi", "decide"): decide,
    ("dhi", "outcome"): outcome, ("dhi", "delegate"): delegate,
}
