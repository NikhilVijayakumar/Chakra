"""Quality assurance of the studio.

Three parts, none of them inside a project's own work:
- measures: plain code that looks at one task output and its run (is it whole, valid, repeated, padded, cut off, retried) and gives numbers;
- sign-off: the QA lead's verdict on a stage, kept with who gave it, on which harness and model, and when;
- feedback: notes on an employee, a task or a skill, from the owner, from an agent or from QA, kept in the studio (not in any project)
  so the people, tasks and skills can be improved later from what was found.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path

from . import studio, studioprojects, vfs, writes
from .errors import ChakraError

SOURCES = ("user", "agent", "qa", "audit")
CATEGORIES = ("quality", "format", "consistency", "truncation", "missing", "genre", "missed", "other")
FEEDBACK_STATUS = ("open", "in_progress", "submitted", "escalated", "applied", "dismissed")
FEEDBACK_PRIORITY = ("critical", "high", "medium", "low")
UNRESOLVED = FEEDBACK_STATUS[:4]
PLACEHOLDER = re.compile(r"\b(TODO|TBD|lorem ipsum|as an ai\b|\[insert|\[\.\.\.\]|xxx+)", re.I)
MIN_CHARS = 200


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


# ---- measures
def _m(mid: str, label: str, value, unit: str, ok: bool, level: str, note: str = "") -> dict:
    """One measure. `level` is what a failure costs: critical, warn or info."""
    return {"id": mid, "label": label, "value": value, "unit": unit, "pass": bool(ok), "level": level, "note": note}


def measure(text: str, run: dict | None, expect_json: bool) -> list[dict]:
    """Numbers about one output and the run that made it. Deterministic: the same input always gives the same measures."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    dup = 1 - len(set(lines)) / len(lines) if len(lines) > 3 else 0.0
    grams = [" ".join(words[i:i + 4]) for i in range(len(words) - 3)]
    rep = 1 - len(set(grams)) / len(grams) if len(grams) > 20 else 0.0
    ttr = len(set(words)) / len(words) if len(words) > 40 else 1.0
    out = [_m("present", "Output is not empty", len(text.strip()), "chars", bool(text.strip()), "critical")]
    if expect_json:
        try:
            json.loads(re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", text.strip()))
            ok, note = True, ""
        except ValueError as e:
            ok, note = False, str(e)[:120]
        out.append(_m("json", "Output is valid JSON", ok, "", ok, "critical", note))
    out += [
        _m("length", "Output has enough substance", len(text), "chars", len(text) >= MIN_CHARS or expect_json and len(text) >= 20, "warn", f"at least {MIN_CHARS} characters"),
        _m("repeat_lines", "Lines are not repeated", round(dup, 2), "ratio", dup <= 0.3, "warn", "share of lines that repeat an earlier line"),
        _m("repeat_phrases", "Phrases are not repeated", round(rep, 2), "ratio", rep <= 0.25, "warn", "share of 4-word phrases seen before"),
        _m("vocabulary", "Words are varied", round(ttr, 2), "ratio", ttr >= 0.3, "warn", "distinct words over all words"),
        _m("placeholders", "No placeholder text", len(PLACEHOLDER.findall(text)), "found", not PLACEHOLDER.search(text), "warn", "TODO, TBD, lorem ipsum, [insert ...]"),
    ]
    if run:
        att = run.get("attempts") or []
        used = (run.get("tokensEstimate") or 0) / max(1, run.get("contextTokens") or 1)
        out += [
            _m("cut_off", "Answer was not cut off", sum(1 for a in att if a.get("cutOff")), "attempts", not any(a.get("cutOff") for a in att), "critical", "the model ran out of tokens"),
            _m("retries", "Right the first time", max(0, len(att) - 1), "retries", len(att) <= 1, "warn", "each retry means the first answer failed a check"),
            _m("trimmed", "Prompt was not trimmed", len(run.get("warnings") or []), "warnings", not run.get("warnings"), "warn", "earlier work or rules were cut to fit"),
            _m("context", "Context has room", round(used, 2), "of window", used <= 0.85, "warn", "estimated prompt tokens over the context size"),
        ]
    return out


def score(metrics: list[dict]) -> int:
    return max(0, 100 - sum(35 if not m["pass"] and m["level"] == "critical" else 10 if not m["pass"] and m["level"] == "warn" else 0 for m in metrics))


def _runs_dir(ctx, p) -> str:
    return f"projects/{p.id}/runs"


def _latest_run(ctx, p, task_id: str) -> dict | None:
    files = sorted((f for f in vfs.listing(ctx, _runs_dir(ctx, p)) if re.fullmatch(rf"{re.escape(task_id)}-\d+\.json", f.rsplit("/", 1)[-1])),
                   key=lambda f: int(f.rsplit("-", 1)[-1][:-5]))
    return vfs.read_json(ctx, files[-1]) if files else None


def report_for(ctx, p, task: dict, req: dict) -> dict:
    """The deterministic report of a QA check task: the output of every task it waits for, measured, with the start of each output so a
    reviewer can read the report instead of every output."""
    me = {k: req[k] for k in ("appId", "actorId") if k in req}
    items = []
    for dep_id in (d for d in task.get("depends_on", "").split(";") if d):
        dep = studioprojects._own_task(p, dep_id)
        text = ""
        if dep.get("output_ref"):
            text = studioprojects.artifact_read(ctx, me | {"projectId": p.id, "path": dep["output_ref"]})["content"]
        run = _latest_run(ctx, p, dep_id)
        expect_json = dep.get("output_ref", "").endswith(".json")
        ms = measure(text, run, expect_json)
        items.append({"taskId": dep_id, "title": dep["title"], "employeeId": dep.get("assignee_id", ""), "status": dep["status"], "outputRef": dep.get("output_ref", ""),
                      "score": score(ms), "metrics": ms, "excerpt": text[:700]})
    fails = [(i["taskId"], m["id"]) for i in items for m in i["metrics"] if not m["pass"]]
    return {"kind": "deterministic", "at": _now(), "checked": len(items), "score": round(sum(i["score"] for i in items) / len(items)) if items else 0,
            "failures": len(fails), "failed": [{"taskId": t, "metric": m} for t, m in fails], "items": items}


# ---- sign-off: who cleared a stage, on which harness, when
def _signoffs_file(ctx, p) -> str:
    return f"projects/{p.id}/qa/signoffs.json"


def signoff_list(ctx, req: dict) -> dict:
    """Every QA sign-off of a project, newest first: stage, verdict, score, the problems found, who signed and on which harness and model."""
    studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    rows = vfs.read_json(ctx, _signoffs_file(ctx, p), [])
    return {"signoffs": sorted(rows, key=lambda r: r["at"], reverse=True)}


def _json_of(answer: str) -> dict:
    try:
        data = json.loads(re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", answer.strip()))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _problems_to_feedback(ctx, p, problems: list, emp: dict, run: dict, label: str, rework: bool = False, only_new: bool = False) -> None:
    """Every problem a QA person names becomes feedback on the employee who did that very task (and reopens it on rework).
    `only_new`: the lead does not repeat a note a specialist already left open on the task."""
    for pr in problems:
        target = next((t for t in [*p.rows("Backlog"), *p.rows("Archive")] if t["id"] == str(pr.get("taskId", ""))), None)
        if not target or not target.get("assignee_id"):
            continue
        if str(target.get("plan_for", "")).startswith("kickoff:intake:"):  # the Section Head's tag of what the owner handed over is not work to redo: the note stays, nothing reopens
            continue
        shut = any(sp["id"] == target.get("sprint_id") and sp["status"] == "closed" for sp in p.rows("Sprints"))  # a run works the active sprint only: a task reopened in a closed one would never run and would hold everything after it
        if only_new and any(r["task_id"] == target["id"] and r["status"] == "open" and r["source"] == "qa" for r in studio._rows(ctx, "feedback")):
            if rework and not shut:
                studioprojects.task_update(ctx, {"projectId": p.id, "taskId": target["id"], "record": {"status": "todo"}})
            continue
        if (rework or target.get("kind") == "fix") and not shut:  # a failed check of a fix sends the fix back; the owner's hand reopens the task: it runs again with the QA note in its brief
            studioprojects.task_update(ctx, {"projectId": p.id, "taskId": target["id"], "record": {"status": "todo"}})
        feedback_add(ctx, {"app": emp["app"], "employeeId": target["assignee_id"], "taskTemplateId": target.get("task_template_id", ""), "projectId": p.id, "taskId": target["id"],
                           "runId": run["id"], "source": "qa", "author": f"{emp['name']} ({label}, {run['runtime']} {run['model']})", "rating": 2, "category": "quality",
                           "text": (str(pr.get("what", "")) + (f" Fix: {pr['fix']}" if pr.get("fix") else "")).strip()[:1500]})


def record_review(ctx, p, task: dict, answer: str, run: dict) -> int:
    """A QA specialist's review of the work it is aimed at: each problem becomes feedback on the employee who did that task. Returns how many."""
    problems = [x for x in _json_of(answer).get("problems", []) if isinstance(x, dict)]
    emp = studio._get(ctx, "virtual_employees", task["assignee_id"], "employee")
    _problems_to_feedback(ctx, p, problems, emp, run, f"{run['employee']['role']}")
    return len(problems)


def record_signoff(ctx, p, task: dict, answer: str, run: dict) -> dict:
    """The QA lead's answer becomes a sign-off, and every problem it names becomes feedback on the employee who did that task."""
    data = _json_of(answer)
    verdict = "pass" if str(data.get("verdict", "")).lower() == "pass" else "rework"
    problems = [x for x in data.get("problems", []) if isinstance(x, dict)]
    emp = studio._get(ctx, "virtual_employees", task["assignee_id"], "employee")
    row = {"id": f"SO-{task['id']}-{run.get('runNo', 1)}", "taskId": task["id"], "stage": task.get("stage", ""), "title": task["title"], "at": _now(), "verdict": verdict,
           "score": int(data["score"]) if str(data.get("score", "")).isdigit() else None, "summary": str(data.get("summary", ""))[:1200], "problems": problems,
           "by": {"employeeId": emp["id"], "name": emp["name"], "role": run["employee"]["role"]}, "harness": {"runtime": run["runtime"], "model": run["model"]}, "runId": run["id"]}
    rows = [r for r in vfs.read_json(ctx, _signoffs_file(ctx, p), []) if r["id"] != row["id"]] + [row]
    rounds = sum(r["taskId"] == task["id"] for r in rows)
    from . import plotsettings  # a project of the agile workflow carries the gaps left after the last round and goes on, where others wait for a person

    cfg = plotsettings.get(ctx, p.id)
    if cfg and verdict != "pass":  # the state the QA lead judged, as a version of the stores
        from . import plotbuild

        plotbuild.refresh(ctx, p, task.get("stage", ""), f"qa-{rounds}")
    v2 = bool(cfg and cfg.get("v2"))  # v2: a rework is never turned into a pass, and its problems wait for the correction sprint instead of being added to this one
    if v2 and verdict != "pass":
        from . import plotv2

        plotv2.note_findings(ctx, p, task.get("stage", ""), "qa", problems)
    if cfg and cfg.get("carryLeftovers") and not v2 and verdict != "pass" and rounds >= int((cfg.get("limits") or {}).get("qaRounds", MAX_QA_ROUNDS)):
        plotsettings.add_leftovers(ctx, p.id, task.get("stage", ""), "qa", rounds, problems)
        row.update({"verdict": "pass", "carried": problems, "summary": ("Gaps carried after the last round: " + row["summary"])[:1200]})
        verdict = "pass"
    vfs.write_json(ctx, _signoffs_file(ctx, p), rows)
    _problems_to_feedback(ctx, p, problems, emp, run, "QA lead", rework=verdict != "pass", only_new=True)
    return row | ({"reopened": _reopen_checks(p, task, problems)} if verdict != "pass" and rounds < MAX_QA_ROUNDS and not v2 else {})


MAX_QA_ROUNDS = 3  # then the stage waits for a person


def _reopen_checks(p, signoff: dict, problems: list) -> list[str]:
    """After a rework verdict, the QA tasks that led to it run again once the weak work is redone. Returns the work and checks to run again;
    empty when the verdict named no work of this project, because nothing would change."""
    tasks = {t["id"]: t for t in [*p.rows("Backlog"), *p.rows("Archive")]}
    work = [i for i in dict.fromkeys(str(x.get("taskId", "")) for x in problems) if i in tasks and not (tasks[i].get("kind") or "").startswith("qa") and tasks[i].get("assignee_id")]
    if not work:
        return []
    checks, queue = [], signoff.get("depends_on", "").split(";")
    while queue:
        t = tasks.get(queue.pop())
        if t and (t.get("kind") or "").startswith("qa") and t["id"] not in checks:
            checks.append(t["id"])
            queue += t.get("depends_on", "").split(";")
    for tid in checks:
        studioprojects.task_update(p.ctx, {"projectId": p.id, "taskId": tid, "record": {"status": "todo"}})
    return [*_fix_plan(p, signoff, [tasks[i] for i in work], problems), *work, *checks, signoff["id"]]


def _fix_plan(p, signoff: dict, work: list[dict], problems: list) -> list[str]:
    """In a project run sprint by sprint, the team lead plans the fixes before the work is redone."""
    if not any(s["name"] == "Planning" for s in p.rows("Sprints")):
        return []
    people = {e["id"]: e for e in studio._rows(p.ctx, "virtual_employees")}
    doer = people.get(work[0]["assignee_id"], {})
    lead = next((e for e in people.values() if e["status"] == "active" and e["level"] == "lead" and e["division_id"] == doer.get("division_id") and e["department"] == doer.get("department")), doer)
    found = "\n".join(f"- {x.get('taskId')}: {x.get('what', '')} Fix asked: {x.get('fix', '')}" for x in problems if isinstance(x, dict))
    new = studioprojects.task_add(p.ctx, {"projectId": p.id, "actorId": p.row["creator_id"], "record": {
        "title": f"Fix plan: {signoff['title']}"[:200], "kind": "plan_final", "stage": signoff.get("stage", ""), "assignee_id": lead["id"],
        "objective": "QA sent work back. Plan the fixes with your team in mind: for each problem, which task changes what, what must stay as it is, and how you will know it is fixed.",
        "inputs": f"What QA found:\n{found}"[:20000], "depends_on": [], "retry_max": "2"}})["task"]["id"]
    p.put("Backlog", p.find("Backlog", new) | {"sprint_id": signoff.get("sprint_id", "")})
    for t in work:
        row = p.find("Backlog", t["id"])
        if row:
            p.put("Backlog", row | {"depends_on": ";".join(filter(None, [row.get("depends_on", ""), new]))})
    return [new]


# ---- feedback: kept in the studio, outside every project
def lessons(ctx, emp_id: str, task_template_id: str, task_id: str, limit: int = 1500) -> str:
    """Open feedback an employee should act on in this task: notes on this very task (from a QA rework), then on this person or this kind of task."""
    rows = [r for r in studio._rows(ctx, "feedback") if r["status"] in UNRESOLVED and r["source"] in SOURCES
            and (r["task_id"] == task_id or r["employee_id"] == emp_id and (not r["task_template_id"] or r["task_template_id"] == task_template_id)
                 or not r["employee_id"] and r["task_template_id"] and r["task_template_id"] == task_template_id)]
    rows.sort(key=lambda r: (r["task_id"] != task_id, r["created_at"]), reverse=False)
    out, used = [], 0
    for r in rows[:8]:
        line = f"- ({r['source']}) {r['text']}"
        if used + len(line) > limit:
            break
        out.append(line)
        used += len(line)
    return "\n".join(out)


def close_feedback(ctx, task_id: str) -> int:
    """A task passed its checks again: the feedback that was written about this very task has been acted on."""
    n = 0
    for r in studio._rows(ctx, "feedback"):
        if r["task_id"] == task_id and r["status"] == "open" and r["priority"] != "critical":  # a critical note is closed only by a verified correction or a person
            studio._save(ctx, "feedback", {**r, "status": "applied"})
            n += 1
    return n


def feedback_add(ctx, req: dict) -> dict:
    """A note about an employee, a task or a skill: `{employeeId?, taskTemplateId?, skillIds?, text, rating 1-5?, category?, source?, author?, projectId?, taskId?, runId?}`."""
    studio._owner(ctx, req)
    content = ctx.registry.get("feedback")
    emp = studio._get(ctx, "virtual_employees", req["employeeId"], "employee") if req.get("employeeId") else None
    app = studio._t(req, "app") or (emp["app"] if emp else "") or getattr(ctx, "scope", "") or ""
    rating = req.get("rating")
    if rating not in (None, "") and str(rating) not in ("1", "2", "3", "4", "5"):
        raise ChakraError("validation_failed", "rating must be 1 to 5")
    rec = {c: "" for c in content.columns} | {
        "app": studio._one_of(app, studio.known_apps(ctx), "app"), "employee_id": emp["id"] if emp else "", "role_template_id": emp["role_template_id"] if emp else studio._t(req, "roleTemplateId"),
        "task_template_id": studio._t(req, "taskTemplateId"), "skill_ids": studio._join(studio._ids(req, "skillIds")), "project_id": studio._t(req, "projectId"),
        "task_id": studio._t(req, "taskId"), "run_id": studio._t(req, "runId"), "source": studio._one_of(studio._t(req, "source") or "user", SOURCES, "source"),
        "author": studio._t(req, "author", limit=200) or str(req.get("actorId") or "owner"), "rating": "" if rating in (None, "") else str(rating),
        "category": studio._one_of(studio._t(req, "category") or "other", CATEGORIES, "category"), "text": studio._t(req, "text", required=True, limit=2000),
        "status": "open", "created_at": _now(), "priority": studio._one_of(studio._t(req, "priority") or "medium", FEEDBACK_PRIORITY, "priority"),
        "expected": studio._t(req, "expected", limit=2000), "assigned_to": emp["id"] if emp else "", "attempts": "0"}
    if not (rec["employee_id"] or rec["task_template_id"] or rec["skill_ids"]):
        raise ChakraError("validation_failed", "feedback must name an employee, a task template or a skill")
    rec["id"] = writes.next_id(ctx.db, content)
    return {"feedback": studio._save(ctx, "feedback", rec)}


def feedback_list(ctx, req: dict) -> dict:
    """Feedback, newest first; filter by `employeeId`, `taskTemplateId`, `skillId`, `source`, `status`. `summary` counts per employee."""
    studio._gate(ctx, req)
    rows = studio._rows(ctx, "feedback")
    for col, key in (("employee_id", "employeeId"), ("task_template_id", "taskTemplateId"), ("source", "source"), ("status", "status"), ("project_id", "projectId"), ("role_template_id", "roleTemplateId")):
        if req.get(key):
            rows = [r for r in rows if r[col] == req[key]]
    if req.get("skillId"):
        rows = [r for r in rows if req["skillId"] in studio._split(r["skill_ids"])]
    rows = sorted(rows, key=lambda r: (r["created_at"], r["id"]), reverse=True)
    rated = [int(r["rating"]) for r in rows if r["rating"]]
    return {"items": rows, "summary": {"total": len(rows), "open": sum(r["status"] == "open" for r in rows), "averageRating": round(sum(rated) / len(rated), 2) if rated else None,
                                       "bySource": dict(Counter(r["source"] for r in rows)), "byCategory": dict(Counter(r["category"] for r in rows))}}


def feedback_update(ctx, req: dict) -> dict:
    """Mark feedback applied (it changed the employee, task or skill) or dismissed; `note` is kept in the text."""
    studio._owner(ctx, req)
    cur = dict(studio._get(ctx, "feedback", req.get("feedbackId"), "feedback"))
    cur["status"] = studio._one_of(studio._t(req, "status", required=True), FEEDBACK_STATUS, "status")
    return {"feedback": studio._save(ctx, "feedback", cur)}


def signoff_record(ctx, req: dict) -> dict:
    """A QA lead on any harness (claude, codex, a person...) hands in its verdict: `{projectId, taskId, answer, runtime, model}`. The `task-brief` of the sign-off task is what it was given."""
    actor, kind = studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req)
    task = studioprojects._own_task(p, req.get("taskId"))
    studioprojects._need_owner_or_assignee(p, kind, task)
    if task.get("kind") != "qa_signoff":
        raise ChakraError("validation_failed", f"task {task['id']} is not a QA sign-off task")
    answer = studio._t(req, "answer", required=True, limit=20000)
    emp = studio._get(ctx, "virtual_employees", task["assignee_id"], "employee")
    role = studio._get(ctx, "role_templates", emp["role_template_id"], "role template")
    runtime = studio._one_of(studio._t(req, "runtime", required=True), studio.RUNTIMES, "runtime")
    run = {"id": f"{task['id']}-{int(time.time())}", "runNo": int(time.time()),
           "employee": {"id": emp["id"], "name": emp["name"], "role": role["name"]}, "runtime": runtime, "model": studio._t(req, "model", limit=120) or runtime}
    so = record_signoff(ctx, p, task, answer, run)
    return {"signoff": so, "by": actor}


COMMANDS = {("studio", "feedback-add"): feedback_add, ("studio", "feedback-list"): feedback_list, ("studio", "feedback-update"): feedback_update, ("studio", "signoff-list"): signoff_list, ("studio", "signoff-record"): signoff_record}
