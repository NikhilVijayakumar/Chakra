"""A new project starts as a plan: the AI operations team posts it in the operational project of a business aspect, a human approves, then it exists.

Operational projects (one per `aspect` row of `policy`) are made on first use in both stores under the same name. A proposal is a Riddhi task there, handed to a
person through `handover` like any other, so it reaches Dharma and Telegram the same way. Approval needs a human member whose role allows `approve_plan`.
The roles a new Dharma project starts with are a `roleset` row of `policy` (the default workflow) or are given at approval (custom roles).
"""
from __future__ import annotations

from datetime import date

from . import handover, policy, projects, studio, studioprojects, writes
from .errors import ChakraError

TITLE = "Project proposal: "
CHANGE_TITLE = "Studio change: "  # a change to the AI employees' own setup (change.py)
OPTIONS_TITLE = "Publishing options: "  # NaradaSutra publishing options of one division, decided option by option (publishingoptions.py)
WORKFLOW_TITLE = "Workflow change: "  # a proposal to change a workflow (evolve.py) is decided the same way


def _aspect(db, name: str) -> str:
    got = next((r["name"] for r in policy.rows(db, "aspect") if r["name"].lower() == str(name or "").strip().lower()), "")
    if not got:
        raise ChakraError("validation_failed", f"no business aspect '{name}'")
    return got


def _roles(cctx, pid: str, roles: list[dict]) -> dict[str, str]:
    """Write the roles into the project's Roles tab; returns name -> id."""
    out = {}
    for i, r in enumerate(roles, 1):
        out[r["name"].lower()] = f"R{i:03d}"
        projects._put(cctx, pid, "Roles", {"id": out[r["name"].lower()], "name": r["name"], "actions": ";".join(r["actions"])})
    return out


def _dharma_project(cctx, name: str, actor: str, roles: list[dict], members: list[dict]) -> str:
    """A local Dharma project (no workbook: projects are local until a person makes one remote). The actor is the product owner and first member."""
    if any(r["name"].strip().lower() == name.lower() for r in projects.dbm.effective_rows(cctx.db, cctx.registry.get("projects"))):
        raise ChakraError("validation_failed", f"a project named '{name}' already exists")
    pid = writes.next_id(cctx.db, cctx.registry.get("projects"))
    writes.store(cctx, cctx.registry.get("projects"), {"id": pid, "name": name, "spreadsheet_id": "", "folder_id": "", "creator_id": actor, "status": "active", "reason": "", "comment": ""})
    ids = _roles(cctx, pid, roles)
    people = {actor: ("", True), **{m["employeeId"]: (str(m.get("role") or "").lower(), False) for m in members}}
    for emp, (role, owner) in people.items():
        if role and role not in ids:
            raise ChakraError("validation_failed", f"no role '{role}' in this project")
        projects._store_member(cctx, {"project_id": pid, "employee_id": emp, "is_product_owner": "TRUE" if owner else "FALSE", "allocation": "100", "status": "active"})
        projects._put(cctx, pid, "Members", {"employee_id": emp, "role_id": ids.get(role, ids.get("editor", "")) if owner else ids.get(role, "")})
    return pid


def _default_roles(cctx) -> list[dict]:
    return policy.rows(cctx.db, "roleset")[0]["data"]["roles"]


def ensure_operational(ctx, req: dict | None = None) -> dict:
    """Make the operational projects that are missing, in both stores. `actorId` (the Dhi user) becomes the owner of a new Dharma one."""
    req = req or {}
    sctx, cctx = handover._ctxs(ctx)
    actor = str(req.get("actorId") or "")
    made = []
    for a in policy.rows(cctx.db, "aspect"):
        if not any(r["name"] == a["name"] for r in studio._rows(sctx, "studio_projects")):
            pid = writes.next_id(sctx.db, sctx.registry.get("studio_projects"))
            writes.store(sctx, sctx.registry.get("studio_projects"), {"id": pid, "name": a["name"], "spreadsheet_id": "", "division_id": "", "creator_id": "", "status": "active", "reason": "", "comment": ""})
            made.append(a["name"])
        if actor and not any(r["name"] == a["name"] for r in projects.dbm.effective_rows(cctx.db, cctx.registry.get("projects"))):
            hid = _dharma_project(cctx, a["name"], actor, _default_roles(cctx), [])
            ai = next((r for r in studio._rows(sctx, "studio_projects") if r["name"] == a["name"]), None)
            if ai:
                handover.pair_set(sctx, ai["id"], hid)
    return {"created": made}


def post(ctx, aspect: str, title: str, plan: str) -> dict:
    """Put a proposal in an aspect's operational project and hand it to a person to decide."""
    sctx, cctx = handover._ctxs(ctx)
    aspect = _aspect(sctx.db, aspect)
    ensure_operational(ctx, {"actorId": ""})
    proj = next(r for r in studio._rows(sctx, "studio_projects") if r["name"] == aspect)
    p = studioprojects._p(sctx, {"projectId": proj["id"]})
    tid = projects._next(sctx, proj["id"], "T", "Backlog", "Archive")
    row = {c: "" for c in studioprojects.STUDIO.backlog} | {"id": tid, "title": title, "description": plan[:4000], "status": "todo", "created_by": "dhi",
                                                              "created_at": date.fromtimestamp(ctx.now()).isoformat()}
    projects._put(sctx, p.id, "Backlog", row)
    try:
        handover.create(ctx, {"projectId": p.id, "taskId": tid})
    except ChakraError as e:
        if e.code != "project_missing":
            raise  # no person has set up this aspect yet: the plan waits in Riddhi until `ensure_operational` is run by one
    return {"proposalId": f"{p.id}:{tid}"}


def propose(ctx, req: dict) -> dict:
    """`{aspect, name, plan, stage?}`: post a project plan in the aspect's operational project and hand it to a person to approve."""
    name = " ".join(str(req.get("name") or "").split() + str(req.get("stage") or "").split())[:80]
    plan = str(req.get("plan") or "").strip()
    if not name or not plan:
        raise ChakraError("validation_failed", "a proposal needs a project name and a plan")
    return post(ctx, str(req.get("aspect") or ""), TITLE + name, plan)


def _proposal(sctx, ref: str):
    pid, _, tid = str(ref or "").partition(":")
    p = studioprojects._p(sctx, {"projectId": pid}, write=False)
    t = p.need("Backlog", tid, "proposal")
    if not t["title"].startswith((TITLE, WORKFLOW_TITLE, CHANGE_TITLE, OPTIONS_TITLE)):
        raise ChakraError("validation_failed", "not a proposal")
    return p, t


def _decide(ctx, req: dict, verdict: str) -> tuple:
    sctx, cctx = handover._ctxs(ctx)
    actor = str(req.get("actorId") or "")
    if not actor:
        raise ChakraError("forbidden", "a project plan is approved by a person")
    p, t = _proposal(sctx, req.get("proposalId"))
    if not t.get("link_ref"):
        raise ChakraError("project_missing", "this plan has no person to approve it yet")
    hpid, _ = handover._ref(t["link_ref"])
    handover._may_act(cctx, hpid, actor, "approve_plan")
    return sctx, cctx, actor, p, t


def proposals(ctx, req: dict) -> dict:
    """Open plans waiting for a person, with what the approval screen needs: divisions, the default roles, the actions a role may allow, and the people."""
    sctx, cctx = handover._ctxs(ctx)
    plans = [{"id": f"{r['id']}:{t['id']}", "aspect": r["name"], "kind": "options" if t["title"].startswith(OPTIONS_TITLE) else "workflow" if t["title"].startswith(WORKFLOW_TITLE) else "change" if t["title"].startswith(CHANGE_TITLE) else "project",
              "name": t["title"].split(": ", 1)[1], "plan": t["description"]}
             for r in studio._rows(sctx, "studio_projects") for t in projects._rows(sctx, r["id"], "Backlog") if t["title"].startswith((TITLE, WORKFLOW_TITLE, CHANGE_TITLE, OPTIONS_TITLE)) and t["status"] != "done"]
    return {"proposals": plans, "divisions": [{"id": d["id"], "name": d["name"]} for d in studio._rows(sctx, "divisions")], "defaultRoles": _default_roles(cctx),
            "actions": list(policy.ACTIONS), "people": [{"id": i, "name": e.get("name", i)} for i, e in projects._employees(cctx).items()]}


def approve(ctx, req: dict) -> dict:
    """`{proposalId, actorId, divisionId, roles?, members?}`: create the project in both stores. `roles` is a list of `{name, actions}` (custom roles); without it the
    default role set applies. `members` is `[{employeeId, role}]`; the approver is always a member."""
    sctx, cctx, actor, p, t = _decide(ctx, req, "approve")
    if not t["title"].startswith(TITLE):
        raise ChakraError("validation_failed", "not a project proposal")
    name = t["title"][len(TITLE):]
    roles = req.get("roles") or _default_roles(cctx)
    if any(not isinstance(r, dict) or not r.get("name") or set(r.get("actions") or []) - set(policy.ACTIONS) for r in roles):
        raise ChakraError("validation_failed", f"roles need a name and actions from {', '.join(policy.ACTIONS)}")
    ai = studioprojects.project_create(sctx, {"name": name, "divisionId": req.get("divisionId")})
    human = _dharma_project(cctx, name, actor, roles, list(req.get("members") or []))
    handover.pair_set(sctx, ai["projectId"], human)
    _close(sctx, p, t, "Approved: the project now exists.", "approved")
    return {"riddhiProjectId": ai["projectId"], "dharmaProjectId": human}


def reject(ctx, req: dict) -> dict:
    """`{proposalId, actorId, reason}`: the plan is not approved; the proposal task is blocked with the reason."""
    sctx, cctx, actor, p, t = _decide(ctx, req, "reject")
    _close(sctx, p, t, "Rejected: " + str(req.get("reason") or "no reason given")[:300], "rejected")
    return {"rejected": True}


def _close(sctx, p, task: dict, note: str, event: str) -> None:
    """Finish the person's task, close the proposal with the verdict, and queue the approved or rejected notice (sent by `notices.flush`)."""
    handover.complete(sctx, {"humanTaskRef": task["link_ref"], "result": note, "actorId": ""})
    studioprojects.task_update(sctx, {"projectId": p.id, "taskId": task["id"], "record": {"status": "done", "blocker_reason": note}})
    sctx.db.execute("INSERT INTO notice (project_id, task_id, event, created_at) VALUES (?,?,?,?)", (p.id, task["id"], event, int(sctx.now())))
    sctx.db.commit()


COMMANDS = {("project", "proposals"): proposals, ("project", "propose"): propose, ("project", "approve"): approve, ("project", "reject"): reject, ("project", "ensure-operational"): ensure_operational}
