"""Changes to the AI employees' own setup, proposed by anyone and applied only when a person approves (same decision as a workflow change).

A change is a list of steps from a fixed set: `set` (fields of one role, task template or employee), `append` (one skill or tool onto a list field),
`add_skill` (a new skill), `add_output_template` (a shared output structure) and `hire` (one more employee in a division). Which tables and fields may be changed is `ALLOWED` below: a security boundary, so code.
`add_role` and `add_template` make a new role with its tasks (skills by name; `ref` names a new role for later steps); names must follow the `naming` rules (alignment.py).
Nothing is written while proposing; every step is checked then, and again when applied, so a stale proposal fails whole instead of half-applying.
"""
from __future__ import annotations

import json

from . import alignment, dhi, policy, proposal, studio, writes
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


def _list(v) -> list[str]:
    return [str(x).strip() for x in (v if isinstance(v, list) else str(v or "").split(";")) if str(x).strip()]


def _names(v, by_name: dict, new: set) -> list[str]:
    """Skill names a role or task uses: ones that exist, or that an add_skill step of this change makes."""
    out = _list(v)
    for n in out:
        if n.strip().lower() not in by_name and n.strip().lower() not in new:
            raise ChakraError("validation_failed", f"no skill '{n}': add it first with add_skill, or use the name of one that exists")
    return out


def _name(sctx, kind: str, name: str) -> None:
    if problem := alignment.name_problem(sctx, kind, name):
        raise ChakraError("validation_failed", problem)


def _check_new(sctx, cid: str, rec: dict) -> None:
    """The studio's own rules for a new role (app, level), on a record that is not saved."""
    full = {c: "" for c in sctx.registry.get(cid).columns} | {"app": rec["app"], "level": rec["level"], "reports_to_level": ""}
    studio.SIMPLE[cid][1](full, sctx)


def _plan(sctx, steps) -> list[tuple]:
    """Each step checked against today's data: (kind, content id, record) to write, or ('hire', request)."""
    if not isinstance(steps, list) or not steps:
        raise ChakraError("validation_failed", "give the steps as a non-empty list")
    skills = {r["id"] for r in studio._rows(sctx, "skills")}
    tools = {r["name"] for r in policy.rows(sctx.db, "tool", "")}
    skills_by_name = {r["name"].strip().lower(): r["id"] for r in studio._rows(sctx, "skills")}
    new_skills: set[str] = set()  # skills an add_skill step of this change makes
    refs: set[str] = set()  # roles an add_role step of this change makes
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
            _name(sctx, "skill", name)
            if name.lower() in skills_by_name or name.lower() in new_skills:
                raise ChakraError("validation_failed", f"a skill named '{name}' exists")
            new_skills.add(name.lower())
            out.append(("skill", "skills", {"name": name, "description": _text(s.get("description"), "description")}))
        elif op == "add_role":
            rec = {k: _text(s.get(k), k) for k in ("name", "section", "department", "level", "goalTemplate", "responsibility", "rubric", "app")}
            _name(sctx, "role", rec["name"])
            _check_new(sctx, "role_templates", rec)
            out.append(("role", "role_templates", {**rec, "ref": _text(s.get("ref"), "ref"), "skills": _names(s.get("skills"), skills_by_name, new_skills)}))
            refs.add(s["ref"])
        elif op == "add_template":
            ref, rid = s.get("roleRef"), s.get("roleId")
            if (ref not in refs) and not (rid and any(r["id"] == rid for r in studio._rows(sctx, "role_templates"))):
                raise ChakraError("validation_failed", "add_template needs roleRef (a role added earlier in this change) or the id of an existing role")
            rec = {k: _text(s.get(k), k) for k in ("title", "objective", "inputSpec", "outputSchema", "acceptance")}
            _name(sctx, "task", rec["title"])
            rec |= {"validationRules": str(s.get("validationRules") or "").strip()}
            bad = [x for x in _list(s.get("tools")) if x not in tools]
            if bad:
                raise ChakraError("validation_failed", f"no tool '{bad[0]}'")
            out.append(("template", "task_templates", {**rec, "roleRef": ref or "", "roleId": rid or "", "tools": _list(s.get("tools")), "skills": _names(s.get("skills"), skills_by_name, new_skills)}))
        elif op == "add_output_template":
            name = _text(s.get("name"), "name")
            if any(r["name"].lower() == name.lower() for r in policy.rows(sctx.db, "template")):
                raise ChakraError("validation_failed", f"an output template named '{name}' exists")
            data = {"sections": s.get("sections"), **({"tools": _list(s["tools"])} if s.get("tools") else {}), **({"skills": _list(s["skills"])} if s.get("skills") else {})}
            policy.check(sctx.db, "template", data)
            out.append(("otemplate", "", {"name": name, "data": data}))
        elif op == "hire":
            studio._get(sctx, "divisions", str(s.get("divisionId") or ""), "division")
            if s.get("roleRef") not in refs:
                studio._get(sctx, "role_templates", str(s.get("roleTemplateId") or ""), "role template")
            out.append(("hire", "", {"divisionId": s["divisionId"], "roleTemplateId": s.get("roleTemplateId") or "", "roleRef": s.get("roleRef") or ""}))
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
    done, made, ids = 0, {}, {}  # made: role ref -> id; ids: skill name -> id
    for kind, cid, rec in _plan(sctx, json.loads(t["description"])["steps"]):
        sk = lambda names: [ids.get(n.strip().lower()) or next(r["id"] for r in studio._rows(sctx, "skills") if r["name"].strip().lower() == n.strip().lower()) for n in names]  # noqa: E731
        if kind == "role":
            made[rec["ref"]] = studio._simple_add("role_templates")(sctx, {**{k: v for k, v in rec.items() if k not in ("ref", "skills")}, "skillIds": sk(rec["skills"]), "source": "design"})["role_template"]["id"]
        elif kind == "template":
            studio._simple_add("task_templates")(sctx, {"roleTemplateId": made.get(rec["roleRef"]) or rec["roleId"], "title": rec["title"], "objective": rec["objective"], "inputSpec": rec["inputSpec"],
                                                        "outputSchema": rec["outputSchema"], "acceptance": rec["acceptance"], "validationRules": rec["validationRules"], "skillIds": sk(rec["skills"]),
                                                        "tools": rec["tools"], "source": "design"})
        elif kind == "otemplate":
            policy.save(sctx, {"kind": "template", "name": rec["name"], "data": rec["data"], "dataSource": "virtual"})
        elif kind == "hire":
            studio.employee_hire(sctx, {"actorId": actor, "divisionId": rec["divisionId"], "roleTemplateId": made.get(rec["roleRef"]) or rec["roleTemplateId"]})
        else:
            if kind == "skill":
                rec = {"id": writes.next_id(sctx.db, sctx.registry.get("skills")), "source_path": "", "status": "active", **rec}
                ids[rec["name"].strip().lower()] = rec["id"]
            studio._save(sctx, cid, rec)
        done += 1
    proposal._close(sctx, p, t, "Approved: the change is applied.", "approved")
    dhi.log(ctx, actor, "studio-change", t["title"], f"{done} steps")
    return {"applied": done}


COMMANDS = {("change", "propose"): propose, ("change", "approve"): approve}
