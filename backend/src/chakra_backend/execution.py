"""Start and finish of a task from outside Chakra: a CLI harness (a terminal, a hook, a launcher) tells Chakra when it begins and ends one task.

Each task is its own session: the task brief already carries the finished work it depends on, the project memory and the feedback to act on
(`task-brief`), so the harness needs no memory of earlier tasks. `task-start` stamps the start; `task-finish` stamps the end, takes the tokens
from the harness session file (what the harness itself recorded; a model's own count of its tokens is not trusted) or from the numbers the caller passes,
and writes the project's work log row. Time is Chakra's clock between the two calls.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path

from . import audit, delivery, hr, messages, planframe, planning, qa, studio, studiodocs, studioprojects, vfs
from .errors import ChakraError

OUTCOME_STATUS = {"success": "done", "needs_fix": "blocked", "blocked": "blocked", "failed": "todo", "abandoned": "todo"}
READERS = {}


def read_claude_session(path: str, since_ms: int = 0) -> dict:
    """Usage of a Claude Code session file: every assistant message once (a message repeats while it streams), input, output and cache apart."""
    msgs: dict[str, dict] = {}
    for line in Path(path).read_text("utf-8", errors="replace").splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        m = o.get("message") or {}
        if o.get("type") == "assistant" and m.get("usage") and m.get("id"):
            msgs[m["id"]] = {"usage": m["usage"], "model": m.get("model")}
    if not msgs:
        raise ChakraError("validation_failed", f"no assistant usage in {path}")
    s = lambda k: sum(int(x["usage"].get(k) or 0) for x in msgs.values())  # noqa: E731
    i, o, cr, cw = s("input_tokens"), s("output_tokens"), s("cache_read_input_tokens"), s("cache_creation_input_tokens")
    return {"in": i, "out": o, "cacheRead": cr, "cacheWrite": cw, "total": i + o + cr + cw, "model": Counter(x["model"] for x in msgs.values() if x["model"]).most_common(1)[0][0] if any(x["model"] for x in msgs.values()) else None}


def read_codex_session(path: str, since_ms: int = 0) -> dict:
    """Usage of a Codex rollout file: its last `token_count` event holds the session's running totals. Codex counts cached input inside input, so it is split out here."""
    last, model = None, None
    for line in Path(path).read_text("utf-8", errors="replace").splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        p = o.get("payload") or {}
        if o.get("type") == "turn_context" and p.get("model"):
            model = p["model"]
        if p.get("type") == "token_count" and (p.get("info") or {}).get("total_token_usage"):
            last = p["info"]["total_token_usage"]
    if not last:
        raise ChakraError("validation_failed", f"no token_count in {path}")
    cached = int(last.get("cached_input_tokens") or 0)
    i, o = int(last.get("input_tokens") or 0) - cached, int(last.get("output_tokens") or 0)
    return {"in": i, "out": o, "cacheRead": cached, "cacheWrite": int(last.get("cache_write_input_tokens") or 0), "total": int(last.get("total_tokens") or i + o + cached), "model": model}


READERS["claude"] = read_claude_session
READERS["codex"] = read_codex_session


def _dir(ctx, p) -> str:
    return f"projects/{p.id}/executions"


def _all(ctx, p, task_id: str) -> list[dict]:
    return [vfs.read_json(ctx, f) for f in vfs.listing(ctx, _dir(ctx, p)) if f.rsplit("/", 1)[-1].startswith(task_id + "-x")]


def _iso(ms: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ms / 1000))


def _me(req: dict, p, task: dict) -> dict:
    return {k: req[k] for k in ("appId",) if k in req} | {"projectId": p.id, "actorId": task["assignee_id"]}


def start(ctx, req: dict) -> dict:
    """`{projectId, taskId, harness, model?}`: the task goes to `doing` and the start is stamped. Returns the execution id for `task-finish`."""
    _, kind = studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req)
    task = studioprojects._own_task(p, req.get("taskId"))
    studioprojects._need_owner_or_assignee(p, kind, task)
    if task["status"] == "done":
        raise ChakraError("validation_failed", f"task {task['id']} is already done")
    planning.need_agreed(p, task)
    from . import brainstorming
    session_run = brainstorming.run_config(ctx, p, task, req)
    if session_run:
        req = req | {"model": session_run["model"] or req.get("model")}
    if (task.get("kind") or "").startswith("vani_") or task.get("validation_rules") == "vani-repair-review":
        raise ChakraError("validation_failed", "this Vani step checks product records: run it with task-run")
    harness = studio._one_of(studio._t(req, "harness", required=True), tuple(r for r in studio.RUNTIMES if r != "deterministic"), "harness")
    d = _dir(ctx, p)
    made = _all(ctx, p, task["id"])
    running = [r["id"] for r in made if r["status"] == "running"]
    if running and not req.get("force"):
        raise ChakraError("validation_failed", f"task {task['id']} already has a running execution: {running[0]} (finish it, or pass force)")
    now = int(time.time() * 1000)
    rec = {"id": f"{task['id']}-x{len(made) + 1}", "taskId": task["id"], "title": task["title"], "employeeId": task["assignee_id"], "harness": harness,
           "model": studio._t(req, "model", limit=120), "startedAt": now, "status": "running"}
    vfs.write_json(ctx, f"{d}/{rec['id']}.json", rec)
    studioprojects.task_update(ctx, _me(req, p, task) | {"taskId": task["id"], "record": {"status": "doing"}})
    return {"executionId": rec["id"], "taskId": task["id"], "startedAt": _iso(now)}


def finish(ctx, req: dict) -> dict:
    """`{projectId, executionId, outcome, sessionFile? | tokensIn?, tokensOut?, cacheRead?, cacheWrite?, outputRef?, summary?, model?}`. The work log row gets start, end,
    duration and tokens; with `outputRef` (saved with `artifact-save`) a successful task is done and goes to review, and the same QA, audit and HR hooks run as for a task Chakra ran."""
    _, kind = studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req)
    eid = studio._t(req, "executionId", required=True)
    rec = vfs.read_json(ctx, f"{_dir(ctx, p)}/{eid}.json") if re.fullmatch(r"[A-Za-z0-9_.-]+", eid) else None
    if rec is None:
        raise ChakraError("not_found", f"no execution '{eid}'")
    if rec["status"] != "running":
        raise ChakraError("validation_failed", f"execution {rec['id']} is already finished")
    task = studioprojects._own_task(p, rec["taskId"])
    studioprojects._need_owner_or_assignee(p, kind, task)
    outcome = studio._one_of(studio._t(req, "outcome", required=True), tuple(OUTCOME_STATUS), "outcome")
    end = int(time.time() * 1000)
    tok, source = {"in": None, "out": None, "cacheRead": None, "cacheWrite": None, "total": None, "model": None}, "unavailable"
    if req.get("sessionFile"):
        read = READERS.get(rec["harness"])
        if not read:
            raise ChakraError("validation_failed", f"no session file reader for {rec['harness']} yet; pass tokensIn and tokensOut")
        tok, source = read(str(req["sessionFile"])), "session file"
    elif any(req.get(k) is not None for k in ("tokensIn", "tokensOut")):
        num = lambda k: int(req[k]) if str(req.get(k, "")).strip().isdigit() else None  # noqa: E731
        tok = {"in": num("tokensIn"), "out": num("tokensOut"), "cacheRead": num("cacheRead"), "cacheWrite": num("cacheWrite"), "model": None}
        tok["total"] = sum(v for k, v in tok.items() if k != "model" and v is not None) or None
        source = "reported by the caller"
    model = studio._t(req, "model", limit=120) or tok.get("model") or rec["model"]
    dur = round((end - rec["startedAt"]) / 1000, 3)
    rec |= {"status": "finished", "endedAt": end, "durationS": dur, "outcome": outcome, "model": model, "tokens": {k: tok[k] for k in tok if k != "model"}, "tokenSource": source}
    vfs.write_json(ctx, f"{_dir(ctx, p)}/{eid}.json", rec)
    me = _me(req, p, task)
    parts = [f"started {_iso(rec['startedAt'])}", f"ended {_iso(end)}"] + [f"{lbl} {tok[k]}" for lbl, k in (("in", "in"), ("out", "out"), ("cache read", "cacheRead"), ("cache write", "cacheWrite")) if tok[k] is not None]
    ref = studio._t(req, "outputRef", limit=300)
    quality = ""
    if ref and outcome == "success":
        quality = str(qa.score(qa.measure(studioprojects.artifact_read(ctx, me | {"path": ref})["content"], None, ref.endswith(".json"))))
    studioprojects.worklog_add(ctx, me | {"quality": quality, "taskId": task["id"], "runtime": rec["harness"], "model": model or "", "outcome": outcome, "outputRef": studio._t(req, "outputRef", limit=300), "durationS": str(dur),
                                          "tokens": "" if tok["total"] is None else str(tok["total"]), "tokensIn": "" if tok["in"] is None else str(tok["in"]), "tokensOut": "" if tok["out"] is None else str(tok["out"]),
                                          "startedAt": _iso(rec["startedAt"]), "endedAt": _iso(end), "summary": studio._t(req, "summary", limit=500), "note": "; ".join(parts + [f"tokens: {source}"]), "harnessRef": rec["id"]})
    status = OUTCOME_STATUS[outcome]
    out_ref = studio._t(req, "outputRef", limit=300) if status == "done" else ""
    studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": status, **({"output_ref": out_ref} if out_ref else {})}})
    if status == "done" and out_ref:
        _after_success(ctx, p, task, rec, me, out_ref)
    return {"executionId": rec["id"], "taskId": task["id"], "status": status, "durationS": dur, "tokens": rec["tokens"], "tokenSource": source}


def _after_success(ctx, p, task: dict, rec: dict, me: dict, out_ref: str) -> None:
    """What follows a finished task wherever it ran: feedback acted on, the project's memory, and the QA, audit and HR hooks of its kind."""
    answer = studioprojects.artifact_read(ctx, me | {"path": out_ref})["content"]
    emp = studio._get(ctx, "virtual_employees", task["assignee_id"], "employee")
    log = {"id": rec["id"], "runNo": int(rec["startedAt"]), "employee": {"id": emp["id"], "name": emp["name"], "role": studio._get(ctx, "role_templates", emp["role_template_id"], "role template")["name"]},
           "runtime": rec["harness"], "model": rec["model"] or rec["harness"]}
    qa.close_feedback(ctx, task["id"])
    studiodocs.memory_add(ctx, me | {"taskId": task["id"], "by": task["assignee_id"], "text": f"Finished '{task['title']}' ({out_ref}): {' '.join(answer.split())[:280]}"})
    kind = task.get("kind")
    planframe.on_done(ctx, p, task, answer, me)
    messages.on_done(ctx, p, task, answer)
    delivery.on_done(ctx, p, task, answer)
    planning.settle(ctx, {k: v for k, v in me.items() if k in ("appId", "projectId")} | {"actorId": p.row["creator_id"]}, task)
    if kind in audit.KINDS:
        audit.record(ctx, p, task, answer, log)
    elif kind == "hr_report":
        hr.record_report(ctx, p, task, answer, log)
    elif kind == "fix":
        audit.apply_fixes(ctx, p, me)
    elif kind == "qa_review":
        qa.record_review(ctx, p, task, answer, log)
    elif kind == "qa_signoff" and qa.record_signoff(ctx, p, task, answer, log)["verdict"] != "pass":
        studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "blocked"}})


COMMANDS = {("studio", "task-start"): start, ("studio", "task-finish"): finish}
