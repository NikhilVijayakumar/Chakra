"""How a team works a task (Dhi docs/operating-model.md): a meeting where each says their own words, then plan, approval, implementation,
check against the plan, verification and audit, each by the right person and only in that order. Also the go / rework / stop gates of a
division's stages, and the work index. A stage's work is what the employee writes: no code is changed by it.
"""
from __future__ import annotations

import json
import re
import time

from . import dhi, dhichat, dhipeople, employeework, studio, studioprojects
from .errors import ChakraError

STAGES = ("meet", "plan", "approve", "implement", "check", "verify", "audit", "done")
WHO = {"meet": "lead", "plan": "doer", "approve": "lead", "implement": "doer", "check": "checker", "verify": "verifier", "audit": "auditor"}
BACK = {"approve": "plan", "check": "implement", "verify": "implement", "audit": "implement"}  # where a refusal sends the work
MAX_RETURNS = 3
ASK = {
    "plan": "Write your plan for this task from the meeting: a table `| # | Step | Result expected | How it will be checked |`, then unknowns and risks. End with a line `DIFFICULTY: low|medium|high - why`.",
    "approve": "Judge the plan against the task's acceptance. Say what is missing. End with a line `VERDICT: pass` or `VERDICT: fail`.",
    "implement": "Carry out the approved plan and write the result. Then a table `| Plan step | Done? | Where the result is | Change from plan, and why |`.",
    "check": "Check the implementation against the plan, step by step: `| Plan step | Met / partly / not | Evidence |`. End with `VERDICT: pass` or `VERDICT: fail`.",
    "verify": "Verify the result against the acceptance checks: `| Acceptance check | Pass / fail | How it was tried |`. Say plainly what you could not try. End with `VERDICT: pass` or `VERDICT: fail`.",
    "audit": "Audit the whole task, plan to verification: `| Finding | Severity | Evidence | Fix owner |`. Add a line `LESSON: what to do differently next time`. End with `VERDICT: pass` or `VERDICT: fail`.",
}


def _project(ctx, s, pid: str):
    p = studioprojects._p(s, {"projectId": pid}, manager=True)
    division = next((d for d in studio._rows(s, "divisions") if d["id"] == p.row["division_id"]), None)
    if not division:
        raise ChakraError("validation_failed", "this project belongs to no division, so it has no team")
    return p, studio.team_of(s, division)


def _task(p, tid: str) -> dict:
    task = p.find("Backlog", tid)
    if not task:
        raise ChakraError("not_found", f"no task '{tid}'")
    return task


def people(s, team: list[dict], task: dict) -> dict:
    """Who plays each part. Whoever does the work neither checks, verifies nor audits it; checker and verifier differ."""
    roles = dhipeople._roles(s)
    role = lambda e: roles.get(e["role_template_id"], {}).get("name", "")  # noqa: E731
    used: list[str] = []

    def pick(*tests) -> dict:
        for test in tests:
            if found := next((e for e in team if e["id"] not in used and test(e)), None):
                used.append(found["id"])
                return found
        raise ChakraError("validation_failed", "the team has too few people for a plan, a check, a verification and an audit by different employees")

    doer = pick(lambda e: e["id"] == task.get("assignee_id"), lambda e: e["level"] == "specialist", lambda e: True)
    lead = pick(lambda e: e["level"] == "lead" and "QA" not in role(e) and "Audit" not in role(e), lambda e: e["level"] in ("lead", "head", "owner"))
    verifier = pick(lambda e: "QA" in role(e), lambda e: role(e) == "Independent Reviewer", lambda e: e["level"] == "lead")
    auditor = pick(lambda e: "Audit" in role(e), lambda e: e["level"] in ("lead", "head"))
    checker = pick(lambda e: e["level"] == "lead", lambda e: e["level"] == "specialist")
    return {"doer": doer, "lead": lead, "checker": checker, "verifier": verifier, "auditor": auditor}


def _say(ctx, s, req: dict, e: dict, prompt: str) -> tuple[str, dict]:
    """One employee's answer, with what it cost."""
    began = time.time()
    runtime = dhipeople._runtime({**req, "harness": req.get("harness") or dhichat.DEFAULT_HARNESS}, {})
    role = dhipeople._roles(s).get(e["role_template_id"], {})
    answer = dhi.model_answer(ctx, runtime, str(req.get("model") or ""), dhipeople._persona(s, e, role), prompt)
    used = getattr(answer, "used", {})
    return str(answer), {"runtime": runtime, "model": str(used.get("model") or req.get("model") or ""), "tokens": str(used.get("total") or ""), "durationS": f"{time.time() - began:.1f}"}


def _log(s, pid: str, tid: str, e: dict, what: str, path: str, cost: dict) -> None:
    studioprojects.worklog_add(s, {"projectId": pid, "taskId": tid, "outcome": "success", "outputRef": path, "summary": f"{e['name']}: {what}"[:500], **cost})


def _line(text: str, limit: int = 300) -> str:
    return " ".join(str(text).replace("|", "/").split())[:limit]


def meet(ctx, s, req: dict, pid: str, tid: str, goal: str, chair: dict, others: list[dict], *, may_create: bool = False) -> dict:
    """A meeting: each speaks in turn, hearing those before; the chair closes. The minutes hold everyone's own words."""
    p, _team = _project(ctx, s, pid)
    task = _task(p, tid)
    roles = dhipeople._roles(s)
    role = lambda e: roles.get(e["role_template_id"], {}).get("name", "")  # noqa: E731
    present = [chair, *others]
    mid = dhi.next_id(ctx, "meetings", "MTG")
    meeting = {"projectId": pid, "taskId": tid, "goal": goal, "chair": chair["name"], "turns": [], "at": time.strftime("%Y-%m-%d %H:%M"), "status": "open"}
    about = f"Meeting goal: {goal}\nTask {tid}: {task['title']}\n{task.get('objective', '')}"
    for e in [*others, chair]:
        heard = "\n\n".join(f"{t['name']} ({t['role']}): {t['said']}" for t in meeting["turns"]) or "- you speak first"
        said, cost = _say(ctx, s, req, e, f"{about}\n\nSaid so far:\n{heard}\n\nSay your part from your role, briefly: what you propose, need, doubt or object to; how hard and long your part looks. Do not repeat others.")
        meeting["turns"].append({"who": e["id"], "name": e["name"], "role": role(e), "said": said[:4000]})
        dhi.save(ctx, "meetings", mid, meeting, e["id"], "meeting-turn")  # kept as it is said: a later failure loses nothing
        _log(s, pid, tid, e, f"spoke in {mid}", "", cost)
    heard = "\n\n".join(f"{i}. {t['name']}: {t['said']}" for i, t in enumerate(meeting["turns"], 1))
    make = ("\nIf the team agreed to create work, add `work`: a list of objects like {\"verb\":\"task-create\",\"title\":\"..\",\"objective\":\"..\",\"minutes\":\"" + tid
            + "\"} (also milestone-create, epic-create, story-create).") if may_create else ""
    closing, cost = _say(ctx, s, req, chair, f"{about}\n\nWhat was said:\n{heard}\n\nClose the meeting. Answer with one JSON object and nothing else: "
                         '{"outcomes": [one per numbered contribution: taken or not, and why], "decisions": [{"decision","by","why"}], "actions": [{"who","what","by"}], '
                         f'"next": "no" or "yes: about what, who, when"}}.{make}')
    found = re.search(r"\{.*\}", closing, re.S)
    try:
        end = json.loads(found.group(0)) if found else {}
    except ValueError:
        end = {}
    if not end:
        raise ChakraError("runtime_error", f"{chair['name']} did not close the meeting in the asked format; what was said is kept in {mid}")
    outcomes = end.get("outcomes") or []
    rows = lambda items, *keys: "\n".join(" | ".join(_line(x.get(k, "")) for k in keys) for x in items or [] if isinstance(x, dict))  # noqa: E731
    text = "\n\n".join((
        f"# Minutes: {mid} - {tid}", f"**Date:** {meeting['at']}  **Recorded by:** {chair['name']} ({role(chair)})", "## Meeting goal", goal,
        "## Attendees", employeework._table("\n".join(f"{e['name']} | {role(e)} | {'chair' if e is chair else 'does or judges part of the work'}" for e in present), "Name", "Role", "Why they were there"),
        "## Who said what", employeework._table("\n".join(f"{i} | {t['name']} | {_line(t['said'])} | {_line(outcomes[i - 1]) if i <= len(outcomes) else ''}" for i, t in enumerate(meeting["turns"], 1)), "#", "Who", "Said", "Outcome and why"),
        "## Decisions", employeework._table(rows(end.get("decisions"), "decision", "by", "why"), "Decision", "Decided by", "Why"),
        "## Action items", employeework._table(rows(end.get("actions"), "who", "what", "by"), "Who", "What to do next", "By when"),
        "## Further meeting", str(end.get("next") or "Not stated."),
        "## In their words", "\n\n".join(f"### {t['name']} ({t['role']})\n\n{t['said']}" for t in meeting["turns"]))) + "\n"
    path = employeework._save(s, pid, tid, f"minutes-{mid}", text, f"minutes by {chair['name']}")
    # the latest minutes are also the task's minutes.md, which task-create and the other work commands name
    minutes = employeework._save(s, pid, tid, "minutes", text, f"minutes by {chair['name']}")
    studioprojects.task_update(s, {"projectId": pid, "taskId": tid, "record": {"output_ref": minutes}})
    _log(s, pid, tid, chair, "closed the meeting and recorded the minutes", path, cost)
    refused = []
    if may_create and (work := [w for w in end.get("work") or [] if isinstance(w, dict)]):
        refused = employeework.act(s, chair["id"], pid, tid, "```work\n" + "\n".join(json.dumps(w) for w in work) + "\n```")
    dhi.save(ctx, "meetings", mid, {**meeting, "status": "closed", "minutes": text, "refused": refused}, chair["id"], "meeting-close")
    return {"id": mid, "minutes": text, "refused": refused}


def meeting_hold(ctx, req: dict) -> dict:
    """`{projectId, taskId, goal, level: epics|stories|tasks, harness?, model?}`: management and leads for epics and stories, a lead and the team for tasks."""
    dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    pid, tid, level = str(req.get("projectId") or ""), str(req.get("taskId") or ""), str(req.get("level") or "tasks")
    _p, team = _project(ctx, s, pid)
    roles = dhipeople._roles(s)
    role = lambda e: roles.get(e["role_template_id"], {}).get("name", "")  # noqa: E731
    leads = [e for e in team if e["level"] == "lead"]
    if level in ("epics", "stories"):
        chair = next((e for e in team if role(e).endswith("Product Owner")), None)
        others = [*(e for e in team if "Scrum Master" in role(e)), *leads[:3]]
    else:
        chair = leads[0] if leads else None
        others = [e for e in team if e["level"] == "specialist"][:3] + [e for e in leads[1:] if "QA" in role(e)][:1]
    if not chair or not others:
        raise ChakraError("validation_failed", "this team has nobody to chair or nobody to join that meeting")
    return {"meeting": meet(ctx, s, req, pid, tid, dhi._text(req, "goal", required=True), chair, others, may_create=True)}


def _cycle(ctx, pid: str, tid: str) -> dict | None:
    return next((r for r in dhi.rows(ctx, "cycles") if r["projectId"] == pid and r["taskId"] == tid), None)


def cycle_advance(ctx, req: dict) -> dict:
    """`{projectId, taskId, harness?, model?}`: do the one stage that is next. Refused work goes back; after three returns it stops for a person."""
    actor = dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    pid, tid = str(req.get("projectId") or ""), str(req.get("taskId") or "")
    p, team = _project(ctx, s, pid)
    task = _task(p, tid)
    cycle = _cycle(ctx, pid, tid)
    if not cycle:
        parts = {k: e["id"] for k, e in people(s, team, task).items()}
        cycle = {"id": dhi.next_id(ctx, "cycles", "CYC"), "projectId": pid, "taskId": tid, "title": task["title"], "stage": "meet", "status": "open",
                 "people": parts, "history": [], "returns": 0, "difficulty": "", "lesson": ""}
    if cycle["stage"] == "done":
        raise ChakraError("validation_failed", "this task has passed every stage")
    if cycle["status"] == "blocked" and not req.get("retry"):
        raise ChakraError("validation_failed", "this work was returned too often; a person decides whether to retry")
    if cycle["status"] == "blocked":
        cycle["status"], cycle["returns"] = "open", 0
    active = {e["id"]: e for e in dhipeople._active(s)}
    who = {k: active[i] for k, i in cycle["people"].items() if i in active}
    stage = cycle["stage"]
    e = who.get(WHO[stage])
    if not e:
        raise ChakraError("validation_failed", f"the employee for the {stage} stage is no longer active")
    verdict = ""
    if stage == "meet":
        made = meet(ctx, s, req, pid, tid, f"Agree how to do: {task['title']}", who["lead"], [who["doer"], who["checker"], who["verifier"]])
        note, path = made["id"], f"{tid}/minutes-{made['id']}.md"
    else:
        before = "\n\n".join(f"## {h['stage']} by {h['by']}\n{h['text']}" for h in cycle["history"][-6:] if h["text"])
        minutes = next((m.get("minutes", "") for m in reversed(dhi.rows(ctx, "meetings")) if m["projectId"] == pid and m["taskId"] == tid), "")
        answer, cost = _say(ctx, s, req, e, f"Task {tid}: {task['title']}\n{task.get('objective', '')}\nAcceptance: {task.get('acceptance') or 'not written'}\n\n"
                                            f"MEETING MINUTES\n{minutes[:8000]}\n\nSO FAR\n{before[-20000:] or '- nothing'}\n\nYOUR STAGE: {stage}. {ASK[stage]}")
        note, path = answer, employeework._save(s, pid, tid, f"{stage}-{len(cycle['history']) + 1}", answer, f"{stage} by {e['name']}")
        _log(s, pid, tid, e, f"{stage}", path, cost)
        if stage in BACK:
            found = re.findall(r"VERDICT:\W*(pass|fail)", answer, re.I)
            verdict = found[-1].lower() if found else "fail"  # no verdict is not a pass
        if m := re.search(r"DIFFICULTY:\W*(.+)", answer):
            cycle["difficulty"] = m.group(1).strip()[:200]
        if m := re.search(r"LESSON:\W*(.+)", answer):
            cycle["lesson"] = m.group(1).strip()[:500]
    cycle["history"].append({"stage": stage, "by": e["name"], "verdict": verdict, "text": note[:8000], "at": time.strftime("%Y-%m-%d %H:%M")})
    if verdict == "fail":
        cycle["stage"], cycle["returns"] = BACK[stage], cycle["returns"] + 1
        cycle["status"] = "blocked" if cycle["returns"] >= MAX_RETURNS else "open"
    else:
        cycle["stage"] = STAGES[STAGES.index(stage) + 1]
    status = "done" if cycle["stage"] == "done" else "blocked" if cycle["status"] == "blocked" else "doing"
    studioprojects.task_update(s, {"projectId": pid, "taskId": tid, "record": {"status": status, **({"blocker_reason": "returned too often", "blocker_kind": "review"} if status == "blocked" else {})}})
    cycle["status"] = "done" if cycle["stage"] == "done" else cycle["status"]
    return {"cycle": dhi.save(ctx, "cycles", cycle["id"], cycle, actor, f"cycle:{stage}")}


def team_work(ctx, req: dict) -> dict:
    """`{projectId?}`: the projects; for one, its tasks with where each is in the cycle, its meetings, and its work index."""
    dhi.actor_of(ctx, req)
    s = studio.studio_ctx(ctx)
    projects = [{"id": r["id"], "name": r["name"]} for r in studio._rows(s, "studio_projects") if r["status"] == "active"]
    pid = str(req.get("projectId") or "")
    if not pid:
        return {"projects": projects, "tasks": [], "meetings": [], "index": []}
    p, _team = _project(ctx, s, pid)
    names = {e["id"]: e["name"] for e in dhipeople._active(s)}
    cycles = {r["taskId"]: r for r in dhi.rows(ctx, "cycles") if r["projectId"] == pid}
    tasks = [{"id": t["id"], "title": t["title"], "status": t.get("status", ""), "assignee": names.get(t.get("assignee_id"), ""),
              "cycle": {**c, "people": {k: names.get(i, i) for k, i in c["people"].items()}} if (c := cycles.get(t["id"])) else None}
             for t in p.rows("Backlog")]
    titles = {t["id"]: t["title"] for t in tasks}
    index = [{"task": titles.get(r.get("task_id"), r.get("task_id", "")), "who": str(r.get("summary", "")).split(":")[0], "what": str(r.get("summary", "")).partition(": ")[2][:80],
              "seconds": r.get("duration_s", ""), "tokens": r.get("tokens", ""), "model": r.get("model", ""), "attempt": r.get("attempt", ""),
              "difficulty": cycles.get(r.get("task_id"), {}).get("difficulty", ""), "lesson": cycles.get(r.get("task_id"), {}).get("lesson", "")}
             for r in p.rows("WorkLog") if r.get("runtime") != "deterministic"][-200:]
    meetings = [{k: m.get(k) for k in ("id", "taskId", "goal", "chair", "at", "status", "minutes", "turns", "refused")} for m in dhi.rows(ctx, "meetings") if m["projectId"] == pid]
    return {"projects": projects, "tasks": tasks, "meetings": meetings[::-1], "index": index[::-1]}


def gates(ctx, req: dict) -> dict:
    dhi.actor_of(ctx, req)
    return {"gates": dhi.rows(ctx, "gates")}


def gate_save(ctx, req: dict) -> dict:
    """`{subject, stage, verdict: go|rework|stop, note?}`: a director's call after a stage. Rework and stop say why. Each call is kept."""
    actor = dhi.actor_of(ctx, req, human=True)
    subject, stage = dhi._text(req, "subject", required=True), dhi._text(req, "stage", required=True)
    verdict = studio._one_of(str(req.get("verdict") or ""), ("go", "rework", "stop"), "verdict")
    note = dhi._text(req, "note", required=verdict != "go")
    row = {"subject": subject, "stage": stage, "verdict": verdict, "note": note, "by": actor, "at": time.strftime("%Y-%m-%d %H:%M"), "company": "CO001"}
    return {"gate": dhi.save(ctx, "gates", dhi.next_id(ctx, "gates", "GAT"), row, actor, f"gate:{verdict}")}


COMMANDS = {("dhi", "team-work"): team_work, ("dhi", "meeting-hold"): meeting_hold, ("dhi", "cycle-advance"): cycle_advance,
            ("dhi", "gates"): gates, ("dhi", "gate-save"): gate_save}
