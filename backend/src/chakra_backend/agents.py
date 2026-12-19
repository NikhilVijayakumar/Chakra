"""The AI employees of the studio as any app asks them: who they are, and one answer from a model."""
from __future__ import annotations

import tempfile
from pathlib import Path

from . import harness, lmstudio, modellist, policy, studio, vfs
from .errors import ChakraError

DEFAULT_HARNESS = "claude"  # what answers when none is chosen; the person picks another per message in the app


class Answer(str):
    """A model's reply, carrying what the run cost as far as it was reported (`used`: model, total, prompt, completion)."""

    used: dict = {}


def model_answer(ctx, runtime: str, model: str, system: str, user: str, web: bool = False, env: dict | None = None, look: str = "") -> str:
    """One model call. None in the background service. The local server is the default: company data then stays on this machine."""
    if harness.background():
        raise ChakraError("deferred", "this needs a model: run it from Chakra's notifications")
    timeout = float(ctx.settings.get("lmstudio_timeout") or 900)
    if runtime != "lmstudio":
        rec = harness.execute(runtime, f"{system}\n\n{user}", model, Path(tempfile.gettempdir()) / "chakra-harness" / "agents", timeout, web, **({"env": env} if env else {}), **({"look": look} if look else {}))
        answer, tok = rec["answer"], rec.get("tokens") or {}
        total, out = tok.get("total"), tok.get("out")
        used = {"model": rec.get("model"), "total": total, "completion": out, "prompt": None if total is None or out is None else total - out}
    else:
        if web:
            raise ChakraError("validation_failed", "web research runs on claude or codex")
        base = str(ctx.settings.get("lmstudio_url") or lmstudio.DEFAULT_URL).rstrip("/")
        model = modellist.local_model(base, model or str(ctx.settings.get("lmstudio_model") or ""))
        if not model:
            raise ChakraError("validation_failed", f"no model: the local server at {base} is not answering")
        reply = lmstudio._post(f"{base}/chat/completions", {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "temperature": 0.3}, timeout)
        answer = ((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        u = reply.get("usage") or {}
        used = {"model": model, "total": u.get("total_tokens"), "completion": u.get("completion_tokens"), "prompt": u.get("prompt_tokens")}
    if not answer.strip():
        raise ChakraError("runtime_error", "the model gave no answer")
    reply = Answer(answer)
    reply.used = used
    return reply


def advice(s, name: str) -> dict:
    """A row of the `advice` policy (charter, format, reviewer), edited in Samanvaya."""
    row = next((r for r in policy.rows(studio.studio_db(s), "advice") if r["name"] == name), None)
    if not row:
        raise ChakraError("not_found", f"Samanvaya has no '{name}' advice row (Policy)")
    return row["data"]


def active(s) -> list[dict]:
    return [e for e in studio._rows(s, "virtual_employees") if e["status"] == "active"]


def roles(s) -> dict:
    return {r["id"]: r for r in studio._rows(s, "role_templates")}


def persona(s, e: dict, role: dict) -> str:
    """Who the employee is, as every app defines them, plus the feedback they got: that is how they improve."""
    skills = [t for i in studio._split(role.get("skill_ids", "")) if (t := vfs.read(s, f"skills/{i}.md"))]
    notes = [f"- {f['text']}" for f in studio._rows(s, "feedback") if f["employee_id"] == e["id"] and f["status"] != "dismissed"]
    return "\n\n".join(x for x in (
        f"You are {e['name']}, {role.get('name', '')} of {e['app']}. {role.get('responsibility', '')}", e["goal"], e["backstory"],
        "\n\n".join(skills), "Feedback you have received; apply it:\n" + "\n".join(notes[-10:]) if notes else "", advice(s, "charter")["text"]) if x)


def runtime_of(req: dict, template: dict) -> str:
    listed = [r for r in studio.runtimes_of(template.get("runtimes", "")) if r == "lmstudio" or r in harness.HARNESSES]
    runtime = req.get("harness") or ("lmstudio" if not listed or "lmstudio" in listed else listed[0])
    if runtime != "lmstudio" and runtime not in harness.HARNESSES:
        raise ChakraError("validation_failed", "unknown harness")
    return runtime


def by_role(s, name: str, app: str = "") -> dict | None:
    """An active holder of the role; of the company (app) when one is given."""
    held = roles(s)
    return next((e for e in active(s) if held.get(e["role_template_id"], {}).get("name", "") == name and (not app or e["app"] == app)), None)


def ceo(s) -> dict:
    ceo = by_role(s, "Virtual CEO")
    if not ceo:
        raise ChakraError("validation_failed", "Dhi has no Virtual CEO")
    return ceo


def ask(ctx, s, req: dict, employee: dict, user: str, look: str = "") -> str:
    """One answer from one employee, as who they are."""
    runtime = runtime_of({**req, "harness": req.get("harness") or DEFAULT_HARNESS}, {})
    role = roles(s).get(employee["role_template_id"], {})
    return str(model_answer(ctx, runtime, str(req.get("model") or ""), persona(s, employee, role), user, **({"look": look} if look and runtime == "claude" else {})))
