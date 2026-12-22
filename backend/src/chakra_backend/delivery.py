"""Delivery rules from the planning brainstorming: the correction cycle of a feedback note, and sprints that are bounded by
time, tokens and cost instead of the calendar.

Correction: a note about a finished task opens a correction (same employee) and a verification (the level above). Only a
verified correction replaces the original; after `MAX_CORRECTIONS` refusals it goes up a level. A critical note is never
closed by a re-run and blocks approval of its task.

Sprint: limits in hours and tokens, and which harness does the work and the reviews. `sprint-run` works through the ready
tasks one at a time inside those limits and leaves what needs a person. Time, tokens, speed and quality come from the
studio's own work log; a task with no history is "unknown", never zero.
"""
from __future__ import annotations

from . import handover, policy, hr, kickoff, lmstudio, messages, planning, projects, qa, studio, studioprojects, vfs
from .errors import ChakraError

MAX_CORRECTIONS = 3
CORRECTION, VERIFICATION = "correction", "verification"

HARNESS_ORDER = ("lmstudio", "opencode", "agy", "claude", "codex")  # the local model first
AUTO = ("quality", "time")  # let the history choose the harness
AUDIT_KINDS = ("audit", "audit_report", "knowledge_audit")
REVIEW_KINDS = ("consult", "plan_approval", "qa_review", "qa_signoff", "audit", "audit_report", "knowledge_audit", VERIFICATION)
LIMITS = ("hours", "tokens")


def _base(req: dict, p) -> dict:
    return {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}


def _tasks(p) -> dict:
    return {t["id"]: t for t in [*p.rows("Archive"), *p.rows("Backlog")]}


def _plan_into_sprint(ctx, p, base: dict, ids: list[str]) -> None:
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if sprint:
        studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint["id"], "taskIds": ids})


# ---- corrections
def _latest(ctx, p, path: str) -> int:
    rows = studioprojects._versions(ctx, p, path)
    return rows[0]["version"] if rows else 0


def _open_correction(ctx, p, note: dict, original: dict) -> list[str]:
    base = {"projectId": p.id}
    team = planning._team(ctx, p)
    checker = planning.superior(team, original["assignee_id"]) or next((e for e in team if e["level"] in planning.SENIOR and e["id"] != original["assignee_id"]), None)
    if not checker:
        raise ChakraError("validation_failed", "nobody in the project can verify the correction")
    about = (f"Feedback {note['id']} ({note['priority'] or 'medium'}) on {original['id']} '{original['title']}'.\n"
             f"What is wrong: {note['text']}\nExpected correction: {note['expected'] or 'fix what is wrong'}")
    if note.get("verification"):
        about += f"\nThe last correction was not accepted: {note['verification']}"
    link = f"feedback:{note['id']}"

    def add(record: dict) -> str:
        return studioprojects.task_add(ctx, base | {"record": record | {"plan_for": link, "stage": original.get("stage", ""), "retry_max": "2"}})["task"]["id"]

    fix = add({"title": f"Correct {original['id']}: {original['title']}"[:200], "kind": CORRECTION, "assignee_id": original["assignee_id"],
               "role_id": original.get("role_id", ""), "depends_on": [original["id"]], "inputs": about, "output_schema": original.get("output_schema", ""),
               "objective": "Correct only the part named in the feedback and give the whole output again in the same format. Keep what is right."})
    check = add({"title": f"Verify the correction of {original['id']}"[:200], "kind": VERIFICATION, "assignee_id": checker["id"],
                 "role_id": checker["project_role_id"], "depends_on": [original["id"], fix], "inputs": about, "output_schema": planning.VERDICT_SCHEMA,
                 "objective": "Compare the corrected output with the original. `approve` only if the problem is gone and nothing else broke; otherwise `revise`, saying what is left."})
    _plan_into_sprint(ctx, p, base, [fix, check])
    studio._save(ctx, "feedback", note | {"status": "in_progress", "fix_task_id": fix, "assigned_to": original["assignee_id"],
                                          "version": str(_latest(ctx, p, original["output_ref"])), "attempts": str(int(note.get("attempts") or 0) + 1)})
    messages.send(ctx, p, checker["id"], original["assignee_id"], "feedback", about, fix)
    return [fix, check]


def feedback_correct(ctx, req: dict) -> dict:
    """`{projectId, feedbackId}`: open the correction and its verification for a note about a finished task."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    note = dict(studio._get(ctx, "feedback", req.get("feedbackId"), "feedback"))
    if note["project_id"] != p.id or not note["task_id"]:
        raise ChakraError("validation_failed", "the feedback must name a task of this project")
    if note["status"] not in ("open", "escalated"):
        raise ChakraError("validation_failed", f"feedback {note['id']} is {note['status']}")
    original = studioprojects._own_task(p, note["task_id"])
    if original["status"] != "done" or not original.get("output_ref"):
        raise ChakraError("validation_failed", "the task has no finished output to correct")
    return {"tasks": _open_correction(ctx, p, note, original)}


def on_done(ctx, p, task: dict, answer: str) -> None:
    """What follows a finished correction or verification, wherever it ran."""
    kind = task.get("kind")
    if kind not in (CORRECTION, VERIFICATION):
        return
    note = dict(studio._get(ctx, "feedback", task["plan_for"].partition(":")[2], "feedback"))
    if kind == CORRECTION:
        studio._save(ctx, "feedback", note | {"status": "submitted", "resolution": " ".join(answer.split())[:500]})
        return
    tasks = _tasks(p)
    fix = tasks[note["fix_task_id"]]
    original = tasks[note["task_id"]]
    try:
        said = planning._json(answer)
        approved, why = said["verdict"] == "approve", str(said.get("notes") or "")
    except (ValueError, KeyError, TypeError):
        approved, why = False, "the verdict could not be read"
    unchanged = str(_latest(ctx, p, original["output_ref"])) == note["version"]
    me = {"projectId": p.id, "actorId": fix["assignee_id"]}
    if approved and unchanged:
        content = studioprojects.artifact_read(ctx, me | {"path": fix["output_ref"]})["content"]
        studioprojects.artifact_save(ctx, me | {"taskId": original["id"], "path": original["output_ref"], "content": content, "reason": f"verified correction of {note['id']}"})
        studio._save(ctx, "feedback", note | {"status": "applied", "verification": why[:500]})
        for t in tasks.values():  # what was built on the old output is looked at again
            if t["id"] not in (fix["id"], task["id"]) and original["id"] in t.get("depends_on", "").split(";") and t["status"] == "done" and t.get("assignee_id"):
                tab = "Backlog" if p.find("Backlog", t["id"]) else "Archive"
                p.put(tab, t | {"review_status": "pending"})
                messages.send(ctx, p, task["assignee_id"], t["assignee_id"], "reverify", f"'{original['title']}' was corrected after you used it. Check your '{t['title']}' against it.", t["id"])
        return
    why = why if unchanged else "the original changed while it was being corrected"
    note |= {"verification": why[:500]}
    messages.send(ctx, p, task["assignee_id"], fix["assignee_id"], "feedback", f"The correction of '{original['title']}' is not accepted: {why}", fix["id"])
    if int(note.get("attempts") or 0) < MAX_CORRECTIONS:
        _open_correction(ctx, p, note, original)
        return
    studio._save(ctx, "feedback", note | {"status": "escalated"})
    owner = {"projectId": p.id, "actorId": p.row["creator_id"]}
    planning.consult_up_task(ctx, p, owner, task, f"{note['id']} is still open after {note['attempts']} corrections: {why}", hold=False)


# ---- which harness, and what it has done before
def _type(task: dict) -> str:
    return task.get("task_template_id") or task.get("kind") or "work"


def _history(ctx, req: dict) -> dict[tuple, dict]:
    """(task type, harness, model) -> the work-log totals of every studio project."""
    groups: dict[tuple, dict] = {}
    for _, p in hr._projects(ctx, {k: req[k] for k in ("appId", "actorId") if k in req}):
        tasks = _tasks(p)
        for w in p.rows("WorkLog"):
            key = (_type(tasks.get(w["task_id"], {})), w["runtime"], w["model"])
            bucket = groups.setdefault(key, hr._bucket() | {"quality": [], "outSeconds": 0.0})
            hr._add(bucket, w | {"task_id": f"{p.id}:{w['task_id']}"})
            if str(w.get("quality") or "").isdigit():
                bucket["quality"].append(int(w["quality"]))
            if str(w.get("tokens_out") or "").isdigit():
                bucket["outSeconds"] += hr._num(w["duration_s"])
    return groups


def _average(values: list) -> int | None:
    return round(sum(values) / len(values)) if values else None


def _per_task(history: dict, kind: str, harness: str) -> dict | None:
    """What one task of this type took on this harness, retries and rework included."""
    got = [b for (t, h, _), b in history.items() if t == kind and h == harness]
    tasks = sum(len(b["tasks"]) for b in got)
    if not tasks:
        return None
    runs, token_runs = sum(b["runs"] for b in got), sum(b["tokenRuns"] for b in got)
    return {"seconds": sum(b["durationS"] for b in got) / tasks, "tokens": sum(b["tokens"] for b in got) / tasks if token_runs == runs else None,
            "firstTimeRate": sum(b["success"] for b in got) / runs, "quality": _average([q for b in got for q in b["quality"]]), "tasks": tasks}


def needs_person(ctx, task: dict) -> bool:
    return policy.needs_person(ctx.db, task)  # the handover rules are data (policy.py)


def choose(task: dict, cfg: dict, history: dict) -> tuple[str, str]:
    """(harness, model) for a task under the sprint's settings; a task that lists its runtimes keeps to them."""
    runtimes = studio.runtimes_of(task.get("runtimes", ""))
    if task.get("kind", "").startswith("brainstorm_") and runtimes:
        return runtimes[0], task.get("model", "")
    if "deterministic" in runtimes:
        return "deterministic", ""
    kind = task.get("kind")
    cls = "audit" if kind in AUDIT_KINDS else "qa"  # the app-wide choice for this sort of review (harnessdefaults)
    if kind in REVIEW_KINDS and cfg.get("reviewHarness"):  # the sprint's own review setting wins
        want, model = cfg["reviewHarness"], cfg.get("reviewModel", "")
    elif kind in REVIEW_KINDS and cfg.get(f"{cls}Harness"):
        want, model = cfg[f"{cls}Harness"], cfg.get(f"{cls}Model", "")
    else:
        want, model = cfg["harness"], cfg.get("model", "")
    allowed = [h for h in HARNESS_ORDER if not runtimes or h in runtimes] or list(HARNESS_ORDER)
    if want in AUTO:
        known = [(h, got) for h in allowed if (got := _per_task(history, _type(task), h))]
        if known:
            return min(known, key=lambda x: x[1]["seconds"] if want == "time" else (-(x[1]["quality"] or 0), -x[1]["firstTimeRate"], x[1]["seconds"]))[0], ""
    if want in allowed:
        return want, model
    return allowed[0], ""


# ---- sprints
def _file(p) -> str:
    return f"projects/{p.id}/delivery.json"


def _settings(ctx, p, sprint_id: str) -> dict:
    from . import harnessdefaults  # the app-wide choice, which this sprint's own settings override

    d = harnessdefaults.get(ctx)
    impl = harnessdefaults.resolve(ctx, "implementation")
    return {"harness": impl[0], "model": impl[1], "reviewHarness": "", "reviewModel": "",
            "qaHarness": d["qa"]["harness"], "qaModel": d["qa"]["model"], "auditHarness": d["audit"]["harness"], "auditModel": d["audit"]["model"]} | vfs.read_json(ctx, _file(p), {}).get(sprint_id, {})


def _sprint(p, req: dict) -> dict:
    if req.get("sprintId"):
        return p.need("Sprints", req["sprintId"], "sprint")
    sprint = next((s for s in p.rows("Sprints") if s["status"] == "active"), None)
    if not sprint:
        raise ChakraError("validation_failed", "the project has no active sprint")
    return sprint


def sprint_limits(ctx, req: dict) -> dict:
    """`{projectId, sprintId?, hours?, tokens?, harness?, reviewHarness?, model?, reviewModel?}`: the sprint's settings; an empty value removes one."""
    p = studioprojects._p(ctx, req, manager=True, write=False)
    sprint = _sprint(p, req)
    keys = (*LIMITS, "harness", "reviewHarness", "model", "reviewModel")
    changing = [k for k in keys if k in req]
    if changing:
        studio._owner(ctx, req)  # an AI employee must not raise its own limits
        data = vfs.read_json(ctx, _file(p), {})
        cur = data.get(sprint["id"], {})
        for key in changing:
            if req[key] in (None, ""):
                cur.pop(key, None)
            elif key in LIMITS:
                try:
                    value = float(req[key])
                except (TypeError, ValueError):
                    value = -1
                if not 0 < value < float("inf"):
                    raise ChakraError("validation_failed", f"{key} must be a number above 0")
                cur[key] = value
            elif key.endswith("odel"):
                cur[key] = studio._t(req, key, limit=120)
            else:
                cur[key] = studio._one_of(studio._t(req, key), (*HARNESS_ORDER, *AUTO), key)
        vfs.write_json(ctx, _file(p), data | {sprint["id"]: cur})
    return {"sprintId": sprint["id"], "settings": _settings(ctx, p, sprint["id"]), "used": _used(p, sprint["id"]), "harnesses": [*HARNESS_ORDER, *AUTO]}


def _used(p, sprint_id: str) -> dict:
    """Work-log totals of the sprint's tasks."""
    mine = {i for i, t in _tasks(p).items() if t.get("sprint_id") == sprint_id}
    rows = [w for w in p.rows("WorkLog") if w["task_id"] in mine]
    return {"hours": round(sum(hr._num(w["duration_s"]) for w in rows) / 3600, 4), "tokens": sum(int(w["tokens"]) for w in rows if str(w["tokens"]).isdigit()),
            "runsWithoutTokens": sum(not str(w["tokens"]).isdigit() for w in rows)}


def _expected(task: dict, harness: str, history: dict) -> dict | None:
    if harness == "deterministic":
        return {"hours": 0.0, "tokens": 0, "quality": None}
    got = _per_task(history, _type(task), harness)
    return {"hours": got["seconds"] / 3600, "tokens": got["tokens"], "quality": got["quality"]} if got else None


def sprint_estimate(ctx, req: dict) -> dict:
    """`{projectId, sprintId?}`: what the open tasks are likely to take with the sprint's harnesses."""
    p = studioprojects._p(ctx, req, write=False)
    sprint = _sprint(p, req)
    cfg = _settings(ctx, p, sprint["id"])
    history = _history(ctx, req)
    total = {k: 0.0 for k in LIMITS}
    out, unknown = [], 0
    for t in sorted(p.rows("Backlog"), key=planning._number):
        if t.get("sprint_id") != sprint["id"] or t["status"] == "done":
            continue
        harness = "person" if needs_person(ctx, t) else choose(t, cfg, history)[0]
        want = None if harness == "person" else _expected(t, harness, history)
        unknown += want is None and harness != "person"
        for k in LIMITS:
            total[k] += (want or {}).get(k) or 0
        out.append({"taskId": t["id"], "title": t["title"], "harness": harness, "expected": want})
    used = _used(p, sprint["id"])
    return {"sprintId": sprint["id"], "used": used, "expected": {k: round(v, 4) for k, v in total.items()}, "tasksWithoutHistory": unknown,
            "exceeds": [k for k in LIMITS if k in cfg and used[k] + total[k] > cfg[k]], "tasks": out}


def sprint_run(ctx, req: dict) -> dict:
    """`{projectId, sprintId?, max?, skip?}`: run the ready tasks one after another until the sprint is done, a limit is
    reached, or only work that needs a person is left. `skip` leaves out tasks that already failed in this sitting."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    sprint = _sprint(p, req)
    cfg = _settings(ctx, p, sprint["id"])
    limit = int(req["max"]) if str(req.get("max") or "").isdigit() else 500
    history = _history(ctx, req)
    ran, waiting, failed, stopped = [], {}, {}, ""
    tried = set(studio._ids(req, "skip")) if req.get("skip") else set()
    task_ids = set(studio._ids(req, "taskIds")) if "taskIds" in req else None
    beat, halt = req.get("_beat"), req.get("_stop")  # a background run (runjob) watches the loop and may ask it to stop
    while len(ran) < limit and not stopped and not (halt and halt()):
        tasks = _tasks(p)
        ready = [t for t in sorted(p.rows("Backlog"), key=planning._number)
                 if t.get("sprint_id") == sprint["id"] and (t["status"] in ("todo", "doing") or (t["status"] == "blocked" and t.get("blocker_kind") == "ai_unavailable"))  # the AI could not work (limit, no internet, client down): try again on the next run
                 and t["id"] not in tried and (task_ids is None or t["id"] in task_ids)  # "doing" here was left by a run that was cut off
                 # ponytail: assumes one runner per project; add a run lock if two machines or processes ever run the same project
                 and all(tasks.get(d, {}).get("status") == "done" for d in t.get("depends_on", "").split(";") if d)]
        if not ready:
            if task_ids is not None:
                break
            moved = kickoff.next_sprint(ctx, _base(req, p), p, sprint)
            if not moved:
                break
            sprint, cfg = moved, _settings(ctx, p, moved["id"])
            continue
        task = ready[0]
        tried.add(task["id"])
        if needs_person(ctx, task):
            try:
                handover.create(ctx, _base(req, p) | {"taskId": task["id"]})
                waiting[task["id"]] = f"{task['title']}: handed to a person"
            except ChakraError as e:  # no Dharma project of that name yet: it still waits for a person
                waiting[task["id"]] = f"{task['title']}: needs you ({e.message})"
            continue
        if beat:
            beat(f"{task['id']} {task['title']}")
        harness, model = choose(task, cfg, history)
        used, want = _used(p, sprint["id"]), _expected(task, harness, history) or {}
        stopped = next((k for k in LIMITS if k in cfg and (used[k] >= cfg[k] or used[k] + (want.get(k) or 0) > cfg[k])), "")
        if stopped:
            break
        run = _base(req, p) | {"taskId": task["id"]} | {k: req[k] for k in ("baseUrl", "streamModel") if k in req}
        if harness != "deterministic":
            run |= {"harness": harness, "model": model}
        try:
            out = lmstudio.run_task(ctx, run)
        except ChakraError as e:
            failed[task["id"]] = f"{task['title']}: {e.message}"
            if req.get("stopOnFailure"):
                break
            continue
        ran.append({"taskId": task["id"], "harness": harness, "status": out["status"]})
        tried -= {task["id"]} if out["status"] == "todo" and out["outcome"] == "blocked" else set()  # asked above: runs again once answered
        tried -= set(out.get("reopened") or [])  # QA sent work back: it and its checks run again
    if not stopped and not failed:  # nothing was ready: say what the rest of the sprint is waiting for, never end as if it were finished
        tasks = _tasks(p)
        for t in sorted(p.rows("Backlog"), key=planning._number):
            if t.get("sprint_id") == sprint["id"] and t["status"] in ("todo", "doing") and t["id"] not in waiting and (task_ids is None or t["id"] in task_ids):
                unmet = [d for d in t.get("depends_on", "").split(";") if d and tasks.get(d, {}).get("status") != "done"]
                if unmet:
                    waiting[t["id"]] = f"{t['title']}: waits for {', '.join(f'{d} ({tasks.get(d, {}).get('status', 'missing')})' for d in unmet)}"
    return {"sprintId": sprint["id"], "ran": ran, "waiting": list(waiting.values()), "failed": list(failed.values()), "failedIds": list(failed),
            "stoppedBy": stopped, "used": _used(p, sprint["id"])}


def _numbers(rows: list[dict]) -> dict:
    """Time, tokens, speed and quality of some work-log rows."""
    seconds = sum(hr._num(w["duration_s"]) for w in rows)
    outs = [w for w in rows if str(w.get("tokens_out") or "").isdigit()]
    spent = sum(hr._num(w["duration_s"]) for w in outs)
    count = lambda col: sum(int(w[col]) for w in rows if str(w.get(col) or "").isdigit()) if any(str(w.get(col) or "").isdigit() for w in rows) else None  # noqa: E731
    return {"runs": len(rows), "seconds": round(seconds, 1), "tokensIn": count("tokens_in"), "tokensOut": count("tokens_out"), "tokens": count("tokens"),
            "tokensPerSecond": round(sum(int(w["tokens_out"]) for w in outs) / spent, 1) if spent else None,
            "quality": _average([int(w["quality"]) for w in rows if str(w.get("quality") or "").isdigit()]),
            "firstTime": sum(w["outcome"] == "success" and str(w.get("attempt")) == "1" and str(w.get("retries") or "0") == "0" for w in rows),
            "retries": sum(int(hr._num(w.get("retries"))) for w in rows)}


def sprint_report(ctx, req: dict) -> dict:
    """`{projectId, sprintId?}`: delivery, and the time, tokens, speed and quality of each task and each harness."""
    p = studioprojects._p(ctx, req, write=False)
    sprint = _sprint(p, req)
    mine = sorted((t for t in _tasks(p).values() if t.get("sprint_id") == sprint["id"]), key=planning._number)
    ids = {t["id"] for t in mine}
    log = [w for w in p.rows("WorkLog") if w["task_id"] in ids]
    people = {e["id"]: e["name"] for e in studio._rows(ctx, "virtual_employees")}
    rows = []
    for t in mine:
        got = [w for w in log if w["task_id"] == t["id"]]
        if got:
            last = got[-1]
            rows.append({"taskId": t["id"], "title": t["title"], "who": people.get(t.get("assignee_id", ""), ""), "status": t["status"],
                         "harness": last["runtime"], "model": last["model"], **_numbers(got), "quality": _numbers([last])["quality"]})
    signed = [s["score"] for s in vfs.read_json(ctx, f"projects/{p.id}/qa/signoffs.json", []) if s["taskId"] in ids and s["score"] is not None]
    stories = {t["item_id"] for t in mine if t.get("item_id")}
    done = {s for s in stories if all(t["status"] == "done" for t in mine if t.get("item_id") == s)}
    notes = [r for r in studio._rows(ctx, "feedback") if r["project_id"] == p.id]
    return {"sprintId": sprint["id"], "tasksDone": sum(t["status"] == "done" for t in mine), "tasksOpen": sum(t["status"] != "done" for t in mine),
            "storiesCompleted": sorted(done), "storiesCarried": sorted(stories - done), "corrections": sum(t.get("kind") == CORRECTION for t in mine),
            "questionsRaised": sum(t.get("kind") == "consult_up" for t in mine), "feedback": {s: sum(r["status"] == s for r in notes) for s in qa.FEEDBACK_STATUS},
            "total": _numbers(log), "qaScore": _average(signed), "tasks": rows,
            "harnesses": [{"harness": h, "model": m, **_numbers([w for w in log if (w["runtime"], w["model"]) == (h, m)])} for h, m in sorted({(w["runtime"], w["model"]) for w in log})]}


def benchmarks(ctx, req: dict) -> dict:
    """Task type x harness x model, from every studio project's work log: what estimates are made of."""
    studio._owner(ctx, req)
    titles = {t["id"]: t["title"] for t in studio._rows(ctx, "task_templates")}
    return {"rows": [{"type": t, "title": titles.get(t, t), "harness": h, "model": m, "tasks": len(b["tasks"]), "runs": b["runs"],
                      "avgSeconds": round(b["durationS"] / b["runs"], 1), "avgTokens": round(b["tokens"] / b["tokenRuns"]) if b["tokenRuns"] else None,
                      "tokensPerSecond": round(b["tokensOut"] / b["outSeconds"], 1) if b["outSeconds"] else None,
                      "quality": _average(b["quality"]), "firstTimeRate": round(b["success"] / b["runs"], 2)} for (t, h, m), b in sorted(_history(ctx, req).items())]}


COMMANDS = {("studio", "feedback-correct"): feedback_correct, ("studio", "sprint-limits"): sprint_limits, ("studio", "sprint-estimate"): sprint_estimate,
            ("studio", "sprint-run"): sprint_run, ("studio", "sprint-report"): sprint_report, ("studio", "benchmarks"): benchmarks}
