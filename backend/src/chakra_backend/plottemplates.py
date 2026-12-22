"""Versioned stage templates for the v2 plot workflow (spec `plot-v2-templates-and-domains`).

A template bundle is a folder outside any project: `<studio root>/plottemplates/<bundle>.json`, one contract per stage. A contract says which sections a stage's output has, which
fields each section needs, the shape of a reference, and what a status may be. There are no versions: the build makes the default bundle, the owner can view, change or upload bundles, and what was saved last is the latest. A project names one bundle when its v2 work starts and uses the latest of it.
The parser reads a stage's output by its contract with plain code (no model) and reports every problem as `{section, entity, field, value, message}`; only those parts are asked for again.
"""
from __future__ import annotations

import json
import re
import time
from hashlib import sha256
from pathlib import Path

from . import plotstores, records, studio, vfs
from .errors import ChakraError

FIELD_STATES = ("required", "conditional", "optional", "deferred")
FIELD_TYPES = ("text", "number", "enum", "ref", "reflist", "list")
FACT_STATUS = ("planned", "established", "unknown", "proposed", "disputed", "withheld", "superseded")
PIN = "projects/{id}/plot-template-pin.json"
LABEL = re.compile(r"^(theme|subgenre|character|protagonist|villain|place|setting|event|chapter|sequence|beat)\s*:\s*", re.I)


def _f(state="optional", type_="text", **kw) -> dict:
    return {"state": state, "type": type_, **kw}


ROLE = _f("required", "enum", values=["protagonist", "villain", "other"])
WOUND = _f("conditional", "text", when="role=protagonist|villain")
# the bundle the build makes the first time it is needed; the owner may change it or replace it with an upload
DEFAULT_BUNDLE = {
    "bundle": "default", "profile": "*", "refSyntax": {"event": r"^E\d+$", "chapter": r"^(CH|Ch)\d+$", "character": r"^[A-Za-z][\w .'-]{1,60}$", "setting": r"^[A-Za-z][\w .'-]{1,60}$", "intent": r"^[A-Za-z][\w .'-]{1,80}$"},
    "statusValues": list(FACT_STATUS), "notApplicable": [],
    "stages": {
        "Core idea": {"layer": "concept", "sections": [
            {"id": "premise", "heading": "premise", "kind": "premise", "store": "plot", "cardinality": "1..1", "fields": {"statement": _f("required"), "pressure": _f("required"), "hook": _f("required")}},
            {"id": "theme", "heading": "theme", "kind": "theme", "store": "intent", "cardinality": "1..n", "fields": {"statement": _f("required")}},
            {"id": "subgenre", "heading": "subgenre", "kind": "subgenre", "store": "intent", "cardinality": "1..n", "fields": {"statement": _f("optional")}},
            {"id": "protagonist", "heading": "protagonist", "kind": "character", "store": "character", "cardinality": "1..n", "fields": {"role": ROLE, "want": _f("required"), "lose": _f("required")}},
            {"id": "villain", "heading": "villain", "kind": "character", "store": "character", "cardinality": "1..n", "fields": {"role": ROLE, "want": _f("required")}},
            {"id": "stakes", "heading": "stakes", "kind": "stakes", "store": "plot", "cardinality": "1..1", "fields": {"lose": _f("required")}}],
            "roles": ["Premise Editor", "Stakes Editor"], "limits": {"maxChars": 12000}, "acceptance": ["one premise", "at least one theme, protagonist and villain"]},
        "Bible": {"layer": "world", "sections": [
            {"id": "character", "heading": "character", "kind": "character", "store": "character", "cardinality": "1..n",
             "fields": {"role": ROLE, "want": _f("required"), "wound": WOUND, "lie": _f("optional"), "embodies": _f("optional", "reflist", ref="intent")}},
            {"id": "setting", "heading": "setting", "kind": "place", "store": "setting", "cardinality": "1..n", "fields": {"description": _f("required")}},
            {"id": "relationship", "heading": "relationship", "kind": "relationship", "store": "relationship", "cardinality": "0..n", "fields": {"with": _f("required", "reflist", ref="character")}}],
            "roles": ["Character Lead", "Setting Lead"], "limits": {"maxChars": 30000}, "acceptance": ["every character has a role and a want"]},
        "Plot structure": {"layer": "structure", "sections": [
            {"id": "sequence", "heading": "sequence", "kind": "sequence", "store": "plot", "cardinality": "1..n",
             "fields": {"order": _f("required", "number"), "purpose": _f("required"), "develops": _f("optional", "reflist", ref="intent"), "events": _f("deferred", "reflist", ref="event")}}],
            "roles": ["Structure Lead"], "limits": {"maxChars": 20000}, "acceptance": ["every theme is developed by a sequence or beat"]},
        "Chapters": {"layer": "chapters", "sections": [
            {"id": "chapter", "heading": "chapter", "kind": "chapter", "store": "plot", "cardinality": "1..n",
             "fields": {"order": _f("required", "number"), "purpose": _f("required"), "viewpoint": _f("required", "ref", ref="character"), "turn": _f("required"), "hook": _f("required"),
                        "events": _f("deferred", "reflist", ref="event")}}],
            "roles": ["Chapters Lead"], "limits": {"maxChars": 30000}, "acceptance": ["every chapter ends on a hook"]},
        "Events": {"layer": "events", "sections": [
            {"id": "event", "heading": "event", "kind": "event", "store": "plot", "cardinality": "1..n",
             "fields": {"order": _f("required", "number"), "chapter": _f("required", "ref", ref="chapter"), "participants": _f("required", "reflist", ref="character"), "setting": _f("optional", "ref", ref="setting"),
                        "cause": _f("optional", "reflist", ref="event"), "story time": _f("optional"), "presented": _f("optional", "number"), "discovered": _f("optional", "number"),
                        "reveal": _f("optional"), "clue": _f("optional"), "hook": _f("optional"), "status": _f("optional", "enum", values=list(FACT_STATUS))}}],
            "roles": ["Events Lead"], "limits": {"maxChars": 60000}, "acceptance": ["every event has a cause or is marked as a start"]}},
}
# genre overlays: domains that do not apply to the genre (not applicable, not missing); the first genre is built, the others are described
OVERLAYS = {"Psychological thriller": {"notApplicable": []}, "Romantic drama": {"notApplicable": ["crime"]}, "Romantic thriller": {"notApplicable": []}, "Action-crime thriller": {"notApplicable": []}}


# ---- the contract
def validate_contract(c: dict) -> list[dict]:
    """Problems of a bundle, each with the place: `{path, message}`."""
    errs: list[dict] = []

    def bad(path: str, msg: str) -> None:
        errs.append({"path": path, "message": msg})

    if not isinstance(c, dict) or not isinstance(c.get("stages"), dict) or not c["stages"]:
        return [{"path": "stages", "message": "a bundle has a `stages` object with at least one stage"}]
    for pat_kind, pat in (c.get("refSyntax") or {}).items():
        try:
            re.compile(pat)
        except re.error as e:
            bad(f"refSyntax.{pat_kind}", f"not a valid pattern: {e}")
    for stage, t in c["stages"].items():
        secs = t.get("sections") if isinstance(t, dict) else None
        if not isinstance(secs, list) or not secs:
            bad(f"stages.{stage}.sections", "needs at least one section")
            continue
        ids = set()
        for s in secs:
            at = f"stages.{stage}.sections.{s.get('id', '?')}"
            for need in ("id", "heading", "kind", "store", "fields"):
                if not s.get(need):
                    bad(at, f"missing `{need}`")
            if s.get("id") in ids:
                bad(at, "section id used twice")
            ids.add(s.get("id"))
            if not re.fullmatch(r"\d+\.\.(\d+|n)", str(s.get("cardinality", "0..n"))):
                bad(at + ".cardinality", "must look like 1..n, 0..1 or 1..1")
            for fname, f in (s.get("fields") or {}).items():
                if f.get("state") not in FIELD_STATES:
                    bad(f"{at}.fields.{fname}", f"state must be one of {', '.join(FIELD_STATES)}")
                if f.get("type") not in FIELD_TYPES:
                    bad(f"{at}.fields.{fname}", f"type must be one of {', '.join(FIELD_TYPES)}")
                if f.get("type") == "enum" and not f.get("values"):
                    bad(f"{at}.fields.{fname}", "an enum needs `values`")
                if f.get("type") in ("ref", "reflist") and f.get("ref") not in (c.get("refSyntax") or {}):
                    bad(f"{at}.fields.{fname}", f"ref kind '{f.get('ref')}' has no pattern in refSyntax")
                if f.get("state") == "conditional" and not f.get("when"):
                    bad(f"{at}.fields.{fname}", "a conditional field needs `when` (field=value|value)")
    return errs


def _present(fields: dict, name: str) -> bool:
    return bool(fields.get(name, "").strip()) and fields[name].strip().lower() not in ("tbd", "todo", "?")


def _applies(f: dict, fields: dict) -> bool:
    if f["state"] == "required":
        return True
    if f["state"] == "conditional":
        k, _, vals = f["when"].partition("=")
        return fields.get(k.strip().lower(), "").strip().lower() in [v.strip() for v in vals.lower().split("|")]
    return False


def _split(value: str) -> list[str]:
    return [x.strip() for x in re.split(r"[;,]|\band\b", value) if x.strip()]


def parse_stage(text: str, template: dict, ref_syntax: dict[str, str]) -> dict:
    """Entries of a stage's output by its template, and every problem found. `template` is one stage of a bundle. A deferred field is never a problem; a reference that is well-formed but names
    something not there yet is left to the graph (it is recorded as unresolved there)."""
    secs = template["sections"]
    entries, errors = [], []
    seen: dict[str, int] = {s["id"]: 0 for s in secs}
    for e in plotstores.parse(text):
        heads = [h.lower() for h in [*e["path"], e["name"]]]
        sec = next((s for s in secs if any(s["heading"] in h for h in reversed(heads))), None)
        if not sec:
            continue
        name = LABEL.sub("", e["name"]).strip()
        fields = dict(e["fields"])
        seen[sec["id"]] += 1
        where = {"section": sec["id"], "entity": name}
        for fname, f in sec["fields"].items():
            have = _present(fields, fname) or bool(e["items"].get(fname))
            if _applies(f, fields) and not have:
                errors.append({**where, "field": fname, "value": "", "message": f"{fname} is required" + (f" when {f['when']}" if f["state"] == "conditional" else "")})
                continue
            if not have or f["state"] == "deferred":
                continue
            raw = fields.get(fname) or "; ".join(e["items"].get(fname, []))
            if f["type"] == "number" and not re.fullmatch(r"\d+", raw.strip()):
                errors.append({**where, "field": fname, "value": raw, "message": f"{fname} must be a whole number"})
            elif f["type"] == "enum" and raw.strip().lower() not in [v.lower() for v in f["values"]]:
                errors.append({**where, "field": fname, "value": raw, "message": f"{fname} must be one of {', '.join(f['values'])}"})
            elif f["type"] in ("ref", "reflist"):
                pat = ref_syntax.get(f["ref"], "")
                for r in (_split(raw) if f["type"] == "reflist" else [raw.strip()]):
                    if pat and not re.fullmatch(pat, r.split(" - ")[0].strip()) and r.lower() not in ("none", "start", "unknown"):
                        errors.append({**where, "field": fname, "value": r, "message": f"'{r}' is not a valid {f['ref']} reference"})
        entries.append({**e, "name": name, "heading": e["name"], "fields": fields, "store": sec["store"], "kind": sec["kind"], "section": sec["id"]})
    for s in secs:
        lo, _, hi = str(s.get("cardinality", "0..n")).partition("..")
        n = seen[s["id"]]
        if n < int(lo) or (hi != "n" and n > int(hi)):
            errors.append({"section": s["id"], "entity": "", "field": "", "value": str(n), "message": f"{s['id']} needs {s.get('cardinality')} entries; found {n}"})
    limit = int((template.get("limits") or {}).get("maxChars", 0))
    if limit and len(text) > limit:
        errors.append({"section": "", "entity": "", "field": "", "value": str(len(text)), "message": f"the output is {len(text)} characters; the limit is {limit}"})
    return {"entries": entries, "errors": errors}


def correction_request(errors: list[dict], cap: int = 20) -> str:
    """What to ask the writer again: only the failing parts, with the exact problem."""
    lines = [f"- section {e['section'] or '(whole output)'}" + (f", {e['entity']}" if e["entity"] else "") + (f", field {e['field']}" if e["field"] else "") + f": {e['message']}" for e in errors[:cap]]
    more = f"\n(and {len(errors) - cap} more)" if len(errors) > cap else ""
    return "Fix only these, and give the corrected sections in the same format:\n" + "\n".join(lines) + more


# ---- bundles on disk
def _root(ctx) -> Path:
    r = studio.studio_root(ctx) / "plottemplates"
    r.mkdir(parents=True, exist_ok=True)
    return r


def _hash(bundle: dict) -> str:
    return sha256(json.dumps(bundle, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _file(ctx, name: str) -> Path:
    return _root(ctx) / f"{name}.json"


def ensure_default(ctx) -> None:
    """The default bundle is made the first time anything reads templates; after that it is the owner's to change or replace."""
    if not _file(ctx, "default").is_file():
        save(ctx, {**DEFAULT_BUNDLE}, by="system", note="made by the build")


def save(ctx, bundle: dict, by: str = "cli", note: str = "") -> dict:
    """Store a bundle as the latest of its name (there are no versions: what is uploaded replaces what was there). It is checked first; a bundle with problems is refused with each problem's place."""
    errs = validate_contract(bundle)
    if errs:
        raise ChakraError("validation_failed", "the bundle is not valid: " + "; ".join(f"{e['path']}: {e['message']}" for e in errs[:8]))
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", str(bundle.get("bundle") or "")).strip("-")
    if not name:
        raise ChakraError("validation_failed", "a bundle needs a `bundle` name")
    body = {**{k: v for k, v in bundle.items() if k not in ("revision", "savedBy", "savedAt", "note")}, "bundle": name, "savedBy": by, "savedAt": time.strftime("%Y-%m-%d %H:%M:%S"), "note": note[:300]}
    f = _file(ctx, name)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    return {"bundle": name, "hash": _hash(bundle)}


def _content(b: dict) -> dict:
    return {k: v for k, v in b.items() if k not in ("revision", "savedBy", "savedAt", "note")}


def load(ctx, name: str) -> dict:
    ensure_default(ctx)
    f = _file(ctx, name)
    if not f.is_file():
        raise ChakraError("not_found", f"no template bundle '{name}'")
    b = json.loads(f.read_text(encoding="utf-8"))
    return {**b, "hash": _hash(_content(b))}


# ---- a project names one bundle; the latest of it is what it uses
def pin(ctx, project_id: str, bundle: str = "default", genre: str = "", repin: bool = False) -> dict:
    """Which bundle this project works from, kept with the project: the bundle name and the genre (so the domains the genre does not use). The bundle's content is whatever was saved last. Made once; `repin` changes it."""
    got = vfs.read_json(ctx, PIN.format(id=project_id), None)
    if got and not repin:
        return got | {"hash": load(ctx, got["bundle"])["hash"]}
    b = load(ctx, bundle)
    row = {"bundle": b["bundle"], "genre": genre, "notApplicable": sorted({*b.get("notApplicable", []), *OVERLAYS.get(genre, {}).get("notApplicable", [])}), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    vfs.write_json(ctx, PIN.format(id=project_id), row)
    return row | {"hash": b["hash"]}


def pinned(ctx, project_id: str) -> dict | None:
    got = vfs.read_json(ctx, PIN.format(id=project_id), None)
    return load(ctx, got["bundle"]) | {"pin": got} if got else None


def contract_for(ctx, project_id: str, stage: str) -> dict | None:
    """The template of a stage in the project's bundle, with the bundle's reference patterns, or None when the project has no bundle or the stage has no template. `revision` is the hash of the content
    that was read, so a node's ledger says which template text produced it."""
    b = pinned(ctx, project_id)
    t = b["stages"].get(stage) if b else None
    return {"template": t, "refSyntax": b["refSyntax"], "revision": b["hash"], "bundle": b["bundle"]} if b and t else None


# ---- commands
def list_cmd(ctx, req: dict) -> dict:
    ensure_default(ctx)
    out = []
    for f in sorted(_root(ctx).glob("*.json")):
        b = load(ctx, f.stem)
        out.append({"bundle": f.stem, "stages": list(b["stages"]), "savedAt": b.get("savedAt", ""), "savedBy": b.get("savedBy", ""), "note": b.get("note", ""), "hash": b["hash"]})
    return {"bundles": out}


def get_cmd(ctx, req: dict) -> dict:
    return {"bundle": load(ctx, records.text(req, "bundle", required=True))}


def save_cmd(ctx, req: dict) -> dict:
    b = req.get("bundle")
    if not isinstance(b, dict):
        raise ChakraError("validation_failed", "give the bundle as an object")
    return save(ctx, b, by=str(req.get("actorId") or "cli"), note=str(req.get("note") or ""))


def import_cmd(ctx, req: dict) -> dict:
    try:
        b = json.loads(records.text(req, "text", required=True))
    except ValueError as e:
        raise ChakraError("validation_failed", f"the upload is not valid JSON: {e}") from e
    return save(ctx, b, by=str(req.get("actorId") or "cli"), note=str(req.get("note") or "uploaded"))


def export_cmd(ctx, req: dict) -> dict:
    b = load(ctx, records.text(req, "bundle", required=True))
    return {"name": f"{b['bundle']}.json", "text": json.dumps(_content(b) | {k: b[k] for k in ("savedAt",) if k in b}, ensure_ascii=False, indent=1)}


def validate_cmd(ctx, req: dict) -> dict:
    """Check a bundle (or one stage's output against a stage template) without saving anything."""
    if isinstance(req.get("bundle"), dict):
        return {"errors": validate_contract(req["bundle"])}
    c = contract_for(ctx, records.text(req, "projectId", required=True), records.text(req, "stage", required=True))
    if not c:
        raise ChakraError("not_found", "this project has no template for that stage")
    r = parse_stage(records.text(req, "text", required=True), c["template"], c["refSyntax"])
    return {"errors": r["errors"], "entries": len(r["entries"]), "request": correction_request(r["errors"]) if r["errors"] else ""}


def pin_cmd(ctx, req: dict) -> dict:
    return {"pin": pin(ctx, records.text(req, "projectId", required=True), str(req.get("bundle") or "default"), str(req.get("genre") or ""), bool(req.get("repin")))}


COMMANDS = {("studio", "plot-template-list"): list_cmd, ("studio", "plot-template-get"): get_cmd, ("studio", "plot-template-save"): save_cmd, ("studio", "plot-template-import"): import_cmd,
            ("studio", "plot-template-export"): export_cmd, ("studio", "plot-template-validate"): validate_cmd, ("studio", "plot-template-pin"): pin_cmd}
