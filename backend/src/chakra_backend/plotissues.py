"""The issue registry of a v2 plot project (spec `plot-v2-issue-registry`): one record for each thing found wrong, whoever found it.

It lives in the project's `graph.sqlite` (the same file as the graph and the ledger), so an issue, the version it was found in and the section it names are one transaction apart, and a rename of the
graph file moves them together. A finding from an analyzer, a QA sign-off or an audit report is added through an adapter; findings with the same fingerprint (rule, entity, field and normalized text)
merge into one issue that keeps every reporter and every piece of evidence. The gate of a stage is computed from the open issues, never from how many rounds were run.
"""
from __future__ import annotations

import json
import re
import time
from hashlib import sha256
from pathlib import Path

from . import plotgraph, plotsettings, records, studioprojects
from .errors import ChakraError

SEVERITIES = ("critical", "high", "medium", "low", "preference")
STATUSES = ("proposed", "confirmed", "assigned", "patch_proposed", "verification_pending", "resolved", "deferred", "accepted_by_owner", "rejected", "reopened", "carried")
OPEN = ("proposed", "confirmed", "assigned", "patch_proposed", "verification_pending", "reopened")
CLASSES = ("extraction_error", "invalid_reference", "missing_knowledge", "creative_inconsistency", "optional_improvement")
# who may move an issue to which status; a status not listed here is reached only by the code that owns it (patch, verification)
MOVES = {"proposed": ("confirmed", "rejected", "deferred"), "confirmed": ("assigned", "deferred", "rejected", "accepted_by_owner"), "assigned": ("patch_proposed", "confirmed", "deferred"),
         "patch_proposed": ("verification_pending", "reopened"), "verification_pending": ("resolved", "reopened"), "resolved": ("reopened",), "deferred": ("confirmed", "accepted_by_owner", "rejected"),
         "accepted_by_owner": ("reopened",), "rejected": ("reopened",), "carried": ("reopened", "accepted_by_owner", "rejected", "confirmed"), "reopened": ("assigned", "deferred", "accepted_by_owner", "rejected", "confirmed")}
SCHEMA = """
CREATE TABLE IF NOT EXISTS issue (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE, version INTEGER NOT NULL DEFAULT 0, stage TEXT NOT NULL, domain TEXT NOT NULL DEFAULT '',
    rule TEXT NOT NULL DEFAULT '', entity TEXT NOT NULL DEFAULT '', field TEXT NOT NULL DEFAULT '', affected TEXT NOT NULL DEFAULT '[]', evidence TEXT NOT NULL DEFAULT '[]',
    reporters TEXT NOT NULL DEFAULT '[]', severity TEXT NOT NULL, action TEXT NOT NULL DEFAULT '', assignee TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, scope TEXT NOT NULL DEFAULT '{}',
    depends TEXT NOT NULL DEFAULT '[]', verification TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '', resolved_in INTEGER NOT NULL DEFAULT 0, cls TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '', checkpoint TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS issue_stage ON issue (stage, status);
CREATE TABLE IF NOT EXISTS counter (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '', source TEXT NOT NULL, ref TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL, n INTEGER NOT NULL, note TEXT NOT NULL DEFAULT '');
"""
WORDS = {"critical": "critical", "blocker": "critical", "blocking": "critical", "severe": "critical", "high": "high", "major": "high", "error": "high", "medium": "medium", "moderate": "medium",
         "warning": "medium", "low": "low", "minor": "low", "preference": "preference", "style": "preference", "nit": "preference", "suggestion": "preference"}
RULE_CLASS = {"unknown-reference": "invalid_reference", "no-order": "missing_knowledge", "no-hook": "missing_knowledge", "no-cause": "missing_knowledge", "domain-empty": "missing_knowledge",
              "cause-cycle": "creative_inconsistency", "effect-before-cause": "creative_inconsistency", "two-places-at-once": "creative_inconsistency", "reveal-before-clue": "creative_inconsistency",
              "unpaid-setup": "creative_inconsistency", "reveal-without-clue": "creative_inconsistency", "clue-unrevealed": "optional_improvement", "discovered-before-presented": "creative_inconsistency", "reveal-learned-before-clues": "creative_inconsistency", "character-never-acts": "creative_inconsistency", "question-never-answered": "optional_improvement"}


def db_of(folder: Path):
    db = plotgraph.open_db(folder)
    db.executescript(SCHEMA)
    return db


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))[:300]


def fingerprint(rule: str, entity: str, field: str, context: str = "") -> str:
    return sha256("|".join([rule, entity, field, _norm(context)]).encode("utf-8")).hexdigest()[:20]


def severity_of(word: str, default: str = "medium") -> str:
    w = str(word or "").strip().lower()
    return w if w in SEVERITIES else WORDS.get(w, default)


def _next_id(db) -> str:
    return f"ISS-{(db.execute('SELECT COUNT(*) FROM issue').fetchone()[0] + 1):03d}"


def _json(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def _row(r) -> dict:
    return {**dict(r), **{k: json.loads(r[k]) for k in ("affected", "evidence", "reporters", "scope", "depends")}}


def locate(db, entity: str) -> dict:
    """The artifact section a node came from (its newest ledger row), so a patch can be scoped to it. Empty when the entity is not a node."""
    r = db.execute("SELECT artifact, section_id, section_hash, evidence FROM ledger WHERE target_type='node' AND target_id=? ORDER BY version DESC, id DESC LIMIT 1", (entity,)).fetchone()
    return {"artifact": r["artifact"], "section": r["section_id"], "baseHash": r["section_hash"], "evidence": r["evidence"]} if r else {}


def add(db, *, stage: str, severity: str, text: str, reporter: dict, rule: str = "", entity: str = "", field: str = "", domain: str = "", affected: list[str] | None = None,
        evidence: list | None = None, action: str = "", verification: str = "", version: int = 0, cls: str = "", status: str = "proposed") -> dict:
    """A finding becomes an issue, or joins the issue with the same fingerprint (every reporter and every piece of evidence is kept). A resolved issue found again is reopened."""
    fp = fingerprint(rule, entity, field, "" if rule else text)
    row = db.execute("SELECT * FROM issue WHERE fingerprint=?", (fp,)).fetchone()
    with db:
        if row:
            reps = json.loads(row["reporters"])
            if reporter not in reps:
                reps.append(reporter)
            ev = json.loads(row["evidence"]) + [x for x in (evidence or []) if x not in json.loads(row["evidence"])]
            aff = sorted({*json.loads(row["affected"]), *(affected or [])})
            sev = min(severity, row["severity"], key=SEVERITIES.index)  # the more serious word stands
            st = "reopened" if row["status"] in ("resolved", "rejected") and reporter.get("source") != "analysis-clear" else row["status"]
            db.execute("UPDATE issue SET reporters=?, evidence=?, affected=?, severity=?, status=?, updated=? WHERE id=?", (_json(reps), _json(ev), _json(aff), sev, st, _now(), row["id"]))
            return {"id": row["id"], "merged": True, "status": st}
        iid = _next_id(db)
        sc = locate(db, entity) if entity else {}
        db.execute("INSERT INTO issue (id, fingerprint, version, stage, domain, rule, entity, field, affected, evidence, reporters, severity, action, status, scope, verification, cls, text, created, updated) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (iid, fp, version, stage, domain, rule, entity, field, _json(sorted(set(affected or ([entity] if entity else [])))), _json(evidence or []),
                                                                         _json([reporter]), severity, action[:700], status, _json(sc), verification[:300], cls, text[:900], _now(), _now()))
    return {"id": iid, "merged": False, "status": status}


def classify(rule: str, severity: str, text: str = "") -> str:
    code = rule.split(":", 1)[-1] if rule else ""
    if code in RULE_CLASS:
        return RULE_CLASS[code]
    return "optional_improvement" if severity in ("low", "preference") else "creative_inconsistency"


def _park(db, iid: str, severity: str) -> None:
    """Low and preference findings are recorded and parked: low on the improvement list, a preference never rewritten."""
    if severity in ("low", "preference"):
        with db:
            db.execute("UPDATE issue SET status='deferred', checkpoint=?, updated=? WHERE id=? AND status='proposed'", ("improvement list" if severity == "low" else "preference: not rewritten", _now(), iid))


# ---- adapters: what each producer hands over becomes issues
def from_review(ctx, p, stage: str, source: str, problems: list[dict], ref: str = "") -> int:
    """QA sign-off or audit problems (`{taskId, what, fix, severity}`), as the legacy producers give them."""
    db = db_of(plotgraph.folder_of(ctx, p.id))
    n = 0
    for x in problems:
        if not isinstance(x, dict) or not str(x.get("what", "")).strip():
            continue
        sev = severity_of(x.get("severity"))
        ent = str(x.get("entity") or x.get("taskId") or "")
        out = add(db, stage=stage, severity=sev, text=str(x["what"]), action=str(x.get("fix", "")), entity=ent, reporter={"source": source, "ref": ref, "at": _now()},
                  cls=classify("", sev), domain=str(x.get("domain", "")))
        _park(db, out["id"], sev)
        n += 1
    return n


def from_analysis(ctx, p, stage: str, version: int, findings: list[dict]) -> dict:
    """Analyzer findings that are not deferred. An analyzer error is a high issue, a warning a medium one. An open rule issue that no analyzer reports any more is resolved."""
    db = db_of(plotgraph.folder_of(ctx, p.id))
    seen, new = set(), 0
    for f in findings:
        if f["severity"] == "deferred":
            continue
        rule = f"{f['analyzer']}:{f['code']}"
        ent = f["ids"][0] if f["ids"] else ""
        sev = "high" if f["severity"] == "error" else "medium"
        fp = fingerprint(rule, ent, f.get("field", ""))
        seen.add(fp)
        got = add(db, stage=stage, severity=sev, text=f["message"], rule=rule, entity=ent, field=f.get("field", ""), domain=(f.get("domains") or [""])[0], affected=f["ids"],
                  evidence=[{"analyzer": f["analyzer"], "revision": f.get("revision"), "version": version}], reporter={"source": "analysis", "ref": f["analyzer"], "at": _now()}, version=version,
                  cls=classify(rule, sev), status="confirmed", action="fix the source section", verification=f"{f['analyzer']} no longer reports it")
        new += not got["merged"]
    cleared = 0
    with db:
        for r in db.execute("SELECT id, fingerprint FROM issue WHERE rule!='' AND stage=? AND status IN (?,?,?,?,?,?)", (stage, *OPEN)).fetchall():
            if r["fingerprint"] not in seen:
                db.execute("UPDATE issue SET status='resolved', resolved_in=?, result=?, updated=? WHERE id=?", (version, "the analyzer no longer reports it", _now(), r["id"]))
                cleared += 1
    return {"new": new, "resolved": cleared}


FINDING_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": ["findings", "summary"], "properties": {"summary": {"type": "string"}, "findings": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["id", "category", "severity", "entities", "evidence", "rationale", "action", "verification"], "properties": {
        "id": {"type": "string"}, "category": {"type": "string"}, "severity": {"type": "string", "enum": list(SEVERITIES)},
        "entities": {"type": "array", "items": {"type": "string"}}, "fields": {"type": "array", "items": {"type": "string"}},
        "evidence": {"type": "array", "items": {"type": "string"}}, "rationale": {"type": "string"}, "action": {"type": "string"}, "verification": {"type": "string"}}}}}})


def from_report(ctx, p, stage: str, report: dict, ref: str, version: int = 0, source: str = "audit", meta: dict | None = None) -> int:
    """One consolidated report (an audit, or a semantic review with `source="semantic"` and `meta` saying what it compared, with which harness and model): each finding names its entities, evidence, rationale, action and the verification it needs."""
    db = db_of(plotgraph.folder_of(ctx, p.id))
    n = 0
    for f in report.get("findings", []):
        sev = severity_of(f.get("severity"))
        ents = [str(x) for x in f.get("entities", [])]
        out = add(db, stage=stage, severity=sev, text=f"{f.get('category', '')}: {f.get('rationale', '')}", entity=ents[0] if ents else "", field=(f.get("fields") or [""])[0], affected=ents,
                  evidence=[str(x) for x in f.get("evidence", [])], action=str(f.get("action", "")), verification=str(f.get("verification", "")), version=version, domain=str(f.get("category", ""))[:40],
                  reporter={"source": source, "ref": ref, "findingId": str(f.get("id", "")), "at": _now(), **(meta or {})}, cls=classify("", sev))
        _park(db, out["id"], sev)
        n += 1
    return n


# ---- status
def set_status(db, iid: str, status: str, by: str = "code", note: str = "") -> dict:
    r = db.execute("SELECT * FROM issue WHERE id=?", (iid,)).fetchone()
    if not r:
        raise ChakraError("not_found", f"no issue {iid}")
    if status not in STATUSES or status not in MOVES.get(r["status"], ()):
        raise ChakraError("validation_failed", f"an issue that is {r['status']} cannot become {status}")
    if status == "accepted_by_owner" and (r["cls"] == "extraction_error" or r["domain"] == "storage"):
        raise ChakraError("forbidden", "an owner exception cannot waive corrupted storage or malformed mandatory data: it is recovered first")
    with db:
        db.execute("UPDATE issue SET status=?, result=CASE WHEN ?!='' THEN ? ELSE result END, updated=? WHERE id=?", (status, note, f"{by}: {note}"[:400], _now(), iid))
    return {"id": iid, "status": status}


def of(db, stage: str = "", status: tuple[str, ...] = ()) -> list[dict]:
    q, a = "SELECT * FROM issue WHERE 1=1", []
    if stage:
        q, a = q + " AND stage=?", [*a, stage]
    if status:
        q, a = q + f" AND status IN ({','.join('?' * len(status))})", [*a, *status]
    return [_row(r) for r in db.execute(q + " ORDER BY id", a)]


def to_correct(ctx, p, stage: str) -> list[dict]:
    """The open issues a correction sprint should work: confirmed, proposed or reopened, of a severity the project corrects (settings `correctSeverities`, default critical, high, medium)."""
    cfg = plotsettings.get(ctx, p.id) or {}
    sev = tuple(cfg.get("correctSeverities", ("critical", "high", "medium")))
    return [x for x in of(db_of(plotgraph.folder_of(ctx, p.id)), stage, ("proposed", "confirmed", "reopened")) if x["severity"] in sev
            and not (x["status"] == "proposed" and x["reporters"] and all(r.get("source") == "semantic" for r in x["reporters"]))]


def gate(ctx, p, stage: str) -> dict:
    """passed, passed_with_warnings, blocked or accepted_exception, from the open issues alone. A blocking issue left after the correction budget stays blocked: it never passes by round count."""
    rows = of(db_of(plotgraph.folder_of(ctx, p.id)), stage)
    open_ = [x for x in rows if x["status"] in OPEN]
    lone = lambda x: x["status"] == "proposed" and bool(x["reporters"]) and all(r.get("source") == "semantic" for r in x["reporters"])  # noqa: E731  a model's reading alone never blocks a stage
    blocking = [x["id"] for x in open_ if x["severity"] in ("critical", "high") and not lone(x)]
    warn = [x["id"] for x in rows if (x["status"] in OPEN and (x["severity"] not in ("critical", "high") or lone(x))) or x["status"] in ("deferred", "carried")]
    excepted = [x["id"] for x in rows if x["status"] == "accepted_by_owner"]
    state = "blocked" if blocking else "passed_with_warnings" if warn else "accepted_exception" if excepted else "passed"
    return {"stage": stage, "state": state, "blocking": blocking, "warnings": warn, "exceptions": excepted, "open": len(open_)}


# ---- the shape the correction sprint reads
def pending(ctx, p, stage: str) -> list[dict]:
    return [{"id": x["id"], "stage": x["stage"], "source": x["reporters"][0]["source"] if x["reporters"] else "", "taskId": "" if re.fullmatch(r"[A-Z]+-\d{3}", x["entity"]) else x["entity"],
             "entity": x["entity"], "what": x["text"], "fix": x["action"], "severity": x["severity"], "scope": x["scope"], "cls": x["cls"], "rule": x["rule"]} for x in to_correct(ctx, p, stage)]


# ---- commands
def _folder(ctx, req: dict) -> Path:
    return plotgraph._folder(ctx, req)


def list_cmd(ctx, req: dict) -> dict:
    return {"issues": of(db_of(_folder(ctx, req)), str(req.get("stage") or ""), tuple(req.get("status") or ()))}


def update_cmd(ctx, req: dict) -> dict:
    """`{projectId, issue, status, note?}`: the owner (or a reviewer) moves an issue; the allowed moves are in `MOVES`. An accepted exception needs a reason."""
    db = db_of(_folder(ctx, req))
    status = records.text(req, "status", required=True)
    if status == "accepted_by_owner" and not str(req.get("note", "")).strip():
        raise ChakraError("validation_failed", "an accepted exception needs a reason")
    return set_status(db, records.text(req, "issue", required=True), status, str(req.get("actorId") or "owner"), str(req.get("note") or ""))


def merge_cmd(ctx, req: dict) -> dict:
    """`{projectId, issue, into}`: a reviewer decides two differently worded findings are one; reporters and evidence move to `into`, the other is rejected."""
    db = db_of(_folder(ctx, req))
    a, b = records.text(req, "issue", required=True), records.text(req, "into", required=True)
    x, y = (db.execute("SELECT * FROM issue WHERE id=?", (i,)).fetchone() for i in (a, b))
    if not x or not y or a == b:
        raise ChakraError("not_found", "give two different issues")
    with db:
        db.execute("UPDATE issue SET reporters=?, evidence=?, affected=?, updated=? WHERE id=?", (_json(json.loads(y["reporters"]) + json.loads(x["reporters"])), _json(json.loads(y["evidence"]) + json.loads(x["evidence"])),
                                                                                                _json(sorted({*json.loads(y["affected"]), *json.loads(x["affected"])})), _now(), b))
        db.execute("UPDATE issue SET status='rejected', result=?, updated=? WHERE id=?", (f"merged into {b}", _now(), a))
    return {"merged": a, "into": b}


def gate_cmd(ctx, req: dict) -> dict:
    p = studioprojects._p(ctx, req, write=False)
    return gate(ctx, p, records.text(req, "stage", required=True))




# ---- counters: what a semantic review got wrong or could not pin down, kept so the owner can decide on an index later (spec `plot-v2-semantic-review`)
def count(db, kind: str, n: int, *, source: str = "semantic", stage: str = "", ref: str = "", note: str = "") -> None:
    if n:
        with db:
            db.execute("INSERT INTO counter (at, stage, source, ref, kind, n, note) VALUES (?,?,?,?,?,?,?)", (_now(), stage, source, ref, kind, int(n), note[:200]))


def check_report(db, g, stage: str, report: dict, ref: str) -> dict:
    """Count, without changing the report: an entity a finding names that is no node id (`unsupported`), one found only by an old name (`alias`), one two nodes answer to (`ambiguous`), a finding that
    names no entity or cites no evidence (`unsupported`), and the analyzer issues of the stage the review never mentioned (`unmentioned`: a proxy for a missed inconsistency, not a measurement of one)."""
    out = {"unsupported": 0, "alias": 0, "ambiguous": 0, "unmentioned": 0}
    named: set[str] = set()
    for f in report.get("findings", []):
        ents = [str(x) for x in f.get("entities", [])]
        bad = not ents or not f.get("evidence")  # one unsupported count for a finding, however many ways it is unsupported
        for e in ents:
            if e in g:
                named.add(e)
                continue
            hits = {r["node_id"] for r in db.execute("SELECT node_id FROM alias WHERE key=? OR title=?", (e, e))}
            if len(hits) > 1:
                out["ambiguous"] += 1
            elif hits:
                out["alias"] += 1
                named |= hits
            else:
                bad = True
        out["unsupported"] += bad
    mine = [x for x in of(db, stage, OPEN) if any(r.get("source") == "analysis" for r in x["reporters"]) and x["entity"]]
    out["unmentioned"] = sum(1 for x in mine if x["entity"] not in named)
    for k, n in out.items():
        count(db, k, n, stage=stage, ref=ref)
    return out


def counters_cmd(ctx, req: dict) -> dict:
    """`{projectId, stage?}`: the totals of each counter, and the semantic runs behind them."""
    db = db_of(_folder(ctx, req))
    where, a = ("WHERE stage=?", (str(req["stage"]),)) if req.get("stage") else ("", ())
    return {"totals": {r["kind"]: r["n"] for r in db.execute(f"SELECT kind, SUM(n) n FROM counter {where} GROUP BY kind", a)},
            "recent": [dict(r) for r in db.execute(f"SELECT at, stage, source, ref, kind, n, note FROM counter {where} ORDER BY id DESC LIMIT 30", a)]}




# ---- no sign-off: code moves a stage on, and says what it carried
def carry(ctx, p, stage: str, reason: str) -> list[str]:
    """After the correction rounds, or when what is open is something no correction sprint can work: every open issue of the stage is marked `carried` with the reason, so the stage can be accepted by code.
    A carried issue stays in the registry (a warning on the gate, listed by `chakra ask plot issues`, given to the next stage's lead) and can be reopened or accepted by the owner later; nothing waits for that."""
    db = db_of(plotgraph.folder_of(ctx, p.id))
    ids = [x["id"] for x in of(db, stage, OPEN)]
    with db:
        for i in ids:
            db.execute("UPDATE issue SET status='carried', result=?, updated=? WHERE id=?", (reason[:300], _now(), i))
    return ids


def triage(ctx, p, stage: str) -> int:
    """A semantic finding only a model reported is confirmed by code when it can be checked: it names at least one node of the candidate, every node it names exists, and it cites evidence. Others stay
    proposals (a warning). This is what takes the place of a person confirming them."""
    db = db_of(plotgraph.folder_of(ctx, p.id))
    g, _ = plotgraph.load_latest(plotgraph.folder_of(ctx, p.id))
    n = 0
    for x in of(db, stage, ("proposed",)):
        if x["reporters"] and all(r.get("source") == "semantic" for r in x["reporters"]) and x["affected"] and all(a in g for a in x["affected"]) and x["evidence"]:
            with db:
                db.execute("UPDATE issue SET status='confirmed', result=?, updated=? WHERE id=?", ("confirmed by code: its nodes exist and it cites evidence", _now(), x["id"]))
            n += 1
    return n


COMMANDS = {("studio", "plot2-issues"): list_cmd, ("studio", "plot2-issue-update"): update_cmd, ("studio", "plot2-issue-merge"): merge_cmd, ("studio", "plot2-gate"): gate_cmd, ("studio", "plot2-counters"): counters_cmd}
