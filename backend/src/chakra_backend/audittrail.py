"""The audit trail of a generated text (a report): who wrote it, and every audit and code check after that, each with the harness, the model and the time.

Only the latest text of a report is kept. Each time an audit changes it the text gets the next revision (r1 written, r2 first audit with fixes, r3 second ...); an
audit that finds nothing to change leaves the revision as it is and only adds its stamp. The older texts are not kept, so each stamp keeps what survives of them: who,
when, what was found and fixed, and the hash of the text it produced. The same trail is rendered as a Markdown block (`audit-trail`) that apps put above the report,
so Copy and Download carry it.
"""
from __future__ import annotations

import hashlib
import re
import time

from . import studioprojects
from .errors import ChakraError

KINDS = ("written", "audited", "checks")
_TABLE = """CREATE TABLE IF NOT EXISTS artifact_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL, path TEXT NOT NULL, revision INTEGER NOT NULL, read_revision INTEGER, kind TEXT NOT NULL,
    harness TEXT NOT NULL, model TEXT NOT NULL, at TEXT NOT NULL, found INTEGER, fixed INTEGER, summary TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL, same_model INTEGER NOT NULL DEFAULT 0)"""


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _latest(ctx, project: str, rel: str):
    return ctx.db.execute("SELECT version, body, reason, at FROM artifact_versions WHERE project_id=? AND path=? ORDER BY version DESC LIMIT 1", (project, rel)).fetchone()


def _rows(ctx, project: str, rel: str) -> list[dict]:
    ctx.db.execute(_TABLE)
    return [dict(r) for r in ctx.db.execute("SELECT * FROM artifact_audit WHERE project_id=? AND path=? ORDER BY id", (project, rel))]


def _add(ctx, project: str, rel: str, kind: str, harness: str, model: str, *, found=None, fixed=None, summary: str = "", changed: bool = False) -> dict:
    latest = _latest(ctx, project, rel)
    if not latest:
        raise ChakraError("not_found", f"no artifact '{rel}'")
    rows = _rows(ctx, project, rel)
    if kind != "written" and not any(r["kind"] == "written" for r in rows):  # a text from before the trail: keep who wrote it before an audit prunes the first version
        first = ctx.db.execute("SELECT reason, at FROM artifact_versions WHERE project_id=? AND path=? ORDER BY version LIMIT 1", (project, rel)).fetchone()
        w = _guess_writer(first)
        ctx.db.execute("INSERT INTO artifact_audit (project_id, path, revision, read_revision, kind, harness, model, at, found, fixed, summary, sha256, same_model) VALUES (?,?,1,NULL,'written',?,?,?,NULL,NULL,'inferred from the save note','',0)",
                       (project, rel, w["harness"], w["model"], w["at"]))
        rows = _rows(ctx, project, rel)
    current = max((r["revision"] for r in rows), default=0)
    if kind != "written" and not any(r["kind"] == "written" for r in rows):
        current = max(current, 1)  # a text from before the trail: its writer counts as revision 1
    writer = next((r for r in reversed(rows) if r["kind"] == "written"), None)
    if kind == "written":
        revision, read = current + 1, None
    elif kind == "audited":
        revision, read = current + (1 if changed or (fixed or 0) > 0 else 0), current
    else:
        revision, read = current, current
    same = int(kind == "audited" and bool(writer) and (writer["harness"], writer["model"]) == (harness, model))
    cur = ctx.db.execute("INSERT INTO artifact_audit (project_id, path, revision, read_revision, kind, harness, model, at, found, fixed, summary, sha256, same_model) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (project, rel, max(revision, 1), read, kind, harness, model, _now(), found, fixed, summary[:600], hashlib.sha256(latest["body"].encode()).hexdigest(), same))
    ctx.db.commit()
    return dict(ctx.db.execute("SELECT * FROM artifact_audit WHERE id=?", (cur.lastrowid,)).fetchone())


def written(ctx, p, rel: str, harness: str, model: str) -> None:
    """Called when a task has produced its output: the first stamp of the text. Never breaks the run it follows."""
    try:
        _add(ctx, p.id, rel, "written", harness, model)
    except Exception:  # noqa: BLE001  a missing stamp must not fail the work that was done
        pass


def stamp(ctx, req: dict) -> dict:
    """`{projectId, path, kind: audited|checks|written, harness, model, found?, fixed?, summary?, changed?}`: add a stamp for the current text of a report. An audit that changed
    the text (`changed`, or `fixed` above 0) gives it the next revision. A check run by code (`kind: checks`) uses harness `code` and model `deterministic`."""
    p = studioprojects._p(ctx, req)
    rel = studioprojects._artifact(p, req.get("path"))
    kind = str(req.get("kind") or "")
    if kind not in KINDS:
        raise ChakraError("validation_failed", f"kind is one of: {', '.join(KINDS)}")
    harness, model = str(req.get("harness") or "").strip(), str(req.get("model") or "").strip()
    if kind == "checks":
        harness, model = harness or "code", model or "deterministic"
    if not harness or not model:
        raise ChakraError("validation_failed", "harness and model are required: the stamp says who did it")
    return _add(ctx, p.id, rel, kind, harness, model, found=_int(req.get("found")), fixed=_int(req.get("fixed")), summary=str(req.get("summary") or ""), changed=bool(req.get("changed")))


def _int(v):
    return int(v) if str(v or "").lstrip("-").isdigit() else None


def _guess_writer(first) -> dict:
    """A report made before the trail existed: the writer from the save note of its first version ("lmstudio qwen attempt 1: ...")."""
    m = re.match(r"^(?:qa rework · )?(\w+) (.+?) attempt \d+:", first["reason"] or "")
    return {"id": 0, "revision": 1, "read_revision": None, "kind": "written", "harness": m[1] if m else "", "model": m[2] if m else "unknown", "at": first["at"], "found": None, "fixed": None,
            "summary": "", "sha256": "", "same_model": 0, "inferred": True}


def block(stamps: list[dict], revision: int, edited: bool) -> str:
    def who(s):
        return f"{s['harness']} · {s['model']}" if s["harness"] else s["model"]

    def when(s):
        return s["at"][:16].replace("T", " ")
    lines = [f"> **Audit trail** · revision {revision}" + (" · edited by hand after the last stamp" if edited else "")]
    for s in stamps:
        if s["kind"] == "written":
            lines.append(f"> - r{s['revision']} written by {who(s)} · {when(s)}" + (" (taken from the save note)" if s.get("inferred") or s.get("summary", "").startswith("inferred") else ""))
        elif s["kind"] == "audited":
            done = (f" · {s['found']} issues found, {s['fixed']} fixed" if s["found"] is not None else "")
            lines.append(f"> - r{s['revision']} audited{' and fixed' if (s['fixed'] or 0) > 0 else ', no change'} by {who(s)} · {when(s)}{done}" + (" · same model as the writer" if s["same_model"] else ""))
        else:
            lines.append(f"> - r{s['revision']} checked by code · {when(s)}" + (f" · {s['summary']}" if s["summary"] else ""))
    return "\n".join(lines) + "\n"


def trail(ctx, req: dict) -> dict:
    """`{projectId, path}`: the stamps of a report in order, its current revision, whether its text was edited after the last stamp, and the trail as a Markdown block."""
    p = studioprojects._p(ctx, req, write=False)
    rel = studioprojects._artifact(p, req.get("path"))
    latest = _latest(ctx, p.id, rel)
    if not latest:
        raise ChakraError("not_found", f"no artifact '{rel}'")
    rows = _rows(ctx, p.id, rel)
    if not any(r["kind"] == "written" for r in rows):
        first = ctx.db.execute("SELECT reason, at FROM artifact_versions WHERE project_id=? AND path=? ORDER BY version LIMIT 1", (p.id, rel)).fetchone()
        rows = [_guess_writer(first), *rows]
    revision = max(r["revision"] for r in rows)
    edited = bool(rows[-1]["sha256"]) and rows[-1]["sha256"] != hashlib.sha256(latest["body"].encode()).hexdigest()
    return {"path": rel, "revision": revision, "stamps": rows, "edited": edited, "markdown": block(rows, revision, edited)}


def prune(ctx, req: dict) -> dict:
    """`{projectId, path}`: keep only the latest text of a report; the audit trail stays."""
    p = studioprojects._p(ctx, req)
    rel = studioprojects._artifact(p, req.get("path"))
    latest = _latest(ctx, p.id, rel)
    if not latest:
        raise ChakraError("not_found", f"no artifact '{rel}'")
    cur = ctx.db.execute("DELETE FROM artifact_versions WHERE project_id=? AND path=? AND version<?", (p.id, rel, latest["version"]))
    ctx.db.commit()
    return {"path": rel, "kept": latest["version"], "removed": cur.rowcount}


COMMANDS = {("studio", "audit-stamp"): stamp, ("studio", "audit-trail"): trail, ("studio", "audit-prune"): prune}
