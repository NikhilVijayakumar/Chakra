"""Who knows what. Each role keeps a sheet of what it needs to decide or do; nobody holds everything (docs/knowledge-templates.md in Dhi).

A sheet belongs to a subject (a software product, an entertainment division, a company or an operations function), a layer and the person
holding it. The employee in the role drafts it (recorded as their task in Yojana), a person corrects and confirms it. `readable` says which
parts of which sheets an employee is told; for more they name a colleague (`ASK:`), who answers from their own sheets.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from . import dhi, dhiboard, dhichat, dhipeople, dhiplan, employeework, harness, studio, studioprojects, workflows
from .rolesheets import FIELDS, KIND, _flow, _flows, _render, _sheets, _subjects, how_we_work, knowledge, readable, reader  # noqa: F401
from .errors import ChakraError

ENTERTAINMENT = ("kathasutra", "chitrakathasutra", "vani", "naradasutra")


def _subject(ctx, s, sid: str) -> dict:
    found = next((x for x in _subjects(ctx, s) if x["id"] == sid), None)
    if not found:
        raise ChakraError("not_found", f"no subject '{sid}'")
    return found


def _owner(s, subject: dict) -> dict | None:
    if subject["kind"] == "software":
        return dhiplan._by_role(s, f"{subject['name']} Product Owner") or dhiplan._by_role(s, f"{subject['name'].replace('Drishti', 'Dristi')} Product Owner")
    if subject["kind"] == "company":
        return dhiplan._by_role(s, "Virtual CEO")
    roles = dhipeople._roles(s)
    team = studio.team_of(s, subject["division"])
    if subject["kind"] == "function":
        return next((e for e in team if e["level"] == "owner"), None)
    return next((e for e in team if e["division_id"] == subject["division"]["id"] and roles.get(e["role_template_id"], {}).get("name", "").endswith("Product Owner")), None)


def _holders(s, subject: dict, wf: dict | None) -> list[dict]:
    """The sheets a subject needs: (layer, holder). With a workflow, its implementers, a lead and the managing role too."""
    roles = dhipeople._roles(s)
    card = lambda layer, e, workflow="": {"layer": layer, "holderId": e["id"] if e else "", "holder": e["name"] if e else "", "workflow": workflow,  # noqa: E731
                                          "role": roles.get(e["role_template_id"], {}).get("name", "") if e else ""}
    owner = _owner(s, subject)
    if subject["kind"] == "company":
        return [card("ceo", owner)]
    if subject["kind"] == "function":
        return [card("operations", owner)]
    out = [card("director", None), card("owner", owner)]
    team = studio.team_of(s, subject["division"])
    if manager := next((e for e in team if "Scrum Master" in roles.get(e["role_template_id"], {}).get("name", "")), None):
        out.append(card("managing", manager))
    if not wf:
        return out
    active = {e["id"]: e for e in team}
    people = [active[i] for i in dict.fromkeys(x["personId"] for x in _flow(s, subject, wf)["steps"]) if i in active]
    lead = next((e for e in people if e["level"] == "lead"), None) or next((e for e in team if e["level"] == "lead" and "QA" in roles.get(e["role_template_id"], {}).get("name", "")), None)
    if lead:
        out.append(card("lead", lead, wf["name"]))
    out += [card("implementer", e, wf["name"]) for e in people if not lead or e["id"] != lead["id"]]
    return out


def _find(ctx, subject: str, layer: str, holder: str, workflow: str) -> dict | None:
    return next((r for r in _sheets(ctx) if r["subject"] == subject and r["layer"] == layer and (layer == "director" or r.get("holder_id") == holder)
                 and (layer != "implementer" or r.get("workflow") == workflow)), None)


def consult(ctx, s, req: dict, asker: dict, prompt: str) -> str:
    """One answer. When the employee writes `ASK: <name>: <question>`, those people answer from what they know and the asker sums up, naming them."""
    from . import stores

    if found := stores.recall(ctx, s, asker, prompt[-1500:]):  # the documents of their own view that the latest words point to
        prompt = f"{prompt}\n\n{found}"
    ask = "If you need detail you were not given, do not guess: add up to two lines `ASK: <name>: <question>`, naming someone listed under WHO KNOWS MORE."
    answer = dhiplan._ask(ctx, s, req, asker, f"{prompt}\n\n{ask}")
    wanted = re.findall(r"^ASK:[ \t]*([^:\n]+):[ \t]*(.+)$", answer, re.M)[:2]
    active = {e["name"].lower(): e for e in dhipeople._active(s)}
    replies = []
    for name, question in wanted:
        if (e := active.get(name.strip(" *`").lower())) and e["id"] != asker["id"]:
            said = dhiplan._ask(ctx, s, req, e, f"{asker['name']} asks you: {question}\n\nWHAT YOU KNOW\n{knowledge(ctx, s, e)}\n\n"
                                                "Answer from what you know, briefly. Say plainly what you do not know.")
            replies.append(f"{e['name']} answered ({question}):\n{said}")
    if not replies:
        return answer
    return dhiplan._ask(ctx, s, req, asker, f"{prompt}\n\nYou asked, and were told:\n\n" + "\n\n".join(replies)
                        + "\n\nAnswer now: sum up, and name who told you what. Do not ask again.")


def subjects(ctx, req: dict) -> dict:
    dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    have = {r["subject"] for r in _sheets(ctx)}
    return {"subjects": [{"id": x["id"], "kind": x["kind"], "name": x["name"], "company": x["company"], "written": x["id"] in have} for x in _subjects(ctx, s)]}


def subject(ctx, req: dict) -> dict:
    """`{subject, workflow?}`: the sheets it needs with what is written, its workflows, and the chosen one step by step."""
    dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    x = _subject(ctx, s, str(req.get("subject") or ""))
    flows = _flows(s, x)
    wf = next((w for w in flows if w["name"] == req.get("workflow")), None)
    kind = x["kind"]
    sheets = []
    for h in _holders(s, x, wf):
        key = "owner_entertainment" if h["layer"] == "owner" and kind == "division" else h["layer"]
        row = _find(ctx, x["id"], h["layer"], h["holderId"], h["workflow"]) or {}
        sheets.append({**h, "stale": bool(row.get("stale")), "checkedAt": row.get("checked_at", ""), "status": row.get("status", ""), "updated": row.get("updated", ""), "confirmedBy": row.get("confirmed_by", ""),
                       "fields": {f: row.get("fields", {}).get(f, "") for f in FIELDS[key]}})
    return {"sheets": sheets, "workflows": [w["name"] for w in flows], "flow": _flow(s, x, wf) if wf else None}


def _wanted(ctx, s, req: dict) -> tuple[dict, dict, dict | None]:
    x = _subject(ctx, s, str(req.get("subject") or ""))
    wf = next((w for w in _flows(s, x) if w["name"] == req.get("workflow")), None)
    h = next((h for h in _holders(s, x, wf) if h["layer"] == req.get("layer") and h["holderId"] == str(req.get("holderId") or "")), None)
    if not h:
        raise ChakraError("validation_failed", "that sheet is not one this subject needs")
    return x, h, wf


def _report(ctx, x: dict) -> dict | None:
    return next((r for r in dhi.rows(ctx, "products") if x["kind"] == "software" and dhiplan._key(r["name"]) == dhiplan._key(x["name"])), None)


def _source(ctx, s, x: dict) -> str:
    """What a subject's sheets were written from: the repository's commit, its workflows and who holds the roles. A change makes them stale."""
    report = _report(ctx, x)
    commit = dhiplan._git(report["repository"], "rev-parse", "HEAD") if report and report.get("repository") else ""
    flows = sorted(f"{w['name']}{w['steps']}" for w in _flows(s, x))
    held = [h["holderId"] for h in _holders(s, x, None)]
    return hashlib.sha256(json.dumps([commit, flows, held]).encode()).hexdigest()[:16]


def _store(ctx, x: dict, h: dict, fields: dict, actor: str, *, status: str, action: str, source: str = "") -> dict:
    old = _find(ctx, x["id"], h["layer"], h["holderId"], h["workflow"])
    row = {"subject": x["id"], "layer": h["layer"], "holder_id": h["holderId"], "holder": h["holder"], "role": h["role"], "workflow": h["workflow"],
           "fields": fields, "status": status, "updated": time.strftime("%Y-%m-%d %H:%M"), "confirmed_by": actor if status == "confirmed" else "",
           "source": source, "checked_at": time.strftime("%Y-%m-%d %H:%M"), "stale": False,
           **({"company": x["company"]} if x["company"] else {})}
    return dhi.save(ctx, KIND, old["id"] if old else dhi.next_id(ctx, KIND, "SHT"), row, actor, action)


def sheet_save(ctx, req: dict) -> dict:
    """`{subject, layer, holderId, workflow?, fields, confirm?}`: a person writes or corrects a sheet."""
    actor = dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    x, h, _wf = _wanted(ctx, s, req)
    given = req.get("fields")
    if not isinstance(given, dict):
        raise ChakraError("invalid_request", "fields must be an object")
    key = "owner_entertainment" if h["layer"] == "owner" and x["kind"] == "division" else h["layer"]
    fields = {f: str(given.get(f) or "").strip()[:dhi.MAX_TEXT] for f in FIELDS[key]}
    return {"sheet": _store(ctx, x, h, fields, actor, status="confirmed" if req.get("confirm") else "draft", action="sheet-save", source=_source(ctx, s, x))}


def _record(ctx, s, x: dict, e: dict, sheet: dict, actor: str) -> None:
    """The sheet as its holder's task in Yojana. A division without a project has nowhere to record it; the sheet is still kept in Dhi."""
    if x["kind"] == "software":
        pid = dhiplan._project_of(ctx, s, {"appId": "", "harness": dhichat.DEFAULT_HARNESS}, x["name"], actor)
    else:
        pid = next((p["id"] for p in studio._rows(s, "studio_projects") if p["status"] == "active" and p["division_id"] == x.get("division", {}).get("id")), "")
    if not pid:
        return
    member = any(m["employee_id"] == e["id"] for m in studioprojects.projects._pm(studioprojects._sctx(s), pid))
    tid = dhiplan._record_task(s, pid, f"Knowledge sheet: {sheet['layer']} of {x['name']}", "Write what your role needs to know, and why your work matters.",
                               e["id"], e["id"] if member else "", "Asked for by Dhi.")
    path = employeework._save(s, pid, tid, "sheet", _render(sheet, tuple(sheet["fields"])), f"by {e['name']}")
    studioprojects.task_update(s, {"projectId": pid, "taskId": tid, "record": {"output_ref": path, "status": "done"}})
    employeework._done(s, pid, tid, e, "wrote the knowledge sheet", path)


def sheet_fill(ctx, req: dict) -> dict:
    """`{subject, layer, holderId, workflow?, harness?, model?}`: the employee in that role drafts their sheet from what they are allowed to know."""
    actor = dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    x, h, wf = _wanted(ctx, s, req)
    return {"sheet": _fill(ctx, s, x, h, wf, actor, req)}


def _fill(ctx, s, x: dict, h: dict, wf: dict | None, actor: str, req: dict) -> dict:
    if h["layer"] == "director":
        raise ChakraError("validation_failed", "the director sheet is written by a director, not by AI")
    e = next((e for e in dhipeople._active(s) if e["id"] == h["holderId"]), None)
    if not e:
        raise ChakraError("validation_failed", "nobody holds that role yet")
    key = "owner_entertainment" if h["layer"] == "owner" and x["kind"] == "division" else h["layer"]
    old = _find(ctx, x["id"], h["layer"], h["holderId"], h["workflow"])
    report = _report(ctx, x)
    code = report["repository"] if report and report.get("repository") and Path(report["repository"]).is_dir() and h["layer"] in ("owner", "lead", "implementer") else ""
    flows = [wf] if wf else _flows(s, x)
    source = "\n\n".join(part for part in (
        f"WHAT YOU KNOW\n{knowledge(ctx, s, e)}",
        "WORKFLOWS\n" + json.dumps([_flow(s, x, w) for w in flows[:12]], ensure_ascii=False)[:30_000] if flows else "",
        dhiplan._document(report) if report and h["layer"] == "owner" else "",
        "Your sheet so far (keep what a person confirmed):\n" + json.dumps(old["fields"], ensure_ascii=False) if old else "") if part)
    user = (f"Write your knowledge sheet for {x['name']} as {h['role']}: only what YOUR role needs to decide or do, not what others hold. Use only the material below"
            f"{' and the code at ' + code if code else ''}. Where it does not say, write `unknown`. `team_gives` and `my_gives` say what your team's and your own work give the "
            "product and the company vision; `team_without` and `my_without` what is lost without them. `gaps` names holes in the flow you see from your step. "
            f"Answer with one JSON object and nothing else, with these keys: {', '.join(FIELDS[key])}.\n\n{source}")
    got = dhiplan._json(dhiplan._ask(ctx, s, req, e, user, code))
    sheet = _store(ctx, x, h, {f: got.get(f, "") for f in FIELDS[key]}, actor, status="draft", action="sheet-fill", source=_source(ctx, s, x))
    _record(ctx, s, x, e, sheet, actor)
    return sheet


# ---- the routine that keeps knowledge current
WEEK = 7 * 86400
PER_ROUND = 2  # sheets drafted in one round of the service, so it keeps sending and reading messages in between


def _kv(ctx, key: str, value=None):
    c = dhi.db(ctx)
    if value is None:
        row = c.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(row["v"]) if row else None
    c.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, json.dumps(value)))
    c.commit()
    return value


def check(ctx) -> dict:
    """Compare every sheet with what it was written from. Reads only; no AI."""
    s = studio.studio_ctx(ctx)
    known = {x["id"]: x for x in _subjects(ctx, s)}
    now, sources, stale = time.strftime("%Y-%m-%d %H:%M"), {}, 0
    for r in _sheets(ctx):
        if x := known.get(r["subject"]):
            current = sources.setdefault(x["id"], _source(ctx, s, x))
            old = r["layer"] != "director" and r.get("source") != current
            stale += old
            dhi.save(ctx, KIND, r["id"], {**r, "checked_at": now, "stale": old}, "routine", "check")
    _kv(ctx, "knowledge_checked", {"at": now, "ts": ctx.now()})
    _kv(ctx, "knowledge_failed", [])
    return {"checkedAt": now, "stale": stale}


def routine(ctx) -> None:
    """Run by the service: once a week check every sheet, then draft anew, a few per round, the stale or missing ones of the subjects a person
    put on weekly refresh. A redrafted sheet is a draft again until a person confirms it."""
    last = _kv(ctx, "knowledge_checked")
    if not last or ctx.now() - last["ts"] >= WEEK:
        check(ctx)
    weekly = _kv(ctx, "knowledge_weekly") or {}
    if not weekly or harness.background():  # redrafting needs a model: it waits in the notifications
        return
    s = studio.studio_ctx(ctx)
    failed, done = _kv(ctx, "knowledge_failed") or [], 0
    for sid, workflow in weekly.items():
        try:
            x = _subject(ctx, s, sid)
        except ChakraError:
            continue
        wf = next((w for w in _flows(s, x) if w["name"] == workflow), None)
        for h in _holders(s, x, wf):
            key = f"{sid}|{h['layer']}|{h['holderId']}|{h['workflow']}"
            row = _find(ctx, sid, h["layer"], h["holderId"], h["workflow"])
            if h["layer"] == "director" or not h["holderId"] or key in failed or (row and not row.get("stale")):
                continue
            try:
                _fill(ctx, s, x, h, wf, "routine", {"appId": "", "harness": dhichat.DEFAULT_HARNESS})
            except ChakraError as e:  # shown in the audit; not tried again until the next weekly check
                dhi.log(ctx, "routine", "failed", f"sheets/{key}", e.message)
                dhi.db(ctx).commit()
                _kv(ctx, "knowledge_failed", [*failed, key])
                failed.append(key)
            done += 1
            if done >= PER_ROUND:
                return


def status(ctx, req: dict) -> dict:
    """Every subject: how much is written and confirmed, what is stale, when it was last checked and updated, and whether it is refreshed weekly."""
    dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    weekly = _kv(ctx, "knowledge_weekly") or {}
    by: dict[str, list[dict]] = {}
    for r in _sheets(ctx):
        by.setdefault(r["subject"], []).append(r)
    rows = []
    for x in _subjects(ctx, s):
        mine = by.get(x["id"], [])
        flows = _flows(s, x)
        wf = next((w for w in flows if w["name"] == weekly.get(x["id"])), None)
        rows.append({"id": x["id"], "kind": x["kind"], "name": x["name"], "company": x["company"], "needed": len(_holders(s, x, wf)), "written": len(mine),
                     "confirmed": sum(r.get("status") == "confirmed" for r in mine), "stale": sum(bool(r.get("stale")) for r in mine),
                     "checkedAt": max((r.get("checked_at", "") for r in mine), default=""), "updatedAt": max((r.get("updated", "") for r in mine), default=""),
                     "weekly": x["id"] in weekly, "workflow": weekly.get(x["id"], "")})
    last = _kv(ctx, "knowledge_checked")
    return {"subjects": rows, "lastCheck": last["at"] if last else ""}


def check_now(ctx, req: dict) -> dict:
    dhi.actor_of(ctx, req, human=True)
    return check(ctx)


def weekly_save(ctx, req: dict) -> dict:
    """`{subject, on, workflow?}`: put a subject on the weekly refresh, or take it off. Only these spend AI time by themselves."""
    actor = dhi.actor_of(ctx, req, human=True)
    s = studio.studio_ctx(ctx)
    x = _subject(ctx, s, str(req.get("subject") or ""))
    weekly = _kv(ctx, "knowledge_weekly") or {}
    weekly.pop(x["id"], None)
    if req.get("on"):
        weekly[x["id"]] = str(req.get("workflow") or "")
    dhi.log(ctx, actor, "knowledge-weekly", x["id"], str(bool(req.get("on"))))
    _kv(ctx, "knowledge_weekly", weekly)
    return {"weekly": weekly}


COMMANDS = {("dhi", "knowledge-subjects"): subjects, ("dhi", "knowledge-subject"): subject, ("dhi", "sheet-save"): sheet_save, ("dhi", "sheet-fill"): sheet_fill,
            ("dhi", "knowledge-status"): status, ("dhi", "knowledge-check"): check_now, ("dhi", "knowledge-weekly"): weekly_save}
