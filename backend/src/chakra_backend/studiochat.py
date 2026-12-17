"""A person talks with a model, optionally as one AI employee of the app, on the agent harness and model they choose. Nothing is stored."""
from __future__ import annotations

import re

from . import dhi, dhipeople, studio, studioprojects, vfs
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
    system += " This is a conversation: nothing in it is recorded or carried out, so add no `work` block."
    said = "\n\n".join(f"{'Person' if m['role'] == 'user' else 'You'}: {m['text']}" for m in messages)
    harness = studio._t(req, "harness") or "lmstudio"
    answer = dhi.model_answer(ctx, harness, studio._t(req, "model"), system, said)
    answer = re.sub(r"```work\b.*?```", "", answer, flags=re.S).strip() or answer  # a role's skills may still ask for one
    if req.get("projectId"):  # kept with the project it is about, so what was discussed can be read later
        pid = studioprojects._p(ctx, req).id
        name = re.sub(r"[^A-Za-z0-9_-]", "", str(req.get("chatId") or ""))[:40] or "chat"
        sctx = studioprojects._sctx(ctx)
        said = [*messages, {"role": "assistant", "text": answer}]
        vfs.write_json(sctx, f"projects/{pid}/chats/{name}.json", {"with": req.get("employeeId") or "", "harness": harness, "messages": said})
        index = [c for c in vfs.read_json(sctx, f"projects/{pid}/chats/index.json", []) if c["id"] != name]
        vfs.write_json(sctx, f"projects/{pid}/chats/index.json", [{"id": name, "title": messages[0]["text"][:80], "with": req.get("employeeId") or ""}, *index][:50])
    return {"answer": answer}


def chats(ctx, req: dict) -> dict:
    """`{projectId, chatId?}`: the saved conversations of a project, newest first; with `chatId`, that one."""
    pid = studioprojects._p(ctx, req, write=False).id
    sctx = studioprojects._sctx(ctx)
    name = re.sub(r"[^A-Za-z0-9_-]", "", str(req.get("chatId") or ""))[:40]
    if name:
        return {"chat": vfs.read_json(sctx, f"projects/{pid}/chats/{name}.json", {"with": "", "messages": []})}
    return {"items": vfs.read_json(sctx, f"projects/{pid}/chats/index.json", [])}


COMMANDS = {("studio", "chat"): chat, ("studio", "chat-list"): chats}
