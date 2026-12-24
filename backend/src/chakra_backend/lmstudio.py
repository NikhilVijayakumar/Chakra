"""Run a studio task on a local model server with an OpenAI-style HTTP API: Strata by default, or LM Studio through the `lmstudio_url` setting.
The harness keeps the name `lmstudio`, which is stored in task templates and work logs.


The runner is plain code around one model call: build the brief, send it, check the answer, send the findings back for a retry
(up to the task's retry limit), save every attempt as a version of the task's artifact, write the work-log line and set the task's
status. The model never calls a tool; whatever a task needs is already in its brief. Other harnesses use the same brief.
"""
from __future__ import annotations

import json
import socket
from pathlib import Path
import re
import tempfile
import time
import urllib.error
import urllib.request

from . import audit, audittrail, calllog, commandapproval, ctxwatch, runbeat, researchsteps, brainstorming, briefs, delivery, harness, knowflow, modellist, promptnotes, hr, messages, planframe, planning, qa, studio, studiodocs, studioprojects, vani_dialogue, vani_production, vani_quality, vfs
from .errors import ChakraError

RUNTIME = "lmstudio"
DEFAULT_URL = "http://127.0.0.1:47831/v1"  # Strata, which holds one model


def _stream_reply(response) -> dict:
    content, event = [], []
    model, finish, usage, stats, timings = "", "", {}, {}, {}
    for line in response:
        runbeat.touch()  # a background run: a model that is still talking is not stuck, however long the answer takes
        line = line.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            event.append(line[5:].lstrip(b" "))
        if line or not event:
            continue
        data = b"\n".join(event)
        event.clear()
        if data == b"[DONE]":
            break
        chunk = json.loads(data)
        if chunk.get("error"):
            raise ChakraError("runtime_error", f"Manas stream failed: {str(chunk['error'])[:300]}")
        model = chunk.get("model") or model
        usage = chunk.get("usage") or usage
        stats = chunk.get("stats") or stats
        timings = chunk.get("timings") or timings
        choices = chunk.get("choices") or []
        if choices:
            choice = choices[0]
            if delta := (choice.get("delta") or {}).get("content"):
                content.append(delta)
            finish = choice.get("finish_reason") or finish
    if not finish:
        raise ChakraError("runtime_error", "Manas ended the stream before the reply was complete")
    return {"model": model, "usage": usage, "stats": stats, "timings": timings,
            "choices": [{"message": {"content": "".join(content)}, "finish_reason": finish}]}


TRANSIENT = (429, 502, 503, 504)  # the server or the gateway in front of it is busy, loading a model or restarting: the same request will work soon
WAITS = (5, 15, 45, 90)  # seconds before each retry; a read timeout is not retried, it already cost the whole timeout


def _post(url: str, body: dict, timeout: float) -> dict:
    """One call to the local server. A chat call is always streamed: a call that waits silently for the whole answer is cut by the
    server or a gateway after about 5 minutes and shows nothing of what the model is doing (a stream shows it, and keeps the connection alive)."""
    if "messages" in body and not body.get("stream"):
        body = body | {"stream": True, "stream_options": {"include_usage": True}}
    req_body = json.dumps(body).encode()
    for wait in (*WAITS, None):
        req = urllib.request.Request(url, req_body, {"Content-Type": "application/json"})
        sent = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                reply = _stream_reply(r) if r.headers.get_content_type() == "text/event-stream" else json.loads(r.read())
                calllog.write(url, body, reply, "", time.monotonic() - sent)
                runbeat.touch()  # a background run: the model answered, so the run is not stuck
                return reply
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            calllog.write(url, body, None, f"{e.code}: {detail}", time.monotonic() - sent)
            if e.code in TRANSIENT and wait is not None and time.monotonic() - sent < 60:  # one that came after a long wait is a timeout, not a restart: sending the same call again would only wait again
                runbeat.touch()
                time.sleep(wait)
                continue
            raise ChakraError("runtime_error", f"Manas answered {e.code}: {detail}") from e
        except (TimeoutError, socket.timeout) as e:
            calllog.write(url, body, None, f"no answer within {timeout:.0f}s", time.monotonic() - sent)
            raise ChakraError("runtime_error", f"Manas did not answer within {timeout:.0f}s") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            calllog.write(url, body, None, str(getattr(e, "reason", e))[:300], time.monotonic() - sent)
            if isinstance(e, urllib.error.URLError) and isinstance(e.reason, (TimeoutError, socket.timeout)):
                raise ChakraError("runtime_error", f"Manas did not answer within {timeout:.0f}s") from e
            if wait is not None and not isinstance(e, ValueError):  # refused or reset: the server is restarting
                time.sleep(wait)
                continue
            raise ChakraError("runtime_error", f"cannot reach Manas at {url}: {getattr(e, 'reason', e)}") from e
    raise ChakraError("runtime_error", "Manas did not answer")  # unreachable: the last pass raises


def _sheet(log: dict, began: str) -> dict:
    """Start, end and tokens for the work log row. A token count nobody reported stays blank (unknown), never 0."""
    use = [a.get("usage") or {} for a in log["attempts"]]
    got = lambda k: str(sum(u[k] for u in use if u.get(k) is not None)) if any(u.get(k) is not None for u in use) else ""  # noqa: E731
    return {"startedAt": began, "endedAt": time.strftime("%Y-%m-%dT%H:%M:%S"), "tokens": got("total"), "tokensIn": got("prompt"), "tokensOut": got("completion")}


def _cold(base: str, model: str):
    """Whether LM Studio has to load the model for this run (its time then includes the load): True, False, or None when it cannot be told."""
    try:
        with urllib.request.urlopen(base.rsplit("/v1", 1)[0] + "/api/v1/models", timeout=3) as r:
            rows = json.loads(r.read()).get("models") or []
        return not any(m.get("key") == model and m.get("loaded_instances") for m in rows)
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        return None


def _json_schema(schema_text: str) -> dict | None:
    try:
        s = json.loads(schema_text)
    except ValueError:
        return None
    return s if isinstance(s, dict) and "type" in s else None


def check(answer: str, schema_text: str) -> list[str]:
    """Deterministic findings about an answer; empty when it passes."""
    if not answer.strip():
        return ["the answer is empty"]
    schema = _json_schema(schema_text)
    if schema or re.search(r"\bjson\b", schema_text, re.I):
        text = re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", answer.strip())
        try:
            data = json.loads(text)
        except ValueError as e:
            return [f"the answer is not valid JSON ({e})"]
        if schema and isinstance(data, dict):
            return [f"missing key '{k}'" for k in schema.get("required", []) if k not in data]
    return []


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "output"


def _runs(ctx, p) -> str:
    return f"projects/{p.id}/runs"


def _save_run(ctx, p, rec: dict) -> str:
    """Write the log of one run: who, which task, what the prompt was made of, every attempt with the model's raw reply."""
    d = _runs(ctx, p)
    n = sum(1 for f in vfs.listing(ctx, d) if re.fullmatch(rf"{re.escape(rec['taskId'])}-\d+\.json", f.rsplit("/", 1)[-1])) + 1
    rec["id"] = f"{rec['taskId']}-{n}"
    rec["runNo"] = n
    vfs.write_json(ctx, f"{d}/{rec['id']}.json", rec)
    return rec["id"]


VANI_CODE = (*vani_dialogue.KINDS, vani_production.KIND, vani_quality.MEDIA_FIX)  # plain code asking the Vani CLI


def _vani(ctx, p, task: dict, req: dict) -> dict:
    if task["kind"] == vani_quality.MEDIA_FIX:
        return vani_quality.media_repair(ctx, p, task, req)
    if task["kind"] == vani_production.KIND:
        return vani_production.run(ctx, p, task, req, studio._get(ctx, "task_templates", task["task_template_id"], "task template")["tools"])
    return vani_dialogue.run(ctx, p, task, req)


def _run_deterministic(ctx, p, task: dict, req: dict) -> dict:
    """A QA check: plain code measures the outputs this task waits for. No model, so no prompt; the report is the task's output."""
    me = {k: req[k] for k in ("appId",) if k in req} | {"projectId": p.id, "actorId": task["assignee_id"]}
    emp = studio._get(ctx, "virtual_employees", task["assignee_id"], "employee")
    role = studio._get(ctx, "role_templates", emp["role_template_id"], "role template")
    code = task.get("kind") in VANI_CODE
    if code:  # a refusal from Vani leaves the task as it was, ready to run again
        product = _vani(ctx, p, task, me | {"variables": req.get("variables")})
    studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "doing"}})
    t0 = time.monotonic()
    from . import knowgraphaudit, knowlegacy  # here, not at the top: they need what this module's importers load first

    from . import plotrank, plotv2

    code_steps = {**plotrank.CODE, **plotv2.CODE, "knowledge_write": knowflow.write_report, "knowledge_migrate": knowlegacy.report, **knowgraphaudit.CODE, **researchsteps.CODE}
    if task.get("kind") in researchsteps.CODE:  # a research step reads with the harness and model this run was started with
        me = me | {"_run": {k: req.get(k) for k in ("harness", "model", "baseUrl")}}
    write = task.get("kind") in code_steps  # a code step of a knowledge story (the nodes added to the graph, an audit's analysis, fix or close), done as this task, by this employee
    report = (code_steps[task["kind"]](ctx, p, task, me) if write else
              product | {"score": 100, "failures": 0, "checked": 1, "failed": []} if code else hr.evidence(ctx, p, task) | {"score": 100, "failures": 0, "checked": 1, "failed": []} if task.get("kind") == "hr_evidence" else qa.report_for(ctx, p, task, me))
    path = f"{task['id']}/{_slug(task['title'])}.json"
    studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": path, "content": json.dumps(product if code else report, ensure_ascii=False, indent=1), "reason": f"deterministic checks: score {report['score']}, {report['failures']} failures"})
    summary = report.get("summary") or f"{report['checked']} outputs measured, score {report['score']}, {report['failures']} failed measures"
    studioprojects.worklog_add(ctx, me | {"taskId": task["id"], "runtime": "deterministic", "model": "qa-measures", "outcome": "success", "outputRef": path, "summary": summary,
                                          "durationS": f"{time.monotonic() - t0:.1f}", "tokens": "0"})
    studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "done", "output_ref": path}})
    messages.on_done(ctx, p, task, summary)
    if not write:
        studiodocs.memory_add(ctx, me | {"projectId": p.id, "taskId": task["id"], "by": task["assignee_id"], "text": f"QA measures for '{task['title']}': {summary}."})
    log = {"taskId": task["id"], "title": task["title"], "taskTemplateId": task.get("task_template_id", ""), "employee": {"id": emp["id"], "name": emp["name"], "role": role["name"], "department": emp["department"]},
           "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "runtime": "deterministic", "model": "qa-measures", "endpoint": "", "temperature": 0, "timeoutS": 0, "structuredOutput": False,
           "skills": [], "sections": {"system": [], "user": []}, "contextTokens": 1, "answerTokens": 0, "tokensEstimate": 0, "promptVersion": "", "warnings": [],
           "system": "", "user": "No model was used: plain code did this step of a knowledge story." if write else "No model was used: plain code measured the outputs this task waits for.", "attempts": [], "outputRef": path, "outcome": "success", "status": "done",
           "tokens": 0, "durationS": round(time.monotonic() - t0, 1), "findings": [], "error": "", "report": {k: report[k] for k in ("checked", "score", "failures", "failed")}}
    run_id = _save_run(ctx, p, log)
    return {"taskId": task["id"], "runId": run_id, "outcome": "success", "status": "done", "attempts": 0, "model": "qa-measures", "outputRef": path, "findings": [], "tokens": 0, "promptVersion": "", "warnings": []}


def _label_calls(ctx, p, task: dict) -> None:
    """What `calllog` writes beside every model call made while this task runs."""
    who = next((e for e in studio._rows(ctx, "virtual_employees") if e["id"] == task.get("assignee_id")), {})
    stage = next((s["name"] for s in studio._rows(ctx, "stages") if s["id"] == task.get("stage")), "")
    calllog.note(ctx=ctx, project=p.id, workflow=vfs.read_json(ctx, f"projects/{p.id}/story.json", {}).get("workflowId", ""), stage=stage, sprint=task.get("sprint_id", ""),
                 step=task.get("workflow_step_key") or task.get("task_template_id", ""), taskId=task["id"], task=task["title"], item="", kind=task.get("kind", ""),
                 purpose="task", attempt=1, employee=who.get("id", ""), employeeName=who.get("name", ""), role=who.get("role") or who.get("role_id", ""), context=None)


def run_task(ctx, req: dict) -> dict:
    p = studioprojects._p(ctx, req)
    task = studioprojects._own_task(p, req.get("taskId"))
    _label_calls(ctx, p, task)
    if task["status"] == "done":
        raise ChakraError("validation_failed", f"task {task['id']} is already done")
    planning.need_agreed(p, task)
    session_run = brainstorming.run_config(ctx, p, task, req)
    if session_run:
        _, kind = studioprojects._actor(ctx, req)
        studioprojects._need_owner_or_assignee(p, kind, task)
        req = req | {"harness": session_run["harness"], "model": session_run["model"] or req.get("model")}
    runtimes = studio.runtimes_of(task.get("runtimes", ""))
    candidate = vani_quality.before_run(ctx, p, task) if vani_quality.is_project(ctx, p) else None
    if "deterministic" in runtimes or task.get("kind") in VANI_CODE:
        return _run_deterministic(ctx, p, task, req)
    rt = studio._one_of(studio._t(req, "harness") or RUNTIME, (RUNTIME, *harness.HARNESSES), "harness")  # lmstudio, or a CLI harness run by Chakra
    if runtimes and rt not in runtimes:
        raise ChakraError("validation_failed", f"task {task['id']} may only run on {', '.join(runtimes)}")
    model = studio._t(req, "model") or ((task.get("model") or str(ctx.settings.get("lmstudio_model") or "")) if rt == RUNTIME else "")
    base = str(req.get("baseUrl") or ctx.settings.get("lmstudio_url") or DEFAULT_URL).rstrip("/")
    extraction = task.get("kind") == "knowledge_extract"
    brief_req = dict(req)
    model_info = {}
    if rt == RUNTIME:
        model, model_info = modellist.local_configuration(base, model)
        if not model:
            raise ChakraError("validation_failed", f"no model: Manas at {base} is not answering or holds several (name one)")
        if model_info.get("context"):
            brief_req["contextTokens"] = model_info["context"]
    if rt == "agy":
        brief_req["transportChars"] = harness.MAX_ARG - 2_000
    timeout = float(ctx.settings.get("lmstudio_timeout") or 900)
    brief = briefs.build(ctx, p, task, brief_req, resolve_private=True, full_source_window=rt == RUNTIME and extraction)
    emp_app = next((e["app"] for e in studio._rows(ctx, "virtual_employees") if e["id"] == task["assignee_id"]), "")
    private = brief.pop("privateInputs")
    if private:
        from urllib.parse import urlsplit

        if rt != RUNTIME or urlsplit(base).hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ChakraError("forbidden", "Tasks using a private workflow brief require Manas.")

    def redact(text):
        for ref, value in private.items():
            text = text.replace(value, f"[dhi-input:{ref}]")
        return text
    if session_run:
        timeout = min(timeout, session_run["remaining"]["durationS"])
        prompt_tokens = brief["tokensEstimate"]
        if prompt_tokens >= session_run["remaining"]["tokens"]:
            raise ChakraError("validation_failed", "estimated prompt exceeds the remaining brainstorming token budget")
    me = {k: req[k] for k in ("appId",) if k in req} | {"projectId": p.id, "actorId": task["assignee_id"]}  # the employee does the work
    studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "doing"}})

    fmt = _json_schema(brief["schema"])
    structured = bool(fmt) and rt == RUNTIME  # the local server forces the answer into the schema: the notes need a field in it
    brief["user"] += promptnotes.request(structured)
    asks = not session_run and not structured  # any task may ask, except one whose answer is forced into a schema
    # an agile plot task may ask for commands (commandapproval)
    if asks:
        brief["user"] += commandapproval.HOW + commandapproval.earlier(ctx, p, task)
    chat = [{"role": "system", "content": brief["system"]}, {"role": "user", "content": brief["user"]}]
    attempts = int(task.get("retry_max") or 2) + 1 + (commandapproval.rounds(ctx, p) if asks else 0)  # a round of commands is not a failed attempt
    rounds, served = 0, ""
    tokens, started, answer, findings, used = 0, time.monotonic(), "", [], model
    began = time.strftime("%Y-%m-%dT%H:%M:%S")
    path = f"{task['id']}/{_slug(task['title'])}.{'json' if fmt or re.search(r'json', brief['schema'], re.I) else 'md'}"
    temperature = float(req.get("temperature", 0.3))
    strata = model_info.get("provider") == "strata"
    cold_start = None
    if rt == RUNTIME and not session_run:
        status = model_info.get("status")
        cold_start = (status != "loaded" if status else None) if strata else _cold(base, model)
    log: dict = {"taskId": task["id"], "title": task["title"], "taskTemplateId": brief["taskTemplateId"], "employee": brief["employee"], "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 "runtime": rt, "provider": model_info.get("provider"), "model": model, "endpoint": base if rt == RUNTIME else "", "temperature": temperature, "timeoutS": timeout, "structuredOutput": bool(fmt),
                 "skills": brief["skills"], "sections": brief["sections"], "contextTokens": brief["contextTokens"], "answerTokens": brief["answerTokens"],
                 "tokensEstimate": brief["tokensEstimate"], "promptVersion": brief["promptVersion"], "warnings": list(brief["warnings"]), "knowledgeInputs": brief["knowledgeInputs"],
                 "system": redact(brief["system"]), "user": redact(brief["user"]), "attempts": [], "outputRef": path, "coldStart": cold_start}
    sent_back = bool(task.get("output_ref")) and any(r["project_id"] == p.id and r["task_id"] == task["id"] and r["source"] == "qa" and r["status"] == "open" for r in studio._rows(ctx, "feedback"))
    notes: dict = {}
    n, carry = 0, ""
    try:
        for n in range(1, attempts + 1):
            t0 = time.monotonic()
            if rt == RUNTIME:
                body = {"model": model, "messages": chat, "temperature": temperature}
                if session_run and not strata:
                    body["max_tokens"] = session_run["remaining"]["tokens"] - prompt_tokens
                if fmt:
                    body["response_format"] = {"type": "json_schema", "json_schema": {"name": "output", "strict": True, "schema": promptnotes.schema(fmt)}}
                calllog.note(attempt=n, context=brief["contextTokens"])
                reply = _post(f"{base}/chat/completions", body, timeout)
                used = reply.get("model") or model
                usage = reply.get("usage") or {}
                choice = (reply.get("choices") or [{}])[0]
                answer = (choice.get("message") or {}).get("content") or ""
                finish, cut, stats, extra = choice.get("finish_reason") or "", choice.get("finish_reason") == "length", reply.get("stats") or {}, {}
                u = {"prompt": usage.get("prompt_tokens"), "completion": usage.get("completion_tokens"), "total": usage.get("total_tokens"),
                     "reasoning": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")}
            else:  # a CLI harness: the brief on standard input, isolated, timed here; a retry sends the problems along because there is no conversation to continue
                feedback = "\n- ".join(findings)
                if rt == "agy":
                    feedback = feedback[:800]
                prompt = brief["system"] + "\n\n" + brief["user"] + served + ("" if n == 1 or (served and not findings) else "\n\nYour previous answer had these problems:\n- " + feedback + "\nAnswer again in the same output format, fixing them.")
                look = knowflow.repo_for_task(ctx, task["id"], p.id)  # a task that makes knowledge of an app may read that app's repository: the model decides what it needs from it
                if look:
                    prompt += (f"\n\nTHE APP'S REPOSITORY is at {look}. You may read it (read only): its README, docs and code. Use it to know what the app is and does, "
                               "what its data and workflows are, and what is missing. Write what you learn in your own words. Never put a folder or file path of this machine in what you write, and read no secret.")
                res = harness.execute(rt, prompt, model, Path(tempfile.gettempdir()) / "chakra-harness" / f"{p.id}-{task['id']}", timeout, look=look)
                used, answer, finish, cut, stats = res["model"] or rt, res["answer"], "stop", False, {}
                tk = res["tokens"]
                u = {"prompt": tk["in"], "completion": tk["out"], "total": tk["total"], "reasoning": tk["reasoning"]}
                extra = {"harness": {k: res[k] for k in ("sessionId", "apiMs", "turns", "reportedCostUsd", "costBasis")} | {"cacheRead": tk["cacheRead"], "cacheWrite": tk["cacheWrite"]}}
            tokens += int(u["total"] or 0)
            if carry:  # this reply continued a cut-off answer: the two parts are one answer
                answer, carry = ctxwatch.join(carry, answer), ""
            answer, said = promptnotes.split(answer, structured)
            notes = {} if private else said or notes
            answer = redact(answer)
            deviated = not session_run and answer.lstrip().startswith(planning.DEVIATION)
            wants = commandapproval.parse(answer) if asks and rounds < commandapproval.rounds(ctx, p) else []
            if wants:  # the model asked for commands instead of answering: Chakra runs the allowed ones, the rest wait for the owner
                rounds += 1
                got, waiting = commandapproval.serve(ctx, p, task, wants)
                log["attempts"].append({"n": n, "durationS": round(time.monotonic() - t0, 1), "model": used, "finishReason": finish, "usage": u, "commands": wants, "waiting": waiting, "answer": answer, "findings": []})
                if waiting:
                    msg = "waiting for the owner to approve: " + "; ".join(waiting)
                    log.update(outcome="waiting", status="blocked", error="", tokens=tokens, durationS=round(time.monotonic() - started, 1), findings=[])
                    studioprojects.worklog_add(ctx, me | {"taskId": task["id"], "runtime": rt, "model": used, "outcome": "blocked", "blockers": msg, "inputVersions": brief["promptVersion"],
                                                          "durationS": f"{time.monotonic() - started:.3f}", **_sheet(log, began), "summary": "asked for commands that need approval"})
                    studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "blocked", "blocker_kind": "human", "blocker_reason": msg[:300]}})
                    return {"taskId": task["id"], "runId": _save_run(ctx, p, log), "outcome": "waiting", "status": "blocked", "attempts": n, "model": used, "outputRef": path,
                            "findings": [], "tokens": tokens, "promptVersion": brief["promptVersion"], "warnings": brief["warnings"], "waitingFor": waiting}
                if rt == RUNTIME:
                    chat += [{"role": "assistant", "content": answer}, {"role": "user", "content": f"ANSWERS TO THE COMMANDS YOU ASKED FOR:\n{got}\nUse them, and answer now."}]
                else:
                    served += f"\n\nANSWERS TO THE COMMANDS YOU ASKED FOR:\n{got}\nUse them, and answer now."
                findings = []
                continue
            findings = [] if deviated else check(answer, brief["schema"])
            if task.get("kind") == "brainstorm_recommend" and not findings:
                try:
                    brainstorming.recommendation(answer)
                except ChakraError as error:
                    findings = [error.message]
            if session_run and (tokens > session_run["remaining"]["tokens"] or time.monotonic() - started > session_run["remaining"]["durationS"]):
                findings = [*findings, "the run exceeded the remaining brainstorming budget"]
            if not findings and not deviated and task.get("kind") == "audit_report" and vani_quality.is_project(ctx, p):
                findings = vani_quality.findings(ctx, p, task, answer)
            if not findings and not deviated and not cut and n == 1 and task.get("output_template"):  # once only: what is still wrong is the stage repair's work, the run goes on
                from . import plotbuild

                findings = plotbuild.answer_problems(ctx, p, task, answer)
            if cut:  # the model ran out of tokens in the middle of its answer
                findings = [*findings, "the answer was cut off: the model ran out of tokens before it finished"]
            dur = round(time.monotonic() - t0, 1)
            log["attempts"].append({"n": n, "durationS": dur, "model": used, "finishReason": finish, "cutOff": cut, "usage": u, "stats": stats, **extra,
                                    "sentMessages": len(chat), "sent": [{**msg, "content": redact(msg["content"])} for msg in chat[-2:]] if n > 1 else [], "answer": redact(answer), "findings": findings})
            studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": path, "content": answer,
                                                    "reason": ("qa rework · " if sent_back else "") + f"{rt} {used} attempt {n}: " + ("passed the checks" if not findings else "; ".join(findings))[:300]})
            if not findings:
                break
            correction = {"role": "user", "content": "Your answer has these problems:\n- " + "\n- ".join(findings)[:800] + "\nAnswer again in the same output format, fixing them."}
            if extraction:
                chat = [*chat[:2], correction]
            elif rt == RUNTIME:  # near the window, or cut off: the instructions stay, the rest becomes a memory (ctxwatch)
                chat, mem, carry = ctxwatch.next_chat(chat, answer, findings, n, cut, bool(fmt) or bool(re.search(r"json", brief["schema"], re.I)), brief["contextTokens"], brief["answerTokens"], u)
                if mem:
                    log["attempts"][-1]["compacted"] = {"carried": len(carry), "memoryChars": len(mem), "window": brief["contextTokens"]}
                    studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": f"{task['id']}/checkpoint.md", "content": mem, "reason": f"memory after attempt {n}"})
            else:
                chat += [{"role": "assistant", "content": answer}, correction]
    except ChakraError as e:  # the model could not be used: record it, hand the task back
        log.update(outcome="failed", status="todo", error=e.message, tokens=tokens, durationS=round(time.monotonic() - started, 1), findings=[])
        _save_run(ctx, p, log)
        studioprojects.worklog_add(ctx, me | {"taskId": task["id"], "runtime": rt, "model": model, "outcome": "failed", "blockers": e.message, "inputVersions": brief["promptVersion"],
                                              "durationS": f"{time.monotonic() - started:.3f}", "retries": str(max(0, n - 1)), **_sheet(log, began)})
        studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "blocked", "blocker_kind": "ai_unavailable", "blocker_reason": e.message[:300]}})
        raise
    if deviated:
        studioprojects.worklog_add(ctx, me | {"taskId": task["id"], "runtime": rt, "model": used, "outcome": "blocked", "outputRef": path, "blockers": answer.strip()[:1000],
                                              "inputVersions": brief["promptVersion"], "durationS": f"{time.monotonic() - started:.3f}", **_sheet(log, began), "summary": "asked the level above"})
        studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "todo"}})
        owner = me | {"actorId": p.row["creator_id"]}
        asked = planning.consult_up_task(ctx, p, owner, p.find("Backlog", task["id"]), answer.strip()[len(planning.DEVIATION):].strip()[:4000])
        status = "todo" if asked else "blocked"
        log.update(outcome="blocked", status=status, model=used, tokens=tokens, durationS=round(time.monotonic() - started, 1), findings=[], error="")
        return {"taskId": task["id"], "runId": _save_run(ctx, p, log), "outcome": "blocked", "status": status, "attempts": n, "model": used, "outputRef": path,
                "findings": [], "tokens": tokens, "promptVersion": brief["promptVersion"], "warnings": brief["warnings"], "askedAbove": asked}
    audittrail.written(ctx, p, path, rt, used)  # first stamp of the text: who wrote it
    outcome = "success" if not findings else "needs_fix"
    quality = qa.score(qa.measure(answer, log, path.endswith(".json")))  # the form of what was generated; judged quality is the QA sign-off
    log["quality"] = quality
    log["promptNotes"] = notes
    studioprojects.worklog_add(ctx, me | {
        "quality": str(quality), "taskId": task["id"], "runtime": rt, "model": used, "outcome": outcome, "inputVersions": brief["promptVersion"], "outputRef": path,
        "validation": "ok" if not findings else "; ".join(findings), "retries": str(n - 1), "durationS": f"{time.monotonic() - started:.3f}", **_sheet(log, began),
        "summary": f"{'answered' if not findings else 'answered, checks still failing'} in {n} attempt{'s' if n > 1 else ''}"},
        artifact_inputs=brief.get("artifactInputs"))
    status = "done" if not findings else "blocked"  # done goes to review; blocked waits for the owner or another harness
    studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": status, "output_ref": path,
                                                                      "blocker_reason": "; ".join(findings)[:300]}})
    if not findings and emp_app in ("vyasa", "dhi"):  # what the employee decided to create or record is carried out as that employee, under its role
        from . import employeework

        employeework.act(ctx, task["assignee_id"], p.id, task["id"], answer)
    if not findings:
        qa.close_feedback(ctx, task["id"])
    if not findings:  # the project remembers what was finished: the first lines of the answer, for the tasks that come after
        gist = " ".join(answer.split())[:280]
        studiodocs.memory_add(ctx, me | {"projectId": p.id, "taskId": task["id"], "by": task.get("assignee_id", ""), "text": f"Finished '{task['title']}' ({path}): {gist}"})
    log.update(outcome=outcome, status=status, model=used, tokens=tokens, durationS=round(time.monotonic() - started, 1), findings=findings, error="")
    run_id = _save_run(ctx, p, log)
    review = task.get("validation_rules") == vani_quality.REPAIR_REVIEW
    reopened: list[str] = []
    if not findings:
        if not review:
            planframe.on_done(ctx, p, task, answer, me)
            messages.on_done(ctx, p, task, answer)
            delivery.on_done(ctx, p, task, answer)
        planning.settle(ctx, {k: req[k] for k in ("appId", "actorId") if k in req} | {"projectId": p.id}, task)
    if task.get("kind") in audit.KINDS and not findings:  # the audit's answer opens issues in the backlog
        audit.record(ctx, p, task, answer, log)
    if task.get("kind") == "hr_report" and not findings:  # the director's findings go to the improvement register
        hr.record_report(ctx, p, task, answer, log)
    if task.get("kind") == "fix" and not findings:  # a fixed output replaces the weak one
        audit.apply_fixes(ctx, p, req)
    if task.get("kind") == "qa_review" and not findings:  # a specialist's notes go to the people whose work it checked
        qa.record_review(ctx, p, task, answer, log)
    if review and not findings:  # Vani's repair verifier decides whether the candidate replaces the audited version
        if vani_quality.finish_review(ctx, p, task, answer, candidate, {k: req[k] for k in ("appId",) if k in req} | {"projectId": p.id}) != "pass":
            status, outcome = "todo", "needs_fix"
            studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": status}})
    elif task.get("kind") == "qa_signoff" and not findings:  # the QA lead's verdict is kept with who gave it, on which harness, and when; a rework verdict holds the stage
        so = qa.record_signoff(ctx, p, task, answer, log)
        if so["verdict"] != "pass":
            reopened = so.get("reopened", [])
            status, outcome = "todo" if reopened else "blocked", "needs_fix"  # todo: the work is redone and checked again by itself
            findings = [f"QA asks for rework: {so['summary'] or 'see the problems in the sign-off'}"]
            studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": status}})
    return {"taskId": task["id"], "runId": run_id, "outcome": outcome, "status": status, "attempts": n, "model": used, "outputRef": path, "findings": findings, "reopened": reopened,
            "tokens": tokens, "promptVersion": brief["promptVersion"], "warnings": brief["warnings"]}


def harness_models(ctx, req: dict) -> dict:
    """`{}`: per harness, the models to choose from and the one the owner's terminal uses."""
    studioprojects._actor(ctx, req)
    url = str(ctx.settings.get("lmstudio_url") or DEFAULT_URL).rstrip("/")
    return {"harnesses": modellist.listing(url, str(ctx.settings.get("lmstudio_model") or ""))}


def prompt_notes(ctx, req: dict) -> dict:
    """`{projectId}`: what the models said was confusing or missing in their instructions, newest first."""
    studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    rows = [vfs.read_json(ctx, f) for f in vfs.listing(ctx, _runs(ctx, p))]
    out = [{"taskId": r["taskId"], "title": r["title"], "taskTemplateId": r.get("taskTemplateId", ""), "role": r.get("employee", {}).get("role", ""),
            "runtime": r.get("runtime", ""), "model": r.get("model", ""), "at": r.get("at", ""), **r["promptNotes"]} for r in rows if r.get("promptNotes")]
    return {"notes": sorted(out, key=lambda x: x["at"], reverse=True)}


_SUMMARY = ("id", "taskId", "title", "at", "outcome", "status", "model", "tokens", "durationS", "error", "tokensEstimate", "contextTokens")


def run_list(ctx, req: dict) -> dict:
    """The runs of a project, newest first (of one task when `taskId` is given): a line each, without the prompt and the answers."""
    studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    d = _runs(ctx, p)
    out = []
    for f in vfs.listing(ctx, d):
        r = vfs.read_json(ctx, f)
        if req.get("taskId") and r["taskId"] != req["taskId"]:
            continue
        out.append({k: r.get(k) for k in _SUMMARY} | {"employee": r["employee"], "attempts": len(r["attempts"]), "cutOff": any(a["cutOff"] for a in r["attempts"]),
                                                     "warnings": len(r["warnings"]), "skills": len(r["skills"])})
    return {"runs": sorted(out, key=lambda r: (r["at"] or "", r["id"]), reverse=True)}


def run_get(ctx, req: dict) -> dict:
    studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    rid = studio._t(req, "runId", required=True)
    run = vfs.read_json(ctx, f"{_runs(ctx, p)}/{rid}.json") if re.fullmatch(r"[A-Za-z0-9_.-]+", rid) else None
    if run is None:
        raise ChakraError("not_found", f"no run '{rid}'")
    return {"run": run}


COMMANDS = {("studio", "harness-models"): harness_models, ("studio", "prompt-notes"): prompt_notes, ("studio", "task-run"): run_task, ("studio", "run-list"): run_list, ("studio", "run-get"): run_get}
