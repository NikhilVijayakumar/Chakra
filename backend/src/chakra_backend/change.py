"""Changes to the AI employees' own setup, proposed by anyone and applied only when a person approves (same decision as a workflow change).

A change is a list of steps from a fixed set: `set` (fields of one role, task template or employee), `append` (one skill or tool onto a list field),
`add_skill` (a new skill) and `hire` (one more employee in a division). Which tables and fields may be changed is `ALLOWED` below: a security boundary, so code.
Nothing is written while proposing; every step is checked then, and again when applied, so a stale proposal fails whole instead of half-applying.
"""
from __future__ import annotations

import json

from . import dhi, policy, proposal, studio, writes
from .errors import ChakraError

CHANGE_TITLE = proposal.CHANGE_TITLE
ALLOWED = {
    "role_templates": ("goal_template", "responsibility", "skill_ids", "rubric"),
    "task_templates": ("objective", "skill_ids", "tools", "input_spec", "output_schema", "acceptance", "validation_rules"),
    "virtual_employees": ("goal", "backstory"),
}
LISTS = ("skill_ids", "tools")  # semicolon-separated fields `append` may add to
MAX = 4000


def _text(v, what: str) -> str:
    s = str(v if v is not None else "").strip()
    if not s or len(s) > MAX:
        raise ChakraError("validation_failed", f"{what} must be 1 to {MAX} characters")
    return s


def _row(sctx, table: str, rid) -> dict:
    if table not in ALLOWED:
        raise ChakraError("validation_failed", f"'{table}' cannot be changed here: {', '.join(ALLOWED)}")
    return studio._get(sctx, table, str(rid or ""), table.rstrip("s").replace("_", " "))


def _plan(sctx, steps) -> list[tuple]:
    """Each step checked against today's data: (kind, content id, record) to write, or ('hire', request)."""
    if not isinstance(steps, list) or not steps:
        raise ChakraError("validation_failed", "give the steps as a non-empty list")
    skills = {r["id"] for r in studio._rows(sctx, "skills")}
    tools = {r["name"] for r in policy.rows(sctx.db, "tool", "")}
    out, pending = [], {}  # pending: edits of the same row earlier in this change
    for s in steps:
        op = s.get("op")
        if op in ("set", "append"):
            cur = pending.get((s.get("table"), s.get("id"))) or _row(sctx, s.get("table"), s.get("id"))
            rec = dict(cur)
            if op == "set":
                fields = s.get("fields")
                if not isinstance(fields, dict) or not fields or any(f not in ALLOWED[s["table"]] for f in fields):
                    raise ChakraError("validation_failed", f"fields must be some of: {', '.join(ALLOWED[s['table']])}")
                for f, v in fields.items():
                    rec[f] = _text(v, f)
            else:
                f, v = s.get("field"), _text(s.get("value"), "value")
                if f not in LISTS or f not in ALLOWED[s["table"]]:
                    raise ChakraError("validation_failed", f"'{f}' is not a list field of {s['table']}")
                if v not in (skills if f == "skill_ids" else tools):
                    raise ChakraError("validation_failed", f"no {'skill' if f == 'skill_ids' else 'tool'} '{v}'")
                have = [x for x in str(rec.get(f) or "").split(";") if x]
                rec[f] = ";".join([*have, v] if v not in have else have)
            pending[(s["table"], s["id"])] = rec
            out.append(("save", s["table"], rec))
        elif op == "add_skill":
            name = _text(s.get("name"), "name")
            if any(r["name"].strip().lower() == name.lower() for r in studio._rows(sctx, "skills")):
                raise ChakraError("validation_failed", f"a skill named '{name}' exists")
            out.append(("skill", "skills", {"name": name, "description": _text(s.get("description"), "description")}))
        elif op == "hire":
            studio._get(sctx, "divisions", str(s.get("divisionId") or ""), "division")
            studio._get(sctx, "role_templates", str(s.get("roleTemplateId") or ""), "role template")
            out.append(("hire", "", {"divisionId": s["divisionId"], "roleTemplateId": s["roleTemplateId"]}))
        else:
            raise ChakraError("validation_failed", f"unknown step '{op}': set, append, add_skill or hire")
    return out


def propose(ctx, req: dict) -> dict:
    """`{title, steps, reason}`: checked now, applied only when a person approves."""
    sctx = studio.studio_ctx(ctx)
    _plan(sctx, req.get("steps"))
    body = json.dumps({"steps": req["steps"], "reason": str(req.get("reason") or "")[:500]})
    return proposal.post(ctx, "Operations", CHANGE_TITLE + _text(req.get("title"), "title")[:120], body)


def approve(ctx, req: dict) -> dict:
    """`{proposalId, actorId}`: a person with the right to approve plans applies every step."""
    sctx, cctx, actor, p, t = proposal._decide(ctx, req, "approve")
    if not t["title"].startswith(CHANGE_TITLE):
        raise ChakraError("validation_failed", "not a studio change")
    done = 0
    for kind, cid, rec in _plan(sctx, json.loads(t["description"])["steps"]):
        if kind == "hire":
            studio.employee_hire(sctx, {"actorId": actor, **rec})
        else:
            if kind == "skill":
                rec = {"id": writes.next_id(sctx.db, sctx.registry.get("skills")), "source_path": "", "status": "active", **rec}
            studio._save(sctx, cid, rec)
        done += 1
    proposal._close(sctx, p, t, "Approved: the change is applied.", "approved")
    dhi.log(ctx, actor, "studio-change", t["title"], f"{done} steps")
    return {"applied": done}


COMMANDS = {("change", "propose"): propose, ("change", "approve"): approve}
