"""Chat between a person and anyone in Dhi, like a team messenger: one thread per person, any agent harness, the thread's history in every question.

The person chooses the harness (and model) for each message; the reply comes from the employee they wrote to, in their own persona, and may use only what
Dhi gives it here: the thread, what is waiting on people in the apps and the employee's own role. Nothing is done by a chat reply: a request is stated back
with what needs approval, and approval is a person's own act.
"""
from __future__ import annotations

import time

import re
import sys

from . import dhi, dhipeople, dhiwatch, harness, studio
from .agents import DEFAULT_HARNESS
from .errors import ChakraError

KIND = "chat"
HISTORY = 12  # earlier messages the employee sees
APPROVAL_KEY = "approval:"  # the purpose of a message goes in its key, one bot per purpose later
CHAT_KEY = "chat:"
SPACE = "space:operations"  # a group chat: the Operations team; its director answers for it
RULES = ("Never claim a change was made unless the data says so. When you need a person to approve or reject something, end the response with one block in exactly this form, "
         "and wait: a line `APPROVAL: <short title>` then the details in Markdown (what, why, the evidence with its sources, cost and time, what happens if rejected). "
         "The person answers with a button; do not ask them to type yes.")
APPROVAL = re.compile(r"^APPROVAL:[ 	]*(.+)$", re.M)


def _owners(ctx, s) -> list[dict]:
    """The product owners the directors talk to: they sit in the apps, not in Dhi."""
    roles = dhipeople._roles(s)
    return [e for e in studio._rows(s, "virtual_employees") if e["status"] == "active" and e["app"] != dhipeople.APP and e["level"] == "owner"
            and roles.get(e["role_template_id"], {}).get("name", "").endswith("Product Owner")]


def _people(ctx, s) -> list[dict]:
    roles = dhipeople._roles(s)
    own = [e for e in studio._rows(s, "virtual_employees") if e["app"] == dhipeople.APP and e["status"] == "active"] + _owners(ctx, s)
    return [{"id": e["id"], "name": e["name"], "role": roles.get(e["role_template_id"], {}).get("name", ""), "section": e["section"], "level": e["level"]} for e in own]


def _order(r: dict) -> int:
    return int(r["id"].split("-")[0][3:])


def _thread(ctx, to_id: str) -> list[dict]:
    return sorted((r for r in dhi.rows(ctx, KIND) if r.get("to_id") == to_id), key=_order)


def _plain(text: str, limit: int = 120) -> str:
    """The Markdown marks and line breaks of a message left out, cut to `limit`."""
    return " ".join(re.sub(r"[#*`>_|]+", " ", text).split())[:limit]


def people(ctx, req: dict) -> dict:
    """The Operations team space, then everyone in Dhi and the product owners with the last message of the thread, the people you have written to first."""
    dhi.actor_of(ctx, req, human=True)
    last: dict[str, dict] = {}
    for r in dhi.rows(ctx, KIND):
        last[r["to_id"]] = r
    out = [{**p, "last": {"text": _plain(last[p["id"]]["text"]), "at": last[p["id"]]["at"]} if p["id"] in last else None} for p in _people(ctx, studio.studio_ctx(ctx))]
    talked = sorted((p for p in out if p["last"]), key=lambda p: p["last"]["at"], reverse=True)
    rest = sorted((p for p in out if not p["last"]), key=lambda p: (studio.LEVELS.index(p["level"]), p["name"]))  # leaders first
    space = {"id": SPACE, "name": "Operations team", "role": "Group chat", "section": "Operations", "level": "space", "last": None}
    if SPACE in last:
        space["last"] = {"text": _plain(last[SPACE]["text"]), "at": last[SPACE]["at"]}
    return {"people": [space] + talked + rest}


def messages(ctx, req: dict) -> dict:
    dhi.actor_of(ctx, req, human=True)
    return {"messages": _thread(ctx, str(req.get("toId") or ""))}


def _say(ctx, actor: str, to_id: str, who: str, text: str, **more) -> dict:
    rid = dhi.next_id(ctx, KIND, "CHT")
    row = {"to_id": to_id, "who": who, "text": text[:dhi.MAX_TEXT], "at": time.strftime("%Y-%m-%d %H:%M"), **more}
    return dhi.save(ctx, KIND, f"{rid}-{int(time.time())}", row, actor, "chat")


def _who(ctx, s, to_id: str) -> tuple[dict, str]:
    """The employee who answers, and a line about the group if it is one."""
    if to_id != SPACE:
        return studio.active_employee(s, to_id), ""
    ops = [e for e in studio._rows(s, "virtual_employees") if e["app"] == dhipeople.APP and e["section"] == "Operations" and e["status"] == "active"]
    lead = next((e for e in ops if e["level"] == "owner"), None) or (ops[0] if ops else None)
    if not lead:
        raise ChakraError("validation_failed", "the Operations team has no director")
    roles = dhipeople._roles(s)
    return lead, "This is the Operations team's group chat. Team: " + ", ".join(f"{e['name']} ({roles.get(e['role_template_id'], {}).get('name', '')})" for e in ops) + ". You answer for the team."


def _answer(ctx, s, to_id: str, runtime: str, model: str, text: str) -> list[dict]:
    """The employee's reply to the thread's last message; an `APPROVAL:` block in it becomes a card the person answers with a button."""
    if harness.background():  # the message is kept; the answer waits in the notifications
        return []
    if text.strip().lower().startswith("order:"):  # planned and checked here; only Execute on its screen runs it
        from . import orders

        order = orders.plan(ctx, {"text": text.strip()[6:].strip(), "harness": runtime})["order"]
        return [_say(ctx, "Virtual CEO", to_id, "employee", orders.summary(order), by="Dhi CEO")]
    to, group = _who(ctx, s, to_id)
    history = "\n".join(f"{'Person' if m['who'] == 'person' else m.get('from') or to['name']}: {m['text']}" for m in _thread(ctx, to_id)[-HISTORY - 1:-1])
    from . import dhiknow

    everything = to["app"] == dhipeople.APP  # only Dhi's own people see what waits across the apps
    waiting = [f"- {i['what']}: {i['title']} ({i['project']})" for i in dhiwatch.items(ctx)[:8]] if everything else []
    guidance = dhipeople._advice(s, "chat")["text"]
    user = "\n\n".join(x for x in (guidance, RULES, group, "WHAT YOU KNOW\n" + dhiknow.knowledge(ctx, s, to),
                                  "Waiting on people in the apps:\n" + ("\n".join(waiting) or "- nothing") if everything else "", "The chat so far:\n" + history if history else "", f"Person: {text}") if x)
    mark = {"harness": runtime, "from": to["name"]}
    try:
        reply = dhiknow.consult(ctx, s, {"harness": runtime, "model": model}, to, user)
    except ChakraError as e:
        return [_tell(ctx, _say(ctx, "cli", to_id, "error", f"I could not answer through {runtime}: {e}", **mark))]  # the phone hears of a failure too
    found = APPROVAL.search(reply)
    if not found:
        return [_tell(ctx, _say(ctx, "cli", to_id, "employee", reply, **mark))]
    before, title, details = reply[:found.start()].strip(), found.group(1).strip(), reply[found.end():].strip()
    out = [_tell(ctx, _say(ctx, "cli", to_id, "employee", before, **mark))] if before else []
    card = _say(ctx, "cli", to_id, "approval", details or title, title=title[:200], status="pending", **mark)
    try:
        announce(ctx, card)
    except ChakraError as e:  # the card is in the chat; a failed ping must not lose it
        print(f"dhi: approval not announced ({e.code})", file=sys.stderr)
    return out + [card]


def _tell(ctx, row: dict) -> dict:
    """What an employee says in the chat also goes to every linked Telegram chat, as a summary: the phone and the app show the same conversation."""
    try:
        dhi.notify_all(ctx, f"{CHAT_KEY}{row['id']}", dhi.say(ctx, "dhi-chat-message", who=row.get("from", "Your team"), text=_plain(row["text"], 600)))
    except ChakraError as e:  # the message is in the chat; a failed ping must not lose it
        print(f"dhi: message not announced ({e.code})", file=sys.stderr)
    return row


def thread_of(ctx, record_id: str) -> str:
    """The thread (person or group) a chat message belongs to, "" if there is no such message."""
    try:
        return dhi.get(ctx, KIND, record_id)["to_id"]
    except ChakraError:
        return ""


def from_phone(ctx, person: str, text: str, thread: str = "") -> list[dict]:
    """A linked person's Telegram text, put in the thread it answers (or the one they wrote in last) and answered like any chat message, with the harness that thread used."""
    mine = [r for r in sorted(dhi.rows(ctx, KIND), key=_order)]
    last = next((r for r in reversed(mine) if r["who"] != "error" and not r["to_id"].startswith(("rec:", "gap:"))), None)  # proposals and missing documents are discussed in Dhi only
    to_id = thread or (last["to_id"] if last else "")
    if not to_id:
        raise ChakraError("validation_failed", "write to someone in Dhi first, or reply to one of their messages")
    runtime = next((r["harness"] for r in reversed(_thread(ctx, to_id)) if r.get("harness")), DEFAULT_HARNESS)
    if to_id.startswith("rec:"):  # a reply about a proposal joins its discussion
        from . import dhiplan

        return dhiplan.discuss(ctx, person, to_id[4:], text, [], {})
    _say(ctx, person, to_id, "person", text, harness=runtime)
    return _answer(ctx, studio.studio_ctx(ctx), to_id, runtime, "", text)


def announce(ctx, card: dict) -> None:
    """Tell everyone linked that an approval waits, as a summary (the full details stay in Dhi's chat): the Telegram message carries Approve and Reject buttons.
    The `approval:` key is the message's purpose: a bot per purpose later means choosing the token by it, and the card id comes back with the button."""
    brief = _plain(card["text"], 600)
    dhi.notify_all(ctx, f"{APPROVAL_KEY}{card['id']}", dhi.say(ctx, "dhi-chat-approval", who=card.get("from", "Your team"), title=card["title"], brief=brief))


def send(ctx, req: dict) -> dict:
    """`{toId, text, harness?, model?}`: a person writes to an employee (or the Operations group) and gets the reply from the harness they chose."""
    actor = dhi.actor_of(ctx, req, human=True)
    text = dhi._text(req, "text", required=True)
    s = studio.studio_ctx(ctx)
    to_id = str(req.get("toId") or "")
    if to_id != SPACE and to_id not in {p["id"] for p in _people(ctx, s)}:
        raise ChakraError("validation_failed", "that person is not in Dhi or a product owner")
    runtime = dhipeople._runtime({**req, "harness": req.get("harness") or DEFAULT_HARNESS}, {})
    mine = _say(ctx, actor, to_id, "person", text, harness=runtime)
    return {"message": mine, "replies": _answer(ctx, s, to_id, runtime, str(req.get("model") or ""), text)}


def decide(ctx, req: dict) -> dict:
    """`{messageId, decision: approve|reject, note?, harness?, model?}`: the person answers an approval card. The answer is kept on the card and written in the
    thread, and the employee carries on from it. Only a person, and only once per card."""
    actor = dhi.actor_of(ctx, req, human=True)
    return answer_card(ctx, actor, str(req.get("messageId") or ""), str(req.get("decision") or ""), dhi._text(req, "note"), str(req.get("harness") or ""), str(req.get("model") or ""))


def answer_card(ctx, actor: str, card_id: str, verdict: str, note: str, harness: str, model: str) -> dict:
    """The one place an approval is answered, from the chat or from Telegram: once per card, then the employee carries on from the answer."""
    card = dhi.get(ctx, KIND, card_id)
    if card.get("who") != "approval" or card.get("status") != "pending":
        raise ChakraError("validation_failed", "that is not an approval waiting for an answer")
    if verdict not in ("approve", "reject"):
        raise ChakraError("validation_failed", "decision must be approve or reject")
    dhi.save(ctx, KIND, card["id"], {**card, "status": "approved" if verdict == "approve" else "rejected", "note": note, "decided_by": actor, "decided_at": time.strftime("%Y-%m-%d %H:%M")}, actor, f"chat:{verdict}")
    said = f"{'Approved' if verdict == 'approve' else 'Rejected'}: {card['title']}" + (f"\n\n{note}" if note else "")
    mine = _say(ctx, actor, card["to_id"], "person", said, harness=harness or card.get("harness", ""))
    runtime = dhipeople._runtime({"harness": harness or card.get("harness") or DEFAULT_HARNESS}, {})  # the harness the request came through, unless the person chose another
    s = studio.studio_ctx(ctx)
    return {"card": card, "message": mine, "replies": _answer(ctx, s, card["to_id"], runtime, model, said + "\n\nThat is the person's answer to your request. Say plainly what you will do now and what you still need; do not ask for the same approval again.")}


COMMANDS = {("dhi", "chat-people"): people, ("dhi", "chat-messages"): messages, ("dhi", "chat-send"): send, ("dhi", "chat-decide"): decide}
