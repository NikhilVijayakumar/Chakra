"""Versioned ``chakra-bundle/1`` import and export for Chakra Studio (``dharma.sqlite``).

A bundle has two views of the same studio. The top-level lists are the exchange shape Vyasa reads and writes. ``chakra``
holds every column of every definition plus the studio documents (skill texts, knowledge), so Chakra to Chakra loses
nothing; when it is present, import uses it and ignores the lists. Projects, runs and portrait images are not carried.
"""
from __future__ import annotations

import json

from . import db as dbm, studio, vfs
from .errors import ChakraError

BUNDLE_SCHEMA = "chakra-bundle/1"


# everything that defines a studio, in the order a reader of the file would want it
DEFINITIONS = ("genre_packs", "skills", "divisions", "stages", "role_templates", "task_templates", "workflows", "virtual_employees")


def _existing(ctx, cid: str) -> dict[str, dict]:
    return {str(r["id"]): r for r in dbm.effective_rows(ctx.db, ctx.registry.get(cid))}


def _put(ctx, cid: str, rec: dict, seen: dict, overwrite: bool, *, merge: bool = False) -> bool:
    rid = str(rec["id"])
    old = seen.get(rid)
    if old is not None:
        if not overwrite:
            return False
        if merge:  # the exchange shape lacks some columns: a blank must not wipe what is here
            rec = old | {k: v for k, v in rec.items() if v != ""}
    studio._store_no_commit(ctx, ctx.registry.get(cid), rec)
    seen[rid] = rec
    return True


def _text(value) -> str:
    return value if isinstance(value, str) else "\n".join(str(x) for x in value or [])


def _items(value) -> list[str]:
    return [x for x in str(value or "").split(";") if x]


def _lines(value) -> list[str]:
    return [x for x in str(value or "").split("\n") if x]


def _restore(ctx, data, overwrite: bool) -> dict:
    """Import the ``chakra`` section: rows as they are, then documents. The file is untrusted, so check before writing."""
    if not isinstance(data, dict):
        raise ChakraError("validation_failed", "chakra must be an object")
    rows, docs = data.get("rows") or {}, data.get("documents") or {}
    if not isinstance(rows, dict) or not isinstance(docs, dict) or set(rows) - set(DEFINITIONS):
        raise ChakraError("validation_failed", "chakra.rows holds studio definitions only, chakra.documents is path to text")
    for cid, items in rows.items():
        if not isinstance(items, list) or not all(isinstance(r, dict) and r.get("id") for r in items):
            raise ChakraError("validation_failed", f"chakra.rows.{cid} must be a list of records with an id")
        if any(isinstance(v, (dict, list)) for r in items for v in r.values()):
            raise ChakraError("validation_failed", f"chakra.rows.{cid} values must be plain text or numbers")
        for r in items:
            portrait = str(r.get("portrait_path") or "").replace("\\", "/")
            if portrait.startswith("/") or ":" in portrait or ".." in portrait.split("/"):
                raise ChakraError("validation_failed", f"portrait_path of {r['id']} must stay inside the images folder")
    for path, body in docs.items():
        if not isinstance(body, str) or ".." in path.replace("\\", "/").split("/") or path.startswith("projects/") or not path.strip("/\\"):
            raise ChakraError("validation_failed", f"bad document '{path}'")

    counts, conflicts = {}, {}
    try:
        for cid in DEFINITIONS:
            columns = ctx.registry.get(cid).columns
            seen = _existing(ctx, cid)
            counts[cid] = 0
            for r in rows.get(cid, []):
                rec = {c: r.get(c, "") for c in columns}
                old = seen.get(str(rec["id"]))
                if old is not None and all(str(old[c]) == str(rec[c]) for c in columns):
                    continue
                if old is not None and not overwrite:
                    conflicts.setdefault(cid, []).append(str(rec["id"]))
                    continue
                _put(ctx, cid, rec, seen, overwrite)
                counts[cid] += 1
        ctx.db.commit()
    except BaseException:
        ctx.db.rollback()
        raise

    counts["documents"] = 0
    for path, body in docs.items():
        old = vfs.read(ctx, path)
        if old == body:
            continue
        if old is not None and not overwrite:
            conflicts.setdefault("documents", []).append(path)
            continue
        vfs.write(ctx, path, body)
        counts["documents"] += 1
    return {"ok": True, "imported": counts, "conflicts": conflicts}


def bundle_push(ctx, req: dict) -> dict:
    """Import a ``chakra-bundle/1`` payload into ``dharma.sqlite``. Existing records are kept unless ``overwrite`` is true."""
    if not isinstance(req, dict) or req.get("schema_version") != BUNDLE_SCHEMA:
        raise ChakraError("validation_failed", f"schema_version must be {BUNDLE_SCHEMA}")
    if ctx.scope:  # an import writes shared skills and any app's rows: not for an app confined to its own studio
        raise ChakraError("forbidden", "bundle import is for the managing apps and the CLI")
    overwrite = req.get("overwrite") is True
    if "chakra" in req:
        return _restore(ctx, req["chakra"], overwrite)

    app = str(req.get("app_id") or req.get("app") or "vyasa").strip().lower()
    scope = req.get("scope") if isinstance(req.get("scope"), dict) else {}
    section = str(scope.get("id") or "vyasa")

    seen_div = _existing(ctx, "divisions")
    seen_st = _existing(ctx, "stages")
    seen_rt = _existing(ctx, "role_templates")
    seen_tt = _existing(ctx, "task_templates")
    seen_wf = _existing(ctx, "workflows")
    seen_sk = _existing(ctx, "skills")
    seen_ve = _existing(ctx, "virtual_employees")
    seen_prj = _existing(ctx, "studio_projects")

    counts = {"divisions": 0, "stages": 0, "role_templates": 0, "task_templates": 0,
              "workflows": 0, "skills": 0, "virtual_employees": 0, "projects": 0}
    try:
        for sk in req.get("skills", []):
            if not isinstance(sk, dict) or not sk.get("id"):
                continue
            sid = str(sk["id"])
            if _put(ctx, "skills", {
                "id": sid, "name": sk.get("title") or sk.get("name") or sid,
                "source_path": f"studio:skills/{sid}.md",
                "description": sk.get("description") or "", "status": "active",
            }, seen_sk, overwrite, merge=True):
                counts["skills"] += 1
                if sk.get("instructions"):
                    vfs.write(ctx, f"skills/{sid}.md", str(sk["instructions"]))

        for div in req.get("divisions", []):
            if not isinstance(div, dict) or not div.get("id"):
                continue
            did = str(div["id"])
            if _put(ctx, "divisions", {
                "id": did, "name": div.get("name") or did, "app": app,
                "genre_pack_id": div.get("genre_pack_id") or "", "status": "active",
            }, seen_div, overwrite, merge=True):
                counts["divisions"] += 1
            for st in div.get("stages", []):
                if not isinstance(st, dict):
                    continue
                pos = st.get("position", 1)
                st_id = f"{did}-{pos}"
                if _put(ctx, "stages", {
                    "id": st_id, "app": app, "section": did, "position": pos,
                    "name": st.get("name") or st_id, "description": "",
                    "output": st.get("output") or "", "status": "active",
                }, seen_st, overwrite, merge=True):
                    counts["stages"] += 1

        for rt in req.get("role_templates", []):
            if not isinstance(rt, dict) or not rt.get("id"):
                continue
            rid = str(rt["id"])
            if _put(ctx, "role_templates", {
                "id": rid, "name": rt.get("name") or rid, "app": app, "section": section,
                "category": rt.get("category") or "", "department": rt.get("department") or "",
                "level": rt.get("level") or "specialist",
                "reports_to_level": rt.get("reports_to_level") or "lead",
                "goal_template": rt.get("goal") or rt.get("goal_template") or "",
                "responsibility": rt.get("responsibility") or "",
                "genres": "", "skill_ids": ";".join(rt.get("skills") or []),
                "rubric": "", "source": "vyasa", "status": "active",
            }, seen_rt, overwrite, merge=True):
                counts["role_templates"] += 1

        for tt in req.get("task_templates", []):
            if not isinstance(tt, dict) or not tt.get("id"):
                continue
            tid = str(tt["id"])
            stage_ref = tt.get("stage_ref") or {}
            stage_val = f"{stage_ref.get('team_id', '')}-{stage_ref.get('position', '')}" if stage_ref else ""
            if _put(ctx, "task_templates", {
                "id": tid, "role_template_id": tt.get("role_id") or tt.get("role_template_id") or "",
                "title": tt.get("title") or tid, "objective": tt.get("objective") or "",
                "skill_ids": ";".join(tt.get("skills") or []), "tools": "",
                "input_spec": tt.get("input") or tt.get("input_spec") or "",
                "output_schema": tt.get("output_schema") or "",
                "acceptance": _text(tt.get("acceptance_criteria") or tt.get("acceptance")),
                "validation_rules": _text(tt.get("validation_rules")),
                "runtimes": "", "retry_max": tt.get("retry_max", 0),
                "reviewer_role_id": tt.get("reviewer_role_id") or "",
                "source": "vyasa", "needs_decomposition": 0, "stage": stage_val,
                "genres": "", "kind": tt.get("kind") or "work", "reviews": "", "status": "active",
            }, seen_tt, overwrite, merge=True):
                counts["task_templates"] += 1

        for wf in req.get("workflows", []):
            if not isinstance(wf, dict) or not wf.get("id"):
                continue
            wid = str(wf["id"])
            steps = [
                {"key": s.get("key"), "taskTemplateId": s.get("task_id") or s.get("taskTemplateId"),
                 "dependsOn": s.get("depends_on") or s.get("dependsOn") or []}
                for s in (wf.get("steps") or []) if isinstance(s, dict)
            ]
            if _put(ctx, "workflows", {
                "id": wid, "name": wf.get("name") or wid, "app": app, "section": section,
                "description": wf.get("description") or "", "input_spec": "",
                "steps": json.dumps(steps), "status": "active", "kind": wf.get("kind") or "other",
            }, seen_wf, overwrite, merge=True):
                counts["workflows"] += 1

        for emp in req.get("virtual_employees", []):
            if not isinstance(emp, dict) or not emp.get("id"):
                continue
            eid = str(emp["id"])
            if _put(ctx, "virtual_employees", {
                "id": eid, "name": emp.get("name") or eid,
                "division_id": emp.get("team_id") or emp.get("division_id") or "",
                "role_template_id": emp.get("role_id") or emp.get("role_template_id") or "",
                "app": app, "section": section, "department": emp.get("department") or "",
                "level": emp.get("level") or "specialist",
                "reports_to": emp.get("reports_to") or "",
                "goal": emp.get("goal") or "", "backstory": emp.get("backstory") or "",
                "status": emp.get("status") or "active",
                "knowledge_path": ";".join(emp.get("knowledge_paths") or []),
                "portrait_path": "", "portrait_seed": 0, "portrait_prompt": "",
            }, seen_ve, overwrite, merge=True):
                counts["virtual_employees"] += 1

        for prj in req.get("projects", []):
            if not isinstance(prj, dict) or not (prj.get("project_id") or prj.get("id")):
                continue
            pid = str(prj.get("project_id") or prj.get("id"))
            if _put(ctx, "studio_projects", {
                "id": pid, "name": prj.get("name") or pid, "spreadsheet_id": "",
                "division_id": prj.get("scope_id") or section, "creator_id": "",
                "status": "active", "reason": "", "comment": "",
            }, seen_prj, overwrite, merge=True):
                counts["projects"] += 1

        ctx.db.commit()
    except BaseException:
        ctx.db.rollback()
        raise

    return {"ok": True, "imported": counts}


def bundle_pull(ctx, req: dict) -> dict:
    """Export an app's studio (``app_id`` "all": every app) with virtual employees and skills as ``chakra-bundle/1``."""
    app = str(req.get("app_id") or req.get("app") or "vyasa").strip().lower()
    scope_id = str(req.get("scope_id") or app)

    def mine(cid: str) -> list[dict]:
        return [r for r in studio._rows(ctx, cid) if app == "all" or r.get("app") == app]

    divisions, stages, roles = mine("divisions"), mine("stages"), mine("role_templates")
    workflows, employees = mine("workflows"), mine("virtual_employees")
    role_ids = {r["id"] for r in roles}
    tasks = [t for t in studio._rows(ctx, "task_templates") if t.get("role_template_id") in role_ids]
    skills = studio._rows(ctx, "skills")  # shared by every app
    texts = {s["id"]: vfs.read(ctx, f"skills/{s['id']}.md") for s in skills}
    division_ids = {d["id"] for d in divisions}

    def stage_ref(task: dict) -> dict:
        team, _, position = str(task.get("stage") or "").rpartition("-")
        return {"stage_ref": {"team_id": team, "position": int(position)}} if team in division_ids and position.isdigit() else {}

    out = {
        "schema_version": BUNDLE_SCHEMA,
        "scope": {"id": scope_id, "name": app.title(), "objective": f"Exported from Chakra ({app})", "technologies": []},
        "divisions": [
            {
                "id": d["id"], "name": d["name"],
                "stages": [
                    {"name": s["name"], "position": int(s["position"] or 1), "output": s["output"]}
                    for s in stages if s.get("section") == d["id"]
                ] or [{"name": "work", "position": 1, "output": "deliverable"}],
            }
            for d in divisions
        ],
        "role_templates": [
            {
                "id": r["id"], "name": r["name"], "level": r["level"],
                "goal": r["goal_template"], "responsibility": r["responsibility"],
                "reports_to_level": r["reports_to_level"], "skills": _items(r.get("skill_ids")),
            }
            for r in roles
        ],
        "task_templates": [
            {
                "id": t["id"], "role_id": t["role_template_id"], "title": t["title"], "objective": t["objective"],
                "input": t["input_spec"], "output_schema": t["output_schema"],
                "acceptance_criteria": _lines(t["acceptance"]), "validation_rules": _lines(t["validation_rules"]),
                "kind": t["kind"] or "work", "skills": _items(t["skill_ids"]), "retry_max": int(t["retry_max"] or 0),
                "reviewer_role_id": t["reviewer_role_id"] or None, **stage_ref(t),
            }
            for t in tasks
        ],
        "workflows": [
            {
                "id": w["id"], "name": w["name"], "kind": w.get("kind") or "delivery",
                "steps": [
                    {"key": st["key"], "task_id": st.get("taskTemplateId") or st.get("task_id"),
                     "depends_on": st.get("dependsOn") or st.get("depends_on") or []}
                    for st in (json.loads(w["steps"] or "[]") if isinstance(w.get("steps"), str) else (w.get("steps") or []))
                ],
            }
            for w in workflows
        ],
        "virtual_employees": [
            {
                "id": e["id"], "name": e["name"], "team_id": e["division_id"],
                "role_id": e["role_template_id"], "goal": e["goal"], "backstory": e["backstory"],
                "skills": [], "knowledge_paths": _items(e.get("knowledge_path")),
                "reports_to": e.get("reports_to") or None,
            }
            for e in employees
        ],
        "skills": [
            {"id": s["id"], "title": s["name"], "description": s["description"],
             "instructions": texts[s["id"]] or s["description"], "files": []}
            for s in skills
        ],
    }
    if not ctx.scope:  # documents are not owned by one app, so a confined app does not get them
        paths = [r[0] for r in ctx.db.execute("SELECT path FROM docs WHERE is_deleted=0 AND path NOT LIKE 'projects/%' ORDER BY path")]
        out["chakra"] = {
            "rows": {"genre_packs": studio._rows(ctx, "genre_packs"), "skills": skills, "divisions": divisions, "stages": stages,
                     "role_templates": roles, "task_templates": tasks, "workflows": workflows, "virtual_employees": employees},
            "documents": {p: vfs.read(ctx, p) for p in paths},
        }
    return out


COMMANDS = {
    ("studio", "bundle-push"): bundle_push,
    ("studio", "bundle-pull"): bundle_pull,
}
