"""Versioned stage templates for the v2 plot workflow (spec `plot-v2-templates-and-domains`).

A template bundle is a folder outside any project: `<studio root>/plottemplates/<bundle>.json`, one contract per stage. A contract says which sections a stage's output has, which
fields each section needs, the shape of a reference, and what a status may be. There are no versions: the build makes the default bundle, the owner can view, change or upload bundles, and what was saved last is the latest. A project names one bundle when its v2 work starts and uses the latest of it.
The parser reads a stage's output by its contract with plain code (no model) and reports every problem as `{section, entity, field, value, message}`; only those parts are asked for again.
"""
from __future__ import annotations

import copy
import json
import re
import time
from hashlib import sha256
from pathlib import Path

from . import plotstores, records, studio, vfs
from .errors import ChakraError

FIELD_STATES = ("required", "conditional", "optional", "deferred")
FIELD_TYPES = ("text", "number", "enum", "ref", "reflist", "list", "weights", "importance", "relation", "registered")  # importance: the one scale of every store (IMPORTANCE); relation: a name from the relation list; # weights: `name 3; other 1`, each name an intent and each value 0-3 (how much it shows)
IMPORTANCE = ("primary", "major", "minor", "contextual")  # how important an entry is to the narrative, the same scale in every store (plot-template-engine, E6); what kind of entry it is stays its own classification field
RELATION_NAME = re.compile(r"^[A-Za-z][A-Za-z _-]{1,40}$")
FACT_STATUS = ("planned", "established", "unknown", "proposed", "disputed", "withheld", "superseded")
PIN = "projects/{id}/plot-template-pin.json"
WEIGHT = re.compile(r"^(.+?)\s*[:=]?\s*([0-3])$")
LABEL = re.compile(r"^(theme|subgenre|genre|character|protagonist|villain|place|setting|event|chapter|sequence|beat)\s*:\s*", re.I)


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


def _num(lo: int, hi: int, state: str = "required") -> dict:
    return _f(state, "number", min=lo, max=hi)


def _layered() -> dict:
    """The default bundle with every knowledge store described at every layer (spec `plot-v2-layered-knowledge`): the main genre, subgenres and themes carry an emphasis 0-3 at each layer; emotion, pace and tension are declared 1-5
    per chapter and event; technology, crime facts, beliefs and relationship changes are linked from the events that use them. Projects name a bundle when they pin one; this one is chosen, it is not made the default."""
    b = copy.deepcopy(DEFAULT_BUNDLE)
    b["bundle"] = "layered"
    b["refSyntax"] |= {"technology": r"^[A-Za-z][\w .'-]{1,60}$", "crime": r"^[A-Za-z][\w .'-]{1,80}$", "relationship": r"^[A-Za-z][\w .'-]{1,80}$"}
    carries = _f("required", "weights", ref="intent")
    st = b["stages"]
    core = st["Core idea"]["sections"]
    core.insert(next(i for i, s in enumerate(core) if s["id"] == "subgenre") + 1, {"id": "genre", "heading": "genre", "kind": "genre", "store": "intent", "cardinality": "1..1", "fields": {"statement": _f("optional")}})
    core.append({"id": "psychology", "heading": "psychology", "kind": "mind", "store": "psychological", "cardinality": "0..n", "fields": {"holder": _f("optional", "ref", ref="character"), "wound": _f("optional"), "lie": _f("optional")}})
    world = st["Bible"]["sections"]
    next(s for s in world if s["id"] == "setting")["fields"]["constraint"] = _f("optional")
    next(s for s in world if s["id"] == "character")["fields"]["knows"] = _f("optional", "reflist", ref="crime")
    next(s for s in world if s["id"] == "relationship")["fields"]["state"] = _f("optional")
    world += [{"id": "crime", "heading": "crime", "kind": "crime", "store": "crime", "cardinality": "0..n", "fields": {"detail": _f("required"), "culprit": _f("optional", "ref", ref="character")}},
              {"id": "technology", "heading": "technology", "kind": "term", "store": "technology", "cardinality": "0..n", "fields": {"capability": _f("required"), "limit": _f("optional")}},
              {"id": "belief", "heading": "belief", "kind": "mind", "store": "psychological", "cardinality": "0..n", "fields": {"holder": _f("required", "ref", ref="character"), "belief": _f("required")}}]
    seq = st["Plot structure"]["sections"][0]["fields"]
    seq |= {"setting": _f("optional", "ref", ref="setting"), "arc": _f("optional", "reflist", ref="character"), "arc stage": _f("optional"), "intensity": _num(1, 5, "optional"), "carries": carries}
    chap = st["Chapters"]["sections"][0]["fields"]
    chap |= {"setting": _f("optional", "ref", ref="setting"), "emotion": _f("required"), "emotion level": _num(1, 5), "intensity": _num(1, 5), "tension": _num(1, 5), "carries": carries, "state": _f("optional")}
    ev = st["Events"]["sections"][0]["fields"]
    ev |= {"emotion": _f("optional"), "emotion level": _num(1, 5), "intensity": _num(1, 5), "carries": carries, "uses": _f("optional", "reflist", ref="technology"),
           "evidences": _f("optional", "reflist", ref="crime"), "learns": _f("optional", "reflist", ref="crime"), "interacts": _f("optional", "ref", ref="relationship"), "changes": _f("optional", "reflist", ref="relationship")}
    st["Chapters"]["acceptance"] = [*st["Chapters"].get("acceptance", []), "every chapter declares emotion, intensity, tension and what it carries"]
    st["Events"]["acceptance"] = [*st["Events"].get("acceptance", []), "every event declares emotion level, intensity and what it carries"]
    return b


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
        by_id = {s.get("id"): s for s in secs}
        for s in secs:
            at = f"stages.{stage}.sections.{s.get('id', '?')}"
            if s.get("parent"):  # a child section (a milestone of a character): its entries are written under an entry of the parent section, one level deep
                if s["parent"] not in by_id or s["parent"] == s.get("id"):
                    bad(at + ".parent", f"the parent section '{s['parent']}' is not another section of this stage")
                elif by_id[s["parent"]].get("parent"):
                    bad(at + ".parent", "a child section cannot have a child of its own: its parent is already a child")
            if s.get("link"):  # a link section is an edge: the parent is the source, `to` the target, `type` the relation, every other field says why
                if not s.get("parent"):
                    bad(at, "a link section needs a `Parent`")
                if (s.get("fields") or {}).get("to", {}).get("type") != "ref":
                    bad(at + ".fields.to", "a link section has a field `to` that is a reference to one entry")
                if (s.get("fields") or {}).get("type", {}).get("type") != "relation":
                    bad(at + ".fields.type", "a link section has a field `type` of the type relation")
                if "from" in (s.get("fields") or {}) and s["fields"]["from"].get("type") != "ref":
                    bad(at + ".fields.from", "the field `from` of a link section is a reference to one milestone of the parent entry")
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
                if f.get("type") == "registered" and not f.get("registry"):
                    bad(f"{at}.fields.{fname}", "a registered name needs `registry` (the list its names come from)")
                if f.get("type") == "enum" and not f.get("values"):
                    bad(f"{at}.fields.{fname}", "an enum needs `values`")
                if f.get("type") == "number" and any(k in f and not isinstance(f[k], int) for k in ("min", "max")):
                    bad(f"{at}.fields.{fname}", "`min` and `max` are whole numbers")
                if f.get("type") in ("ref", "reflist", "weights") and f.get("ref") not in (c.get("refSyntax") or {}):
                    bad(f"{at}.fields.{fname}", f"ref kind '{f.get('ref')}' has no pattern in refSyntax")
                if f.get("state") == "conditional" and not f.get("when"):
                    bad(f"{at}.fields.{fname}", "a conditional field needs `when` (field=value|value)")
                elif f.get("state") == "conditional" and f["when"].partition("=")[0].strip().lower() not in {k.lower() for k in (s.get("fields") or {})}:
                    bad(f"{at}.fields.{fname}", f"the condition names a field this section does not have: '{f['when'].partition('=')[0].strip()}'")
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


def _check(sec: dict, fields: dict, items: dict, where: dict, ref_syntax: dict[str, str], step: str, errors: list[dict]) -> None:
    """The problems of one entry (or one child) against its section: a missing required or conditional field, and a value of the wrong kind."""
    for fname, f in sec["fields"].items():
        have = _present(fields, fname) or bool(items.get(fname))
        if _applies(f, fields) and not have and not f.get("by"):
            if step and f.get("step") and f["step"] != step:
                continue  # another step of the stage writes this field: it is not missing from this step's output
            errors.append({**where, "field": fname, "value": "", "message": f"{fname} is required" + (f" when {f['when']}" if f["state"] == "conditional" else "")})
            continue
        if not have or f["state"] == "deferred":
            continue
        raw = fields.get(fname) or "; ".join(items.get(fname, []))
        if f["type"] == "number" and not re.fullmatch(r"-?\d+", raw.strip()):
            errors.append({**where, "field": fname, "value": raw, "message": f"{fname} must be a whole number"})
        elif f["type"] == "number" and not int(f.get("min", 0)) <= int(raw.strip()) <= int(f.get("max", 10**9)):
            errors.append({**where, "field": fname, "value": raw, "message": f"{fname} must be from {f.get('min', 0)} to {f.get('max', 'any')}"})
        elif f["type"] == "weights":
            pat = ref_syntax.get(f["ref"], "")
            for part in [x.strip() for x in re.split(r"[;,]", raw) if x.strip()]:
                m = WEIGHT.match(part)
                if not m:
                    errors.append({**where, "field": fname, "value": part, "message": f"'{part}' must be a name and a value from 0 to 3, like 'Trust 2'"})
                elif pat and not re.fullmatch(pat, m[1]):
                    errors.append({**where, "field": fname, "value": part, "message": f"'{m[1]}' is not a valid {f['ref']} reference"})
        elif f["type"] == "importance" and raw.strip().lower() not in IMPORTANCE:
            errors.append({**where, "field": fname, "value": raw, "message": f"{fname} must be one of {', '.join(IMPORTANCE)}"})
        elif f["type"] in ("relation", "registered") and not RELATION_NAME.fullmatch(raw.strip()):
            errors.append({**where, "field": fname, "value": raw, "message": f"'{raw.strip()}' is not a relation name (letters and spaces, 2 to 41)"})
        elif f["type"] == "enum" and raw.strip().lower() not in [v.lower() for v in f["values"]]:
            errors.append({**where, "field": fname, "value": raw, "message": f"{fname} must be one of {', '.join(f['values'])}"})
        elif f["type"] in ("ref", "reflist"):
            pat = ref_syntax.get(f["ref"], "")
            for r in (_split(raw) if f["type"] == "reflist" else [raw.strip()]):
                if pat and not re.fullmatch(pat, r.split(" - ")[0].strip()) and r.lower() not in ("none", "start", "unknown"):
                    errors.append({**where, "field": fname, "value": r, "message": f"'{r}' is not a valid {f['ref']} reference"})


CHILD_ID = re.compile(r"[A-Za-z0-9][\w.-]{0,23}")


def parse_stage(text: str, template: dict, ref_syntax: dict[str, str], step: str = "") -> dict:
    """Entries of a stage's output by its template, and every problem found. `template` is one stage of a bundle. A deferred field is never a problem; a reference that is well-formed but names
    something not there yet is left to the graph (it is recorded as unresolved there). A child (a milestone of a character) is written one heading level under its parent entry as
    `#### <child section>: <identifier>`; it comes back as an entry of its own named `<parent>#<identifier>`, with `parent`, `parentSection` and `childId` (and `link` for a link section)."""
    secs = template["sections"]
    kids_of = {s["heading"].lower(): s for s in secs if s.get("parent")}
    entries, errors = [], []
    seen: dict[str, int] = {s["id"]: 0 for s in secs if not s.get("parent")}
    latest: dict[str, dict] = {}  # section id -> the entry of it read last: the parent of the children that follow
    used: set[tuple] = set()
    count: dict[tuple, int] = {}  # (parent name, child section id) -> children read
    for e in plotstores.parse(text):
        m = re.fullmatch(r"(.+?)\s*:\s*(\S.*)", e["name"])
        csec = kids_of.get(m[1].strip().lower()) if m else None
        if csec:
            cid, par = m[2].strip(), latest.get(csec["parent"])
            where = {"section": csec["id"], "entity": f"{par['name']}#{cid}" if par else e["name"]}
            if not par or not e["path"] or par["heading"] != e["path"][-1]:
                errors.append({**where, "field": "", "value": "", "message": f"{csec['heading']} '{cid}' is written under an entry of {csec['parent']}, one heading level deeper than it"})
                continue
            if not CHILD_ID.fullmatch(cid):
                errors.append({**where, "field": "", "value": cid, "message": f"'{cid}' is not an identifier (letters, digits, . _ -; up to 24 characters)"})
                continue
            if (par["name"].lower(), csec["id"], cid.lower()) in used:
                errors.append({**where, "field": "", "value": cid, "message": f"the identifier '{cid}' is used twice under '{par['name']}'"})
                continue
            used.add((par["name"].lower(), csec["id"], cid.lower()))
            count[(par["name"].lower(), csec["id"])] = count.get((par["name"].lower(), csec["id"]), 0) + 1
            fields = dict(e["fields"])
            if csec["fields"].get("order", {}).get("by") == "code":
                fields["order"] = str(count[(par["name"].lower(), csec["id"])])
            _check(csec, fields, e["items"], where, ref_syntax, step, errors)
            entries.append({**e, "name": f"{par['name']}#{cid}", "heading": e["name"], "fields": fields, "store": csec["store"], "kind": csec["kind"], "section": csec["id"],
                            "parent": par["name"], "parentSection": par["section"], "childId": cid, **({"link": True} if csec.get("link") else {})})
            continue
        heads = [h.lower() for h in [*reversed(e["path"]), e["name"]]]  # the section heading above an entry first: an entry called "The third character" is not the character section
        sec = next((s for h in heads for s in secs if not s.get("parent") and s["heading"] in h), None)
        if not sec:
            continue
        name = LABEL.sub("", e["name"]).strip()
        fields = dict(e["fields"])
        seen[sec["id"]] += 1
        _check(sec, fields, e["items"], {"section": sec["id"], "entity": name}, ref_syntax, step, errors)
        entries.append({**e, "name": name, "heading": e["name"], "fields": fields, "store": sec["store"], "kind": sec["kind"], "section": sec["id"]})
        latest[sec["id"]] = entries[-1]
    for s in secs:
        lo, _, hi = str(s.get("cardinality", "0..n")).partition("..")
        if s.get("parent"):  # for each parent entry, unless this step does not write the children
            writes = {f.get("step") or "" for f in s["fields"].values()}
            if step and step not in writes and "" not in writes:
                continue
            for pe in (x for x in entries if x["section"] == s["parent"]):
                n = count.get((pe["name"].lower(), s["id"]), 0)
                if n < int(lo) or (hi != "n" and n > int(hi)):
                    errors.append({"section": s["id"], "entity": pe["name"], "field": "", "value": str(n), "message": f"{pe['name']} needs {s.get('cardinality')} {s['heading']} entries; found {n}"})
            continue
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
    if not _file(ctx, "layered").is_file():
        save(ctx, _layered(), by="system", note="every store at every layer; choose it on a project to use it")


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


def version_of(row: dict) -> int:
    return int(row["data"].get("version") or 1)


def base_of(row: dict) -> str:
    """The id of the template a row is a version of: version 1 is the row itself, a later version names its base."""
    return str(row["data"].get("base") or row["id"])


def newest(ctx) -> dict[str, int]:
    """The newest saved version of every plot template, by base id: what a new project pins (decision 73)."""
    newest_rows: dict[str, dict] = {}
    for r in _all_rows(ctx):
        if base_of(r) not in newest_rows or version_of(r) > version_of(newest_rows[base_of(r)]):
            newest_rows[base_of(r)] = r
    return {b: 0 if r["data"].get("deprecated") else version_of(r) for b, r in newest_rows.items()}  # version 0 matches no row: a new project does not take a deprecated template


def _all_rows(ctx) -> list[dict]:
    from . import policy

    return [r for r in policy.rows(studio.studio_db(ctx), "template") if r["data"].get("product") == "plot" and r["data"].get("sections")]


def _plot_rows(ctx, project_id: str | None = None) -> list[dict]:
    """The plot output templates Samanvaya holds (`policy` rows of kind `template`, product `plot`), in the order the defaults list them; rows the owner added come after, by name. A row marked `enabled: false` is not used."""
    from . import plottemplatedata, policy

    order = {r[0]: i for i, r in enumerate(plottemplatedata.ROWS)}
    pin = None
    if project_id:  # a started project keeps the versions it took at its start (decisions 72, 73); a template it did not pin, and a project with no pins at all, read the latest saved version
        from . import plotsettings

        pin = ((plotsettings.get(ctx, project_id) or {}).get("templateVersions")) or None
    chosen: dict[str, dict] = {}
    for r in _all_rows(ctx):
        b = base_of(r)
        if pin is not None and b in pin:
            if version_of(r) == int(pin[b]):
                chosen[b] = r
        elif b not in chosen or version_of(r) > version_of(chosen[b]):
            chosen[b] = r
    chosen = {b: r for b, r in chosen.items() if (pin is not None and b in pin) or not r["data"].get("deprecated")}  # the newest of an unpinned template; a deprecated one is left out
    rows = [r for r in chosen.values() if r["data"].get("enabled", True)]
    return sorted(rows, key=lambda r: (order.get(base_of(r), len(order)), r["name"]))


def stage_template(ctx, stage: str, project_id: str | None = None) -> dict | None:
    """The template of one stage, put together from its rows in Samanvaya (the Bible is many rows, one for each area). None when the stage has none."""
    rows = [r for r in _plot_rows(ctx, project_id) if r["data"].get("stage") == stage]
    if not rows:
        return None
    from . import plottemplatedata

    ref: dict = dict(plottemplatedata.REF)  # the patterns of today; a saved version's own patterns win
    for r in rows:
        ref |= r["data"].get("refSyntax") or {}
    sections = [s for r in rows for s in r["data"]["sections"]]
    full = [r["data"].get("reference") or r["data"] for r in rows]  # a lean version keeps its whole text under `reference`; the writer never sees it, analysis does
    return {"template": {"sections": sections, "acceptance": [a for r in rows for a in r["data"].get("acceptance", [])], "fullAcceptance": [a for d in full for a in d.get("acceptance", [])],
                         "notes": [n for d in full for n in d.get("notes") or []]}, "refSyntax": ref,
            "revision": _hash({"rows": [[r["id"], r["data"]] for r in rows]}), "bundle": "Samanvaya"}


def revision(ctx, project_id: str | None = None) -> str:
    """One hash over the plot templates a project reads (the newest when no project is given), for the places that say which templates a project worked from."""
    return _hash({"rows": [[r["id"], r["data"]] for r in _plot_rows(ctx, project_id)]})


def contract_for(ctx, project_id: str, stage: str) -> dict | None:
    """The template of a stage, with its reference patterns, from Samanvaya, or None when the stage has none. `revision` is the hash of the content that was read, so a node's ledger says which template
    text produced it. Every project uses the same templates."""
    return stage_template(ctx, stage, project_id)


# ---- commands
def list_cmd(ctx, req: dict) -> dict:
    ensure_default(ctx)
    out = []
    for f in sorted(_root(ctx).glob("*.json")):
        b = load(ctx, f.stem)
        out.append({"bundle": f.stem, "stages": list(b["stages"]), "savedAt": b.get("savedAt", ""), "savedBy": b.get("savedBy", ""), "note": b.get("note", ""), "hash": b["hash"]})
    return {"bundles": out}


def get_cmd(ctx, req: dict) -> dict:
    name = records.text(req, "bundle", required=True)
    if name == "Samanvaya":  # what the projects run on: the stage templates in Samanvaya, in the shape the stage views read
        stages: dict = {}
        for r in _plot_rows(ctx):
            st = stages.setdefault(str(r["data"].get("stage")), {"layer": r["data"].get("layer", ""), "sections": [], "acceptance": []})
            st["sections"] += r["data"]["sections"]
            st["acceptance"] += r["data"].get("acceptance", [])
        return {"bundle": {"stages": stages}}
    return {"bundle": load(ctx, name)}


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
