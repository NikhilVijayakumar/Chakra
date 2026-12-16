"""Scoped evidence read by Dhi when the director selects a studio project."""
from __future__ import annotations

import json
from collections import Counter

from . import dhi, dhifinance, dhiproduct, handover, hr, projects, studio
from .errors import ChakraError


def _scope(ctx, project):
    if receipt := dhiproduct.approved_project(ctx, project["id"]):
        return set(json.loads(receipt["request"])["scope"])
    division = studio._get(ctx, "divisions", project["division_id"], "division")
    return {c["id"] for c in dhi.rows(ctx, "companies") if division["app"] in c["apps"]}


def project_for(ctx, project_id, scope, actor="cli"):
    s = studio.studio_ctx(ctx)
    project = studio._get(s, "studio_projects", project_id, "project")
    owners = _scope(s, project)
    receipt = dhiproduct.approved_project(s, project_id)
    business = json.loads(receipt["request"])["company"] if receipt else None
    permitted = business in scope if business else owners <= set(scope)
    if not owners or not permitted or not owners <= dhi.allowed(ctx, actor):
        raise ChakraError("forbidden", "The evidence project is outside the approved company scope.")
    return project


def _rows(ctx, scope, kind):
    return [row for row in dhi.rows(ctx, kind) if set(dhi.scope_of(row)) <= scope]


def _publishing(ctx, work_id):
    if not work_id:
        return None
    folder = studio.studio_root(ctx).parent / "karma" / "naradasutra" / "publishing"
    file = folder / "workflow-evidence.json"
    try:
        exported_at = file.stat().st_mtime_ns
        if any(source.is_file() and source.stat().st_mtime_ns > exported_at
               for source in (folder / "works.json", folder / "plans.json", folder / "metrics.json")):
            return {"workId": work_id, "status": "evidence_stale"}
        exported = json.loads(file.read_text(encoding="utf-8"))
        if exported.get("version") == 1 and work_id in exported["works"]:
            return {"workId": work_id, **exported["works"][work_id]}
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return {"workId": work_id, "status": "evidence_unavailable"}


def _release_checks(ctx, scope, project_id):
    budgets = {row["id"]: row for row in _rows(ctx, scope, "budgets")}
    licences = {row["id"]: row for row in _rows(ctx, scope, "licences")}
    checks = []
    for release in _rows(ctx, scope, "releases"):
        if release.get("project_id") != project_id:
            continue
        budget = budgets.get(release.get("budget_id"))
        approved_budget = bool(budget and budget["status"] == "approved" and dhifinance._amount(budget) > 0)
        linked = studio._split(release.get("licence_ids", ""))
        outstanding = [ref for ref in linked if ref not in licences or licences[ref]["status"] != "approved"
                       or licences[ref]["assessment"] != "recommended"]
        publication = _publishing(ctx, release.get("narada_work_id"))
        checks.append({"id": release["id"], "target": release["target_date"], "status": release["status"],
                       "budgetApproved": approved_budget, "licencesLinked": len(linked),
                       "licencesRequiringReview": outstanding,
                       "publishing": publication,
                       "held": not approved_budget or not linked or bool(outstanding) or not (publication or {}).get("approved")})
    return checks


def _related_sources(s, project_id, scope):
    linked = set()
    if s.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='insight_research'").fetchone():
        linked = {r["project_id"] for r in s.db.execute("SELECT project_id FROM insight_research WHERE source_project_id=?", (project_id,))}
    apps = {d["id"]: d["app"] for d in studio._rows(s, "divisions")}
    found = []
    for project in studio._rows(s, "studio_projects"):
        app = apps.get(project["division_id"])
        if not app or project["id"] not in linked and (project["id"] != project_id or app != "vyasa"):
            continue
        owners = _scope(s, project)
        if owners and owners <= scope:
            found.append({"id": project["id"], "app": app, "name": project["name"],
                          "acceptedArtifactReviews": sum(r.get("verdict") == "approved" for r in projects._rows(s, project["id"], "Reviews"))})
    return found


def gather(ctx, project_id, scope, section):
    """Read safe tracking metadata and selected policy evidence. Artifact content stays in the owning app."""
    if not project_id:
        return {}
    scope = set(scope)
    s = studio.studio_ctx(ctx)
    project = project_for(s, project_id, scope)
    division = studio._get(s, "divisions", project["division_id"], "division")
    tasks = {t["id"]: t for t in [*projects._rows(s, project_id, "Archive"), *projects._rows(s, project_id, "Backlog")]}
    accepted = [t["id"] for t in tasks.values() if t.get("review_status") == "approved"]
    holds = [dict(id=t["id"], status=t["status"]) for t in tasks.values()
             if t["status"] in {"blocked", "waiting_on_human"}]
    needs_review = [t["id"] for t in tasks.values() if t.get("review_status") in {"pending", "rejected"}]
    upstream = []
    for task in tasks.values():
        if task["status"] == "done":
            continue
        deps = [dep for dep in studio._split(task.get("depends_on", ""))
                if dep not in tasks or tasks[dep]["status"] != "done" or tasks[dep].get("review_status") in {"pending", "rejected"}]
        if deps:
            upstream.append({"taskId": task["id"], "unacceptedOrOpen": deps})
    evidence = {"project": {"id": project_id, "app": division["app"], "division": division["name"]},
                "taskCounts": dict(Counter(t["status"] for t in tasks.values())),
                "acceptedTaskIds": accepted[:40], "acceptedTaskCount": len(accepted),
                "reviewPendingOrRejected": needs_review[:40], "holds": holds[:40], "upstream": upstream[:40]}
    if section in {"Strategy", "Commercial"}:
        evidence["researchProjects"] = _related_sources(s, project_id, scope)
    if section in {"Operations", "Technology"}:
        external = [r for r in _rows(ctx, scope, "external_work") if r.get("project_id") == project_id]
        evidence["outsideWork"] = [dict(id=r["id"], status=r["status"], tool=r["tool"], hours=r["hours"],
                                       broughtBack=r["brought_back"]) for r in external[:40]]
        _, company = handover._ctxs(ctx)
        human_project = handover.pair_of(s, project_id)
        evidence["humanHours"] = (sum(float(r.get("hours") or 0) for r in projects._rows(company, human_project, "TimeLog"))
                                  if human_project else None)
    if section in {"Strategy", "Operations", "Commercial"}:
        evidence["releaseChecks"] = _release_checks(ctx, scope, project_id)
        evidence["weeklyCommitments"] = [
            dict(id=r["id"], week=r["week"], hours=r["hours"]) for r in _rows(ctx, scope, "capacity")[-25:]
        ]
    if section == "Technology":
        metrics = hr.metrics(s, {"projectId": project_id})
        evidence["modelRuns"] = metrics["model"][:30]
    return evidence
