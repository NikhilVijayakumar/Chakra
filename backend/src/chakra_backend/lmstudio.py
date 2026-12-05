"""Run a studio task on a model served by LM Studio (its OpenAI-style HTTP API, by default http://localhost:1234/v1).

The runner is plain code around one model call: build the brief, send it, check the answer, send the findings back for a retry
(up to the task's retry limit), save every attempt as a version of the task's artifact, write the work-log line and set the task's
status. The model never calls a tool; whatever a task needs is already in its brief. Other harnesses use the same brief.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

from . import briefs, studio, studioprojects
from .errors import ChakraError

RUNTIME = "lmstudio"
DEFAULT_URL = "http://localhost:1234/v1"


def _post(url: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise ChakraError("runtime_error", f"LM Studio answered {e.code}: {detail}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ChakraError("runtime_error", f"cannot reach LM Studio at {url}: {getattr(e, 'reason', e)}") from e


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


def run_task(ctx, req: dict) -> dict:
    p = studioprojects._p(ctx, req)
    task = studioprojects._own_task(p, req.get("taskId"))
    if task["status"] == "done":
        raise ChakraError("validation_failed", f"task {task['id']} is already done")
    runtimes = [r for r in task.get("runtimes", "").split(";") if r]
    if runtimes and RUNTIME not in runtimes:
        raise ChakraError("validation_failed", f"task {task['id']} may only run on {', '.join(runtimes)}")
    model = studio._t(req, "model") or task.get("model") or str(ctx.settings.get("lmstudio_model") or "")
    if not model:
        raise ChakraError("validation_failed", "model is required (in the request, on the task, or as the lmstudio_model setting)")
    base = str(req.get("baseUrl") or ctx.settings.get("lmstudio_url") or DEFAULT_URL).rstrip("/")
    timeout = float(ctx.settings.get("lmstudio_timeout") or 900)
    brief = briefs.build(ctx, p, task, req)
    me = {k: req[k] for k in ("appId",) if k in req} | {"projectId": p.id, "actorId": task["assignee_id"]}  # the employee does the work
    studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "doing"}})

    fmt = _json_schema(brief["schema"])
    messages = [{"role": "system", "content": brief["system"]}, {"role": "user", "content": brief["user"]}]
    attempts = int(task.get("retry_max") or 2) + 1
    tokens, started, answer, findings, used = 0, time.monotonic(), "", [], model
    path = f"{task['id']}/{_slug(task['title'])}.{'json' if fmt or re.search(r'json', brief['schema'], re.I) else 'md'}"
    n = 0
    try:
        for n in range(1, attempts + 1):
            body = {"model": model, "messages": messages, "temperature": float(req.get("temperature", 0.3))}
            if fmt:
                body["response_format"] = {"type": "json_schema", "json_schema": {"name": "output", "strict": True, "schema": fmt}}
            reply = _post(f"{base}/chat/completions", body, timeout)
            used = reply.get("model") or model
            tokens += int((reply.get("usage") or {}).get("total_tokens") or 0)
            answer = ((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            findings = check(answer, brief["schema"])
            studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": path, "content": answer,
                                                    "reason": f"{RUNTIME} {used} attempt {n}: " + ("passed the checks" if not findings else "; ".join(findings))[:300]})
            if not findings:
                break
            messages += [{"role": "assistant", "content": answer},
                         {"role": "user", "content": "Your answer has these problems:\n- " + "\n- ".join(findings) + "\nAnswer again in the same output format, fixing them."}]
    except ChakraError as e:  # the model could not be used: record it, hand the task back
        studioprojects.worklog_add(ctx, me | {"taskId": task["id"], "runtime": RUNTIME, "model": model, "outcome": "failed", "blockers": e.message, "inputVersions": brief["promptVersion"],
                                              "durationS": f"{time.monotonic() - started:.1f}", "tokens": str(tokens), "retries": str(max(0, n - 1))})
        studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": "todo"}})
        raise
    outcome = "success" if not findings else "needs_fix"
    studioprojects.worklog_add(ctx, me | {
        "taskId": task["id"], "runtime": RUNTIME, "model": used, "outcome": outcome, "inputVersions": brief["promptVersion"], "outputRef": path,
        "validation": "ok" if not findings else "; ".join(findings), "retries": str(n - 1), "durationS": f"{time.monotonic() - started:.1f}", "tokens": str(tokens),
        "summary": f"{'answered' if not findings else 'answered, checks still failing'} in {n} attempt{'s' if n > 1 else ''}"})
    status = "done" if not findings else "blocked"  # done goes to review; blocked waits for the owner or another harness
    studioprojects.task_update(ctx, me | {"taskId": task["id"], "record": {"status": status, "output_ref": path}})
    return {"taskId": task["id"], "outcome": outcome, "status": status, "attempts": n, "model": used, "outputRef": path, "findings": findings,
            "tokens": tokens, "promptVersion": brief["promptVersion"], "warnings": brief["warnings"]}


COMMANDS = {("studio", "task-run"): run_task}
