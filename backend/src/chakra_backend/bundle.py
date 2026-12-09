"""Versioned ``chakra-bundle/1`` import and export for Chakra Studio (``dharma.sqlite``)."""
from __future__ import annotations

import json

from . import db as dbm, studio, vfs
from .errors import ChakraError

BUNDLE_SCHEMA = "chakra-bundle/1"


def _existing_ids(ctx, cid: str) -> set[str]:
    return {str(r["id"]) for r in studio._rows(ctx, cid)}


def _put_if_new(ctx, cid: str, rec: dict, seen: set[str]) -> bool:
    rid = str(rec["id"])
    if rid in seen:
        return False
    studio._store_no_commit(ctx, ctx.registry.get(cid), rec)
    seen.add(rid)
    return True


def bundle_push(ctx, req: dict) -> dict:
    """Import a ``chakra-bundle/1`` payload into ``dharma.sqlite`` idempotently."""
    if not isinstance(req, dict) or req.get("schema_version") != BUNDLE_SCHEMA:
        raise ChakraError("validation_failed", f"schema_version must be {BUNDLE_SCHEMA}")

    app = str(req.get("app_id") or req.get("app") or "vyasa").strip().lower()
    scope = req.get("scope") if isinstance(req.get("scope"), dict) else {}
    section = str(scope.get("id") or "vyasa")

    seen_div = _existing_ids(ctx, "divisions")
    seen_st = _existing_ids(ctx, "stages")
    seen_rt = _existing_ids(ctx, "role_templates")
    seen_tt = _existing_ids(ctx, "task_templates")
    seen_wf = _existing_ids(ctx, "workflows")
    seen_sk = _existing_ids(ctx, "skills")
    seen_ve = _existing_ids(ctx, "virtual_employees")
    seen_prj = _existing_ids(ctx, "studio_projects")

    counts = {"divisions": 0, "stages": 0, "role_templates": 0, "task_templates": 0,
              "workflows": 0, "skills": 0, "virtual_employees": 0, "projects": 0}
    try:
        for sk in req.get("skills", []):
            if not isinstance(sk, dict) or not sk.get("id"):
                continue
            sid = str(sk["id"])
            if _put_if_new(ctx, "skills", {
                "id": sid, "name": sk.get("title") or sk.get("name") or sid,
                "source_path": f"studio:skills/{sid}.md",
                "description": sk.get("description") or "", "status": "active",
            }, seen_sk):
                counts["skills"] += 1
                if sk.get("instructions"):
                    vfs.write(ctx, f"skills/{sid}.md", str(sk["instructions"]))

        for div in req.get("divisions", []):
            if not isinstance(div, dict) or not div.get("id"):
                continue
            did = str(div["id"])
            if _put_if_new(ctx, "divisions", {
                "id": did, "name": div.get("name") or did, "app": app,
                "genre_pack_id": div.get("genre_pack_id") or "", "status": "active",
            }, seen_div):
                counts["divisions"] += 1
            for st in div.get("stages", []):
                if not isinstance(st, dict):
                    continue
                pos = st.get("position", 1)
                st_id = f"{did}-{pos}"
                if _put_if_new(ctx, "stages", {
                    "id": st_id, "app": app, "section": did, "position": pos,
                    "name": st.get("name") or st_id, "description": "",
                    "output": st.get("output") or "", "status": "active",
                }, seen_st):
                    counts["stages"] += 1

        for rt in req.get("role_templates", []):
            if not isinstance(rt, dict) or not rt.get("id"):
                continue
            rid = str(rt["id"])
            if _put_if_new(ctx, "role_templates", {
                "id": rid, "name": rt.get("name") or rid, "app": app, "section": section,
                "category": rt.get("category") or "", "department": rt.get("department") or "",
                "level": rt.get("level") or "specialist",
                "reports_to_level": rt.get("reports_to_level") or "lead",
                "goal_template": rt.get("goal") or rt.get("goal_template") or "",
                "responsibility": rt.get("responsibility") or "",
                "genres": "", "skill_ids": ";".join(rt.get("skills") or []),
                "rubric": "", "source": "vyasa", "status": "active",
            }, seen_rt):
                counts["role_templates"] += 1

        for tt in req.get("task_templates", []):
            if not isinstance(tt, dict) or not tt.get("id"):
                continue
            tid = str(tt["id"])
            stage_ref = tt.get("stage_ref") or {}
            stage_val = f"{stage_ref.get('team_id', '')}-{stage_ref.get('position', '')}" if stage_ref else ""
            if _put_if_new(ctx, "task_templates", {
                "id": tid, "role_template_id": tt.get("role_id") or tt.get("role_template_id") or "",
                "title": tt.get("title") or tid, "objective": tt.get("objective") or "",
                "skill_ids": ";".join(tt.get("skills") or []), "tools": "",
                "input_spec": tt.get("input") or tt.get("input_spec") or "",
                "output_schema": tt.get("output_schema") or "",
                "acceptance": "\n".join(tt.get("acceptance_criteria") or []),
                "validation_rules": "\n".join(tt.get("validation_rules") or []),
                "runtimes": "", "retry_max": tt.get("retry_max", 0),
                "reviewer_role_id": tt.get("reviewer_role_id") or "",
                "source": "vyasa", "needs_decomposition": 0, "stage": stage_val,
                "genres": "", "kind": tt.get("kind") or "work", "reviews": "", "status": "active",
            }, seen_tt):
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
            if _put_if_new(ctx, "workflows", {
                "id": wid, "name": wf.get("name") or wid, "app": app, "section": section,
                "description": wf.get("description") or "", "input_spec": "",
                "steps": json.dumps(steps), "status": "active", "kind": wf.get("kind") or "other",
            }, seen_wf):
                counts["workflows"] += 1

        for emp in req.get("virtual_employees", []):
            if not isinstance(emp, dict) or not emp.get("id"):
                continue
            eid = str(emp["id"])
            if _put_if_new(ctx, "virtual_employees", {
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
            }, seen_ve):
                counts["virtual_employees"] += 1

        for prj in req.get("projects", []):
            if not isinstance(prj, dict) or not (prj.get("project_id") or prj.get("id")):
                continue
            pid = str(prj.get("project_id") or prj.get("id"))
            if _put_if_new(ctx, "studio_projects", {
                "id": pid, "name": prj.get("name") or pid, "spreadsheet_id": "",
                "division_id": prj.get("scope_id") or section, "creator_id": "",
                "status": "active", "reason": "", "comment": "",
            }, seen_prj):
                counts["projects"] += 1

        ctx.db.commit()
    except BaseException:
        ctx.db.rollback()
        raise

    return {"ok": True, "imported": counts}


def bundle_pull(ctx, req: dict) -> dict:
    """Export an app's studio definitions and virtual employees as ``chakra-bundle/1``."""
    app = str(req.get("app_id") or req.get("app") or "vyasa").strip().lower()
    scope_id = str(req.get("scope_id") or app)

    divisions = [d for d in studio._rows(ctx, "divisions") if d.get("app") == app]
    stages = [s for s in studio._rows(ctx, "stages") if s.get("app") == app]
    roles = [r for r in studio._rows(ctx, "role_templates") if r.get("app") == app]
    role_ids = {r["id"] for r in roles}
    tasks = [t for t in studio._rows(ctx, "task_templates") if t.get("role_template_id") in role_ids]
    workflows = [w for w in studio._rows(ctx, "workflows") if w.get("app") == app]
    employees = [e for e in studio._rows(ctx, "virtual_employees") if e.get("app") == app]
    skills = studio._rows(ctx, "skills")

    return {
        "schema_version": BUNDLE_SCHEMA,
        "scope": {"id": scope_id, "name": app.title(), "objective": f"Exported from Chakra ({app})", "technologies": []},
        "divisions": [
            {
                "id": d["id"], "name": d["name"],
                "stages": [
                    {"name": s["name"], "position": s["position"], "output": s["output"]}
                    for s in stages if s.get("section") == d["id"]
                ] or [{"name": "work", "position": 1, "output": "deliverable"}],
            }
            for d in divisions
        ],
        "role_templates": [
            {
                "id": r["id"], "name": r["name"], "level": r["level"],
                "goal": r["goal_template"], "responsibility": r["responsibility"],
                "reports_to_level": r["reports_to_level"],
                "skills": [x for x in str(r.get("skill_ids") or "").split(";") if x],
            }
            for r in roles
        ],
        "task_templates": tasks,
        "workflows": [
            {
                "id": w["id"], "name": w["name"], "kind": w.get("kind") or "delivery",
                "steps": [
                    {"key": st["key"], "task_id": st.get("taskTemplateId") or st.get("task_id"),
                     "depends_on": st.get("dependsOn") or st.get("depends_on") or []}
                    for st in (json.loads(w["steps"]) if isinstance(w.get("steps"), str) else (w.get("steps") or []))
                ],
            }
            for w in workflows
        ],
        "virtual_employees": [
            {
                "id": e["id"], "name": e["name"], "team_id": e["division_id"],
                "role_id": e["role_template_id"], "goal": e["goal"], "backstory": e["backstory"],
                "skills": [], "knowledge_paths": [x for x in str(e.get("knowledge_path") or "").split(";") if x],
                "reports_to": e.get("reports_to") or None,
            }
            for e in employees
        ],
        "skills": [
            {"id": s["id"], "title": s["name"], "description": s["description"], "instructions": s["description"], "files": []}
            for s in skills
        ],
    }


COMMANDS = {
    ("studio", "bundle-push"): bundle_push,
    ("studio", "bundle-pull"): bundle_pull,
}
