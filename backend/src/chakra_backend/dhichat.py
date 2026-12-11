"""Chat between a person and anyone in Dhi, like a team messenger: one thread per person, any agent harness, the thread's history in every question.

The person chooses the harness (and model) for each message; the reply comes from the employee they wrote to, in their own persona, and may use only what
Dhi gives it here: the thread, what is waiting on people in the apps and the employee's own role. Nothing is done by a chat reply: a request is stated back
with what needs approval, and approval is a person's own act.
"""
from __future__ import annotations

import time

from . import dhi, dhipeople, dhiwatch, studio
from .errors import ChakraError

KIND = "chat"
HISTORY = 12  # earlier messages the employee sees
RULES = ("You are chatting with a person who runs the company. Answer only from your role and the data below; where the data does not say, say so and say what you would "
         "need. Name the source of each fact. If you are asked to do something, say in a few lines how you would do it and what the person must approve; never say it is done "
         "unless the data says so. Be brief and plain, as in a team chat.")


def _people(s) -> list[dict]:
    roles = dhipeople._roles(s)
    return [{"id": e["id"], "name": e["name"], "role": roles.get(e["role_template_id"], {}).get("name", ""), "section": e["section"], "level": e["level"]}
            for e in studio._rows(s, "virtual_employees") if e["app"] == dhipeople.APP and e["status"] == "active"]


def _order(r: dict) -> int:
    return int(r["id"].split("-")[0][3:])


def _thread(ctx, to_id: str) -> list[dict]:
    return sorted((r for r in dhi.rows(ctx, KIND) if r.get("to_id") == to_id), key=_order)


def people(ctx, req: dict) -> dict:
    """Everyone in Dhi with the last message of the thread, the people you have written to first."""
    dhi.actor_of(ctx, req, human=True)
    last: dict[str, dict] = {}
    for r in dhi.rows(ctx, KIND):
        last[r["to_id"]] = r
    out = [{**p, "last": {"text": last[p["id"]]["text"][:120], "at": last[p["id"]]["at"]} if p["id"] in last else None} for p in _people(studio.studio_ctx(ctx))]
    talked = sorted((p for p in out if p["last"]), key=lambda p: p["last"]["at"], reverse=True)
    rest = sorted((p for p in out if not p["last"]), key=lambda p: (studio.LEVELS.index(p["level"]), p["name"]))  # leaders first
    return {"people": talked + rest}


def messages(ctx, req: dict) -> dict:
    dhi.actor_of(ctx, req, human=True)
    return {"messages": _thread(ctx, str(req.get("toId") or ""))}


def _say(ctx, actor: str, to_id: str, who: str, text: str, **more) -> dict:
    rid = dhi.next_id(ctx, KIND, "CHT")
    row = {"to_id": to_id, "who": who, "text": text[:dhi.MAX_TEXT], "at": time.strftime("%Y-%m-%d %H:%M"), **more}
    return dhi.save(ctx, KIND, f"{rid}-{int(time.time())}", row, actor, "chat")


def send(ctx, req: dict) -> dict:
    """`{toId, text, harness?, model?}`: a person writes to an employee of Dhi and gets the employee's reply, from the harness they chose."""
    actor = dhi.actor_of(ctx, req, human=True)
    text = dhi._text(req, "text", required=True)
    s = studio.studio_ctx(ctx)
    to = studio.active_employee(s, req.get("toId"))
    if to["app"] != dhipeople.APP:
        raise ChakraError("validation_failed", f"{to['name']} is not a Dhi employee")
    runtime = dhipeople._runtime(req, {})
    mine = _say(ctx, actor, to["id"], "person", text, harness=runtime)
    history = "\n".join(f"{'Person' if m['who'] == 'person' else to['name']}: {m['text']}" for m in _thread(ctx, to["id"])[-HISTORY - 1:-1])
    waiting = [f"- {i['what']}: {i['title']} ({i['project']})" for i in dhiwatch.items(ctx)[:8]]
    user = "\n\n".join(x for x in (RULES, "Waiting on people in the apps:\n" + ("\n".join(waiting) or "- nothing"), "The chat so far:\n" + history if history else "", f"Person: {text}") if x)
    try:
        reply = dhi.model_answer(ctx, runtime, str(req.get("model") or ""), dhipeople._persona(s, to, dhipeople._roles(s).get(to["role_template_id"], {})), user)
    except ChakraError as e:
        return {"message": mine, "reply": _say(ctx, "cli", to["id"], "error", f"I could not answer through {runtime}: {e}", harness=runtime)}
    return {"message": mine, "reply": _say(ctx, "cli", to["id"], "employee", reply, harness=runtime)}


COMMANDS = {("dhi", "chat-people"): people, ("dhi", "chat-messages"): messages, ("dhi", "chat-send"): send}
