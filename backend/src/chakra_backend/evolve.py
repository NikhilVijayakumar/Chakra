"""Workflows that can be improved without code: measure, audit, propose a change, and keep a good output's structure as a template.

Everything here is driven by `policy` rows (Samanvaya edits them): `checklist` (what a workflow should contain), `difficulty` (score weights) and `template`
(the fixed and filled-in parts of an output). Code only measures and applies data. An AI (Dhi) may *propose* a change; a person *approves* it, like a project plan.
 - difficulty: per task template and model, from the run logs (failures, retries, cut-off answers, warnings, what the model said confused it).
 - audit: the checklist against a workflow's steps, plus what the difficulty and the templates say should be improved.
 - propose/approve: add, change or remove steps. Checked first by the workflow's own validation, applied only after a person approves.
 - template: from a saved output (headings, or the keys of a JSON answer) to a template row; the workflow step names it and the task's output description gets the structure.
"""
from __future__ import annotations

import json
import re

from . import handover, policy, projects, proposal, studio, studioprojects, vfs
from .errors import ChakraError

ASPECT = "Operations"  # where workflow changes are discussed
OPS = ("add_step", "set_step", "remove_step")
SET_FIELDS = ("sheet", "template", "stage", "note", "assigneeId", "title", "objective", "output", "dependsOn", "taskTemplateId")


def _sctx(ctx):
    return studio.studio_ctx(ctx)


def _person(ctx, req: dict) -> str:
    actor = str(req.get("actorId") or "")
    if not actor:
        raise ChakraError("forbidden", "this is done by a signed-in person")
    return actor


# ---- difficulty
def _weights(db) -> dict:
    return policy.rows(db, "difficulty")[0]["data"]


def _runs(ctx):
    sctx = _sctx(ctx)
    for pr in studio._rows(sctx, "studio_projects"):
        for f in vfs.listing(sctx, f"projects/{pr['id']}/runs"):
            r = vfs.read_json(sctx, f)
            if r and r.get("taskTemplateId"):
                yield r


def difficulty(ctx, req: dict) -> dict:
    """`{taskTemplateId?}`: how hard each task template is for each model, from every run so far (higher is harder), and which template sections confused the models."""
    sctx = _sctx(ctx)
    db = studio.studio_db(ctx)
    w = _weights(db)
    titles = {t["id"]: t["title"] for t in studio._rows(sctx, "task_templates")}
    sections = [(t["name"], s["heading"]) for t in policy.rows(db, "template") for s in t["data"]["sections"]]
    acc: dict[tuple, dict] = {}
    for r in _runs(ctx):
        key = (r["taskTemplateId"], r.get("model") or "")
        if req.get("taskTemplateId") and key[0] != req["taskTemplateId"]:
            continue
        a = acc.setdefault(key, {"runs": 0, "failed": 0, "extraAttempts": 0, "cutOff": 0, "warnings": 0, "confusions": 0, "slots": {}})
        notes = r.get("promptNotes") or {}
        said = [n for v in notes.values() if isinstance(v, list) for n in v]  # difficulty is a number, not a remark
        a["runs"] += 1
        a["failed"] += r.get("outcome") != "success"
        a["extraAttempts"] += max(0, len(r.get("attempts") or []) - 1)
        a["cutOff"] += any(x.get("cutOff") for x in r.get("attempts") or [])
        a["warnings"] += len(r.get("warnings") or [])
        a["confusions"] += len(said)
        for tpl, heading in sections:  # a note that quotes a section's heading counts against that section
            n = sum(heading.lower() in s.lower() for s in said)
            if n:
                a["slots"][f"{tpl} / {heading}"] = a["slots"].get(f"{tpl} / {heading}", 0) + n
    out = []
    for (tid, model), a in acc.items():
        n = a["runs"]
        score = (a["failed"] / n * w["failed"] + a["extraAttempts"] / n * w["retry"] + a["cutOff"] / n * w["cutOff"]
                 + a["warnings"] / n * w["warning"] + a["confusions"] / n * w["confusion"])
        out.append({"taskTemplateId": tid, "title": titles.get(tid, tid), "model": model, "runs": n, "failed": a["failed"], "retries": a["extraAttempts"], "cutOff": a["cutOff"],
                    "confusions": a["confusions"], "slots": a["slots"], "score": round(min(100, score)), "hard": score >= w["hard"]})
    return {"items": sorted(out, key=lambda x: -x["score"])}


# ---- audit
def _bag(step: dict, tpl: dict, role: dict, stages: dict) -> dict:
    return {"title": f"{step.get('title', '')} {tpl.get('title', '')}".lower(), "role": role.get("name", "").lower(), "stage": stages.get(step.get("stage", ""), "").lower()}


def _matches(match: dict, bag: dict) -> bool:
    return (any(w.lower() in bag["title"] for w in match.get("titleHas", [])) or any(w.lower() in bag["role"] for w in match.get("roleHas", []))
            or any(w.lower() in bag["stage"] for w in match.get("stageHas", [])))


def audit(ctx, req: dict) -> dict:
    """`{workflowId}`: what the workflow lacks (the checklist) and what to improve (hard steps, steps with no fixed output structure or review sheet)."""
    sctx = _sctx(ctx)
    db = studio.studio_db(ctx)
    wf = studio._get(sctx, "workflows", req.get("workflowId"), "workflow")
    steps = json.loads(wf["steps"] or "[]")
    templates = {t["id"]: t for t in studio._rows(sctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(sctx, "role_templates")}
    stages = {s["id"]: s["name"] for s in studio._rows(sctx, "stages")}
    bags = [(s, _bag(s, templates.get(s["taskTemplateId"], {}), roles.get(templates.get(s["taskTemplateId"], {}).get("role_template_id"), {}), stages)) for s in steps]
    hard = {}
    for d in difficulty(ctx, {})["items"]:
        if d["hard"]:
            hard.setdefault(d["taskTemplateId"], []).append(d)
    found = []
    for item in policy.rows(db, "checklist", ""):
        scope = item["data"].get("appliesTo") or {}
        if (scope.get("app") and scope["app"] != wf["app"]) or (scope.get("section") and scope["section"].lower() != wf["section"].lower()):
            continue
        if not any(_matches(item["data"]["match"], bag) for _, bag in bags):
            found.append({"level": "missing", "check": item["name"], "message": f"No step covers: {item['name']}.", "suggest": item["data"].get("suggest", "")})
    for s, _ in bags:
        t = templates.get(s["taskTemplateId"], {})
        if s["taskTemplateId"] in hard:
            models = ", ".join(f"{d['model']} ({d['score']})" for d in hard[s["taskTemplateId"]])
            found.append({"level": "improve", "step": s["key"], "message": f"Hard for: {models}.", "suggest": "Give it a template, split it, or add what the models said confused them."})
        if not s.get("template") and not t.get("output_schema"):
            found.append({"level": "improve", "step": s["key"], "message": "No fixed output structure.", "suggest": "Make a template from a good output of this step and name it on the step."})
        if t.get("reviews") and not s.get("sheet"):
            found.append({"level": "improve", "step": s["key"], "message": "Reviewed by a person but has no review sheet.", "suggest": "Name a questionnaire on the step."})
    return {"workflow": wf["name"], "steps": len(steps), "findings": found}


# ---- changes
def _apply(steps: list[dict], changes: list) -> list[dict]:
    steps = [dict(s) for s in steps]
    for c in changes:
        if not isinstance(c, dict) or c.get("op") not in OPS:
            raise ChakraError("validation_failed", f"a change is one of {', '.join(OPS)}")
        keys = [s["key"] for s in steps]
        if c["op"] == "add_step":
            new = dict(c.get("step") or {})
            if not new.get("key") or new["key"] in keys or not new.get("taskTemplateId"):
                raise ChakraError("validation_failed", "a new step needs an unused key and a taskTemplateId")
            after = c.get("after") or (keys[-1] if keys else "")
            if after and after not in keys:
                raise ChakraError("validation_failed", f"no step '{after}' to add after")
            new.setdefault("dependsOn", [after] if after else [])
            steps.insert(keys.index(after) + 1 if after else 0, new)
        else:
            key = c.get("key")
            if key not in keys:
                raise ChakraError("validation_failed", f"no step '{key}'")
            if c["op"] == "remove_step":
                steps = [s for s in steps if s["key"] != key]
            else:
                bad = set(c.get("fields") or {}) - set(SET_FIELDS)
                if bad or not c.get("fields"):
                    raise ChakraError("validation_failed", f"set_step changes {', '.join(SET_FIELDS)}")
                steps[keys.index(key)].update({k: v for k, v in c["fields"].items() if v not in ("", None)})
                for k, v in c["fields"].items():
                    if v in ("", None):
                        steps[keys.index(key)].pop(k, None)
    seen = []
    for s in steps:  # a step may only wait for a step before it
        s["dependsOn"] = [d for d in s.get("dependsOn", []) if d in seen]
        seen.append(s["key"])
    return steps


def propose(ctx, req: dict) -> dict:
    """`{workflowId, changes, reason}`: checked now, applied only when a person approves. `changes`: `{op: add_step, step, after?}`, `{op: set_step, key, fields}`, `{op: remove_step, key}`."""
    from . import workflows
    sctx = _sctx(ctx)
    wf = studio._get(sctx, "workflows", req.get("workflowId"), "workflow")
    changes = req.get("changes")
    if not isinstance(changes, list) or not changes:
        raise ChakraError("validation_failed", "give the changes as a non-empty list")
    workflows._steps(sctx, {"steps": _apply(json.loads(wf["steps"] or "[]"), changes)}, wf["app"])  # the workflow's own rules, before anyone is asked
    body = json.dumps({"workflowId": wf["id"], "changes": changes, "reason": str(req.get("reason") or "")[:500]})
    return proposal.post(ctx, ASPECT, proposal.WORKFLOW_TITLE + wf["name"], body)


def approve(ctx, req: dict) -> dict:
    """`{proposalId, actorId}`: a person with the right to approve plans applies the change."""
    from . import workflows
    sctx, cctx, actor, p, t = proposal._decide(ctx, req, "approve")
    if not t["title"].startswith(proposal.WORKFLOW_TITLE):
        raise ChakraError("validation_failed", "not a workflow change")
    d = json.loads(t["description"])
    wf = studio._get(sctx, "workflows", d["workflowId"], "workflow")
    workflows._save(sctx, {"steps": _apply(json.loads(wf["steps"] or "[]"), d["changes"])}, dict(wf))
    proposal._close(sctx, p, t, "Approved: the workflow is updated.", "approved")
    return {"workflowId": wf["id"]}


# ---- templates
def _sections(text: str) -> list[dict]:
    text = text.strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
            return [{"heading": k, "slot": True, "hint": type(v).__name__} for k, v in data.items()]
        except ValueError:
            pass
    parts = re.split(r"(?m)^(#{1,6})\s+(.+?)\s*$", text)
    out = []
    for i in range(1, len(parts) - 2, 3):
        body = parts[i + 2].strip()
        table = [ln for ln in body.splitlines() if ln.lstrip().startswith("|")][:2]
        sec = {"heading": parts[i + 1], "level": len(parts[i]), "slot": True, "hint": re.sub(r"\s+", " ", " ".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("|")))[:120]}
        if len(table) == 2:  # a table's header row is part of the structure, its rows are the data
            sec["fixedText"] = "\n".join(table)
        out.append(sec)
    return out


def _by_heading(text: str) -> dict:
    return {s["heading"]: s for s in _sections_full(text)}


def _sections_full(text: str) -> list[dict]:
    """Like `_sections` but with each section's whole body, for comparing outputs."""
    parts = re.split(r"(?m)^(#{1,6})\s+(.+?)\s*$", text.strip())
    return [{"heading": parts[i + 1], "level": len(parts[i]), "body": parts[i + 2].strip()} for i in range(1, len(parts) - 2, 3)]


def _merge(texts: list[str]) -> tuple[list[dict], dict]:
    """The structure shared by several outputs of the same step. What is the same in all of them is fixed; a `Key: value` line whose value differs becomes
    `Key: {{key}}`; any other part that differs is a slot. (A single output: headings are fixed, bodies are slots.)"""
    first = _sections(texts[0])
    if len(texts) == 1:
        return first, {}
    maps = [_by_heading(t) for t in texts]
    sections, holders = [], {}
    for sec in _sections_full(texts[0]):
        bodies = [m[sec["heading"]]["body"] for m in maps if sec["heading"] in m]
        if len(bodies) < len(texts):  # not in every output: not part of the shared structure
            continue
        if len(set(bodies)) == 1:
            sections.append({"heading": sec["heading"], "level": sec["level"], "slot": False, "fixedText": bodies[0]})
            continue
        lines_of = [[ln.strip() for ln in b.splitlines() if ln.strip()] for b in bodies]
        keep, dynamic = [], False
        for ln in lines_of[0]:
            if all(ln in other for other in lines_of[1:]):
                keep.append(ln)
                continue
            key = ln.split(":", 1)[0] if ":" in ln else ""
            if key and all(any(o.startswith(key + ":") for o in other) for other in lines_of[1:]):
                name = re.sub(r"\W+", "_", key.lower()).strip("_") or "value"
                holders[name] = {"hint": f"the {key}", "source": "ai"}
                keep.append(f"{key}: {{{{{name}}}}}")
            else:
                dynamic = True
        dynamic = dynamic or any(len(o) > len(lines_of[0]) for o in lines_of[1:])
        sections.append({"heading": sec["heading"], "level": sec["level"], "slot": dynamic, "fixedText": "\n".join(keep),
                         "hint": re.sub(r"\s+", " ", bodies[0])[:120] if dynamic else ""})
    return sections, holders


def template_from_run(ctx, req: dict) -> dict:
    """`{projectId, taskId, name}`: keep the structure of a task's saved output as a template. Headings and a table's header are fixed; everything else is a slot
    to fill. Edit the row in Samanvaya to fix more or to describe a slot (`hint`)."""
    _person(ctx, req)
    sctx = _sctx(ctx)
    p = studioprojects._p(sctx, req, write=False)
    ids = [str(i) for i in (req.get("taskIds") or [req.get("taskId")])]  # several outputs of the same step: what they share is fixed
    texts, task = [], {}
    for tid in ids:
        task = p.need("Backlog", tid, "task") if p.find("Backlog", tid) else p.need("Archive", tid, "task")
        if not task.get("output_ref"):
            raise ChakraError("validation_failed", f"task {tid} has no saved output yet")
        texts.append(studioprojects.artifact_read(sctx, {"projectId": p.id, "path": task["output_ref"]})["content"])
    fmt = "json" if str(task["output_ref"]).endswith(".json") or texts[0].lstrip().startswith("{") else "markdown"  # not every output is markdown
    sections, holders = _merge(texts) if fmt == "markdown" else (_sections(texts[0]), {})
    if not sections:
        raise ChakraError("validation_failed", "the output has no headings (or JSON keys) to build a template from")
    name = str(req.get("name") or "").strip()
    out = policy.save(sctx, {"dataSource": "virtual", "kind": "template", "name": name, "scope": "",
                             "data": {"source": {"project": p.id, "task": task["id"], "templateId": task.get("task_template_id", ""), "outputs": len(texts)}, "format": fmt,
                                              "sections": sections, **({"placeholders": holders} if holders else {}), "tools": list(req.get("tools") or []), "skills": list(req.get("skills") or [])}})
    return {"id": out["id"], "sections": len(sections)}


def _template(ctx, name: str):
    return next((r for r in policy.rows(studio.studio_db(ctx), "template") if r["name"] == name), None)


def _layout_template(ctx, name: str, project_id: str | None = None):
    """The template a writer is shown. A plot template has one row for each saved version; the layout is built from the version the project started with (decisions 72 to 75), the newest when no
    project is given, never from the base row alone (that ignored every saved version). Other templates, and a name no plot row has, are looked up as before."""
    from . import plottemplates

    return next((r for r in plottemplates._plot_rows(_sctx(ctx), project_id) if r["name"] == name), None) or _template(ctx, name)


def retrieve(sctx, p, names: list[str], task: dict | None = None) -> str:
    """The text of the named tools (`tool` rows, tools.py) for a project and task. Plain code: no model, nothing written."""
    from . import tools
    by = {r["name"]: r["data"] for r in policy.rows(studio.studio_db(sctx), "tool")}
    out = []
    for n in names:
        if n in by and (text := tools.run(sctx, p, by[n], task)):
            out.append(f"{by[n].get('title') or n}:\n{text}")
    return "\n\n".join(out)


def template_skills(ctx, name: str) -> list[str]:
    row = _template(ctx, name) if name else None
    return [str(x) for x in (row["data"].get("skills") or [])] if row else []


def task_info(ctx, p, task: dict) -> str:
    """What a task is told about its surroundings before the work: the `auto` tools (the upstream map) and the tools its template names."""
    sctx = _sctx(ctx)
    row = _template(ctx, task.get("output_template", "")) if task.get("output_template") else None
    auto = [r["name"] for r in policy.rows(studio.studio_db(sctx), "tool") if r["data"].get("auto")]
    return retrieve(sctx, p, list(dict.fromkeys([*auto, *((row["data"].get("tools") or []) if row else [])])), task)


def _fill_of(f: dict) -> str:
    """What to write for one field of a plot template, in words a model follows."""
    t, hint = f.get("type"), f.get("hint") or ""
    from . import plottemplatedata

    child = f.get("ref") in plottemplatedata.CHILD_KINDS  # a part of another entry is named by its owner and its identifier
    one = f"the exact reference of one {f.get('ref')} written elsewhere, as `Entry name#Identifier`" if child else f"the exact name of one {f.get('ref')} written elsewhere"
    many = f"the exact references of {f.get('ref')} items, as `Entry name#Identifier`, separated by ;" if child else f"the exact names of {f.get('ref')} items, separated by ;"
    how = {"text": "plain text on one line", "number": f"a whole number from {f['min']} to {f['max']}" if "min" in f and "max" in f else "a whole number", "ref": one, "reflist": many,
           "importance": "one of primary, major, minor, contextual", "relation": "a relation name, in words, for example REALIZES", "registered": "a name from the project's list, in words", "weights": f"every {f.get('ref')} name with a number 0 to 3, like `Name 2; Other 3`",
           "enum": "one of " + ", ".join(f.get("values") or [])}.get(str(t), "text")
    return f"<fill: {hint} ({how}{'' if f.get('state') == 'required' else '; leave it out if nothing applies'})>"


def _plot_skeleton(row: dict, step: str) -> str:
    """The answer layout of a plot template (what `plotstores.parse` reads): a `##` heading for the section, a `###` heading for each entry, one `field: value` line for each field. A step
    (plan, hook, detail, order) asks only for the fields of that step."""
    d = row["data"]
    notes = [f"{n['title'].upper()}\n" + re.sub(r"(?m)^#{3,6}\s+", "- ", str(n.get("text") or "")) for n in d.get("notes") or []]  # guidance blocks the owner wrote: plain text, so they are not read as sections of the answer
    lines = [d.get("guidance", "").strip(), "", *[x for n in notes for x in (n, "")], "Answer in exactly this layout: a `##` heading for each section, a `###` heading with a short name for each entry, then one `field: value` line for each field. "
             "Write nothing before the first heading or after the last entry.", ""]
    steps = {f.get("step") for s in d["sections"] for f in s["fields"].values() if f.get("step")}
    mine = step if step in steps else ""
    kids = {}
    for s in d["sections"]:
        if s.get("parent"):
            kids.setdefault(s["parent"], []).append(s)
    for s in d["sections"]:
        if s.get("parent"):
            continue  # a child is written inside its parent's entry
        card = str(s.get("cardinality", "0..n"))
        many = card.endswith("n")
        lines += [f"## {s['heading']}", s.get("hint", ""), "Write one entry." if not many else ("Write one `###` entry for each one, at least one." if card.startswith("1") else "Write one `###` entry for each one; none if none applies."), "",
                  f"### <short name of this {s['kind']}>"]
        lines += [f"{n}: {_fill_of(f)}" for n, f in s["fields"].items() if not f.get("by") and (not mine or f.get("step") in (None, mine))]
        for c in kids.get(s["id"], []):
            cf = [(n, f) for n, f in c["fields"].items() if not f.get("by") and (not mine or f.get("step") in (None, mine))]
            if not cf:
                continue  # another step writes this child
            ccard = str(c.get("cardinality", "0..n"))
            lines += ["", f"After the fields above and still inside this entry, write {'one `####` entry' if not ccard.endswith('n') else 'a `####` entry for each one' + (', at least one' if ccard.startswith('1') else '; none if none applies')}, headed `#### {c['heading']}: <identifier>` "
                      f"(an identifier such as {'P1' if c.get('link') else 'M1'}, unique inside this entry). {c.get('hint', '')}".strip(),
                      f"#### {c['heading']}: <identifier>", *[f"{n}: {_fill_of(f)}" for n, f in cf]]
        lines.append("")
    if d.get("acceptance"):
        lines += ["It is accepted when: " + "; ".join(d["acceptance"]) + "."]
    return "\n".join(lines).strip()


def skeleton(ctx, req: dict) -> dict:
    """`{name}`: the template as text for a model: fixed parts given, slots marked to fill. `step` (the workflow step's key) picks the fields of a plot template written in more than one step."""
    row = _layout_template(ctx, str(req.get("name") or ""), req.get("projectId"))
    if not row:
        raise ChakraError("not_found", f"no template '{req.get('name')}'")
    if row["data"].get("product") == "plot" and any(s.get("fields") for s in row["data"].get("sections", [])):
        return {"text": _plot_skeleton(row, str(req.get("step") or "").rsplit("-", 1)[-1])}
    if row["data"].get("format") == "json":
        return {"text": json.dumps({x["heading"]: f"<fill: {x.get('hint', '')}>" for x in row["data"]["sections"]}, indent=2)}
    lines = ["Answer with exactly these sections, in this order. Keep every heading and fixed text as written; write only where it says <fill>.", ""]
    for s in row["data"]["sections"]:
        lines += ["#" * int(s.get("level", 2)) + " " + s["heading"], s.get("fixedText", ""), f"<fill: {s['hint']}>" if s.get("slot", True) and s.get("hint") else "<fill>" if s.get("slot", True) else "", ""]
    for name, ph in (row["data"].get("placeholders") or {}).items():
        lines.append(f"Replace {{{{{name}}}}} with: {ph.get('hint') or name}")
    return {"text": "\n".join(x for x in lines if x is not None).strip()}


def with_template(ctx, base: str, name: str, step: str = "", project_id: str | None = None) -> str:
    """The task's output description plus the template's structure (a missing template leaves it as it was)."""
    from . import lmstudio
    row = _layout_template(ctx, name, project_id)
    if lmstudio._json_schema(base) or re.search(r"json", base, re.I) or (row and row["data"].get("format") == "json"):
        return base  # a JSON answer follows its schema; a markdown skeleton would break it
    try:
        return (base.rstrip() + "\n\n" + skeleton(ctx, {"name": name, "step": step, "projectId": project_id})["text"]).strip()
    except ChakraError:
        return base


def check(ctx, req: dict) -> dict:
    """`{name, text}`: which fixed headings an answer lacks, and whether the order held."""
    row = _template(ctx, str(req.get("name") or ""))
    if not row:
        raise ChakraError("not_found", f"no template '{req.get('name')}'")
    text = str(req.get("text") or "")
    heads = [s["heading"] for s in row["data"]["sections"]]
    found = [(text.lower().find(h.lower()), h) for h in heads]
    pos = [p for p, _ in found if p >= 0]
    return {"missing": [h for p, h in found if p < 0], "inOrder": pos == sorted(pos), "unreplaced": sorted(set(re.findall(r"\{\{(\w+)\}\}", text)))}


# ---- Dhi's proposals from an audit
def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:30] or "step"


def suggest(ctx, req: dict) -> dict:
    """`{workflowId}`: turn what the audit found into changes where that can be done without judgement: a missing area gets a step from an existing task template of the
    app whose title or role matches the checklist item; a step with no template gets the template made from its own task; a reviewed step with no sheet gets `general`.
    The rest is returned as `skipped` for a person."""
    sctx = _sctx(ctx)
    db = studio.studio_db(ctx)
    wf = studio._get(sctx, "workflows", req.get("workflowId"), "workflow")
    steps = json.loads(wf["steps"] or "[]")
    templates = {t["id"]: t for t in studio._rows(sctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(sctx, "role_templates") if r["app"] == wf["app"]}
    made = {r["data"].get("source", {}).get("templateId"): r["name"] for r in policy.rows(db, "template") if r["data"].get("source", {}).get("templateId")}
    checks = {r["name"]: r["data"]["match"] for r in policy.rows(db, "checklist", "")}
    changes, skipped, last = [], [], steps[-1]["key"] if steps else ""
    taken = {s["key"] for s in steps}
    for f in audit(ctx, {"workflowId": wf["id"]})["findings"]:
        if f["level"] == "missing":
            m = checks.get(f["check"], {})
            cand = next((t for t in templates.values() if t["role_template_id"] in roles and t["id"] not in {s["taskTemplateId"] for s in steps}
                         and (any(w.lower() in t["title"].lower() for w in m.get("titleHas", [])) or any(w.lower() in roles[t["role_template_id"]]["name"].lower() for w in m.get("roleHas", [])))), None)
            key = _slug(f["check"])
            if cand and key not in taken:
                changes.append({"op": "add_step", "step": {"key": key, "taskTemplateId": cand["id"]}, "after": last})
                taken.add(key)
                last = key
                continue
        elif f["message"].startswith("No fixed output"):
            step = next(s for s in steps if s["key"] == f["step"])
            if step["taskTemplateId"] in made:
                changes.append({"op": "set_step", "key": step["key"], "fields": {"template": made[step["taskTemplateId"]]}})
                continue
        elif f["message"].startswith("Reviewed by a person"):
            changes.append({"op": "set_step", "key": f["step"], "fields": {"sheet": "general"}})
            continue
        skipped.append(f)
    return {"changes": changes, "skipped": skipped}


def propose_fixes(ctx, req: dict) -> dict:
    """`{workflowId}`: post what `suggest` could do as one proposal for a person to decide."""
    got = suggest(ctx, req)
    if not got["changes"]:
        raise ChakraError("validation_failed", "the audit found nothing that can be changed without a decision: see `skipped`")
    out = propose(ctx, {"workflowId": req.get("workflowId"), "changes": got["changes"], "reason": "From the workflow audit."})
    return {**out, "changes": len(got["changes"]), "skipped": len(got["skipped"])}


# ---- fill a template slot by slot
ACTIONS = policy.SLOT_ACTIONS


def _bullets(text: str) -> list[tuple[int, str]]:
    out = []
    for ln in text.splitlines():
        m = re.match(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*\S)\s*$", ln)
        if m:
            out.append((len(m.group(1).replace("\t", "    ")), re.sub(r"[*_`]", "", m.group(2))[:200]))
    return out


def _act(sctx, base: dict, action: str, text: str, epics: dict) -> list[str]:
    made = []
    if action == "create_tasks":
        for _, title in _bullets(text):
            made.append(studioprojects.task_add(sctx, base | {"record": {"title": title}})["task"]["id"])
    elif action == "create_epics":
        p = studioprojects._p(sctx, base, write=False)
        ms = p.rows("Milestones")
        ms_id = ms[0]["id"] if ms else studioprojects.milestone_save(sctx, base | {"name": "Plan"})["milestone"]["id"]
        for ind, title in _bullets(text):
            if ind == 0:
                eid = studioprojects.epic_save(sctx, base | {"title": title, "milestoneId": ms_id})["epic"]["id"]
                epics[title.lower()] = eid
                made.append(eid)
    else:  # create_items: a story under an epic when it is an indented bullet below that epic's line
        parent = ""
        for ind, title in _bullets(text):
            if ind == 0 and title.lower() in epics:
                parent = epics[title.lower()]
                continue
            made.append(studioprojects.item_save(sctx, base | {"title": title, **({"epicId": parent} if parent and ind > 0 else {})})["item"]["id"])
    return made


def fill(ctx, req: dict) -> dict:
    """`{projectId, taskId, name, harness?, model?}`: write a task's output from a template, one slot per model call, so a small model only has to write one part at a time.
    Fixed text is copied, never asked of the model. A slot whose row has `action` (one of ACTIONS) also becomes Yojana items. The result is saved as the task's output."""
    from . import briefs, dhi
    _person(ctx, req)
    sctx = handover._ctxs(ctx)[0]  # the studio context in the studio's project space
    base = {k: req[k] for k in ("appId", "actorId", "projectId") if k in req}
    p = studioprojects._p(sctx, req)
    task = studioprojects._own_task(p, req.get("taskId"))
    row = _template(ctx, str(req.get("name") or ""))
    if not row:
        raise ChakraError("not_found", f"no template '{req.get('name')}'")
    if row["data"].get("format") == "json":
        raise ChakraError("validation_failed", "slot-by-slot filling is for markdown outputs; a JSON output follows its schema")
    brief = briefs.build(sctx, p, task | {"output_template": row["name"]}, req)  # the template's skills and tool information come with it
    runtime, model = str(req.get("harness") or "lmstudio"), str(req.get("model") or "")
    parts, done, made, epics = [], [], {}, {}
    for s in row["data"]["sections"]:
        head = "#" * int(s.get("level", 2)) + " " + s["heading"]
        text = s.get("fixedText", "")
        if s.get("slot", True):
            ask = (f"{brief['user']}\n\nWrite only the part that goes under the heading \"{s['heading']}\". {s.get('hint', '')}\n"
                   f"Do not write the heading itself, and do not write other sections.\n\nAlready written:\n" + "\n\n".join(parts))
            body = dhi.model_answer(sctx, runtime, model, brief["system"], ask).strip()
            body = re.sub(rf"(?im)^#+\s*{re.escape(s['heading'])}\s*\n", "", body, count=1).strip()
            text = (text + "\n" + body).strip()
            done.append(s["heading"])
            if s.get("action") in ACTIONS:
                made[s["heading"]] = _act(sctx, base, s["action"], body, epics)
        parts.append(head + "\n" + text)
    content = "\n\n".join(parts) + "\n"
    for name in dict.fromkeys(re.findall(r"\{\{(\w+)\}\}", content)):  # the changing data inside the fixed text
        ph = (row["data"].get("placeholders") or {}).get(name, {})
        src = str(ph.get("source", "ai"))
        if src.startswith("task:"):
            value = str(task.get(src[5:], ""))
        elif src.startswith("tool:"):
            value = retrieve(sctx, p, [src[5:]])
        else:
            value = dhi.model_answer(sctx, runtime, model, brief["system"], f"{brief['user']}\n\nGive only the value for {ph.get('hint') or name}. No explanation.\n\nThe text so far:\n{content}").strip()
        content = content.replace("{{" + name + "}}", value)
    path = task.get("output_ref") or f"{task['id']}.md"
    studioprojects.artifact_save(sctx, base | {"taskId": task["id"], "path": path, "content": content, "reason": f"filled from template {row['name']}"})
    if not task.get("output_ref"):
        studioprojects.task_update(sctx, base | {"taskId": task["id"], "record": {"output_ref": path}})
    return {"path": path, "filled": done, "created": made}


def options(ctx, req: dict) -> dict:
    """What the template editor offers: tools, slot actions, skills, and finished outputs a template can be built from."""
    sctx = _sctx(ctx)
    outputs = []
    for pr in studio._rows(sctx, "studio_projects"):
        for tab in ("Backlog", "Archive"):
            outputs += [{"projectId": pr["id"], "project": pr["name"], "taskId": t["id"], "title": t["title"], "ref": t["output_ref"]}
                        for t in projects._rows(sctx, pr["id"], tab) if t.get("output_ref")]
    return {"tools": [r["name"] for r in policy.rows(studio.studio_db(sctx), "tool")], "actions": list(policy.SLOT_ACTIONS), "skills": [{"id": k["id"], "name": k["name"]} for k in studio._rows(sctx, "skills")],
            "fields": ["title", "objective", "inputs", "acceptance"], "outputs": outputs[:300]}


COMMANDS = {("template", "options"): options, ("workflow", "suggest"): suggest, ("workflow", "propose-fixes"): propose_fixes, ("template", "fill"): fill, ("workflow", "difficulty"): difficulty, ("workflow", "audit"): audit, ("workflow", "propose"): propose, ("workflow", "approve"): approve,
            ("template", "from-run"): template_from_run, ("template", "skeleton"): skeleton, ("template", "check"): check}
