"""Queue studio starts under the Dhi director ledger when Dhi is enabled."""
from __future__ import annotations

import dataclasses
import json
import re
from uuid import uuid4

from . import appfeatures, dhi, dhiapproval, planning, policy, story, studio, studioprojects, workflows
from .errors import ChakraError

FIELDS = {
    "project-start": ("divisionId", "workflowId", "name", "inputs", "storyId", "productOwnerId", "reviewAfter", "allocation"),
    "workflow-run": ("projectId", "workflowId", "itemId", "after", "inputs"),
    "story-part": ("projectId", "part", "force"),
    "repo-work": ("projectId", "divisionId", "workflowId", "name", "title", "description", "productOwnerId"),
}

INTERNAL = ("Guideline review", "Guideline adoption")  # matched by name: renaming one brings the approval back


def _enabled(ctx):
    return "dhi" in studio.app_names(ctx)


def _caller(ctx, req):
    if not req.get("appId"):
        return "cli"
    actor, kind = studio._gate(ctx, req)
    if kind == "owner":
        appfeatures.require_user_access(ctx, req, actor)
    elif getattr(ctx, "scope", None) is None:
        raise ChakraError("forbidden", "A virtual employee must request work in its own product app.")
    else:
        employee = studio.active_employee(ctx, actor)
        if employee["app"] != ctx.scope:
            raise ChakraError("forbidden", "A virtual employee must request work in its own product app.")
    return actor


def _definition(ctx, operation, req):
    project = studioprojects._p(ctx, req, manager=True) if req.get("projectId") else None
    if operation == "story-part":
        if not project:
            raise ChakraError("validation_failed", "Choose the target project.")
        wf, tale, _link, _division = story.part_definition(ctx, project, req)
    else:
        wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
        tale = story._load(ctx, wf["app"], req["storyId"]) if req.get("storyId") else None
    division_id = project.row["division_id"] if project else req.get("divisionId")
    div = studio._get(ctx, "divisions", division_id, "division")
    if div["status"] != "active" or wf["status"] != "active" or wf["app"] != div["app"]:
        raise ChakraError("validation_failed", "Choose an active workflow of this division's app.")
    if req.get("divisionId") and req["divisionId"] != div["id"]:
        raise ChakraError("validation_failed", "The project belongs to a different division.")
    if operation == "project-start":
        studio._t(req, "name", required=True, limit=80)
        if wf["section"] and wf["section"].lower() != studio.division_section(ctx, div).lower():
            raise ChakraError("validation_failed", "The workflow and division must belong to the same section.")
    if operation == "workflow-run" and project is None:
        raise ChakraError("validation_failed", "Choose the target project.")
    item = project.need("Items", req["itemId"], "story") if project and req.get("itemId") else None
    return wf, div, item, tale


def _company(ctx, actor, app, explicit, project_id=None):
    companies = dhi.rows(ctx, "companies")
    producing = next((c["id"] for c in companies if app in c["apps"]), "")
    inherited = set()
    business = ""
    if project_id and (prior := approved_project(ctx, project_id)):
        saved = json.loads(prior["request"])
        business, inherited = saved["company"], set(saved["scope"])
        if explicit and explicit != business:
            raise ChakraError("forbidden", "Use the business company approved for this project.")
    company = explicit or business or producing
    if not company or company not in dhi.allowed(ctx, actor):
        raise ChakraError("forbidden", "Choose a company you can access for this workflow.")
    scope = sorted((inherited | {company, producing}) - {""})
    if not set(scope) <= dhi.allowed(ctx, actor):
        raise ChakraError("forbidden", "You do not have access to both the business and producing companies.")
    return company, scope


def _revision(ctx, wf, div, item, tale):
    return {"division": div, "item": item, "story": tale, "kind": wf.get("kind"),
            "team": sorted(studio.team_of(ctx, div), key=lambda row: row["id"]),
            "planning": planning.workflow_settings(ctx, wf["id"]), "planningRule": planning.rule(ctx, wf["section"]),
            "templates": sorted(policy.rows(ctx.db, "template"), key=lambda row: row["name"]),
            "resourcePolicy": sorted(policy.rows(ctx.db, "tool"), key=lambda row: row["name"])}


def request(ctx, operation, req, *, research_link=None, schedule=None):
    if not _enabled(ctx):
        return None
    actor = _caller(ctx, req)
    wf, div, item, tale = _definition(ctx, operation, req)
    if wf["app"] == "vyasa" and wf["name"] in INTERNAL:  # AI employees keeping their own guidelines; moving an app still needs a director
        return None
    if schedule is None and not ctx.settings.get("dhi_product_approval"):  # off unless the setting is on: the product owner starts a workflow directly. A schedule still waits for a director
        return None
    args = {k: req[k] for k in FIELDS[operation] if k in req}
    # Bind name-based repo work to the existing project before the director approves it.
    if operation == "repo-work" and not args.get("projectId"):
        name = studio._t(req, "name", required=True, limit=80)
        existing = next((p for p in studio._rows(ctx, "studio_projects")
                         if p["division_id"] == div["id"] and p["name"].strip().casefold() == name.casefold()), None)
        if existing:
            args["projectId"] = existing["id"]
    if operation == "repo-work":
        studio._t(req, "title", required=True, limit=200)
    company, scope = _company(ctx, actor, wf["app"], dhi._text(req, "company"), args.get("projectId"))
    source = {k: req[k] for k in ("appId", "actorId", "dataSource") if req.get("appId") and k in req}
    payload = {"kind": "product", "operation": operation, "workflow": wf["id"], "name": wf["name"],
               "question": json.dumps(args, ensure_ascii=False, indent=2), "scope": scope, "company": company,
               "product": wf["app"], "settings": {}, "requested_by": actor, "caller": source, "args": args,
               "researchLink": research_link, "revision": _revision(ctx, wf, div, item, tale)}
    if schedule is not None:
        payload["occurrence"] = str(ctx.now())
    return dhiapproval._enqueue(ctx, wf, payload, schedule)


def scheduled_work(ctx, schedule):
    s = studio.studio_ctx(ctx)
    if not _enabled(s):
        raise ChakraError("forbidden", "Enable Dhi before running product schedules.")
    project = studioprojects._p(s, {"projectId": schedule.get("project_id")}, manager=True)
    return request(s, "repo-work", {"projectId": project.id, "divisionId": project.row["division_id"],
                                    "workflowId": schedule["workflow"], "company": schedule.get("business_company_id"),
                                    "title": schedule["name"], "description": schedule.get("message", "")}, schedule=schedule)


def prepare(ctx, payload, fingerprint):
    source = payload["caller"]
    req = source | payload["args"]
    scope = studio.app_slug(ctx, source["appId"]) if source and source.get("dataSource") != "virtual" else None
    ctx = dataclasses.replace(ctx, scope=scope if scope not in studio.ALL_APPS else None)
    actor = _caller(ctx, req)
    wf, div, item, tale = _definition(ctx, payload["operation"], req)
    if actor != payload["requested_by"] or not _enabled(ctx):
        raise ChakraError("forbidden", "The initiating app or employee no longer has access.")
    _, companies = _company(ctx, actor, wf["app"], payload["company"], req.get("projectId"))
    current = payload | {"revision": _revision(ctx, wf, div, item, tale), "scope": companies}
    if dhiapproval._fingerprint(ctx, wf, current) != fingerprint:
        raise ChakraError("validation_failed", "The product workflow, company or inputs changed. Request approval again.")
    if payload["operation"] == "repo-work" and not req.get("projectId") and any(
        p["division_id"] == div["id"] and p["name"].strip().casefold() == req["name"].strip().casefold()
        for p in studio._rows(ctx, "studio_projects")
    ):
        raise ChakraError("validation_failed", "A project with this name was created while approval was pending. Request approval again.")
    return ctx, req


PRIVATE_INPUT = re.compile(r"\[dhi-input:([a-f0-9]{32})\]")


def store_input(ctx, project_id, scope, text):
    if not text:
        return text
    ref = uuid4().hex
    db = dhi.db(ctx)
    with db:
        dhi._put(db, "approved_product_inputs", ref, {"project_id": project_id, "scope": scope, "text": text}, "workflow")
    return f"[dhi-input:{ref}]"


def resolve_input(ctx, project_id, actor, text):
    """Resolve opaque references for the executor, within their owning project."""
    refs = {}
    for ref in dict.fromkeys(PRIVATE_INPUT.findall(text)):
        row = dhi.db(ctx).execute("SELECT data FROM records WHERE kind='approved_product_inputs' AND id=? AND is_deleted=0", (ref,)).fetchone()
        value = json.loads(row["data"]) if row else {}
        if value.get("project_id") != project_id or not set(value["scope"]) <= dhi.allowed(ctx, actor):
            raise ChakraError("forbidden", "The approved workflow input does not belong to this project or is unavailable.")
        refs[ref] = value["text"]
    return PRIVATE_INPUT.sub(lambda match: refs[match[1]], text), refs


def start(ctx, req, payload, approval_id):
    operation = payload["operation"]

    def protect(project_id, text):
        return store_input(ctx, project_id, payload["scope"], text)

    if operation == "project-start":
        result = workflows._project_start(ctx, req, protect=protect)
        if link := payload.get("researchLink"):
            ctx.db.execute("INSERT INTO insight_research VALUES (?,?,?,?,?)", (result["projectId"], *link))
            ctx.db.commit()
    elif operation == "repo-work":
        result = workflows._repo_work(ctx, req, protect=protect)
    elif operation == "story-part":
        result = story._part_add(ctx, req, protect=protect)
    else:
        result = {"projectId": req["projectId"], **workflows._workflow_run(ctx, req, protect=protect)}
    # Persist the result once all studio effects are complete. This record is sufficient
    # to reconcile the queue and retain project ownership without restoring a standing approval.
    receipt = {key: payload[key] for key in ("scope", "company", "product", "operation")}
    db = dhi.db(ctx)
    with db:
        dhi._put(db, "product_dispatches", approval_id, receipt | {"project_id": result["projectId"], "result": result}, "workflow")
    return result


def approved_project(ctx, project_id):
    if not _enabled(ctx):
        return None
    db = dhiapproval._db(ctx)
    receipt = db.execute("""SELECT data AS request FROM records
        WHERE kind='product_dispatches' AND is_deleted=0 AND json_extract(data,'$.project_id')=?
        AND json_extract(data,'$.operation')='project-start' ORDER BY updated_at DESC LIMIT 1""", (project_id,)).fetchone()
    if receipt:
        return receipt
    return db.execute("""SELECT request FROM workflow_approvals WHERE run_id=? AND status='started'
        AND json_extract(request,'$.kind')='product' AND json_extract(request,'$.operation')='project-start'
        ORDER BY created_at DESC LIMIT 1""", (project_id,)).fetchone()


def status(ctx, req):
    actor = _caller(ctx, req)
    row = dhiapproval._db(ctx).execute("SELECT * FROM workflow_approvals WHERE id=?", (req.get("approvalId"),)).fetchone()
    if row:
        payload = json.loads(row["request"])
        app_id = payload.get("caller", {}).get("appId")
        if (payload.get("kind") == "product" and actor == payload["requested_by"] and app_id == req.get("appId")
                and set(payload["scope"]) <= dhi.allowed(ctx, actor)):
            status = dhiapproval._display_status(ctx, row)
            return {"approval": {"id": row["id"], "status": status}, **(json.loads(row["result"]) if row["result"] else {})}
    raise ChakraError("not_found", "No workflow start request is available to this caller.")
