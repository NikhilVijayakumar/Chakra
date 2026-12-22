"""Dhi notifies people on Telegram, and by mail those who ask, and runs the monitoring schedules. It is not a chat: what a person has to say is said in Dhi.

Three things are read from Telegram: the one-time code that links a private chat, the Approve or Reject button of an approval message (summary only; the
details stay in Dhi's chat), and the planned hours of the week (`/hours 6`, or a bare number answering Sunday's question) from a linked private chat, kept for that person only. `dhi tick` does one round; `dhi bot` repeats it until stopped.
The bot token is a secret: no error message carries the request address.
"""
from __future__ import annotations

import json
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

from . import commandapproval, dhi, dhichat, dhiexternal, dhipeople, dhireview, dhiretry, dhiwatch, net, notices, studio
from .errors import ChakraError

CODE_TTL = 3600
MAX_TRIES = 5
PERIOD_DAYS = {"daily": 1, "weekly": 7, "monthly": 30, "quarterly": 91, "annually": 365}  # ponytail: fixed periods, not calendar dates
REMIND_DAYS = 14
HOURS_KEY = "hours:"  # hours:<week>:<1|2>:<person>: Sunday's question, asked once and repeated once in the evening
MAX_WEEK_HOURS = 168
HOURS_TEXT = re.compile(r"(/hours\s+)?(\d+(?:\.\d+)?)")


def week_of(day: date) -> str:
    """The Sunday that starts the week (Sunday to Saturday)."""
    return (day - timedelta(days=(day.weekday() + 1) % 7)).isoformat()


def set_hours(ctx, person: str, hours: float, channel: str) -> tuple[str, str]:
    """Record this week's planned hours for `person` (an employee id), the one the channel identified: never someone named in the text."""
    name = dhi.employees(ctx).get(person)
    if not name:
        raise ChakraError("forbidden", "an active company employee is required")
    if not 0 <= hours <= MAX_WEEK_HOURS:
        raise ChakraError("validation_failed", f"hours must be between 0 and {MAX_WEEK_HOURS}")
    week = week_of(datetime.fromtimestamp(ctx.now()).date())
    old = next((r for r in dhi.rows(ctx, "capacity") if r.get("person") == name and r.get("week") == week), None)
    rid = old["id"] if old else dhi.next_id(ctx, "capacity", "CAP")
    dhi.save(ctx, "capacity", rid, {"commitments": "", "skills": "", **(old or {}), "person": name, "week": week, "hours": hours}, person, f"hours via {channel}")
    return name, week


def _missing_hours(ctx, week: str) -> list[tuple[str, str]]:
    have = {r.get("person") for r in dhi.rows(ctx, "capacity") if r.get("week") == week}
    linked = dhi.linked(ctx)
    return [(person, name) for person, name in sorted(dhi.employees(ctx).items()) if person in linked and name not in have]


def _send_hours(ctx, today: date, slot: int) -> None:
    week = week_of(today)
    end = (today + timedelta(days=6)).isoformat()
    for person, name in _missing_hours(ctx, week):
        text = dhi.say(ctx, "dhi-hours-ask", name=name, week=week, end=end)
        dhi.notify(ctx, person, text if slot == 1 else dhi.say(ctx, "dhi-hours-reminder", text=text), f"{HOURS_KEY}{week}:{slot}:{person}")


def _ext(ctx, token: str, chat: dict, text: str) -> bool:
    """`/ext` and its questions, and `none` to Sunday's question about work outside our tools; for a linked private chat only."""
    row = dhi.db(ctx).execute("SELECT person FROM links WHERE chat_id=?", (str(chat["id"]),)).fetchone()
    if not row:
        return False  # a stranger's /ext is not read
    if text.strip().lower() == "none" and dhi.db(ctx).execute("SELECT 1 FROM outbox WHERE key LIKE ?", (f"{HOURS_KEY}%:{row['person']}",)).fetchone():
        api(token, "sendMessage", {"chat_id": str(chat["id"]), "text": dhi.say(ctx, "dhi-ext-none")})
        return True
    return dhiexternal.chat(ctx, api, token, str(chat["id"]), row["person"], text)


def _hours(ctx, token: str, chat: dict, text: str) -> bool:
    """`/hours 6`, or a bare number while Sunday's question is open, from the private chat of a linked person. True when the text was for this."""
    m = HOURS_TEXT.fullmatch(text.strip())
    if not m:
        return False
    c, chat_id = dhi.db(ctx), str(chat["id"])
    row = c.execute("SELECT person FROM links WHERE chat_id=?", (chat_id,)).fetchone()
    if not row:
        return True  # a stranger gets no answer
    week = week_of(datetime.fromtimestamp(ctx.now()).date())
    if not m.group(1) and not c.execute("SELECT 1 FROM outbox WHERE key LIKE ?", (f"{HOURS_KEY}{week}:_:{row['person']}",)).fetchone():
        return False  # a bare number with no question open is a chat message
    try:
        name, week = set_hours(ctx, row["person"], float(m.group(2)), "telegram")
        said = dhi.say(ctx, "dhi-hours-recorded", hours=f"{float(m.group(2)):g}", name=name, week=week)
    except ChakraError as e:
        said = dhi.say(ctx, "dhi-not-recorded", why=e.message)
    api(token, "sendMessage", {"chat_id": chat_id, "text": said})
    return True


def api(token: str, method: str, body: dict, timeout: float = 30) -> list | dict:
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())["result"]
    except urllib.error.HTTPError as e:
        raise ChakraError("telegram_unavailable", f"Telegram {method} failed ({e.code})") from None
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        raise ChakraError("telegram_unavailable", f"Telegram {method} failed ({type(e).__name__})") from None


def _token(ctx) -> str:
    token = ctx.settings.get("telegram_bot_token")
    if not token:
        raise ChakraError("telegram_unavailable", "telegram_bot_token is not set")
    return token


def _ready(ctx) -> str:
    """The bot token, or "" when only mail is used."""
    return ctx.settings.get("telegram_bot_token") or ("" if dhi.mailed(ctx) else _token(ctx))


def settings_save(ctx, req: dict) -> dict:
    """`{token?, workbooks?}`: a person only. The token is stored, never returned."""
    actor = dhi.actor_of(ctx, req, human=True)
    if req.get("token"):
        ctx.settings.set("telegram_bot_token", str(req["token"]).strip())
    if "workbooks" in req:
        if not isinstance(req["workbooks"], dict):
            raise ChakraError("validation_failed", "workbooks must be an object")
        ctx.settings.set("dhi_workbooks", req["workbooks"])
    dhi.log(ctx, actor, "settings", "telegram" if req.get("token") else "workbooks")
    dhi.db(ctx).commit()
    return telegram_status(ctx, req)


def telegram_status(ctx, req: dict) -> dict:
    actor = dhi.actor_of(ctx, req)
    c = dhi.db(ctx)
    people = dhi.employees(ctx)
    return {"mail": actor in dhi.mailed(ctx), "tokenSet": bool(ctx.settings.get("telegram_bot_token")), "workbooks": ctx.settings.get("dhi_workbooks") or {},
            "linked": [{"id": r["person"], "name": people.get(r["person"], r["person"])} for r in c.execute("SELECT person FROM links WHERE chat_id IS NOT NULL AND person=?", (actor,))],
            "pending": c.execute("SELECT COUNT(*) FROM outbox WHERE status='pending'").fetchone()[0]}


def _own(req: dict, actor: str) -> str:
    if req.get("personId") not in (None, "", actor):
        raise ChakraError("forbidden", "each person links their own Telegram")
    return actor


def link(ctx, req: dict) -> dict:
    """A one-time code the signed-in person sends to the bot as `/start CODE`, to get their notifications there."""
    actor = dhi.actor_of(ctx, req, human=True)
    person = _own(req, actor)
    code = secrets.token_hex(4)
    c = dhi.db(ctx)
    c.execute("INSERT INTO links (person, code, code_expires) VALUES (?,?,?) ON CONFLICT(person) DO UPDATE SET code=excluded.code, code_expires=excluded.code_expires",
              (person, code, ctx.now() + CODE_TTL))
    dhi.log(ctx, actor, "telegram-link", person)
    c.commit()
    return {"code": code, "expiresInSeconds": CODE_TTL}


def unlink(ctx, req: dict) -> dict:
    actor = dhi.actor_of(ctx, req, human=True)
    dhi.db(ctx).execute("DELETE FROM links WHERE person=?", (_own(req, actor),))
    dhi.log(ctx, actor, "telegram-unlink", actor)
    dhi.db(ctx).commit()
    return {"unlinked": True}


def mail_prefer(ctx, req: dict) -> dict:
    """`{on}`: the signed-in person wants (or no longer wants) their notifications by mail too, at their company address."""
    actor = dhi.actor_of(ctx, req, human=True)
    c = dhi.db(ctx)
    if req.get("on") is True:
        c.execute("INSERT OR REPLACE INTO kv VALUES (?, '1')", (dhi.MAIL + actor,))
    else:
        c.execute("DELETE FROM kv WHERE k=?", (dhi.MAIL + actor,))
    dhi.log(ctx, actor, "mail-notifications", "on" if req.get("on") is True else "off")
    c.commit()
    return telegram_status(ctx, req)


def send(ctx, req: dict) -> dict:
    """`{text, personId?}`: queue a notification for yourself (`personId`), or for everyone linked."""
    actor = dhi.actor_of(ctx, req)
    text = dhi._text(req, "text", required=True)
    scope = [c] if (c := dhi.company_of(ctx, req, actor)) else []
    if req.get("personId"):
        dhi.notify(ctx, _own(req, actor) if req.get("appId") else str(req["personId"]), text, scope=scope)
    elif not dhi.notify_all(ctx, f"send:{ctx.now()}", text, scope):
        raise ChakraError("validation_failed", "nobody has linked Telegram or asked for mail yet")
    dhi.log(ctx, actor, "send", str(req.get("personId") or "all"), text)
    dhi.db(ctx).commit()
    return {"queued": True}


def message_list(ctx, req: dict) -> dict:
    """The notifications sent, newest first."""
    dhi.actor_of(ctx, req)
    got = [{"at": r["at"], "person": r["person"].removeprefix(dhi.MAIL), "channel": "mail" if r["person"].startswith(dhi.MAIL) else "telegram",
            "text": r["text"], "status": r["status"]} for r in dhi.db(ctx).execute("SELECT * FROM outbox ORDER BY at DESC LIMIT 100")]
    return {"messages": got}


# ---- linking: the only thing read from Telegram
def _tap(ctx, token: str, tap: dict) -> None:
    """A button on an approval message. Only the private chat linked to a person answers for them, once per card; anything else is ignored."""
    msg, data = tap.get("message") or {}, str(tap.get("data") or "")
    chat_id = str((msg.get("chat") or {}).get("id") or "")
    row = dhi.db(ctx).execute("SELECT person FROM links WHERE chat_id=?", (chat_id,)).fetchone() if chat_id and (msg.get("chat") or {}).get("type") == "private" else None
    verdict, _, card_id = data.partition(":")
    if row and verdict in ("va", "vr"):
        return _decided(ctx, token, chat_id, tap, row["person"], card_id, "approve" if verdict == "va" else "reject")
    if row and verdict in ("ca", "cr"):
        try:
            done = dhi.decide_as(ctx, row["person"], card_id, "approved" if verdict == "ca" else "rejected", "from Telegram")
            dhi.db(ctx).commit()
            said = f"{done['status'].title()}: {done['title']}"
        except ChakraError as e:
            said = f"Not done: {e.message}"
        api(token, "answerCallbackQuery", {"callback_query_id": tap.get("id"), "text": said[:190]})
        return api(token, "editMessageText", {"chat_id": chat_id, "message_id": msg.get("message_id"), "text": f"{msg.get('text', '')}\n\n{said}"})
    if row and verdict in ("xa", "xr"):
        try:
            done = commandapproval.decide_by(ctx, row["person"], card_id, "approve" if verdict == "xa" else "reject")
            said = f"{done['status'].title()}: chakra ask {' '.join(done['command'].split()[2:] if done['command'].startswith('chakra ask') else done['command'].split())}"
        except ChakraError as e:
            said = "Already decided." if "nothing is waiting" in e.message else f"Not done: {e.message}"
        api(token, "answerCallbackQuery", {"callback_query_id": tap.get("id"), "text": said[:190]})
        return api(token, "editMessageText", {"chat_id": chat_id, "message_id": msg.get("message_id"), "text": f"{msg.get('text', '')}\n\n{said}"})
    if row and verdict in ("sa", "sr"):
        return _start(ctx, token, chat_id, tap, row["person"], card_id, "approve" if verdict == "sa" else "reject")
    if row and verdict in ("r", "h", "m", "g"):
        return _fix(ctx, token, chat_id, tap, data, row["person"])
    if not row or verdict not in ("approve", "reject") or not card_id:
        return
    try:
        done = dhichat.answer_card(ctx, row["person"], card_id, verdict, "", "", "")
        said = ("Approved" if verdict == "approve" else "Rejected") + ": " + done["card"]["title"]
    except ChakraError as e:
        said = "Already answered." if "waiting for an answer" in e.message else f"Not done: {e.message}"
    api(token, "answerCallbackQuery", {"callback_query_id": tap.get("id"), "text": said[:190]})
    api(token, "editMessageText", {"chat_id": chat_id, "message_id": msg.get("message_id"), "text": f"{msg.get('text', '')}\n\n{said}"})


def _decided(ctx, token: str, chat_id: str, tap: dict, person: str, ref: str, decision: str) -> None:
    """Approve or Reject on an owner-review message: the linked chat is the person, once per task."""
    pid, _, tid = ref.partition(":")
    try:
        done = dhireview.decide_by(ctx, person, pid, tid, decision)
        said = dhi.say(ctx, "dhi-review-decided", verdict="Approved" if decision == "approve" else "Rejected", title=done["title"], project=done["project"])
    except ChakraError as e:
        said = "Already decided." if "nothing is waiting" in e.message else f"Not done: {e.message}"
    msg = tap.get("message") or {}
    api(token, "answerCallbackQuery", {"callback_query_id": tap.get("id"), "text": said[:190]})
    api(token, "editMessageText", {"chat_id": chat_id, "message_id": msg.get("message_id"), "text": f"{msg.get('text', '')}\n\n{said}"})


def _start(ctx, token: str, chat_id: str, tap: dict, person: str, rid: str, decision: str) -> None:
    """Approve or Reject a workflow start: the linked director, for this once. The running service then starts it."""
    from . import dhiapproval

    try:
        done = dhiapproval.decide(ctx, person, rid, decision, "ask_every_time", "from Telegram")
        said = f"{'Approved' if decision == 'approve' else 'Rejected'}: {done['title']}"
    except ChakraError as e:
        said = "Already decided." if "nothing is waiting" in e.message else f"Not done: {e.message}"
    msg = tap.get("message") or {}
    api(token, "answerCallbackQuery", {"callback_query_id": tap.get("id"), "text": said[:190]})
    api(token, "editMessageText", {"chat_id": chat_id, "message_id": msg.get("message_id"), "text": f"{msg.get('text', '')}\n\n{said}"})


def _fix(ctx, token: str, chat_id: str, tap: dict, data: str, actor: str) -> None:
    """The retry buttons on a blocked-task message: retry as before, or choose another harness, then a model."""
    kind, *a = data.split(":")
    api(token, "answerCallbackQuery", {"callback_query_id": tap.get("id"), "text": "Working on it" if kind in ("r", "g") else ""})
    try:
        from . import dhiapproval, dhiproduct, dhirun

        project_id = a[0]
        advisory = [r for r in dhi.rows(ctx, dhirun.KIND) if r["project_id"] == project_id and r["status"] == "running"]
        product = dhiproduct.approved_project(studio.studio_ctx(ctx), project_id)
        scopes = [r["scope"] for r in advisory] + ([json.loads(product["request"])["scope"]] if product else [])
        if scopes:
            if not dhiapproval.is_director(ctx, actor) or any(not set(scope) <= dhi.allowed(ctx, actor) for scope in scopes):
                raise ChakraError("forbidden", "A director with access to the project must authorize this retry.")
            if kind != "r":
                raise ChakraError("forbidden", "Retry with the authorized harness, or request approval for the changed scope in Dhi.")
        if advisory:
            tasks = dhiretry.blocked(studio.studio_ctx(ctx), project_id)
            runs = [r for r in advisory if any(t["id"] in r["tasks"].values() for t in tasks)]
            for run in runs:
                dhirun.advance(ctx, run["id"], {})
            text = dhiretry._report(studio.studio_ctx(ctx), project_id, tasks) if tasks else "Nothing is blocked there any more."
            api(token, "sendMessage", {"chat_id": chat_id, "text": text})
            return
        if kind in ("h", "m"):
            text, keys = dhiretry.harness_menu(ctx, a[0]) if kind == "h" else dhiretry.model_menu(ctx, a[0], int(a[1]))
            api(token, "sendMessage", {"chat_id": chat_id, "text": text if keys else "No harness is available right now.", "reply_markup": {"inline_keyboard": keys}})
            return
        text = dhiretry.retry(ctx, a[0]) if kind == "r" else dhiretry.go(ctx, a[0], int(a[1]), int(a[2]))
    except (ChakraError, IndexError, ValueError) as e:
        text = f"Not done: {getattr(e, 'message', 'that choice is no longer available')}"
    api(token, "sendMessage", {"chat_id": chat_id, "text": text})


def _talk(ctx, token: str, msg: dict) -> None:
    """Plain text from the private chat of a linked person is their message in the Dhi chat: to the thread of the message they replied to, else the one they
    wrote in last. The answer comes back to the phone and shows in the app. A stranger's text is ignored."""
    c, chat_id = dhi.db(ctx), str(msg["chat"]["id"])
    row = c.execute("SELECT person FROM links WHERE chat_id=?", (chat_id,)).fetchone()
    if not row:
        return
    replied = (msg.get("reply_to_message") or {}).get("message_id")
    mapped = c.execute("SELECT v FROM kv WHERE k=?", (f"tg:{chat_id}:{replied}",)).fetchone() if replied else None
    try:
        dhichat.from_phone(ctx, row["person"], msg["text"][:4000], mapped["v"] if mapped else "")
    except ChakraError as e:
        api(token, "sendMessage", {"chat_id": chat_id, "text": e.message})


def _receive(ctx, token: str, update: dict) -> None:
    if update.get("callback_query"):
        return _tap(ctx, token, update["callback_query"])
    msg = update.get("message") or {}
    chat, text = msg.get("chat") or {}, msg.get("text") or ""
    if chat.get("type") == "private" and _ext(ctx, token, chat, text):
        return
    if chat.get("type") == "private" and _hours(ctx, token, chat, text):
        return
    if chat.get("type") == "private" and text and not text.startswith("/"):
        return _talk(ctx, token, msg)
    if chat.get("type") != "private" or not text.startswith("/start"):
        return  # nothing else is read, kept or answered
    c, chat_id, code = dhi.db(ctx), str(chat["id"]), text[6:].strip()
    row = c.execute("SELECT person FROM links WHERE code=? AND code_expires>?", (code, ctx.now())).fetchone() if code else None
    if row:
        c.execute("UPDATE links SET chat_id=NULL WHERE chat_id=?", (chat_id,))
        c.execute("UPDATE links SET chat_id=?, code=NULL WHERE person=?", (chat_id, row["person"]))
        dhi.log(ctx, row["person"], "telegram-linked", row["person"])
        c.commit()
        api(token, "sendMessage", {"chat_id": chat_id, "text": dhi.say(ctx, "dhi-linked")})


# ---- the round
def _poll(ctx, token: str, wait: int) -> int:
    c = dhi.db(ctx)
    row = c.execute("SELECT v FROM kv WHERE k='offset'").fetchone()
    updates = api(token, "getUpdates", {"offset": int(row["v"]) if row else 0, "timeout": wait, "allowed_updates": ["message", "callback_query"]}, wait + 30)
    for u in updates:
        try:
            _receive(ctx, token, u)
        except ChakraError as e:
            print(f"dhi: update not handled ({e.code})", file=sys.stderr)
        c.execute("INSERT INTO kv VALUES ('offset', ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (str(u["update_id"] + 1),))
        c.commit()
    return len(updates)


def _flush(ctx, token: str) -> int:
    c, sent = dhi.db(ctx), 0
    active = {r["id"]: str(r["email"]).strip() for r in studio._rows(ctx, "employees") if str(r["status"]).strip().lower() == "active"}
    chats = {r["person"]: r["chat_id"] for r in c.execute("SELECT person, chat_id FROM links WHERE chat_id IS NOT NULL")}
    for m in c.execute("SELECT n, key, text, tries, person FROM outbox WHERE status='pending' ORDER BY n").fetchall():
        by_mail, person = m["person"].startswith(dhi.MAIL), m["person"].removeprefix(dhi.MAIL)
        # someone who left is told nothing more; a Telegram message waits until its chat is linked
        if person not in active or not (active[person] if by_mail else token and person in chats):
            continue
        claimed = c.execute("UPDATE outbox SET status='sending' WHERE n=? AND status='pending'", (m["n"],)).rowcount  # the bot and the app may both flush
        c.commit()
        if not claimed:
            continue
        try:
            if by_mail:
                subject = dhi.say(ctx, "dhi-email-subject", headline=m["text"].split("\n", 1)[0][:120])
                body = dhi.say(ctx, "dhi-email-body", message=m["text"])
                ctx.mailer.send(active[person], " ".join(subject.splitlines())[:180], body)
            else:
                body = {"chat_id": chats[person], "text": m["text"]}
                if str(m["key"] or "").startswith(notices.RETRY_KEY):  # the project id sits between the purpose and the notice number
                    pid = m["key"][len(notices.RETRY_KEY):].split(":")[0]
                    body["reply_markup"] = {"inline_keyboard": [[{"text": "Retry", "callback_data": f"r:{pid}"}, {"text": "Another harness", "callback_data": f"h:{pid}"}]]}
                elif str(m["key"] or "").startswith(dhireview.KEY):  # project and task sit between the purpose and the person
                    ref = m["key"][len(dhireview.KEY):].rsplit(":", 1)[0]
                    body["reply_markup"] = {"inline_keyboard": [[{"text": "Approve", "callback_data": f"va:{ref}"}, {"text": "Reject", "callback_data": f"vr:{ref}"}]]}
                elif str(m["key"] or "").startswith(commandapproval.KEY):  # the request number sits between the purpose and the person
                    rid = m["key"][len(commandapproval.KEY):].split(":")[0]
                    body["reply_markup"] = {"inline_keyboard": [[{"text": "Approve", "callback_data": f"xa:{rid}"}, {"text": "Reject", "callback_data": f"xr:{rid}"}]]}
                elif str(m["key"] or "").startswith(dhireview.START):
                    rid = m["key"][len(dhireview.START):].split(":")[0]
                    body["reply_markup"] = {"inline_keyboard": [[{"text": "Approve", "callback_data": f"sa:{rid}"}, {"text": "Reject", "callback_data": f"sr:{rid}"}]]}
                elif str(m["key"] or "").startswith("rec:"):
                    rid = m["key"].split(":")[1]
                    body["reply_markup"] = {"inline_keyboard": [[{"text": "Approve", "callback_data": f"ca:{rid}"}, {"text": "Reject", "callback_data": f"cr:{rid}"}]]}
                elif str(m["key"] or "").startswith(dhichat.APPROVAL_KEY):  # the card id sits between the purpose and the person
                    card_id = m["key"][len(dhichat.APPROVAL_KEY):].rsplit(":", 1)[0]
                    body["reply_markup"] = {"inline_keyboard": [[{"text": "Approve", "callback_data": f"approve:{card_id}"}, {"text": "Reject", "callback_data": f"reject:{card_id}"}]]}
                shown = api(token, "sendMessage", body)
                key = str(m["key"] or "")
                purpose = next((p for p in (dhichat.APPROVAL_KEY, dhichat.CHAT_KEY) if key.startswith(p)), "")
                if purpose and isinstance(shown, dict) and shown.get("message_id"):  # a reply to this message goes to the thread it came from
                    thread = dhichat.thread_of(ctx, key[len(purpose):].rsplit(":", 1)[0])
                    c.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (f"tg:{chats[person]}:{shown['message_id']}", thread))
                if key.startswith("rec:") and isinstance(shown, dict) and shown.get("message_id"):  # a reply to a proposal is its discussion
                    c.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (f"tg:{chats[person]}:{shown['message_id']}", f"rec:{key.split(':')[1]}"))
            c.execute("UPDATE outbox SET status='sent' WHERE n=?", (m["n"],))
            sent += 1
        except ChakraError:
            c.execute("UPDATE outbox SET status=?, tries=tries+1 WHERE n=?", ("failed" if m["tries"] + 1 >= MAX_TRIES else "pending", m["n"]))
        c.commit()
    return sent


def _hours_rule(ctx) -> dict:
    return {"kind": "availability", "ask": dhi.say(ctx, "dhi-hours-ask", name="{name}", week="{week}", end="{end}"),
            "repeat": dhi.say(ctx, "dhi-hours-reminder", text="{text}")}


def _deadline_rule(ctx, kind: str, row: dict, today: date) -> dict | None:
    if kind == "obligations":
        if row["status"] == "done":
            return None
        deadline = row.get("due_date")
    elif row["status"] in ("applied", "closed") or row["eligibility"] == "not_eligible":
        return None
    else:
        deadline = row.get("closes")
    try:
        if not deadline or (date.fromisoformat(deadline) - today).days > REMIND_DAYS:
            return None
    except ValueError:
        return None
    person = None
    if kind == "obligations":
        names = dhi.employees(ctx)
        requested = row.get("person")
        matches = [eid for eid, name in names.items() if requested in (eid, name)] if requested else []
        if requested and len(matches) != 1:
            return None  # a private recipient must never turn into a broadcast after a rename or departure
        person = matches[0] if matches else None
        text = dhi.say(ctx, "dhi-compliance-due", title=row["title"], due=deadline, applicability=row["applicability"])
    else:
        text = dhi.say(ctx, "dhi-funding-closes", opportunity=row["opportunity"], closes=deadline, eligibility=row["eligibility"])
    return {"kind": kind, "id": row["id"], "deadline": deadline, "text": text, "person": person}


def _queue_service_notifications(ctx) -> None:
    """Prepare review requests for built-in notices, with no outbound reminder before approval."""
    from . import dhiapproval

    now = datetime.fromtimestamp(ctx.now())
    today = now.date()
    group = sorted(dhi.allowed(ctx, "cli"))
    if today.weekday() == 6 and _missing_hours(ctx, week_of(today)):
        for slot in (1, 2) if now.hour >= 17 else (1,):
            dhiapproval.request_service_notice(ctx, _hours_rule(ctx), f"{today}:{slot}", "Sunday availability",
                                               "Ask linked employees who have not submitted hours for this week.", group)
    for kind, title in (("obligations", "Compliance deadline"), ("funding", "Funding deadline")):
        for row in dhi.rows(ctx, kind):
            rule = _deadline_rule(ctx, kind, row, today)
            if rule:
                audience = f"Recipient: {dhi.employees(ctx)[rule['person']]}" if rule["person"] else "Recipients: linked employees and email subscribers"
                dhiapproval.request_service_notice(ctx, rule, today.isoformat(), title, f"{rule['text']}\n\n{audience}", dhi.scope_of(row) or group)


def dispatch_service_notice(ctx, payload: dict) -> None:
    today = datetime.fromtimestamp(ctx.now()).date()
    occurrence, _, slot = payload["occurrence"].partition(":")
    if today.isoformat() != occurrence:
        raise ChakraError("validation_failed", "The notification occurrence has passed.")
    rule = payload["service"]
    kind = rule["kind"]
    group = sorted(dhi.allowed(ctx, "cli"))
    if kind == "availability":
        if today.weekday() != 6 or slot not in {"1", "2"} or rule != _hours_rule(ctx) or group != payload["scope"]:
            raise ChakraError("validation_failed", "The availability request is no longer current.")
        _send_hours(ctx, today, int(slot))
        return
    if kind not in {"obligations", "funding"}:
        raise ChakraError("validation_failed", "Unknown scheduled notification.")
    row = dhi.get(ctx, kind, rule["id"])
    if rule != _deadline_rule(ctx, kind, row, today) or sorted(dhi.scope_of(row) or group) != payload["scope"]:
        raise ChakraError("validation_failed", "The deadline or recipient changed. Request approval again.")
    prefix = "due" if kind == "obligations" else "closes"
    key = f"{prefix}:{row['id']}:{rule['deadline']}:{today}"
    if rule["person"]:
        dhi.notify(ctx, rule["person"], rule["text"], key, payload["scope"])
    else:
        dhi.notify_all(ctx, key, rule["text"], payload["scope"])


def run_schedules(ctx) -> list[str]:
    """Request approvals for due schedules and queue notifications without transport access."""
    from . import dhiapproval, dhiproduct

    ran = []
    _queue_service_notifications(ctx)
    for s in dhi.rows(ctx, "schedules"):
        if s["status"] != "on" or ctx.now() - float(s.get("last_run") or 0) < PERIOD_DAYS[s["frequency"]] * 86400:
            continue
        try:
            if s["action"] == "advise":
                result = dhipeople.advise(ctx, {"workflow": s["workflow"], "question": s["message"] or s["name"],
                                                "web": s.get("web") == "yes", **({"harness": "claude"} if s.get("web") == "yes" else {})}, schedule=s)
            elif s["action"] == "product_work":
                result = dhiproduct.scheduled_work(ctx, s)
            else:
                result = dhiapproval.request_reminder(ctx, s)
            if result["approval"]["status"] != "schedule_changed":
                ran.append(s["id"])
        except ChakraError as e:
            dhi.log(ctx, "scheduler", "failed", f"schedules/{s['id']}", e.code)
            dhi.db(ctx).commit()
    try:
        dhireview.announce(ctx)  # what waits for the owner, once per task
    except ChakraError as e:  # no studio yet: nothing waits
        dhi.log(ctx, "scheduler", "review-announce-failed", "", e.message)
    try:
        notices.flush(ctx)
        dhiwatch.digest(ctx)
    except Exception as e:  # noqa: BLE001  the watch must never stop the schedules below
        dhi.log(ctx, "scheduler", "failed", "watch", str(e))
        dhi.db(ctx).commit()
    return ran


def tick(ctx, req: dict) -> dict:
    """One round: take link codes, run what is due, send what is queued. `{waitSeconds?}` waits that long for a code."""
    dhi.actor_of(ctx, req)
    ran = []
    if not req.get("appId"):
        from . import dhiapproval

        from . import dhirun

        dhirun.carry_on(ctx)
        ran = run_schedules(ctx)
        dhiapproval.dispatch(ctx)
        from . import dhiplan

        dhiplan.make_tasks(ctx)
        from . import dhiknow

        dhiknow.routine(ctx)
    token = _ready(ctx)
    if not net.track(ctx):  # nothing can be sent or read: the messages wait in the outbox
        return {"online": False, "received": 0, "ran": ran, "sent": 0}
    received = _poll(ctx, token, max(0, min(int(req.get("waitSeconds") or 0), 50))) if token else 0
    return {"online": True, "received": received, "ran": ran, "sent": _flush(ctx, token)}


def bot(ctx, req: dict) -> dict:
    """`chakra dhi bot`: the background service in a terminal, for a machine with no Chakra window. Stop it with Ctrl+C."""
    if req.get("appId"):
        raise ChakraError("forbidden", "start the bot from a terminal")
    _ready(ctx)
    print("dhi bot running; Ctrl+C stops it", file=sys.stderr, flush=True)
    from . import services

    services.background(lambda: ctx, watch_parent=False)
    return {}


COMMANDS = {
    ("dhi", "settings-save"): settings_save, ("dhi", "telegram-status"): telegram_status, ("dhi", "telegram-link"): link,
    ("dhi", "telegram-unlink"): unlink, ("dhi", "send"): send, ("dhi", "mail-prefer"): mail_prefer, ("dhi", "message-list"): message_list, ("dhi", "tick"): tick, ("dhi", "bot"): bot,
}
