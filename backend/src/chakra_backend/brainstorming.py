"""Optional exploration in an AI project, with Samanvaya tasks and an explicit decision."""
from __future__ import annotations

import json
import re
from uuid import uuid4

from . import studio, studioprojects, vfs
from .errors import ChakraError

MODES = ("individual", "independent", "collaborative", "debate", "hybrid")
STRATEGIES = ("local", "cloud-assisted", "hybrid", "human-collaborative")
AI_RUNTIMES = ("lmstudio", "claude", "codex", "opencode", "agy")
CRITERIA = "Feasibility, originality, cost and expected quality"
IDEATION = "brainstorm_ideate"
SCOPES = {"project": "", "milestone": "milestoneId", "story": "itemId", "task": "taskId"}


def _folder(p) -> str:
    return f"projects/{p.id}/brainstorming"


def _path(p, session_id: str) -> str:
    return f"{_folder(p)}/{session_id}.json"


def _need(ctx, p, session_id) -> dict:
    if not isinstance(session_id, str) or not re.fullmatch(r"BS-[0-9a-f]{32}", session_id):
        raise ChakraError("not_found", "no brainstorming session with that ID")
    session = vfs.read_json(ctx, _path(p, session_id))
    if session is None:
        raise ChakraError("not_found", f"no brainstorming session '{session_id}' in this project")
    return session


def _integer(req: dict, key: str, default: int, maximum: int) -> int:
    value = req.get(key, default)
    if type(value) is not int or not 1 <= value <= maximum:
        raise ChakraError("validation_failed", f"{key} must be an integer from 1 to {maximum}")
    return value


def _target(p, req: dict) -> tuple[dict, str]:
    scope = studio._one_of(studio._t(req, "scope") or "project", tuple(SCOPES), "scope")
    key = SCOPES[scope]
    if any(k and k != key and req.get(k) for k in SCOPES.values()):
        raise ChakraError("validation_failed", "supply only the target ID for the chosen scope")
    target = {"scope": scope}
    if key:
        target[key] = studio._t(req, key, required=True, limit=80)
    if scope == "task":
        task = studioprojects._own_task(p, target[key])
        target |= {"itemId": task.get("item_id", "")}
        return target, f"Task: {task['title']}\n{task.get('objective', '')}"
    if scope == "story":
        item = p.need("Items", target[key], "story")
        return target, f"Story: {item['title']}\n{item['description']}\n{item['acceptance']}"
    if scope == "milestone":
        milestone = p.need("Milestones", target[key], "milestone")
        return target, f"Milestone: {milestone['name']}\n{milestone['goal']}"
    return target, f"Project: {p.row['name']}"


def _people(ctx, p, req: dict, target: dict, mode: str, strategy: str) -> tuple[list[dict], dict]:
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    members = {m["employee_id"] for m in p.pm}
    team = {e["id"]: e for e in studio.team_of(ctx, div) if e["id"] in members}
    ids = studio._ids(req, "participantIds")
    preferred = (studioprojects._own_task(p, target["taskId"])["assignee_id"] if target["scope"] == "task"
                 else p.need("Items", target["itemId"], "story")["lead_id"] if target["scope"] == "story" else "")
    fallback = next((e["id"] for level in ("owner", "lead", "head", "director", "specialist")
                     for e in team.values() if e["level"] == level), "")
    team_owner = next((e["id"] for e in team.values() if e["level"] == "owner"), fallback)
    owner = studio._t(req, "ownerId") or (preferred if preferred in (ids or team) else "") or (ids[0] if ids else fallback)
    if not ids and owner in team:
        peers = [e["id"] for e in team.values() if e["id"] != owner]
        peers.sort(key=lambda i: team[i]["department"] != team[owner]["department"])
        ids = [owner] if mode == "individual" else [owner, *peers[:2]]
    if not 1 <= len(ids) <= 12 or len(set(ids)) != len(ids) or set(ids) - team.keys():
        raise ChakraError("validation_failed", "select 1 to 12 distinct active AI employees in the project")
    if (mode == "individual" and len(ids) != 1) or (mode != "individual" and len(ids) < 2):
        raise ChakraError("validation_failed", "individual mode needs one participant and other modes need at least two")
    if owner not in ids:
        raise ChakraError("validation_failed", "the session owner must be a participant")
    default_reviewer = next((i for i in ids if i != owner), owner)
    roles = {"owner": owner, "facilitator": owner, "challenger": default_reviewer,
             "evaluator": default_reviewer, "synthesizer": owner}
    overrides = req.get("roles", {})
    if not isinstance(overrides, dict) or set(overrides) - (roles.keys() - {"owner"}) or any(
        not isinstance(i, str) or i not in ids for i in overrides.values()
    ):
        raise ChakraError("validation_failed", "assign session roles to selected participants")
    roles.update(overrides)
    runtimes = req.get("runtimes", {})
    if not isinstance(runtimes, dict) or set(runtimes) - set(ids):
        raise ChakraError("validation_failed", "runtimes must be keyed by participant ID")
    people = []
    for i in ids:
        config = runtimes.get(i, {})
        if not isinstance(config, dict) or set(config) - {"harness", "model"}:
            raise ChakraError("validation_failed", "each runtime takes a harness and a model")
        default = "claude" if strategy == "cloud-assisted" or (strategy == "hybrid" and i == roles["evaluator"]) else "lmstudio"
        allowed = ("lmstudio",) if strategy == "local" else AI_RUNTIMES
        harness = studio._one_of(studio._t(config, "harness") or default, allowed, "harness")
        people.append({"employeeId": i, "name": team[i]["name"], "harness": harness, "model": studio._t(config, "model", limit=120)})
    policy = studio._one_of(studio._t(req, "approvalPolicy") or "human", ("human", "employee"), "approvalPolicy")
    if strategy == "human-collaborative" and policy != "human":
        raise ChakraError("validation_failed", "human-collaborative sessions need a human decision")
    decision_maker = studio._t(req, "decisionMakerId") or (team_owner if policy == "employee" else p.actor)
    if (policy == "employee" and decision_maker not in team) or (policy == "human" and decision_maker != p.actor):
        raise ChakraError("validation_failed", "the decision maker must be an active AI project member or the creating person, according to the approval policy")
    return people, roles | {"decisionMaker": decision_maker}


def _schedule(ctx, p, req: dict, session: dict, target_text: str) -> list[dict]:
    tasks = []
    people = {e["employeeId"]: e for e in session["participants"]}
    roles = session["roles"]
    mode = session["mode"]
    inputs = "\n\n".join(x for x in (
        f"Objective: {session['objective']}", session["context"],
        f"Constraints: {session['constraints']}" if session["constraints"] else "",
        f"Evaluation criteria: {session['evaluationCriteria']}", target_text,
    ) if x)[:studioprojects.MAX_FIELD]
    active_sprint = next((s["id"] for s in p.rows("Sprints") if s["status"] == "active"), "")
    base = {k: req[k] for k in ("appId", "actorId", "projectId") if k in req}

    def add(phase: str, title: str, employee: str, objective: str, deps=(), schema: str = "") -> str:
        config = people[employee]
        record = {
            "title": f"Brainstorm: {title}", "kind": f"brainstorm_{phase}", "plan_for": session["id"],
            "assignee_id": employee, "item_id": session["target"].get("itemId", ""), "depends_on": list(deps),
            "objective": objective, "inputs": inputs, "output_schema": schema,
            "runtimes": config["harness"], "model": config["model"], "retry_max": "0",
        }
        row = studioprojects.task_add(ctx, base | {"record": record}, commit=False)["task"]
        if active_sprint:
            p.put("Backlog", row | {"sprint_id": active_sprint}, commit=False)
        tasks.append({"taskId": row["id"], "phase": phase, "employeeId": employee})
        return row["id"]

    ideas = [
        add("ideate", f"Ideas from {e['name']}", e["employeeId"],
            "Independently propose several distinct approaches from your expertise. Explain their promise, assumptions and drawbacks.")
        for e in people.values()
    ]
    combined = add("consolidate", "Consolidate ideas", roles["facilitator"],
                   "Group and deduplicate the ideas. Keep distinct alternatives, attribute contributions, and state open questions.", ideas)
    candidates = [combined]
    if mode in ("hybrid", "collaborative", "debate"):
        for rnd in range(1, session["maximumRounds"] + 1):
            prompt = ("Argue competing cases, address the strongest counterargument and identify what would change your position."
                      if mode == "debate" else "Review the alternatives from your expertise. Identify concrete weaknesses and suggest improvements.")
            reviews = [add("discuss", f"Round {rnd} discussion by {e['name']}", e["employeeId"], prompt, candidates)
                       for e in people.values()]
            challenge = add("challenge", f"Round {rnd} challenge", roles["challenger"],
                            "Challenge the assumptions and identify overlooked risks. Give reasons and actionable feedback.", [*candidates, *reviews])
            candidates = [add("improve", f"Round {rnd} revision by {e['name']}", e["employeeId"],
                              "Improve your proposals or combine promising ideas. Address the relevant feedback and record remaining trade-offs.",
                              [idea, *candidates, *reviews, challenge]) for e, idea in zip(people.values(), ideas)]
    evaluation = add("evaluate", "Score alternatives", roles["evaluator"],
                     "Score and compare the alternatives against each stated criterion. Explain the scores and uncertainties. "
                     "Attribute ideas, constructive criticism and improvements to the people who contributed them. "
                     "Assess creativity, feasibility, collaboration and critical thinking using specific evidence. "
                     "Credit valuable contributions regardless of which idea is recommended.", [*ideas, *candidates])
    add("recommend", "Rank and recommend options", roles["synthesizer"],
        "Give the session owner ranked alternatives, trade-offs and a recommendation with rationale. An authorized decision follows this task.",
        [*candidates, evaluation], 'JSON object: {"options":[{"id":"A","approach":"...","tradeoffs":"..."}],"recommendedId":"A","rationale":"..."}')
    return tasks


def start(ctx, req: dict) -> dict:
    if studio._gate(ctx, req)[1] != "owner":
        raise ChakraError("forbidden", "a signed-in person starts brainstorming sessions")
    with ctx.db:
        ctx.db.execute("BEGIN IMMEDIATE")
        p = studioprojects._p(ctx, req, manager=True)
        target, target_text = _target(p, req)
        mode = studio._one_of(studio._t(req, "mode") or "hybrid", MODES, "mode")
        strategy = studio._one_of(studio._t(req, "strategy") or "local", STRATEGIES, "strategy")
        people, roles = _people(ctx, p, req, target, mode, strategy)
        session = {
            "id": f"BS-{uuid4().hex}", "projectId": p.id, "target": target, "mode": mode, "strategy": strategy,
            "objective": studio._t(req, "objective", required=True, limit=2000),
            "context": studio._t(req, "context", limit=3000), "constraints": studio._t(req, "constraints", limit=1000),
            "evaluationCriteria": studio._t(req, "evaluationCriteria", limit=1000) or CRITERIA,
            "maximumRounds": _integer(req, "maximumRounds", 1, 3),
            "tokenBudget": _integer(req, "tokenBudget", 250000, 10000000),
            "timeBudgetS": _integer(req, "timeBudgetS", 7200, 604800),
            "approvalPolicy": studio._t(req, "approvalPolicy") or "human", "participants": people, "roles": roles,
            "createdBy": p.actor, "createdAt": ctx.now(), "decision": None, "planningReferences": [],
        }
        session["tasks"] = _schedule(ctx, p, req, session, target_text)
        vfs.write_json(ctx, _path(p, session["id"]), session, commit=False)
    return {"session": session}


def _usage(p, session: dict) -> dict:
    ids = {t["taskId"] for t in session["tasks"]}
    rows = [r for r in p.rows("WorkLog") if r["task_id"] in ids]
    return {"tokens": sum(int(r["tokens"]) for r in rows if r["tokens"].isascii() and r["tokens"].isdigit()),
            "unreportedTokenRuns": sum(not (r["tokens"].isascii() and r["tokens"].isdigit()) for r in rows),
            "durationS": round(sum(float(r["duration_s"]) for r in rows if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", r["duration_s"])), 3)}


def _view(p, session: dict, rows: dict) -> dict:
    tasks = [t | {k: rows.get(t["taskId"], {}).get(k, "") for k in ("status", "output_ref")} for t in session["tasks"]]
    usage = _usage(p, session)
    consolidated = next(t for t in tasks if t["phase"] == "consolidate")
    status = "exploring"
    if session["decision"]:
        status = session["decision"]["status"]
    elif tasks[-1]["status"] == "done" and tasks[-1]["output_ref"]:
        status = "awaiting_decision"
    elif usage["tokens"] >= session["tokenBudget"] or usage["durationS"] >= session["timeBudgetS"]:
        status = "budget_exhausted"
    elif session["strategy"] == "human-collaborative" and consolidated["status"] == "done" and not session.get("humanFeedback"):
        status = "awaiting_feedback"
    return session | {"status": status, "tasks": tasks, "usage": usage}


def show(ctx, req: dict) -> dict:
    studio._gate(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    rows = {t["id"]: t for t in [*p.rows("Backlog"), *p.rows("Archive")]}
    return {"session": _view(p, _need(ctx, p, req.get("sessionId")), rows)}


def list_sessions(ctx, req: dict) -> dict:
    studio._gate(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    rows = {t["id"]: t for t in [*p.rows("Backlog"), *p.rows("Archive")]}
    sessions = [vfs.read_json(ctx, path) for path in vfs.listing(ctx, _folder(p))]
    return {"sessions": [_view(p, s, rows) for s in sorted(sessions, key=lambda s: s["createdAt"], reverse=True)]}


def feedback(ctx, req: dict) -> dict:
    actor, kind = studio._gate(ctx, req)
    with ctx.db:
        ctx.db.execute("BEGIN IMMEDIATE")
        p = studioprojects._p(ctx, req, manager=True)
        session = _need(ctx, p, req.get("sessionId"))
        if kind != "owner" or actor != session["createdBy"]:
            raise ChakraError("forbidden", "only the person who started the session can give this feedback")
        if session["strategy"] != "human-collaborative" or session.get("humanFeedback"):
            raise ChakraError("validation_failed", "there is no open human feedback checkpoint")
        consolidation = next(t for t in session["tasks"] if t["phase"] == "consolidate")
        task = studioprojects._own_task(p, consolidation["taskId"])
        if task["status"] != "done" or not task["output_ref"]:
            raise ChakraError("validation_failed", "finish consolidation before giving feedback")
        session["humanFeedback"] = studio._t(req, "feedback", required=True, limit=2000)
        vfs.write_json(ctx, _path(p, session["id"]), session, commit=False)
    return {"session": session}


def run_config(ctx, p, task: dict, req: dict) -> dict | None:
    if not task.get("kind", "").startswith("brainstorm_"):
        return None
    session = _need(ctx, p, task["plan_for"])
    if session["decision"] or not any(t["taskId"] == task["id"] and t["employeeId"] == task["assignee_id"] for t in session["tasks"]):
        raise ChakraError("validation_failed", "brainstorming task is outside the active session or its assignment changed")
    studio.active_employee(ctx, task["assignee_id"])
    for i in studio._split(task.get("depends_on", "")):
        dep = studioprojects._own_task(p, i)
        if dep["status"] != "done" or not dep["output_ref"]:
            raise ChakraError("validation_failed", f"brainstorming task waits for the saved output of {i}")
    if session["strategy"] == "human-collaborative" and task["kind"] not in (IDEATION, "brainstorm_consolidate") and not session.get("humanFeedback"):
        raise ChakraError("validation_failed", "brainstorming task waits for human feedback on the consolidated ideas")
    config = next(e for e in session["participants"] if e["employeeId"] == task["assignee_id"])
    for key in ("harness", "model"):
        if req.get(key) and config[key] and req[key] != config[key]:
            raise ChakraError("validation_failed", f"{key} differs from the brainstorming session configuration")
    usage = _usage(p, session)
    remaining = {"tokens": session["tokenBudget"] - usage["tokens"], "durationS": session["timeBudgetS"] - usage["durationS"]}
    if min(remaining.values()) <= 0:
        raise ChakraError("validation_failed", "brainstorming session budget is exhausted")
    return config | {"remaining": remaining}


def recommendation(answer: str) -> dict:
    try:
        data = json.loads(re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", answer.strip()))
        options = data["options"]
        ids = [o["id"] for o in options]
        if (not isinstance(options, list) or not options or len(set(ids)) != len(ids) or data["recommendedId"] not in ids
                or any(not isinstance(o[k], str) or not o[k].strip() or len(o[k]) > limit
                       for o in options for k, limit in (("id", 80), ("approach", 2000), ("tradeoffs", 1500)))
                or not isinstance(data["rationale"], str) or not data["rationale"].strip()):
            raise ValueError
    except (TypeError, ValueError, KeyError):
        raise ChakraError("validation_failed", "recommendation needs ranked options with unique IDs, trade-offs and a rationale for the recommended ID") from None
    return data


def decide(ctx, req: dict) -> dict:
    actor, kind = studio._gate(ctx, req)
    with ctx.db:
        ctx.db.execute("BEGIN IMMEDIATE")
        p = studioprojects._p(ctx, req)
        session = _need(ctx, p, req.get("sessionId"))
        if actor != session["roles"]["decisionMaker"] or kind != ("owner" if session["approvalPolicy"] == "human" else "virtual"):
            raise ChakraError("forbidden", "only the designated decision maker can decide this session")
        if session["decision"]:
            raise ChakraError("validation_failed", "the session already has a decision")
        task = studioprojects._own_task(p, session["tasks"][-1]["taskId"])
        if task["status"] != "done" or not task["output_ref"]:
            raise ChakraError("validation_failed", "finish the recommendation before recording a decision")
        status = studio._one_of(studio._t(req, "decision", required=True), ("approved", "rejected"), "decision")
        decision = {"status": status, "by": actor, "at": ctx.now(), "rationale": studio._t(req, "rationale", required=True, limit=1000),
                    "recommendationRef": task["output_ref"]}
        if status == "approved":
            artifact_req = req | {"path": task["output_ref"]}
            history = studioprojects.artifact_history(ctx, artifact_req)["versions"]
            if not history:
                raise ChakraError("validation_failed", "the recommendation has no saved version")
            artifact = studioprojects.artifact_read(ctx, artifact_req | {"version": history[0]["version"]})
            options = recommendation(artifact["content"])["options"]
            selected = next((o for o in options if o["id"] == req.get("optionId")), None)
            if selected is None:
                raise ChakraError("validation_failed", "optionId must identify an option in the recommendation")
            decision["selected"] = selected
            decision["recommendationVersion"] = artifact["version"]
        session["decision"] = decision
        vfs.write_json(ctx, _path(p, session["id"]), session, commit=False)
    return {"session": session}


def handoff(ctx, p, req: dict, level: str, target: dict) -> tuple[dict, str]:
    session = _need(ctx, p, req["brainstormingId"])
    decision = session["decision"]
    if not decision or decision["status"] != "approved":
        raise ChakraError("validation_failed", "the brainstorming outcome must be approved before planning")
    origin = session["target"]
    expected = {"project": ("project", None), "milestone": ("milestone", origin.get("milestoneId")),
                "story": ("item", origin.get("itemId")), "task": ("item", origin.get("itemId"))}
    scope, item = expected[origin["scope"]]
    if origin["scope"] == "task" and not item:
        scope, item = "project", None
    if (level not in (("item", "detail") if scope == "item" else (scope,))) or target.get("id") != item:
        raise ChakraError("validation_failed", "the plan must match the brainstorming target")
    selected = decision["selected"]
    notes = (f"Approved brainstorming session {session['id']}\nObjective: {session['objective']}\n"
             f"Selected approach: {selected['approach']}\nTrade-offs: {selected['tradeoffs']}\n"
             f"Decision rationale: {decision['rationale']}\nConstraints: {session['constraints']}")
    return session, notes


def record_handoff(ctx, p, session: dict, final_task_id: str) -> None:
    session["planningReferences"].append(final_task_id)
    vfs.write_json(ctx, _path(p, session["id"]), session, commit=False)


COMMANDS = {
    ("studio", "brainstorm-start"): start,
    ("studio", "brainstorm-show"): show,
    ("studio", "brainstorm-list"): list_sessions,
    ("studio", "brainstorm-feedback"): feedback,
    ("studio", "brainstorm-decide"): decide,
}
