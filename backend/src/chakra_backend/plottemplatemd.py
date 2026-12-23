"""A plot output template as markdown, to read and edit as text.

The row in Samanvaya (`policy`, kind `template`, id `template:plot:*`) is the data. This module writes it out as a document and reads such a document back, so the
owner edits headings and notes, not JSON. Nothing in the document is JSON. The layout:

    # <name>
    <guidance>
    Stage: <stage> | Layer: <layer>

    ## <section>
    Store: <store> | Kind: <kind> | Entries: <1..n>
    > <what the section holds>

    ### <field>
    <Required, Optional or Deferred> | <type> [| Step: <step>]
    <what the field holds>

    ## Acceptance
    - <a line the output must meet>

Types: `text`, `number 1 to 5`, `reference to <kind>`, `list of references to <kind>`, `weights 0 to 3 on <kind>`, `one of a, b, c`.
The original of a template is the default in `plottemplatedata.py`; an edit is saved over the row and becomes the template every project uses.
"""
from __future__ import annotations

import json
import re
import time

from . import plottemplatedata, plottemplates, policy, studio
from .errors import ChakraError

NAMES = {"required": "Required", "optional": "Optional", "deferred": "Deferred"}
STATES = {v.lower(): k for k, v in NAMES.items()}
DOT = " | "


def _type(f: dict) -> str:
    t = f.get("type")
    if t == "number":
        return f"number {f['min']} to {f['max']}" if "min" in f and "max" in f else "number"
    if t == "ref":
        return f"reference to {f.get('ref')}"
    if t == "reflist":
        return f"list of references to {f.get('ref')}"
    if t == "weights":
        return f"weights 0 to 3 on {f.get('ref')}"
    if t == "enum":
        return "one of " + ", ".join(f.get("values") or [])
    return str(t)


def render(name: str, d: dict) -> str:
    out = [f"# {name}", "", str(d.get("guidance") or "").strip(), "", f"Stage: {d.get('stage')}{DOT}Layer: {d.get('layer')}", ""]
    for n in d.get("notes") or []:  # guidance for the writer in the owner's own headings (execution steps, how a stage reads): free text, not a section
        out += [f"## {n['title']}", "", str(n.get("text") or "").strip(), ""]
    for s in d.get("sections", []):
        out += [f"## {s['heading']}", f"Store: {s['store']}{DOT}Kind: {s['kind']}{DOT}Entries: {s.get('cardinality', '0..n')}", ""]
        if s.get("hint"):
            out += [f"> {s['hint']}", ""]
        for fname, f in (s.get("fields") or {}).items():
            meta = NAMES.get(f.get("state"), str(f.get("state"))) + DOT + _type(f) + (f"{DOT}Step: {f['step']}" if f.get("step") else "")
            out += [f"### {fname}", meta, "", str(f.get("hint") or "").strip(), ""]
    if d.get("acceptance"):
        out += ["## Acceptance"]
        groups = d.get("acceptanceGroups")
        if groups and [i for g in groups for i in g["items"]] == list(d["acceptance"]):  # the owner grouped the lines under ### headings: they come back grouped
            for g in groups:
                out += ([f"### {g['title']}", ""] if g.get("title") else []) + [f"- {a}" for a in g["items"]] + [""]
        else:
            out += [*[f"- {a}" for a in d["acceptance"]], ""]
    return "\n".join(out).rstrip() + "\n"


def _field(state: str, rest: list[str], hint: str, at: str, bad) -> dict | None:
    f: dict = {"state": STATES.get(state.strip().lower(), state.strip().lower())}
    step = None
    if rest and rest[-1].startswith("Step:"):
        step = rest.pop().split(":", 1)[1].strip()
    ty = (rest[0] if rest else "").strip()
    if (m := re.fullmatch(r"number (\d+) to (\d+)", ty)):
        f.update(type="number", min=int(m[1]), max=int(m[2]))
    elif ty == "number":
        f["type"] = "number"
    elif ty == "text":
        f["type"] = "text"
    elif (m := re.fullmatch(r"list of references to (\w+)", ty)):
        f.update(type="reflist", ref=m[1])
    elif (m := re.fullmatch(r"reference to (\w+)", ty)):
        f.update(type="ref", ref=m[1])
    elif (m := re.fullmatch(r"weights 0 to 3 on (\w+)", ty)):
        f.update(type="weights", ref=m[1])
    elif ty.startswith("one of "):
        f.update(type="enum", values=[v.strip() for v in ty[7:].split(",") if v.strip()])
    else:
        bad(at, f"the type '{ty}' is not one of: text, number 1 to 5, reference to <kind>, list of references to <kind>, weights 0 to 3 on <kind>, one of a, b, c")
        return None
    f["hint"] = hint
    if step:
        f["step"] = step
    return f


def _take_notes(text: str) -> tuple[str, list[dict]]:
    """A `##` block that is not a section (no Store line, no field with a state and a type) is guidance for the writer: it is kept as a note with its text as written, `###` lines and all, and taken out
    of the text the template parser reads (its lines stay, empty, so line numbers in a problem still point at the document)."""
    lines, notes = text.splitlines(), []
    heads = [i for i, ln in enumerate(lines) if ln.startswith("## ")] + [len(lines)]
    for a, b in zip(heads, heads[1:]):
        title, body = lines[a][3:].strip(), lines[a + 1:b]
        if title.lower() == "acceptance" or any(ln.startswith("Store:") for ln in body) or any(re.match(r"(Required|Optional|Deferred)\b", ln) for ln in body):
            continue
        notes.append({"title": title, "text": "\n".join(body).strip()})
        lines[a:b] = [""] * (b - a)
    return "\n".join(lines), notes


def parse(text: str, base: dict) -> tuple[dict, list[dict]]:
    """The row data the document says, keeping what the document does not carry (app, product, stage, area, optional, enabled, refSyntax). Plus its problems, each with a line."""
    errs: list[dict] = []

    def bad(line: int | str, msg: str) -> None:
        errs.append({"path": f"line {line}" if isinstance(line, int) else line, "message": msg})

    d = {k: v for k, v in base.items() if k not in ("sections", "acceptance", "acceptanceGroups", "guidance", "layer", "notes")}
    d["refSyntax"] = {**plottemplatedata.REF, **(d.get("refSyntax") or {})}  # a kind added since a version was saved still has its pattern
    secs: list[dict] = []
    guidance: list[str] = []
    accept: list[str] = []
    groups: list[dict] = []  # the acceptance lines under their ### headings, kept so the document comes back as it was written
    cur_s: dict | None = None
    cur_f: dict | None = None
    cur_name = ""
    pend_meta: tuple[int, str] | None = None
    hint: list[str] = []
    mode = "head"
    sec_base = {s["heading"]: s for s in base.get("sections", [])}
    text, notes = _take_notes(text)

    def close_field() -> None:
        nonlocal cur_f, pend_meta, hint
        if cur_f is not None and cur_s is not None:
            if pend_meta is None:
                bad(cur_name, "the field has no line with its state and type")
            else:
                parts = pend_meta[1].split(DOT.strip())
                parts = [p.strip() for p in parts]
                f = _field(parts[0], parts[1:], " ".join(h for h in hint if h).strip(), f"line {pend_meta[0]}", bad)
                if f is not None:
                    if cur_name in cur_s["fields"]:
                        bad(pend_meta[0], f"the field '{cur_name}' is written twice in this section")
                    cur_s["fields"][cur_name] = f
        cur_f, pend_meta, hint = None, None, []

    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if line.startswith("### ") and mode == "accept":
            groups.append({"title": line[4:].strip(), "items": []})  # a heading inside Acceptance names a group of lines; it is not a field
        elif line.startswith("### "):
            close_field()
            if cur_s is None:
                bad(i, "a field comes after a section heading (##)")
                continue
            cur_f, cur_name, mode = {}, line[4:].strip(), "field"
        elif line.startswith("## "):
            close_field()
            head = line[3:].strip()
            if head.lower() == "acceptance":
                cur_s, mode = None, "accept"
                continue
            old = sec_base.get(head, {})
            cur_s = {"id": old.get("id", head), "heading": head, "level": old.get("level", 2), "slot": old.get("slot", True), "kind": old.get("kind", head), "store": old.get("store", ""),
                     "cardinality": old.get("cardinality", "0..n"), "hint": "", "fields": {}}
            secs.append(cur_s)
            mode = "section"
        elif line.startswith("# "):
            mode = "head"
        elif mode == "head":
            if line.startswith("Stage:"):
                m = re.search(r"Layer:\s*(.+)$", line)
                if m:
                    d["layer"] = m[1].strip()
            elif line.strip():
                guidance.append(line.strip())
        elif mode == "section" and cur_s is not None:
            if line.startswith("Store:"):
                kv = {k.strip(): v.strip() for k, _, v in (p.partition(":") for p in line.split(DOT.strip()))}
                cur_s["store"] = kv.get("Store", cur_s["store"])
                cur_s["kind"] = kv.get("Kind", cur_s["kind"])
                cur_s["cardinality"] = kv.get("Entries", cur_s["cardinality"])
            elif line.startswith(">"):
                cur_s["hint"] = (cur_s["hint"] + " " + line[1:].strip()).strip()
            elif line.strip():
                bad(i, "write a section as its Store line, then a > note, then its fields (###)")
        elif mode == "field":
            if pend_meta is None and line.strip():
                pend_meta = (i, line.strip())
            elif line.strip():
                hint.append(line.strip())
        elif mode == "accept" and line.startswith("- "):
            accept.append(line[2:].strip())
            if not groups:
                groups.append({"title": "", "items": []})
            groups[-1]["items"].append(line[2:].strip())
    close_field()
    d["guidance"] = " ".join(guidance)
    if notes:
        d["notes"] = notes
    d["sections"] = secs
    d["acceptance"] = accept
    if any(g["title"] for g in groups):
        d["acceptanceGroups"] = groups
    if not secs:
        bad("document", "a template has at least one section (##)")
    for s in secs:
        if not s["store"]:
            bad(s["heading"], "the section has no Store line")
    errs += [{"path": e["path"], "message": e["message"]} for e in plottemplates.validate_contract({"refSyntax": d.get("refSyntax") or {}, "stages": {str(d.get("stage") or "stage"): {"sections": secs}}})]
    return d, errs


def _versions(ctx, base: str) -> list[dict]:
    """Every saved version of one template, oldest first (the base id is the id of version 1)."""
    rows = sorted((r for r in plottemplates._all_rows(ctx) if plottemplates.base_of(r) == base), key=plottemplates.version_of)
    if not rows:
        raise ChakraError("not_found", "no such plot template")
    return rows


def _row(ctx, rid: str, version: int = 0) -> dict:
    """A version of the template `rid` (a base id): the one asked for, else the newest."""
    rows = _versions(ctx, rid)
    if not version:
        return rows[-1]
    row = next((r for r in rows if plottemplates.version_of(r) == version), None)
    if row is None:
        raise ChakraError("not_found", f"this template has no version {version}")
    return row


def _original(rid: str) -> tuple[str, dict] | None:
    return next(((r[2], r[3]) for r in plottemplatedata.ROWS if r[0] == rid), None)


def _same(a: dict, b: dict) -> bool:
    drop = ("version", "base", "savedAt")
    return json.dumps({k: v for k, v in a.items() if k not in drop}, sort_keys=True) == json.dumps({k: v for k, v in b.items() if k not in drop}, sort_keys=True)


def _new_version(ctx, base: str, name: str, data: dict) -> int:
    """Nothing is changed in place (decision 74): every save is the next version, which new projects start on and a started project never takes (decisions 73, 75)."""
    n = plottemplates.version_of(_versions(ctx, base)[-1]) + 1
    policy.save(ctx, {"kind": "template", "id": f"{base}@{n}", "name": name, "data": {**data, "version": n, "base": base, "savedAt": time.strftime("%Y-%m-%d %H:%M:%S")}, "dataSource": "virtual"})
    return n


def _users(ctx, base: str, version: int) -> int:
    """How many projects read this version (for the editor to say so)."""
    from . import plotsettings, studio as _studio

    n = 0
    for pr in _studio._rows(ctx, "studio_projects"):
        cfg = plotsettings.get(ctx, pr["id"]) or {}
        if cfg and int((cfg.get("templateVersions") or {}).get(base, 1)) == version:
            n += 1
    return n


def list_cmd(ctx, req: dict) -> dict:
    order = {r[0]: i for i, r in enumerate(plottemplatedata.ROWS)}
    bases: dict[str, list[dict]] = {}
    for r in plottemplates._all_rows(ctx):
        bases.setdefault(plottemplates.base_of(r), []).append(r)
    out = []
    for base, rs in sorted(bases.items(), key=lambda kv: (order.get(kv[0], len(order)), kv[1][0]["name"])):
        rs.sort(key=plottemplates.version_of)
        last, first = rs[-1], rs[0]
        o = _original(base)
        out.append({"id": base, "name": last["name"], "stage": last["data"].get("stage"), "layer": last["data"].get("layer"), "area": last["data"].get("area") or "",
                    "version": plottemplates.version_of(last), "versions": len(rs), "edited": len(rs) > 1 or (o is not None and not _same(o[1], first["data"])), "original": o is not None})
    return {"templates": out}


def get_cmd(ctx, req: dict) -> dict:
    base = str(req.get("id") or "")
    r = _row(ctx, base, int(req.get("version") or 0))
    o = _original(base)
    vs = _versions(ctx, base)
    return {"id": base, "name": r["name"], "version": plottemplates.version_of(r), "newest": plottemplates.version_of(vs[-1]), "markdown": render(r["name"], r["data"]),
            "original": render(o[0], o[1]) if o else "", "edited": len(vs) > 1 or (o is not None and not _same(o[1], vs[0]["data"])),
            "versions": [{"version": plottemplates.version_of(x), "savedAt": x["data"].get("savedAt", ""), "projects": _users(ctx, base, plottemplates.version_of(x))} for x in vs]}


def check_cmd(ctx, req: dict) -> dict:
    r = _row(ctx, str(req.get("id") or ""), int(req.get("version") or 0))
    _, errs = parse(str(req.get("markdown") or ""), r["data"])
    return {"errors": errs}


def save_cmd(ctx, req: dict) -> dict:
    """`{id, markdown, version?}`: the text becomes the next version of the template (it is read against the version it was edited from, the newest when none is given)."""
    base = str(req.get("id") or "")
    r = _row(ctx, base, int(req.get("version") or 0))
    data, errs = parse(str(req.get("markdown") or ""), r["data"])
    if errs:
        raise ChakraError("validation_failed", "; ".join(f"{e['path']}: {e['message']}" for e in errs[:6]))
    return {"saved": True, "version": _new_version(ctx, base, r["name"], data)}


def reset_cmd(ctx, req: dict) -> dict:
    """The original text, as a new version (assumed from decision 74: nothing is changed in place)."""
    base = str(req.get("id") or "")
    o = _original(base)
    if o is None:
        raise ChakraError("not_found", "this template has no original to go back to")
    _row(ctx, base)
    return {"reset": True, "version": _new_version(ctx, base, o[0], o[1])}


COMMANDS = {("studio", "plot-tpl-list"): list_cmd, ("studio", "plot-tpl-get"): get_cmd, ("studio", "plot-tpl-check"): check_cmd, ("studio", "plot-tpl-save"): save_cmd, ("studio", "plot-tpl-reset"): reset_cmd}
