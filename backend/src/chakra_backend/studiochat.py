"""A person talks with a model, optionally as one AI employee of the app, on the agent harness and model they choose. Nothing is stored."""
from __future__ import annotations

from . import dhi, dhipeople, studio, studioprojects
from .errors import ChakraError

MAX_TURNS, MAX_TEXT = 40, 8000


def chat(ctx, req: dict) -> dict:
    """`{harness, model?, employeeId?, messages: [{role: user|assistant, text}]}` -> `{answer}`."""
    studioprojects._actor(ctx, req)
    messages = req.get("messages")
    if not isinstance(messages, list) or not 0 < len(messages) <= MAX_TURNS or any(
            not isinstance(m, dict) or m.get("role") not in ("user", "assistant") or not isinstance(m.get("text"), str) or len(m["text"]) > MAX_TEXT for m in messages):
        raise ChakraError("validation_failed", f"a chat is up to {MAX_TURNS} messages of up to {MAX_TEXT} characters")
    system = "Answer the person plainly. Say when you do not know."
    if req.get("employeeId"):
        employee = studio.active_employee(ctx, req["employeeId"])
        if req.get("app") and employee["app"] != req["app"]:
            raise ChakraError("forbidden", "that employee belongs to another app")
        role = studio._get(ctx, "role_templates", employee["role_template_id"], "role template")
        system = dhipeople._persona(ctx, employee, role) + "\n\n" + system
    said = "\n\n".join(f"{'Person' if m['role'] == 'user' else 'You'}: {m['text']}" for m in messages)
    harness = studio._t(req, "harness") or "lmstudio"
    return {"answer": dhi.model_answer(ctx, harness, studio._t(req, "model"), system, said)}


COMMANDS = {("studio", "chat"): chat}
