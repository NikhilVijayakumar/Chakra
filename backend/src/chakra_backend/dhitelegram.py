"""Dhi talks to people on Telegram: pairing, notifications, availability, blockers, decisions, and the monitoring schedules.

Only a private chat linked with a one-time code is heard. `dhi tick` does one round; `dhi bot` repeats it until stopped.
The bot token is a secret: no error message carries the request address.
"""
from __future__ import annotations

import json
import secrets
import sys
import time
import urllib.error
import urllib.request
from datetime import date

from . import appfeatures, dhi, dhipeople
from .errors import ChakraError

CODE_TTL = 3600
MAX_TRIES = 5
PERIOD_DAYS = {"daily": 1, "weekly": 7, "monthly": 30, "quarterly": 91, "annually": 365}  # ponytail: fixed periods, not calendar dates
REMIND_DAYS = 14
HELP = ("/hours <number> [note] - your hours this week\n/blocker <text> - report a blocker\n/pending - recommendations awaiting a decision\n"
        "/approve <id> [note], /reject <id> [note], /defer <id> [note]\nAnything else is kept as feedback.")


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
    dhi.actor_of(ctx, req)
    c = dhi.db(ctx)
    people = dhi.employees(ctx)
    return {"tokenSet": bool(ctx.settings.get("telegram_bot_token")), "workbooks": ctx.settings.get("dhi_workbooks") or {},
            "linked": [{"id": r["person"], "name": people.get(r["person"], r["person"])} for r in c.execute("SELECT person FROM links WHERE chat_id IS NOT NULL")],
            "pending": c.execute("SELECT COUNT(*) FROM outbox WHERE status='pending'").fetchone()[0]}


def link(ctx, req: dict) -> dict:
    """`{personId}`: a one-time code the person sends to the bot as `/start CODE`. A person only issues it."""
    actor = dhi.actor_of(ctx, req, human=True)
    person = req.get("personId")
    if person not in dhi.employees(ctx):
        raise ChakraError("validation_failed", "personId is not an active employee")
    code = secrets.token_hex(4)
    c = dhi.db(ctx)
    c.execute("INSERT INTO links (person, code, code_expires) VALUES (?,?,?) ON CONFLICT(person) DO UPDATE SET code=excluded.code, code_expires=excluded.code_expires",
              (person, code, ctx.now() + CODE_TTL))
    dhi.log(ctx, actor, "telegram-link", person)
    c.commit()
    return {"code": code, "expiresInSeconds": CODE_TTL}


def unlink(ctx, req: dict) -> dict:
    actor = dhi.actor_of(ctx, req, human=True)
    dhi.db(ctx).execute("DELETE FROM links WHERE person=?", (req.get("personId"),))
    dhi.log(ctx, actor, "telegram-unlink", str(req.get("personId")))
    dhi.db(ctx).commit()
    return {"unlinked": True}


def send(ctx, req: dict) -> dict:
    """`{text, personId?}`: queue a message for one linked person, or all of them."""
    actor = dhi.actor_of(ctx, req)
    text = dhi._text(req, "text", required=True)
    scope = [c] if (c := dhi.company_of(ctx, req, actor)) else []
    if req.get("personId"):
        dhi.notify(ctx, str(req["personId"]), text, scope=scope)
    elif not dhi.notify_all(ctx, f"send:{ctx.now()}", text, scope):
        raise ChakraError("validation_failed", "nobody has linked Telegram yet")
    dhi.log(ctx, actor, "send", str(req.get("personId") or "all"), text)
    dhi.db(ctx).commit()
    return {"queued": True}


def message_list(ctx, req: dict) -> dict:
    """The communication log, newest first."""
    ok = dhi.allowed(ctx, dhi.actor_of(ctx, req))
    c = dhi.db(ctx)
    got = [{"at": r["at"], "person": r["person"], "text": r["text"], "direction": "in", "status": "received"} for r in c.execute("SELECT * FROM inbox ORDER BY at DESC LIMIT 100")]
    got += [{"at": r["at"], "person": r["person"], "text": r["text"], "direction": "out", "status": r["status"]} for r in c.execute("SELECT * FROM outbox ORDER BY at DESC LIMIT 100") if set(filter(None, r["scope"].split(","))) <= ok]
    return {"messages": sorted(got, key=lambda m: m["at"], reverse=True)[:100]}


# ---- what a person says
def _authorized(ctx, person: str) -> None:
    """Checked on every message: a person who left or lost the app is no longer heard."""
    if person not in dhi.employees(ctx):
        raise ChakraError("forbidden", "your account is not active")
    appfeatures.require_user_access(ctx, appfeatures.resolve_app(ctx, {"appName": dhi.APP_NAME}), person)


def handle(ctx, person: str, text: str) -> str:
    _authorized(ctx, person)
    command, _, rest = text.strip().partition(" ")
    command, rest = command.lower().split("@")[0], rest.strip()
    today = date.today()
    if command == "/hours":
        hours, _, note = rest.partition(" ")
        try:
            if not 0 <= float(hours) <= 168:
                raise ValueError
        except ValueError:
            return "Use /hours <number between 0 and 168> [note]"
        week = "{}-W{:02d}".format(*today.isocalendar()[:2])
        name = dhi.employees(ctx)[person]
        old = next((r for r in dhi.rows(ctx, "capacity") if r["person"] == name and r["week"] == week), {})
        dhi.save(ctx, "capacity", old.get("id") or dhi.next_id(ctx, "capacity", "CAP"),
                 {"person": name, "week": week, "hours": hours, "commitments": note[:dhi.MAX_TEXT], "skills": old.get("skills", "")}, person, "telegram:hours")
        return f"Noted: {hours} hours in {week}."
    if command == "/blocker":
        if not rest:
            return "Use /blocker <what blocks you>"
        dhi.save(ctx, "operations_log", dhi.next_id(ctx, "operations_log", "OPE"),
                 {"entry": rest[:dhi.MAX_TEXT], "type": "blocker", "person": dhi.employees(ctx)[person], "date": str(today), "status": "open"}, person, "telegram:blocker")
        return "Blocker recorded."
    if command == "/pending":
        waiting = [r for r in dhi.visible(ctx, person, "recommendations") if r["status"] in ("proposed", "deferred")]
        return "\n".join(f"{r['id']}: {r['title']}" for r in waiting) or "Nothing is waiting for a decision."
    decision = {"/approve": "approved", "/reject": "rejected", "/defer": "deferred"}.get(command)
    if decision:
        rid, _, note = rest.partition(" ")
        row = dhi.decide_as(ctx, person, rid.upper(), decision, note.strip())
        return f"{row['id']} {row['status']}. Recorded as your decision."
    if command.startswith("/"):
        return HELP
    return "Kept as feedback."


def _receive(ctx, token: str, update: dict) -> None:
    msg = update.get("message") or {}
    chat, text = msg.get("chat") or {}, msg.get("text") or ""
    if chat.get("type") != "private" or not text:
        return
    c, chat_id = dhi.db(ctx), str(chat["id"])
    if text.startswith("/start"):
        code = text[6:].strip()
        row = c.execute("SELECT person FROM links WHERE code=? AND code_expires>?", (code, ctx.now())).fetchone() if code else None
        if row:
            c.execute("UPDATE links SET chat_id=NULL WHERE chat_id=?", (chat_id,))
            c.execute("UPDATE links SET chat_id=?, code=NULL WHERE person=?", (chat_id, row["person"]))
            dhi.log(ctx, row["person"], "telegram-linked", row["person"])
            c.commit()
            api(token, "sendMessage", {"chat_id": chat_id, "text": "Linked.\n" + HELP})
        return
    row = c.execute("SELECT person FROM links WHERE chat_id=?", (chat_id,)).fetchone()
    if not row:
        return  # strangers get no answer
    # the update id is the key: a redelivered message is not acted on twice
    if not c.execute("INSERT OR IGNORE INTO inbox VALUES (?,?,?,?)", (update["update_id"], row["person"], text[:4000], ctx.now())).rowcount:
        return
    c.commit()
    try:
        reply = handle(ctx, row["person"], text)
    except ChakraError as e:
        reply = e.message
    dhi.notify(ctx, row["person"], reply, f"reply:{update['update_id']}", dhi.allowed(ctx, row["person"]))  # logged as private as what its reader may see


# ---- the round
def _poll(ctx, token: str, wait: int) -> int:
    c = dhi.db(ctx)
    row = c.execute("SELECT v FROM kv WHERE k='offset'").fetchone()
    updates = api(token, "getUpdates", {"offset": int(row["v"]) if row else 0, "timeout": wait, "allowed_updates": ["message"]}, wait + 30)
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
    for m in c.execute("SELECT o.n, o.text, o.tries, l.chat_id FROM outbox o JOIN links l ON l.person=o.person WHERE o.status='pending' AND l.chat_id IS NOT NULL ORDER BY o.n").fetchall():
        claimed = c.execute("UPDATE outbox SET status='sending' WHERE n=? AND status='pending'", (m["n"],)).rowcount  # the bot and the app may both flush
        c.commit()
        if not claimed:
            continue
        try:
            api(token, "sendMessage", {"chat_id": m["chat_id"], "text": m["text"]})
            c.execute("UPDATE outbox SET status='sent' WHERE n=?", (m["n"],))
            sent += 1
        except ChakraError:
            c.execute("UPDATE outbox SET status=?, tries=tries+1 WHERE n=?", ("failed" if m["tries"] + 1 >= MAX_TRIES else "pending", m["n"]))
        c.commit()
    return sent


def run_schedules(ctx) -> list[str]:
    """Deadline reminders and every schedule that is on and due."""
    today, ran = date.today(), []
    names = {n: i for i, n in dhi.employees(ctx).items()}
    for o in dhi.rows(ctx, "obligations"):
        if o["status"] == "done" or not o["due_date"] or (date.fromisoformat(o["due_date"]) - today).days > REMIND_DAYS:
            continue
        text = (f"Compliance reminder: {o['title']} is due {o['due_date']}. Applicability: {o['applicability']}. "
                "Dhi has not filed or committed anything.")
        person = o["person"] if o["person"] in names.values() else names.get(o["person"])
        key = f"due:{o['id']}:{o['due_date']}:{today}"  # once a day until done
        scope = dhi.scope_of(o)
        dhi.notify(ctx, person, text, key, scope) if person else dhi.notify_all(ctx, key, text, scope)
    for s in dhi.rows(ctx, "schedules"):
        if s["status"] != "on" or ctx.now() - float(s.get("last_run") or 0) < PERIOD_DAYS[s["frequency"]] * 86400:
            continue
        data = {k: v for k, v in s.items() if k != "id"} | {"last_run": ctx.now()}
        dhi.save(ctx, "schedules", s["id"], data, "scheduler", "run")  # before the work: a failing model is not retried every minute
        try:
            if s["action"] == "advise":
                dhipeople.advise(ctx, {"workflow": s["workflow"], "question": s["message"] or s["name"], "web": s.get("web") == "yes", **({"harness": "claude"} if s.get("web") == "yes" else {})})
            else:
                dhi.notify_all(ctx, f"{s['id']}:{today}", s["message"] or s["name"])
            ran.append(s["id"])
        except ChakraError as e:
            dhi.log(ctx, "scheduler", "failed", f"schedules/{s['id']}", e.message)
            dhi.db(ctx).commit()
    return ran


def tick(ctx, req: dict) -> dict:
    """One round: hear Telegram, run what is due, send what is queued. `{waitSeconds?}` waits that long for a message."""
    dhi.actor_of(ctx, req)
    token = _token(ctx)
    received = _poll(ctx, token, max(0, min(int(req.get("waitSeconds") or 0), 50)))
    ran = run_schedules(ctx) if not req.get("appId") else []  # model runs take minutes: the bot does them, not a screen
    return {"received": received, "ran": ran, "sent": _flush(ctx, token)}


def bot(ctx, req: dict) -> dict:
    """The running service: `chakra dhi bot`. Only from a terminal; stop it with Ctrl+C."""
    if req.get("appId"):
        raise ChakraError("forbidden", "start the bot from a terminal")
    _token(ctx)
    print("dhi bot running; Ctrl+C stops it", file=sys.stderr, flush=True)
    while True:
        try:
            tick(ctx, {"waitSeconds": 50})
        except ChakraError as e:
            print(f"dhi bot: {e.message}", file=sys.stderr, flush=True)
            time.sleep(30)


COMMANDS = {
    ("dhi", "settings-save"): settings_save, ("dhi", "telegram-status"): telegram_status, ("dhi", "telegram-link"): link,
    ("dhi", "telegram-unlink"): unlink, ("dhi", "send"): send, ("dhi", "message-list"): message_list, ("dhi", "tick"): tick, ("dhi", "bot"): bot,
}
