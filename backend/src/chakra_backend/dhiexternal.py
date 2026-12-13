"""Work a person did outside our tools for a division's workflow step (register `external_work`).

It still counts: the hours go to Kaala for that person, a Telegram `/ext` chat can log it, and the report lists which steps keep going outside and why,
so the tool that needs fixing is known. Whose work it is comes from who is signed in or which Telegram account is linked, never from typed text.
"""
from __future__ import annotations

import json
import re
from datetime import date

from . import dhi, handover, projects, studio
from .errors import ChakraError

TASK_TITLE = "External work (outside our tools)"
TOOLS = ["assistant", "spreadsheet", "document", "design_tool", "manual", "other"]
REPEATS = 3  # a step that went outside this often in the report is worth a proposal
STATE = "ext:"  # kv: ext:<chat> -> the Telegram questions answered so far


def divisions(ctx) -> list[str]:
    """Names of the active divisions, read from Riddhi's studio; nothing is copied."""
    return sorted(d["name"] for d in studio._rows(studio.studio_ctx(ctx), "divisions") if str(d["status"]).lower() == "active")


def check_division(ctx, name: str) -> None:
    known = divisions(ctx)
    if name and known and name not in known:
        raise ChakraError("validation_failed", "division is not one of the active divisions")


def _post(ctx, req: dict, who: str, data: dict, old: dict) -> str:
    """Put the hours in Kaala as `who`, once. A changed number replaces the earlier entry. Anything that stops it is said, never hidden."""
    hours = float(data["hours"] or 0)
    rq = {"appId": req["appId"], "actorId": who}
    _, cctx = handover._ctxs(ctx)
    prior = str(old.get("kaala") or "")
    if prior.startswith("posted:"):
        _, pid, entry, was = prior.split(":")
        if float(was) == hours:
            return prior
        try:
            projects.time_delete(cctx, {**rq, "projectId": pid, "entryId": entry})
        except ChakraError:
            pass
    if hours <= 0:
        return "no hours"
    try:
        project = handover._project(cctx, str(data["division"]).split(" ")[0])
        rq["projectId"] = project["id"]
        p = projects.P(cctx, rq)
        task = next((t for t in [*p.rows("Backlog"), *p.rows("Archive")] if t["title"] == TASK_TITLE), None) \
            or projects.task_add(cctx, {**rq, "record": {"title": TASK_TITLE, "description": "Work done outside our tools, logged from Dhi."}})["task"]
        day = data["date"] or date.fromtimestamp(ctx.now()).isoformat()
        entry = projects.time_log(cctx, {**rq, "taskId": task["id"], "date": day, "hours": data["hours"], "note": str(data["what"])[:200]})["entry"]
        return f"posted:{project['id']}:{entry['id']}:{hours:g}"
    except ChakraError as e:
        return f"not posted: {e.message}"


def finish(ctx, req: dict, who: str, data: dict, old: dict) -> dict:
    check_division(ctx, data.get("division", ""))
    return {**data, "kaala": _post(ctx, req, who, data, old)}


def add(ctx, person: str, record: dict) -> dict:
    """A new entry for the person a Telegram account is linked to."""
    from . import appfeatures
    name = dhi.employees(ctx).get(person)
    if not name:
        raise ChakraError("forbidden", "an active company employee is required")
    req = {"appId": appfeatures.resolve_app(ctx, {"appName": dhi.APP_NAME})["appId"], "actorId": person}
    data = finish(ctx, req, person, dhi._clean("external_work", {**record, "person": name}), {})
    return dhi.save(ctx, "external_work", dhi.next_id(ctx, "external_work", "EXT"), data, person, "log via telegram")


def report(ctx, req: dict) -> dict:
    """Which workflow steps keep going outside our tools: how often, who, why, and whose output is still outside."""
    dhi.actor_of(ctx, req)
    rows = dhi.rows(ctx, "external_work")
    steps: dict[tuple, dict] = {}
    for r in rows:
        s = steps.setdefault((r["division"], r["workflow_step"]), {"division": r["division"], "step": r["workflow_step"], "times": 0, "hours": 0.0, "people": set(), "why": {}})
        s["times"] += 1
        s["hours"] += float(r["hours"] or 0)
        s["people"].add(r["person"])
        s["why"][r["why_outside"]] = s["why"].get(r["why_outside"], 0) + 1
    out = sorted(({**s, "hours": round(s["hours"], 2), "people": sorted(s["people"]), "propose": s["times"] >= REPEATS} for s in steps.values()), key=lambda s: -s["times"])
    outside = [{"id": r["id"], "division": r["division"], "step": r["workflow_step"], "person": r["person"], "output": r["output"]}
               for r in rows if r["brought_back"] == "no" and r["status"] == "done"]
    return {"steps": out, "notBroughtBack": outside, "total": len(rows), "hours": round(sum(float(r["hours"] or 0) for r in rows), 2),
            "notPosted": [r["id"] for r in rows if str(r.get("kaala", "")).startswith("not posted")]}


# ---- Telegram: /ext, a short guided chat from a linked private chat
def _say(api, token: str, chat_id: str, text: str) -> None:
    api(token, "sendMessage", {"chat_id": chat_id, "text": text})


def chat(ctx, api, token: str, chat_id: str, person: str, text: str) -> bool:
    """True when the text belongs to /ext (a new one, or the answer to its next question)."""
    c = dhi.db(ctx)
    row = c.execute("SELECT v FROM kv WHERE k=?", (STATE + chat_id,)).fetchone()
    if text.strip().startswith("/ext"):
        c.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (STATE + chat_id, json.dumps({"step": "division"})))
        c.commit()
        _say(api, token, chat_id, "Which division? Type some words of its name, for example: katha film romantic. /cancel stops.")
        return True
    if not row:
        return False
    if text.strip().startswith("/"):
        c.execute("DELETE FROM kv WHERE k=?", (STATE + chat_id,))
        c.commit()
        _say(api, token, chat_id, "Stopped. Nothing was recorded.")
        return text.strip() == "/cancel"
    st, said = json.loads(row["v"]), text.strip()
    try:
        ask = _next(ctx, st, said)
        if ask is None:
            done = add(ctx, person, st["data"])
            c.execute("DELETE FROM kv WHERE k=?", (STATE + chat_id,))
            c.commit()
            ask = f"Recorded {done['id']} for {done['person']}: {done['hours']} h. Kaala: {done['kaala']}."
        else:
            c.execute("UPDATE kv SET v=? WHERE k=?", (json.dumps(st), STATE + chat_id))
            c.commit()
    except ChakraError as e:
        ask = f"Not recorded: {e.message}"
        c.execute("DELETE FROM kv WHERE k=?", (STATE + chat_id,))
        c.commit()
    _say(api, token, chat_id, ask)
    return True


def _next(ctx, st: dict, said: str) -> str | None:
    """Take the answer to the current question; return the next question, or None when the entry is complete."""
    d = st.setdefault("data", {})
    step = st["step"]
    if step in ("division", "pick"):
        names = st.get("options") if step == "pick" and said.isdigit() and 0 < int(said) <= len(st.get("options", [])) else None
        if names:
            d["division"], st["step"] = names[int(said) - 1], "what"
            return "What did you do? One or two lines."
        words = said.lower().split()
        found = [n for n in divisions(ctx) if all(w in n.lower() for w in words)] if words else []
        if len(found) == 1:
            d["division"], st["step"] = found[0], "what"
            return f"{found[0]}. What did you do? One or two lines."
        if not found or len(found) > 8:
            st["step"] = "division"
            return "No match." if not found else f"{len(found)} divisions match; type more of the name."
        st["step"], st["options"] = "pick", found
        return "Which one?\n" + "\n".join(f"{i}. {n}" for i, n in enumerate(found, 1))
    if step == "what":
        d["what"], st["step"] = said[:2000], "tool"
        return "Which tool?\n" + "\n".join(f"{i}. {t.replace('_', ' ')}" for i, t in enumerate(TOOLS, 1))
    if step == "tool":
        if not (said.isdigit() and 0 < int(said) <= len(TOOLS)):
            raise ChakraError("validation_failed", f"answer with a number from 1 to {len(TOOLS)}")
        d["tool"], st["step"] = TOOLS[int(said) - 1], "hours"
        return "How many hours?"
    if step == "hours":
        if not re.fullmatch(r"\d+(?:\.\d+)?", said) or not 0 < float(said) <= 24:
            raise ChakraError("validation_failed", "hours must be a number up to 24")
        d["hours"], st["step"] = said, "output"
        return "A link or file name for the result, or - if there is none yet."
    d["output"] = "" if said == "-" else said[:500]
    d["status"] = "done" if d["output"] else "in_progress"
    return None


COMMANDS = {("dhi", "external-report"): report}
