"""Section patches (spec `plot-v2-section-patches`): a correction changes one section of one artifact, not the whole output.

A patch names its issue, the artifact, the section, the hash the section had when the issue was found (`old_hash`), an operation and the replacement. It is applied only when the section still has that
hash, lies inside the issue's own scope, and is not owner text. The artifact is then rebuilt into a candidate graph version; if the rebuild is blocked the artifact is put back, so a failed patch never
publishes anything and the accepted version stays. Deterministic fixes (a reference with a typo, a renamed name) are made here by code; only creative changes are asked of a model, section by section.
"""
from __future__ import annotations

import difflib
import json
import re

import networkx as nx

from . import plotgraph, plotissues, plottemplates, studio, studioprojects
from .errors import ChakraError

OPS = ("replace_section", "replace_text", "supplement")
PATCH_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": ["patches"], "properties": {"patches": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["issue", "replacement"], "properties": {"issue": {"type": "string"}, "replacement": {"type": "string"}, "note": {"type": "string"}}}}}})


def _task_of(p, artifact: str) -> dict | None:
    return next((t for t in [*p.rows("Archive"), *p.rows("Backlog")] if t.get("output_ref") == artifact), None)


def _read(ctx, p, artifact: str) -> tuple[str, dict]:
    t = _task_of(p, artifact)
    if not t:
        raise ChakraError("not_found", f"no task wrote {artifact}")
    me = {"projectId": p.id, "actorId": t["assignee_id"]}
    return studioprojects.artifact_read(ctx, me | {"path": artifact})["content"], me | {"taskId": t["id"]}


def _span(text: str, section: str) -> tuple[int, int]:
    hit = next(((s, e) for _, (s, e, slug) in plotgraph._sections(text).items() if slug == section), None)
    if not hit:
        raise ChakraError("not_found", f"no section '{section}' in the artifact")
    return hit


def rebuild(ctx, p, stage: str, accept: bool = False) -> dict:
    """A new candidate from the stage's outputs, read by the pinned contract. Raises when the build is blocked."""
    from . import plotbuild

    sid = next((s["id"] for s in studio._rows(ctx, "stages") if s["name"] == stage), "")
    docs = plotbuild.collect(ctx, p, sid) if sid else []
    contract = plottemplates.contract_for(ctx, p.id, stage)
    docs = [{**d, "contract": contract} for d in docs] if contract else docs
    out = plotgraph.build(ctx, {"projectId": p.id, "stage": stage, "phase": "correction", "documents": docs, "actor": "plotpatch", "accept": accept})
    if out.get("blocked"):
        raise ChakraError("validation_failed", "; ".join(out["failures"])[:600])
    return out


def apply(ctx, p, patch: dict, issue: dict, authorised: bool = False) -> dict:
    """One patch: returns `{status: applied|rejected, reason?, version?}`. Nothing changes when it is rejected."""
    art, section = str(patch["artifact"]), str(patch["section"])
    op = patch.get("op", "replace_section")
    if op not in OPS:
        return {"status": "rejected", "reason": f"unknown operation '{op}'"}
    sc = issue.get("scope") or {}
    if sc and (sc.get("artifact") != art or sc.get("section") != section):
        return {"status": "rejected", "reason": f"out of scope: the issue names {sc.get('artifact')} {sc.get('section')}"}
    text, me = _read(ctx, p, art)
    try:
        a, b = _span(text, section)
    except ChakraError as e:
        return {"status": "rejected", "reason": e.message}
    if plotgraph._hash(text[a:b]) != patch["old_hash"]:
        return {"status": "rejected", "reason": "stale: the section changed since the issue was found"}
    if sc.get("evidence") == "owner_provided" and op != "supplement" and not authorised:
        return {"status": "rejected", "reason": "owner text is supplemented, never replaced, unless the owner authorises it"}
    old = text[a:b]
    if op == "replace_section":
        head = old.splitlines()[0] if old.strip() else ""
        new = patch["replacement"] if patch["replacement"].lstrip().startswith(head.split()[0] if head else "#") else head + "\n" + patch["replacement"]
        new = new.rstrip() + "\n"
        text2 = text[:a] + new + text[b:]
    elif op == "replace_text":
        if str(patch.get("old", "")) not in old:
            return {"status": "rejected", "reason": "the text to replace is not in the section"}
        text2 = text[:a] + old.replace(patch["old"], patch["replacement"]) + text[b:]
    else:
        text2 = text[:b].rstrip("\n") + "\n" + patch["replacement"].strip("\n") + "\n" + text[b:]
    stage = issue.get("stage", "")
    c = plottemplates.contract_for(ctx, p.id, stage)
    if c:  # the patched section may not add a template error the old one did not have
        was = {(e["entity"], e["field"], e["message"]) for e in plottemplates.parse_stage(text, c["template"], c["refSyntax"])["errors"]}
        now = [e for e in plottemplates.parse_stage(text2, c["template"], c["refSyntax"])["errors"] if (e["entity"], e["field"], e["message"]) not in was]
        if now:
            return {"status": "rejected", "reason": "the patch breaks the template: " + plottemplates.correction_request(now, 4)}
    studioprojects.artifact_save(ctx, me | {"path": art, "content": text2, "reason": f"patch of {issue['id']}"})
    try:
        out = rebuild(ctx, p, stage)
    except ChakraError as e:  # the artifact goes back as it was: nothing is published
        studioprojects.artifact_save(ctx, me | {"path": art, "content": text, "reason": f"patch of {issue['id']} undone"})
        return {"status": "rejected", "reason": "the rebuild was blocked: " + e.message}
    return {"status": "applied", "version": out.get("version"), "impact": impact(ctx, p, issue)}


# ---- root cause first: what code can fix by itself
def deterministic(ctx, p, issue: dict) -> dict | None:
    """A patch made by code, or None when the issue needs a model. Only an invalid reference with exactly one near match among the nodes of that kind qualifies."""
    if issue["cls"] != "invalid_reference" or not issue["scope"] or not issue["rule"]:
        return None
    folder = plotgraph.folder_of(ctx, p.id)
    g, _ = plotgraph.load_latest(folder)
    node = issue["entity"] if issue["entity"] in g else ""
    if not node:
        return None
    for ref in g.nodes[node]["unresolved"]:
        label, _, value = ref.partition(": ")
        store = plotgraph.LABELS.get(label, ("", False, ""))[2]
        titles = [a["title"] for _, a in g.nodes(data=True) if not store or a["store"] == store]
        near = difflib.get_close_matches(value, titles, n=2, cutoff=0.85)
        if len(near) == 1 and near[0] != value:
            sc = issue["scope"]
            return {"issue": issue["id"], "artifact": sc["artifact"], "section": sc["section"], "old_hash": sc["baseHash"], "op": "replace_text", "old": value, "replacement": near[0]}
    return None


def rename(ctx, p, node_id: str, new_name: str) -> dict:
    """A character, place or other node gets a new display name. Its own heading changes and keeps its id (a `formerly:` line), and the sections that refer to it are edited in the reference fields only.
    Other documents are not touched. Every edit is an ordinary patch, so a stale or locked section is rejected, not forced."""
    folder = plotgraph.folder_of(ctx, p.id)
    g, _ = plotgraph.load_latest(folder)
    if node_id not in g:
        raise ChakraError("not_found", f"no node {node_id}")
    old = g.nodes[node_id]["title"]
    db = plotissues.db_of(folder)
    targets = [(node_id, True), *((s, False) for s in sorted({*g.predecessors(node_id), *g.successors(node_id)}) if s != node_id)]
    done: list[dict] = []
    for nid, own in targets:
        sc = plotissues.locate(db, nid)
        if not sc:
            continue
        text, _ = _read(ctx, p, sc["artifact"])
        a, b = _span(text, sc["section"])
        sec = text[a:b]
        if own:
            first, _, rest = sec.partition("\n")
            new_sec = first.replace(old, new_name, 1) + f"\nformerly: {old}\n" + rest
        else:
            new_sec = re.sub(r"(?m)^([A-Za-z][\w ]*:\s*.*?)\b" + re.escape(old) + r"\b", lambda m: m.group(1) + new_name, sec)
        if new_sec == sec:
            continue
        r = apply(ctx, p, {"artifact": sc["artifact"], "section": sc["section"], "old_hash": plotgraph._hash(sec), "op": "replace_section", "replacement": new_sec},
                  {"id": f"rename:{node_id}", "stage": g.nodes[nid]["stage"], "scope": {}})
        done.append({"node": nid, **r})
    return {"node": node_id, "from": old, "to": new_name, "edits": done}


def impact(ctx, p, issue: dict) -> dict:
    """What a change touches, by typed edges: the units to judge again. It never rewrites them."""
    folder = plotgraph.folder_of(ctx, p.id)
    g, _ = plotgraph.load_latest(folder)
    ent = [i for i in (issue.get("affected") or [issue.get("entity", "")]) if i in g]
    near = sorted({n for i in ent for n in nx.single_source_shortest_path_length(nx.Graph(g), i, cutoff=1)} - set(ent))
    kinds: dict[str, list[str]] = {}
    for n in near:
        kinds.setdefault(g.nodes[n]["kind"], []).append(n)
    return {"changed": ent, "judgeAgain": {k: v[:15] for k, v in kinds.items() if k in ("event", "chapter", "sequence", "relationship", "character")}}


# ---- the correction round
def _mark(db, iid: str, status: str, note: str) -> None:
    with db:
        db.execute("UPDATE issue SET status=?, result=CASE WHEN ?!='' THEN ? ELSE result END, updated=? WHERE id=?", (status, note, note[:400], plotissues._now(), iid))


def apply_round(ctx, p, task: dict, me: dict) -> dict:
    """Code step of a correction sprint: the issues listed in the task's inputs are patched, grouped by artifact. A deterministic fix is made by code; for the rest the patches the model gave (the output of
    the fix task this one waits for) are used. An issue that was patched is `verification_pending`; one whose patch was rejected is `reopened` with the reason."""
    ids = [x for x in re.findall(r"ISS-\d{3}", task.get("inputs", ""))]
    folder = plotgraph.folder_of(ctx, p.id)
    db = plotissues.db_of(folder)
    given: dict[str, str] = {}
    for dep in (d for d in task.get("depends_on", "").split(";") if d):
        t = p.find("Backlog", dep) or p.find("Archive", dep)
        if t and t.get("kind") == "fix" and t.get("output_ref"):
            try:
                body = json.loads(studioprojects.artifact_read(ctx, me | {"path": t["output_ref"]})["content"])
                given |= {x["issue"]: x["replacement"] for x in body.get("patches", []) if isinstance(x, dict) and "issue" in x and "replacement" in x}
            except (ValueError, KeyError, ChakraError):
                pass
    applied, rejected = [], []
    for iid in ids:
        issue = next((x for x in plotissues.of(db) if x["id"] == iid), None)
        if not issue or issue["status"] not in ("assigned", "reopened", "confirmed"):
            continue
        patch = deterministic(ctx, p, issue)
        if not patch and iid in given and issue["scope"]:
            sc = issue["scope"]
            patch = {"issue": iid, "artifact": sc["artifact"], "section": sc["section"], "old_hash": sc["baseHash"], "op": "replace_section", "replacement": given[iid]}
        if not patch:
            rejected.append({"issue": iid, "reason": "no patch: the issue names no section, or the model gave none"})
            _mark(db, iid, "reopened", "no patch was made")
            continue
        r = apply(ctx, p, patch, issue)
        if r["status"] == "applied":
            _mark(db, iid, "verification_pending", "")
            applied.append(iid)
        else:
            rejected.append({"issue": iid, "reason": r["reason"]})
            _mark(db, iid, "reopened", f"patch rejected: {r['reason']}")
    return {"score": 100 if not rejected else 50, "failures": len(rejected), "checked": len(ids), "failed": [f"{x['issue']}: {x['reason']}" for x in rejected],
            "summary": f"{len(applied)} issues patched, {len(rejected)} rejected." + ("".join(f" {x['issue']}: {x['reason']}." for x in rejected))[:600]}


def apply_cmd(ctx, req: dict) -> dict:
    """`{projectId, issue, replacement?, authorised?}`: apply a patch for one issue now (the deterministic one when no replacement is given). For the owner, outside a sprint."""
    p = studioprojects._p(ctx, req, manager=True)
    db = plotissues.db_of(plotgraph.folder_of(ctx, p.id))
    issue = next((x for x in plotissues.of(db) if x["id"] == str(req.get("issue"))), None)
    if not issue:
        raise ChakraError("not_found", "no such issue")
    patch = deterministic(ctx, p, issue)
    if not patch:
        sc = issue["scope"]
        if not sc or not req.get("replacement"):
            raise ChakraError("validation_failed", "this issue needs a replacement for its section (and it must name one)")
        patch = {"issue": issue["id"], "artifact": sc["artifact"], "section": sc["section"], "old_hash": sc["baseHash"], "op": req.get("op", "replace_section"), "replacement": str(req["replacement"])}
    return apply(ctx, p, patch, issue, bool(req.get("authorised")))


def rename_cmd(ctx, req: dict) -> dict:
    p = studioprojects._p(ctx, req, manager=True)
    return rename(ctx, p, str(req.get("node") or ""), str(req.get("name") or ""))


COMMANDS = {("studio", "plot2-patch"): apply_cmd, ("studio", "plot2-rename"): rename_cmd}
