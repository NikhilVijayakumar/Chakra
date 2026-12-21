"""The director's chat: with the Dhi CEO only, who calls in other employees by name; one thread for general talk, and one for each item under review.

The person chooses the harness (and model) for each message. Nothing is done by a chat reply: a request for approval is a card the person answers,
and agreed work is a card the director adds to the order queue or rejects.
"""
from __future__ import annotations

import time

import re
import sys

from . import dhi, dhipeople, dhiwatch, harness, harnessdefaults, studio
from .agents import DEFAULT_HARNESS
from .errors import ChakraError

KIND = "chat"
HISTORY = 12  # earlier messages the employee sees
APPROVAL_KEY = "approval:"  # the purpose of a message goes in its key, one bot per purpose later
CHAT_KEY = "chat:"
TEAM = 3  # how many the CEO may bring into one answer
RELEASE_TEAM = 6  # a release meeting needs the product owner, project manager, market, publishing, audience and marketing
RULES = ("Never claim a change was made unless the data says so. When you need a person to approve or reject something, end the response with one block in exactly this form, "
         "and wait: a line `APPROVAL: <short title>` then the details in Markdown (what, why, the evidence with its sources, cost and time, what happens if rejected). "
         "The person answers with a button; do not ask them to type yes.")
APPROVAL = re.compile(r"^APPROVAL:[ \t]*(.+)$", re.M)
ORDER = re.compile(r"^ORDER:[ \t]*(.+)$", re.M)
ASK = re.compile(r"^ASK:[ \t]*(.+)$", re.M)
PUBLISH = re.compile(r"^(PRIORITY|PRODUCT|RELEASE):[ \t]*(.+)$", re.M)
PUBLISH_RULES = ("This conversation is about publishing. There is no default priority: it follows market demand and the director's vision. Products are those agreed here "
                 "and those the teams made in their apps. A missing product is discussed with its product owner before it is listed. A release date is discussed with the "
                 "product owner, the project manager, and the marketing and publishing people. Only once the director agrees, end with lines, one per thing, using division names "
                 "exactly as listed: `PRIORITY: <division>; <division>` (the whole order, highest first), `PRODUCT: <title> | <division>`, "
                 "`RELEASE: <title> | <division> | initial, estimated or actual | <YYYY-MM-DD>`.")
CEO_RULES = ("You are the only one the director talks with. When someone on the team knows better, bring them in: end with a line `ASK: <names, from the team list, comma separated>` "
             "and they answer in this conversation. When the director wants work done while they are away, discuss it until it is clear what is to be done; only once it is agreed, "
             "end with a line `ORDER: <short title>` followed by exactly what is to be done. Never put publishing in an order.")


def _owners(ctx, s) -> list[dict]:
    """The product owners the directors talk to: they sit in the apps, not in Dhi."""
    roles = dhipeople._roles(s)
    return [e for e in studio._rows(s, "virtual_employees") if e["status"] == "active" and e["app"] != dhipeople.APP and e["level"] == "owner"
            and roles.get(e["role_template_id"], {}).get("name", "").endswith("Product Owner")]


def _order(r: dict) -> int:
    return int(r["id"].split("-")[0][3:])


def _thread(ctx, to_id: str) -> list[dict]:
    return sorted((r for r in dhi.rows(ctx, KIND) if r.get("to_id") == to_id), key=_order)


def _plain(text: str, limit: int = 120) -> str:
    """The Markdown marks and line breaks of a message left out, cut to `limit`."""
    return " ".join(re.sub(r"[#*`>_|]+", " ", text).split())[:limit]


def people(ctx, req: dict) -> dict:
    """Whom the director talks with: the CEO."""
    dhi.actor_of(ctx, req, human=True)
    ceo = _ceo(studio.studio_ctx(ctx))
    return {"people": [{"id": ceo["id"], "name": ceo["name"], "role": "Virtual CEO", "section": ceo["section"], "level": ceo["level"], "last": None}]}


def _ceo(s) -> dict:
    from . import agents

    return agents.ceo(s)


def messages(ctx, req: dict) -> dict:
    dhi.actor_of(ctx, req, human=True)
    return {"messages": _thread(ctx, str(req.get("toId") or ""))}


def _say(ctx, actor: str, to_id: str, who: str, text: str, **more) -> dict:
    rid = dhi.next_id(ctx, KIND, "CHT")
    row = {"to_id": to_id, "who": who, "text": text[:dhi.MAX_TEXT], "at": time.strftime("%Y-%m-%d %H:%M"), **more}
    return dhi.save(ctx, KIND, f"{rid}-{int(time.time())}", row, actor, "chat")


def _subject(ctx, s, to_id: str) -> str:
    """For a thread about a review (`review:<project>:<task>`): what is being reviewed. For publishing: what is listed now."""
    if to_id == "publishing":
        from . import dhipublish

        units = dhipublish.view(ctx)
        ranked = "; ".join(u["name"] for u in units if u["rank"]) or "not set"
        listed = "\n".join(f"- {p['name']} | {u['name']} | {p['done']}/{p['total']} tasks | initial {p['initial'] or '-'}, estimated {p['estimated'] or '-'}, actual {p['actual'] or '-'}"
                           for u in units for p in u["products"])
        return f"Divisions that publish: {', '.join(u['name'] for u in units)}\nPriority now: {ranked}\nProducts listed:\n{listed or '- none'}"
    if not to_id.startswith("review:"):
        return ""
    from . import dhiapproval, dhireview, orders

    _, pid, tid = to_id.split(":", 2)
    task = next((t for t in orders._tasks(s, pid) if t["id"] == tid), None)
    if not task:  # a workflow waiting to start has no task yet
        item = next((i for i in dhiapproval.waiting(ctx) + dhireview.waiting(ctx) if i["projectId"] == pid and i["taskId"] == tid), {})
        return f"The director is reviewing this: {item.get('title', 'a request')}\n{item.get('objective', '')}"
    work = orders._deliverables(s, pid, [d for d in str(task.get("depends_on") or "").split(";") if d])
    return f"The director is reviewing this: {task['title']}\n{task.get('objective', '')}\n\nThe work to judge:\n{work[:20_000] or 'nothing written'}"


def _reply(ctx, s, to_id: str, employee: dict, runtime: str, model: str, extra: str, text: str) -> str:
    """One employee's answer to the thread's last message, or "" after the failure was said in the thread."""
    from . import dhiknow

    history = "\n".join(f"{'Director' if m['who'] == 'person' else m.get('from', '')}: {m['text']}" for m in _thread(ctx, to_id)[-HISTORY - 1:])
    user = "\n\n".join(x for x in (dhipeople._advice(s, "chat")["text"], extra, "WHAT YOU KNOW\n" + dhiknow.knowledge(ctx, s, employee),
                                   _subject(ctx, s, to_id), "The chat so far:\n" + history, f"The director's last message: {text}") if x)
    try:
        return dhiknow.consult(ctx, s, {"harness": runtime, "model": model}, employee, user)
    except ChakraError as e:
        _tell(ctx, _say(ctx, "cli", to_id, "error", f"{employee['name']} could not answer through {runtime}: {e}", harness=runtime))
        return ""


def _answer(ctx, s, to_id: str, runtime: str, model: str, text: str) -> list[dict]:
    """The CEO's reply, then those the CEO called in. An `APPROVAL:` or `ORDER:` block becomes a card the director answers."""
    if harness.background():  # the message is kept; the answer waits in the notifications
        return []
    ceo = _ceo(s)
    roles = dhipeople._roles(s)
    team = {e["name"]: e for e in _owners(ctx, s) + [e for e in studio._rows(s, "virtual_employees") if e["app"] == dhipeople.APP and e["status"] == "active" and e["id"] != ceo["id"]]}
    publishing = to_id == "publishing"
    if publishing:  # NaradaSutra holds the market and publishing knowledge
        team |= {e["name"]: e for e in studio._rows(s, "virtual_employees") if e["app"] == "naradasutra" and e["status"] == "active" and e["level"] in ("owner", "director")}
    divisions = {d["id"]: d["name"] for d in studio._rows(s, "divisions")}
    listed = "Team you may bring in: " + "; ".join(
        f"{n} ({roles.get(e['role_template_id'], {}).get('name', '')}{', ' + divisions[e['division_id']] if publishing and e.get('division_id') in divisions else ''})" for n, e in team.items())
    waiting = "Waiting on people in the apps:\n" + ("\n".join(f"- {i['what']}: {i['title']} ({i['project']})" for i in dhiwatch.items(ctx)[:8]) or "- nothing")
    reply = _reply(ctx, s, to_id, ceo, runtime, model, "\n\n".join((RULES, CEO_RULES, *([PUBLISH_RULES] if publishing else []), listed, waiting)), text)
    if not reply:
        return []
    mark = {"harness": runtime, "from": ceo["name"]}
    asked, order, approval = ASK.search(reply), ORDER.search(reply), APPROVAL.search(reply)
    said = ASK.sub("", reply[: min(m.start() for m in (order, approval) if m)] if (order or approval) else reply)
    said = (PUBLISH.sub("", said) if publishing else said).strip()
    out = [_tell(ctx, _say(ctx, "cli", to_id, "employee", said, **mark))] if said else []
    if asked:
        for name in [n.strip() for n in asked.group(1).split(",") if n.strip() in team][:RELEASE_TEAM if publishing else TEAM]:
            answer = _reply(ctx, s, to_id, team[name], runtime, model, "The CEO brought you into this conversation. Answer what concerns your role, briefly.", text)
            if answer:
                out.append(_tell(ctx, _say(ctx, "cli", to_id, "employee", answer, harness=runtime, **{"from": name})))
    for m in PUBLISH.finditer(reply) if publishing else ():
        word, parts = m.group(1), [x.strip() for x in m.group(2).split("|")]
        if word == "PRIORITY":
            names = [n.strip() for n in m.group(2).split(";") if n.strip()]
            title, button, action = "Priority", "Set priority", {"kind": "priority", "order": names}
            body = "\n".join(f"{i + 1}. {n}" for i, n in enumerate(names))
        elif word == "PRODUCT" and len(parts) == 2:
            title, button, action = parts[0], "Add product", {"kind": "product", "name": parts[0], "division": parts[1]}
            body = parts[1]
        elif word == "RELEASE" and len(parts) == 4:
            title, button, action = parts[0], "Set release date", {"kind": "release", "name": parts[0], "division": parts[1], "which": parts[2].lower(), "date": parts[3]}
            body = f"{parts[1]}: {parts[2]} release date {parts[3]}"
        else:
            continue
        out.append(_say(ctx, "cli", to_id, "publish", body, title=title[:200], status="pending", button=button, action=action, **mark))
    if order:
        from . import orders

        try:
            planned = orders.draft(ctx, s, runtime, f"{order.group(1).strip()}\n{reply[order.end():].strip()}")
        except ChakraError as e:
            return out + [_say(ctx, "cli", to_id, "error", str(e), **mark)]
        lines = "\n".join(f"{i + 1}. {x['title']}: {x['workflow']}, {x['division']}" + (f" (after {', '.join(str(a + 1) for a in x['after'])})" if x["after"] else "")
                          + (f" - **cannot run:** {'; '.join(x['problems'])}" if x["problems"] else "") for i, x in enumerate(planned["items"]))
        ok = bool(planned["items"]) and not any(x["problems"] for x in planned["items"])
        out.append(_say(ctx, "cli", to_id, "order", f"{lines}\n\n{planned['notes']}".strip(), title=order.group(1).strip()[:200], status="pending",
                        items=planned["items"], notes=planned["notes"], ok=ok, **mark))
    elif approval:
        card = _say(ctx, "cli", to_id, "approval", reply[approval.end():].strip() or approval.group(1).strip(), title=approval.group(1).strip()[:200], status="pending", **mark)
        try:
            announce(ctx, card)
        except ChakraError as e:  # the card is in the chat; a failed ping must not lose it
            print(f"dhi: approval not announced ({e.code})", file=sys.stderr)
        out.append(card)
    return out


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
    last = next((r for r in reversed(mine) if r["who"] != "error" and not r["to_id"].startswith(("rec:", "gap:", "review:", "publishing"))), None)  # those are discussed in Dhi only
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
    if to_id not in (_ceo(s)["id"], "publishing") and not to_id.startswith("review:"):
        raise ChakraError("validation_failed", "you talk with the CEO; the CEO brings the others in")
    own = harnessdefaults.get(s)["chat"]
    runtime = dhipeople._runtime({**req, "harness": req.get("harness") or own["harness"] or DEFAULT_HARNESS}, {})  # the person's choice, else the app-wide chat choice, else the old default
    mine = _say(ctx, actor, to_id, "person", text, harness=runtime)
    return {"message": mine, "replies": _answer(ctx, s, to_id, runtime, str(req.get("model") or (own["model"] if not req.get("harness") else "")), text)}


def decide(ctx, req: dict) -> dict:
    """`{messageId, decision: approve|reject, note?, harness?, model?}`: the person answers an approval card. The answer is kept on the card and written in the
    thread, and the employee carries on from it. Only a person, and only once per card."""
    actor = dhi.actor_of(ctx, req, human=True)
    card = dhi.get(ctx, KIND, str(req.get("messageId") or ""))
    if card.get("who") == "publish":
        return _publish_card(ctx, actor, card, str(req.get("decision") or ""))
    if card.get("who") == "order":
        return _order_card(ctx, actor, card, str(req.get("decision") or ""))
    return answer_card(ctx, actor, str(req.get("messageId") or ""), str(req.get("decision") or ""), dhi._text(req, "note"), str(req.get("harness") or ""), str(req.get("model") or ""))


def _order_card(ctx, actor: str, card: dict, verdict: str) -> dict:
    """"Add to orders" or "Reject" on what was agreed; once per card."""
    from . import dhiapproval, orders

    if card.get("status") != "pending" or verdict not in ("approve", "reject"):
        raise ChakraError("validation_failed", "that order was already answered")
    if not dhiapproval.is_director(ctx, actor):
        raise ChakraError("forbidden", "a director decides this")
    if verdict == "approve":
        orders.add(ctx, actor, card["title"], card["items"], card.get("notes", ""), card.get("harness", DEFAULT_HARNESS))
    dhi.save(ctx, KIND, card["id"], {**card, "status": "approved" if verdict == "approve" else "rejected", "decided_by": actor}, actor, f"order-card:{verdict}")
    return {"card": card}


def _publish_card(ctx, actor: str, card: dict, verdict: str) -> dict:
    """Priority, product or release date agreed in the publishing chat: saved only when confirmed, once."""
    from . import dhiapproval, dhipublish

    if card.get("status") != "pending" or verdict not in ("approve", "reject"):
        raise ChakraError("validation_failed", "that was already answered")
    if not dhiapproval.is_director(ctx, actor):
        raise ChakraError("forbidden", "a director decides this")
    if verdict == "approve":
        dhipublish.apply(ctx, actor, card["action"])
    dhi.save(ctx, KIND, card["id"], {**card, "status": "approved" if verdict == "approve" else "rejected", "decided_by": actor}, actor, f"publish-card:{verdict}")
    return {"card": card}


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
