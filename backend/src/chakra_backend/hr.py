"""People analytics of the studio, in plain code: what each employee, role, model and stage cost in time and tokens, how much rework and feedback it
brought, and what a workflow is likely to cost. Same data in, same numbers out. The HR team (AI) reads these numbers; it does not make them.

- `hr-metrics`: from every project's work log, task list and the studio's feedback (time of AI employees is in the same TimeLog as people's hours);
- `hr-plan`: for a workflow, the time and tokens of the whole, the longest chain, and three paths (fast, balanced, full) from history.
Time is work time (the sum of the runs), not the clock on the wall; tokens are what the harness reported (0 when it reports none).
"""
from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from pathlib import Path

from . import audit, projects, qa, studio, studioprojects, vfs, workflows
from .errors import ChakraError

RATE_KEY, CURRENCY_KEY = "hr_hourly_cost", "hr_currency"
LOCAL = ("lmstudio",)  # harnesses that run on the owner's machine: their cost is the machine's hourly cost; others report no cost here
PRIORITIES = ("high", "medium", "low")
REGISTER_STATUS = ("proposed", "approved", "rejected", "done")


def cost_settings(ctx) -> dict:
    rate = ctx.settings.get(RATE_KEY)
    return {"hourlyCost": float(rate) if rate not in (None, "") else 10.0, "currency": str(ctx.settings.get(CURRENCY_KEY) or "INR")}


def settings_get(ctx, req: dict) -> dict:
    studio._gate(ctx, req)
    return cost_settings(ctx)


def settings_set(ctx, req: dict) -> dict:
    """The owner sets what an hour of the local machine costs: `{hourlyCost?, currency?}`. Used for every run on a local harness."""
    studio._owner(ctx, req)
    if "hourlyCost" in req:
        try:
            rate = float(req["hourlyCost"])
        except (TypeError, ValueError):
            rate = -1
        if rate < 0:
            raise ChakraError("validation_failed", "hourlyCost must be a number, 0 or more")
        ctx.settings.set(RATE_KEY, rate)
    if "currency" in req:
        cur = studio._t(req, "currency", required=True).upper()
        if not re.fullmatch(r"[A-Z]{3}", cur):
            raise ChakraError("validation_failed", "currency must be a 3-letter code such as INR")
        ctx.settings.set(CURRENCY_KEY, cur)
    return cost_settings(ctx)


def local_cost(runtime: str, active_s: float, rate: float):
    """What a run cost on the owner's machine; None (unknown, not zero) for a harness whose cost is not this machine's."""
    return round(active_s / 3600 * rate, 4) if runtime in LOCAL else None


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _projects(ctx, req: dict):
    rows = [r for r in studio._rows(ctx, "studio_projects") if not req.get("projectId") or r["id"] == req["projectId"]]
    for r in rows:
        if r["status"] == "active" or req.get("projectId"):
            yield r, studioprojects._p(ctx, {"projectId": r["id"], **{k: req[k] for k in ("appId", "actorId") if k in req}}, write=False)


def _bucket() -> dict:
    return {"tasks": set(), "runs": 0, "success": 0, "needsFix": 0, "failed": 0, "retries": 0, "durationS": 0.0, "tokens": 0, "tokensIn": 0, "tokensOut": 0, "tokenRuns": 0, "localS": 0.0}


def _add(b: dict, w: dict) -> None:
    b["tasks"].add(w["task_id"])
    b["runs"] += 1
    b["success"] += w["outcome"] == "success"
    b["needsFix"] += w["outcome"] == "needs_fix"
    b["failed"] += w["outcome"] in ("failed", "blocked", "abandoned")
    b["retries"] += int(_num(w["retries"]))
    b["durationS"] += _num(w["duration_s"])
    if str(w["tokens"]).strip().isdigit():  # a blank is unknown, not 0
        b["tokens"] += int(w["tokens"])
        b["tokenRuns"] += 1
    b["tokensIn"] += int(w["tokens_in"]) if str(w.get("tokens_in", "")).strip().isdigit() else 0
    b["tokensOut"] += int(w["tokens_out"]) if str(w.get("tokens_out", "")).strip().isdigit() else 0
    if w["runtime"] in LOCAL:
        b["localS"] += _num(w["duration_s"])


def _out(b: dict, rate: float = 0.0) -> dict:
    n = b["runs"] or 1
    return {**{k: v for k, v in b.items() if k not in ("tasks", "localS")}, "tasks": len(b["tasks"]), "durationS": round(b["durationS"], 1), "avgDurationS": round(b["durationS"] / n, 1),
            "avgTokens": round(b["tokens"] / b["tokenRuns"]) if b["tokenRuns"] else None, "runsWithoutTokens": b["runs"] - b["tokenRuns"], "firstTimeRate": round(b["success"] / n, 2),
            "localCost": round(b["localS"] / 3600 * rate, 2)}


def metrics(ctx, req: dict) -> dict:
    """`{projectId?}`: per employee, role, model, stage and project: runs, outcomes, retries, time, tokens, and the feedback each employee got."""
    studio._owner(ctx, req)
    return _metrics(ctx, req)


def _metrics(ctx, req: dict) -> dict:
    cfg = cost_settings(ctx)
    rate = cfg["hourlyCost"]
    people = {e["id"]: e for e in studio._rows(ctx, "virtual_employees")}
    roles = {r["id"]: r["name"] for r in studio._rows(ctx, "role_templates")}
    stages = {s["id"]: s["name"] for s in studio._rows(ctx, "stages")}
    by: dict[str, dict[str, dict]] = {k: defaultdict(_bucket) for k in ("employee", "role", "model", "stage", "project", "kind")}
    for row, p in _projects(ctx, req):
        tasks = {t["id"]: t for t in [*p.rows("Backlog"), *p.rows("Archive")]}
        for w in p.rows("WorkLog"):
            t = tasks.get(w["task_id"], {})
            if req.get("stageName") and stages.get(t.get("stage", ""), "-") != req["stageName"]:
                continue
            e = people.get(w["employee_id"] or t.get("assignee_id", ""), {})
            for dim, key in (("employee", e.get("id", "?")), ("role", roles.get(e.get("role_template_id", ""), "?")), ("model", f"{w['runtime']}:{w['model']}"),
                             ("stage", stages.get(t.get("stage", ""), "-")), ("project", f"{row['id']} {row['name']}"), ("kind", t.get("kind") or "work")):
                _add(by[dim][key], w)
    fb: dict[str, dict] = defaultdict(lambda: {"open": 0, "bySource": defaultdict(int), "byCategory": defaultdict(int)})
    for r in studio._rows(ctx, "feedback"):
        if r["employee_id"]:
            f = fb[r["employee_id"]]
            f["open"] += r["status"] == "open"
            f["bySource"][r["source"]] += 1
            f["byCategory"][r["category"]] += 1
    emp = [{"employeeId": k, "name": people.get(k, {}).get("name", "?"), "role": roles.get(people.get(k, {}).get("role_template_id", ""), "?"), **_out(b, rate),
            "feedback": {"open": fb[k]["open"], "bySource": dict(fb[k]["bySource"]), "byCategory": dict(fb[k]["byCategory"])}} for k, b in by["employee"].items()]
    out = {d: [{"key": k, **_out(b, rate)} for k, b in sorted(by[d].items())] for d in ("role", "model", "stage", "project", "kind")}
    return {"employees": sorted(emp, key=lambda r: r["durationS"], reverse=True), **out, **cfg,
            "totals": {"runs": sum(b["runs"] for b in by["employee"].values()), "durationS": round(sum(b["durationS"] for b in by["employee"].values()), 1), "tokens": sum(b["tokens"] for b in by["employee"].values()),
                       "runsWithoutTokens": sum(b["runs"] - b["tokenRuns"] for b in by["employee"].values()), "localCost": round(sum(b["localS"] for b in by["employee"].values()) / 3600 * rate, 2)}}


def _history(ctx, req: dict) -> tuple[dict, dict]:
    """Average work time and tokens per run of each task template (and overall), over every project."""
    sums: dict[str, list] = defaultdict(lambda: [0, 0.0, 0])
    for _, p in _projects(ctx, {k: req[k] for k in ("appId", "actorId") if k in req}):
        tpl = {t["id"]: t.get("task_template_id", "") for t in [*p.rows("Backlog"), *p.rows("Archive")]}
        for w in p.rows("WorkLog"):
            for key in (tpl.get(w["task_id"], ""), "*"):
                s = sums[key]
                s[0] += 1
                s[1] += _num(w["duration_s"])
                s[2] += int(_num(w["tokens"]))
    return {k: {"runs": s[0], "durationS": s[1] / s[0], "tokens": s[2] / s[0]} for k, s in sums.items() if s[0]}, sums


def _path(steps: list[dict], cost: dict, drop: set) -> dict:
    """Total work time and tokens of the kept steps, and the longest chain of them (the time it takes if everything that can run together does)."""
    keep = [s for s in steps if s["key"] not in drop]
    done: dict[str, float] = {}
    by = {s["key"]: s for s in steps}

    def finish(k: str) -> float:
        if k not in done:
            s = by[k]
            up = [d for d in s["dependsOn"]]
            done[k] = (cost[k]["durationS"] if k not in drop else 0.0) + max((finish(d) for d in up), default=0.0)
        return done[k]
    return {"steps": len(keep), "workS": round(sum(cost[s["key"]]["durationS"] for s in keep)), "tokens": round(sum(cost[s["key"]]["tokens"] for s in keep)),
            "longestChainS": round(max((finish(s["key"]) for s in keep), default=0.0))}


def plan(ctx, req: dict) -> dict:
    """`{workflowId}`: what it takes, from what the same task templates took before. Paths: `fast` (no QA reviews and no audit: only the work, the plain-code
    measures and the sign-offs), `balanced` (adds the benchmark, not the in-depth QA review), `full` (everything, and one audit round is on top). `confidence` is how many steps have history."""
    studio._owner(ctx, req)
    wf = studio._get(ctx, "workflows", req.get("workflowId"), "workflow")
    steps = json.loads(wf["steps"])
    tpl = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    hist, _ = _history(ctx, req)
    if "*" not in hist:
        raise ChakraError("validation_failed", "no history yet: run some tasks first")
    cost, known = {}, 0
    for s in steps:
        h = hist.get(s["taskTemplateId"])
        known += bool(h)
        det = "deterministic" in tpl[s["taskTemplateId"]]["runtimes"]
        cost[s["key"]] = {"durationS": 0.0 if det else (h or hist["*"])["durationS"], "tokens": 0.0 if det else (h or hist["*"])["tokens"]}
    kind = {s["key"]: tpl[s["taskTemplateId"]]["kind"] for s in steps}
    reviews = {k for k, v in kind.items() if v == "qa_review"}
    deep = {s["key"] for s in steps if s["key"] in reviews and "in depth" in (s.get("title") or tpl[s["taskTemplateId"]]["title"])}
    return {"workflow": wf["name"], "stepsWithHistory": known, "steps": len(steps), "confidence": round(known / len(steps), 2) if steps else 0,
            "paths": {"fast": _path(steps, cost, reviews), "balanced": _path(steps, cost, deep), "full": _path(steps, cost, set())},
            "note": "work time sums the runs; longestChainS is the lower bound if everything that can run together does. Audit adds one round on top of the full path."}


# ---- the HR review: a project of the HR division. Plain code gathers the evidence, the HR team reads it, the director's findings go to the register for the owner to decide.
def evidence(ctx, p, task: dict) -> dict:
    """The deterministic first step of an HR review: the numbers about the project under review (named in this task's inputs), with their states and sample sizes."""
    m = re.search(r"Review project (\S+?)\.", task.get("inputs", ""))
    if not m:
        raise ChakraError("validation_failed", f"task {task['id']} does not say which project to review")
    stage = (re.search(r"Scope: (.+?)\.", task.get("inputs", "")) or [None, ""])[1]
    stage = "" if stage.startswith("the whole") else stage
    target = studioprojects._p(ctx, {"projectId": m.group(1)}, write=False)
    met = _metrics(ctx, {"projectId": target.id, **({"stageName": stage} if stage else {})})
    hours: dict[str, float] = defaultdict(float)
    for t in target.rows("TimeLog"):  # the same TimeLog people use: hours per employee
        hours[t["employee_id"]] += _num(t["hours"])
    fb = [r for r in studio._rows(ctx, "feedback") if r["project_id"] == target.id]
    rounds = audit._load(ctx, target)["rounds"]
    return {"kind": "hr-evidence", "at": qa._now(), "project": {"id": target.id, "name": target.row["name"]}, "scope": stage or "the whole project", **cost_settings(ctx),
            "totals": met["totals"], "hoursByEmployee": {k: round(v, 3) for k, v in hours.items()}, "stages": met["stage"], "roles": met["role"], "models": met["model"], "kinds": met["kind"], "employees": met["employees"][:40],
            "feedback": {"total": len(fb), "open": sum(r["status"] == "open" for r in fb), "bySource": dict(qa.Counter(r["source"] for r in fb)), "byCategory": dict(qa.Counter(r["category"] for r in fb))},
            "audit": [{"round": r["n"], "verdict": r["verdict"], "score": r.get("score"), "issues": len(r["issues"])} for r in rounds],
            "sample": {"runs": met["totals"]["runs"], "note": "A finding backed by few runs is a hint, not a fact. Say the sample size. A number marked unavailable is unknown, not zero."}}


def _hr_division(ctx, app: str) -> dict:
    """The studio's HR division: the reviewed app's own when it has one, else the first active one (HR is one team for the whole studio)."""
    found = [d for d in studio._rows(ctx, "divisions") if d["status"] == "active" and studio.division_section(ctx, d) == "HR"]
    for d in found:
        if d["app"] == app:
            return d
    if found:
        return found[0]
    raise ChakraError("validation_failed", "the studio has no HR division (run scripts/hr_seed.py)")


def review_start(ctx, req: dict) -> dict:
    """Start an HR review of a project (`{projectId, stage?, note?}`) as a project of the app's HR division: its evidence step runs at once, the team reads it,
    the director consolidates. Run at a stage milestone or when a project is complete, not after every task."""
    studio._owner(ctx, req)
    target = studioprojects._p(ctx, {"projectId": req.get("projectId")}, write=False)
    div = studio._get(ctx, "divisions", target.row["division_id"], "division")
    hr = _hr_division(ctx, div["app"])
    wf = next((w for w in studio._rows(ctx, "workflows") if w["app"] == hr["app"] and w["name"] == "HR review" and w["status"] == "active"), None)
    if not wf:
        raise ChakraError("validation_failed", "no 'HR review' workflow (run scripts/hr_seed.py)")
    stage = studio._t(req, "stage", limit=80)
    when = time.strftime("%Y-%m-%d %H:%M")
    caller = {k: req[k] for k in ("appId", "actorId", "dataSource", "company") if k in req}
    out = workflows.project_start(ctx, caller | {"divisionId": hr["id"], "workflowId": wf["id"], "name": f"HR review · {target.row['name']} · {stage or 'whole project'} · {when}",
                                        "inputs": f"Review project {target.id}. Scope: {stage or 'the whole project'}. {studio._t(req, 'note', limit=500)}".strip()})
    if "approval" in out:
        return out | {"reviewing": target.id}
    return {"hrProjectId": out["projectId"], "reviewing": target.id, "tasks": out["tasks"]}


def _register(ctx) -> str:
    return "hr/register.json"


def _reg_load(ctx) -> list:
    return vfs.read_json(ctx, _register(ctx), [])


def record_report(ctx, p, task: dict, answer: str, run: dict) -> list[str]:
    """The HR director's findings go to the improvement register as `proposed`: nothing changes until the owner decides."""
    data = qa._json_of(answer)
    rows, made = _reg_load(ctx), []
    reviewed = next((m.group(1) for t in [*p.rows("Backlog"), *p.rows("Archive")] if (m := re.search(r"Review project (\S+?)\.", t.get("inputs", "")))), "")
    for x in (x for x in data.get("findings", []) if isinstance(x, dict)):
        item = {"id": f"HR-{len(rows) + 1:04d}", "at": qa._now(), "hrProject": p.id, "reviewed": reviewed, "by": task["assignee_id"], "priority": x.get("priority") if x.get("priority") in PRIORITIES else "medium",
                "area": str(x.get("area", ""))[:80], "what": str(x.get("what", ""))[:800], "evidence": str(x.get("evidence", ""))[:800], "recommend": str(x.get("recommend", ""))[:800],
                "status": "proposed", "decision": "", "summary": str(data.get("summary", ""))[:600]}
        rows.append(item)
        made.append(item["id"])
    vfs.write_json(ctx, _register(ctx), rows)
    return made


def register_list(ctx, req: dict) -> dict:
    """The improvement register, high priority first; filter by `status`, `reviewed` (the project reviewed)."""
    studio._gate(ctx, req)
    rows = [r for r in _reg_load(ctx) if (not req.get("status") or r["status"] == req["status"]) and (not req.get("reviewed") or r["reviewed"] == req["reviewed"])]
    rows.sort(key=lambda r: (PRIORITIES.index(r["priority"]), r["id"]))
    return {"items": rows, "open": sum(r["status"] in ("proposed", "approved") for r in rows)}


def register_update(ctx, req: dict) -> dict:
    """The owner decides an item: `{itemId, status: approved|rejected|done, note?}`. The decision is told to the HR director so it learns what the owner wants."""
    studio._owner(ctx, req)
    rows = _reg_load(ctx)
    it = next((r for r in rows if r["id"] == req.get("itemId")), None)
    if not it:
        raise ChakraError("not_found", f"no register item '{req.get('itemId')}'")
    it["status"] = studio._one_of(studio._t(req, "status", required=True), REGISTER_STATUS[1:], "status")
    it["decision"] = studio._t(req, "note", limit=800)
    vfs.write_json(ctx, _register(ctx), rows)
    if it["by"]:
        qa.feedback_add(ctx, {"employeeId": it["by"], "source": "user", "author": "owner", "category": "quality", "rating": 4 if it["status"] != "rejected" else 2,
                              "text": f"Owner {it['status']} your finding '{it['what'][:120]}'." + (f" {it['decision']}" if it["decision"] else "")})
    return {"item": it}


COMMANDS = {("studio", "hr-review"): review_start, ("studio", "hr-register-list"): register_list, ("studio", "hr-register-update"): register_update, ("studio", "hr-metrics"): metrics, ("studio", "hr-plan"): plan, ("studio", "hr-settings-get"): settings_get, ("studio", "hr-settings-set"): settings_set}
