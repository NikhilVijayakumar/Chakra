"""Vani's workflow-specific audits and version-bound repair gate."""
from __future__ import annotations

import json
import re

from . import qa, studio, studioprojects, vani_dialogue, vani_production
from .errors import ChakraError

APP = "vani"
SOURCE = "vani-audit"
MEDIA_FIX = "vani_repair_evidence"
REPAIR_REVIEW = "vani-repair-review"
EDITABLE = {"work", vani_production.KIND, vani_dialogue.VERIFY}
EVIDENCE = {vani_production.KIND, vani_dialogue.VERIFY}
AUDIT_PREFIX = "Audit and fix: "


def is_project(ctx, p) -> bool:
    return studio._get(ctx, "divisions", p.row["division_id"], "division")["app"] == APP


def snapshot(ctx, p, task: dict) -> dict:
    path = task.get("output_ref")
    if path:
        versions = studioprojects._versions(ctx, p, path)
        if versions:
            return {"path": path, "version": versions[0]["version"]}
    return {}


def audit_workflow(ctx, p, tasks: dict, requested: str | None = None) -> dict:
    """Select by the evidence template already present, including legacy four-step projects."""
    evidence = {t["task_template_id"] for t in tasks.values() if t["kind"] in EVIDENCE}
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    section = studio.division_section(ctx, div)
    flows = [w for w in studio._rows(ctx, "workflows", app=APP, section=section)
             if w["status"] == "active" and w["kind"] == "generate"
             and evidence.intersection(s["taskTemplateId"] for s in json.loads(w["steps"]))]
    if len(flows) != 1:
        raise ChakraError("validation_failed", "This Vani project could not be matched to one production workflow.")
    name = AUDIT_PREFIX + flows[0]["name"]
    match = next((w for w in studio._rows(ctx, "workflows", app=APP, section=section, name=name)
                  if w["status"] == "active" and w["kind"] == "audit"), None)
    if not match or (requested and requested != match["id"]):
        raise ChakraError("validation_failed", "Use the independent audit workflow paired with this Vani project.")
    return match


def audit_targets(ctx, p, tasks: dict, prior: dict) -> dict:
    audit_tasks = {i for r in prior["rounds"] for i in r["tasks"]}
    production = {i: t for i, t in tasks.items() if i not in audit_tasks}
    versions = {i: snapshot(ctx, p, t) for i, t in production.items()}
    waiting = [t["title"] for i, t in production.items() if t["status"] != "done" or not versions[i]]
    for i, task in production.items():
        if task["kind"] == "qa_signoff" and task["status"] == "done" and versions[i]:
            verdict = qa._json_of(studioprojects.artifact_read(ctx, {"projectId": p.id} | versions[i])["content"])
            if verdict.get("verdict") != "pass":
                waiting.append(task["title"])
    if not production or waiting:
        raise ChakraError("validation_failed", "Finish Vani production and QA before starting an audit."
                          + (f" Waiting for {', '.join(waiting[:3])}." if waiting else ""))
    return versions


def findings(ctx, p, task: dict, answer: str) -> list[str]:
    from . import audit

    rnd = next((r for r in audit._load(ctx, p)["rounds"] if task["id"] in r["tasks"]), None)
    if not rnd or "targets" not in rnd:
        return ["The task does not belong to a Vani audit round."]
    for dep_id in studio._split(task["depends_on"]):
        dep = studioprojects._own_task(p, dep_id)
        if dep["status"] != "done" or not dep["output_ref"]:
            return [f"Complete '{dep['title']}' before submitting the audit report."]
    res = qa._json_of(answer)
    issues = res.get("issues")
    if res.get("verdict") not in ("pass", "fix") or not isinstance(issues, list) or len(issues) > 12:
        return ["Return a pass or fix verdict and at most 12 findings."]
    tasks = audit._tasks(p)
    errors = []
    actionable = False
    for issue in issues:
        if (not isinstance(issue, dict) or not isinstance(issue.get("taskId"), str)
                or issue.get("severity") not in ("low", "medium", "high")
                or any(not isinstance(issue.get(k), str) or not issue[k].strip() for k in ("what", "fix"))):
            return ["Each issue needs a task ID, severity, evidence and a concrete fix."]
        target_id = issue["taskId"]
        if target_id not in rnd["targets"]:
            errors.append(f"Use a production task ID from this round instead of {target_id}.")
        if issue["severity"] in ("medium", "high"):
            actionable = True
            if tasks.get(target_id, {}).get("kind") not in EDITABLE:
                errors.append(f"Use the plan, work product, or media evidence task that can repair the issue with {target_id}.")
    if (res.get("verdict") == "fix") != actionable:
        errors.append("Return fix exactly when a medium or high issue requires repair.")
    if any(snapshot(ctx, p, tasks.get(i, {})) != version for i, version in rnd["targets"].items()):
        errors.append("A production version changed during audit. Restore the audited revision or have the owner start a fresh round.")
    return errors


def open_repairs(ctx, p, rnd: dict, issues: list[dict]) -> list[str]:
    from . import audit, projects

    tasks = audit._tasks(p)
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    team = {e["role_template_id"]: e["id"] for e in studio.team_of(ctx, div)}
    verifier = next((t for t in studio._rows(ctx, "task_templates", source=SOURCE)
                     if t["validation_rules"] == REPAIR_REVIEW and t["role_template_id"] in team), None)
    if not verifier:
        raise ChakraError("validation_failed", "This Vani division has no active repair verifier.")
    verifier_id = team[verifier["role_template_id"]]
    by_target = {}
    for issue in issues:
        if issue["severity"] in ("high", "medium"):
            by_target.setdefault(issue["taskId"], []).append(issue)
    base = {"projectId": p.id}
    sprint = audit._sprint(ctx, p, base, f"Audit round {rnd['n']}")
    made = []
    for target_id, problems in by_target.items():
        target = tasks[target_id]
        version = rnd["targets"][target_id]
        instructions = "\n\n".join(f"{x['severity']}: {x['what'][:500]}\nRepair: {x['fix'][:500]}" for x in problems)
        instructions = instructions[:12000]
        media = target["kind"] in EVIDENCE
        repair = studioprojects.task_add(ctx, base | {"fromTemplateId": target["task_template_id"], "record": {
            "assignee_id": target["assignee_id"], "title": f"Repair {target_id}: {target['title'][:75]}",
            "depends_on": [target_id], "stage": target["stage"], "kind": MEDIA_FIX if media else "fix",
            "inputs": f"Audited {target_id}, artifact {version['path']} version {version['version']}.\n\n{instructions}",
            "objective": ("Verify replacement media evidence from Vani." if media else
                          "Revise the complete audited output in its original format. Preserve correct material and address every listed issue."),
        }})["task"]["id"]
        review = studioprojects.task_add(ctx, base | {"fromTemplateId": verifier["id"], "record": {
            "assignee_id": verifier_id, "title": f"Verify repair of {target_id}", "depends_on": [target_id, repair],
            "inputs": f"Compare the candidate with {target_id} at audited version {version['version']}.\n\n{instructions}\n\n"
                      "Pass only when every issue is resolved without regression. Otherwise return rework and describe remaining changes.",
        }})["task"]["id"]
        rnd.setdefault("repairs", {})[review] = {"target": target_id, "fix": repair, "baseline": version, "decision": ""}
        made.extend((repair, review))
    if made:
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint, "taskIds": made})
    return made


def repair_info(ctx, p, task_id: str, *, verifier=False):
    from . import audit

    data = audit._load(ctx, p)
    for rnd in data["rounds"]:
        for review, info in rnd.get("repairs", {}).items():
            if (review if verifier else info["fix"]) == task_id:
                return data, info
    return data, None


def before_run(ctx, p, task: dict) -> dict | None:
    """Require finished inputs and capture the repair revision given to QA."""
    for dep_id in studio._split(task["depends_on"]):
        dep = studioprojects._own_task(p, dep_id)
        if dep["status"] != "done" or not dep["output_ref"]:
            raise ChakraError("validation_failed", f"Complete '{dep['title']}' before running this task.")
    verifier = task.get("validation_rules") == REPAIR_REVIEW
    if not verifier and task["kind"] not in ("fix", MEDIA_FIX):
        return None
    _, info = repair_info(ctx, p, task["id"], verifier=verifier)
    if not info:
        raise ChakraError("validation_failed", "This task is missing its Vani repair record.")
    original = studioprojects._own_task(p, info["target"])
    current = snapshot(ctx, p, original)
    adopted = verifier and info["decision"] == "pass" and current == {
        "path": info["baseline"]["path"], "version": info.get("adoptedVersion")}
    if current != info["baseline"] and not adopted:
        raise ChakraError("validation_failed", "The audited artifact changed. The current repair cannot overwrite it.")
    if verifier:
        fix = studioprojects._own_task(p, info["fix"])
        return snapshot(ctx, p, fix)
    return None


def media_repair(ctx, p, task: dict, req: dict) -> dict:
    _, info = repair_info(ctx, p, task["id"])
    original = studioprojects._own_task(p, info["target"])
    if original["kind"] == vani_production.KIND:
        template = studio._get(ctx, "task_templates", original["task_template_id"], "task template")
        return vani_production.run(ctx, p, original, req, template["tools"])
    raw = req.get("variables")
    ids = re.split(r"[\s,]+", str(raw.get("vani_result") or "").strip()) if isinstance(raw, dict) else []
    if not ids or any(not vani_dialogue.IDENTIFIER.fullmatch(i) for i in ids) or len(ids) != len(set(ids)):
        raise ChakraError("validation_failed", "Enter unique Vani render IDs in script order.")
    old = json.loads(studioprojects.artifact_read(ctx, req | info["baseline"])["content"])
    if len(ids) != len(old["takes"]):
        raise ChakraError("validation_failed", "Supply exactly one accepted Vani render per script line, in order.")
    conn = vani_dialogue._connection(ctx)
    project = old["projectId"]
    renders = {r["id"]: r for r in vani_dialogue._call(conn, "dialogue", "list", project)["renders"]}
    assets = {a["id"]: a for a in vani_dialogue._call(conn, "assets", "check", "--project-id", project)["assets"]
              if a["kind"] == "dialogue_render"}
    takes = []
    for rid, line in zip(ids, old["takes"]):
        render = renders.get(rid, {})
        if (render.get("review") != "accepted" or render.get("text") != line["text"]
                or render.get("sample_id") != line["sampleId"] or assets.get(rid, {}).get("state") != "ok"):
            raise ChakraError("validation_failed", f"Line {line['id']} needs an accepted, intact take with its original text and voice sample.")
        takes.append(line | {"renderId": rid, "sha256": assets[rid]["sha256"]} |
                     ({"jobId": None, "previousRenderId": line["renderId"]} if rid != line["renderId"] else {}))
    return old | {"takes": takes}


def finish_review(ctx, p, task: dict, answer: str, candidate: dict, req: dict) -> str:
    from . import audit

    data, info = repair_info(ctx, p, task["id"], verifier=True)
    original = studioprojects._own_task(p, info["target"])
    fix = studioprojects._own_task(p, info["fix"])
    if (info["decision"] == "pass" and info.get("candidate") == candidate
            and snapshot(ctx, p, original) == {"path": info["baseline"]["path"], "version": info["adoptedVersion"]}):
        return "pass"
    report = qa._json_of(answer)
    if report.get("verdict") not in ("pass", "rework"):
        raise ChakraError("validation_failed", "The repair verifier must return pass or rework.")
    if not candidate or snapshot(ctx, p, fix) != candidate:
        raise ChakraError("validation_failed", "The repair changed while QA was running. Verify the current revision again.")
    if report["verdict"] == "rework":
        reason = str(report.get("summary") or "Review the outstanding audit issues.")[:1500]
        who = studio._get(ctx, "virtual_employees", fix["assignee_id"], "employee")
        qa.feedback_add(ctx, {"app": APP, "projectId": p.id, "taskId": fix["id"], "employeeId": who["id"],
                              "taskTemplateId": fix["task_template_id"], "source": "qa", "rating": 2,
                              "category": "quality", "text": reason})
        studioprojects.task_update(ctx, {"projectId": p.id, "taskId": fix["id"], "record": {"status": "todo"}})
        info.update(decision="rework", candidate=candidate)
    else:
        who = req | {"projectId": p.id, "actorId": fix["assignee_id"]}
        body = studioprojects.artifact_read(ctx, who | candidate)["content"]
        if fix["kind"] == MEDIA_FIX:
            result = json.loads(body)
            result_id = result.get("resultId") or ",".join(take["renderId"] for take in result["takes"])
            try:
                current_evidence = media_repair(ctx, p, fix, who | {"variables": {"vani_result": result_id}})
                if current_evidence != result:
                    raise ChakraError("validation_failed", "The Vani evidence changed. Verify the replacement again.")
            except ChakraError:
                studioprojects.task_update(ctx, {"projectId": p.id, "taskId": fix["id"], "record": {"status": "todo"}})
                raise
        ctx.db.execute("BEGIN IMMEDIATE")
        try:
            data, info = repair_info(ctx, p, task["id"], verifier=True)
            current = snapshot(ctx, p, original)
            if snapshot(ctx, p, fix) != candidate or current != info["baseline"]:
                raise ChakraError("validation_failed", "The original or repair version changed before adoption.")
            adopted = studioprojects.artifact_save(ctx, who | {
                "taskId": original["id"], "path": info["baseline"]["path"], "content": body,
                "reason": f"Verified Vani audit repair {fix['id']} reviewed by {task['id']}",
            }, commit=False)
            info.update(decision="pass", candidate=candidate, adoptedVersion=adopted["version"])
            audit._save(ctx, p, data)  # commits the artifact and approval together
        except BaseException:
            ctx.db.rollback()
            raise
        return "pass"
    audit._save(ctx, p, data)
    return "rework"


def ready(ctx, p, data: dict, tasks: dict) -> bool:
    if not data["rounds"]:
        return False
    rnd = data["rounds"][-1]
    return bool(rnd.get("targets") and rnd["verdict"] == "pass"
                and all(t["status"] == "done" for t in tasks.values())
                and all(snapshot(ctx, p, tasks.get(i, {})) == v for i, v in rnd["targets"].items()))
