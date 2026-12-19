"""The knowledge admin's check: `knowledge.audit`. The health report's checks are deterministic: they count, compare dates and follow links, and give the same answer every time. These are the other half, a judgement,
made by an AI employee holding the company's **knowledge admin** role (chosen with the workflow setup). The admin reads everything of a store, its data, common knowledge, private knowledge and the knowledge
written for each role and each employee, which no other role reads in full, and answers whether it is healthy: accurate to the data, complete for what the store needs, consistent between common, private and
role knowledge, and (for a role) usable by the people in it.

One check is of a store, one of a store as seen by a role. The answer is kept (kind `knowaudit`, the newest per store and role) with who gave it, the harness and model, and when, and is addressed to the store's
owners, who see it in Health. It is a model's opinion: run it again and it may differ, and it changes no status. A model runs, so a signed-in person starts it, never the background service.
"""
from __future__ import annotations

import json
import re
import time

from . import agents, harness, knowdata, knowflow, records, stores, studio
from .errors import ChakraError

KIND = "knowaudit"
LIMIT = 45_000  # characters the admin reads in one check; more is cut and the answer says so
STORE_CHECKS = (("accurate", "every claim in the common and private knowledge is supported by the data"), ("complete", "the data and knowledge cover what the store needs"),
                ("consistent", "common, private and role knowledge do not contradict each other or the data"), ("safe", "nothing in common knowledge belongs only in private knowledge"),
                ("current", "the knowledge is not behind the data or out of date"))
ROLE_CHECKS = (("grounded", "what is written for the role is supported by the store's data and common knowledge"), ("usable", "it gives the role what it needs to do its work"),
               ("consistent", "it does not contradict the common knowledge or the data"), ("present", "every employee of the role has knowledge of their own and a memory"))


def _text(title: str, docs: list[dict]) -> str:
    return "".join(f"\n### {title}: {d['title']}\n{d['body']}\n" for d in docs)


def _material(folder, define: dict, role: str, held: list[dict]) -> tuple[str, bool]:
    parts = [_text("DATA", knowdata._docs(folder / "data")), _text("COMMON", knowdata._docs(folder / "common")), _text("PRIVATE", knowdata._docs(folder / "private"))]
    if role:
        parts.append(_text(f"WRITTEN FOR THE ROLE {role}", knowdata._docs(folder / "roles" / stores.slug(role))))
        for e in held:
            parts.append(_text(f"OWN KNOWLEDGE AND MEMORY OF {e['name']}", knowdata._docs(folder / "employees" / e["id"])))
    else:
        for sub in sorted((folder / "roles").iterdir()) if (folder / "roles").is_dir() else []:
            parts.append(_text(f"WRITTEN FOR THE ROLE {sub.name}", knowdata._docs(sub)))
    body = "".join(parts)
    return body[:LIMIT], len(body) > LIMIT


def _parse(text: str, checks) -> dict:
    found = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(found.group(0)) if found else {}
    except ValueError:
        data = {}
    names = [c for c, _ in checks]
    got = {str(x.get("check")): x for x in data.get("checks", []) if isinstance(x, dict)}
    rows = [{"check": c, "state": got.get(c, {}).get("state") if got.get(c, {}).get("state") in ("ok", "weak", "bad") else "weak", "note": str(got.get(c, {}).get("note", "not answered"))[:500]} for c in names]
    return {"checks": rows, "fixes": [str(x)[:300] for x in data.get("fixes", [])], "summary": str(data.get("summary", ""))[:600]}


def audit(ctx, req: dict) -> dict:
    """`{store, role?, harness?, model?}`: the knowledge admin checks the store, or the store as the role has it, and the answer is kept for the store's owners."""
    actor = stores._writer(req)
    if harness.background():
        raise ChakraError("forbidden", "the background service runs no model")
    folder = knowdata._folder(ctx, records.text(req, "store", required=True))
    define = knowdata._define(folder)
    s = studio.studio_ctx(ctx)
    cfg = knowflow._config(ctx, define["app"])
    name = str(cfg.get("admin") or "")
    if not name:
        raise ChakraError("validation_failed", "choose the knowledge admin role first (Stores tab > Workflow)")
    admin = agents.by_role(s, name, define["app"])
    if not admin:
        raise ChakraError("not_found", f"Employee not found: nobody holds the knowledge admin role {name}")
    role = records.text(req, "role")
    roles = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    held = [e for e in agents.active(s) if e["app"] == define["app"] and roles.get(e["role_template_id"]) == role] if role else []
    if role and not held:
        raise ChakraError("not_found", f"Employee not found: nobody holds the role {role}")
    checks = ROLE_CHECKS if role else STORE_CHECKS
    body, cut = _material(folder, define, role, held)
    if not body.strip():
        raise ChakraError("validation_failed", "the store has nothing to check yet")
    needs = "\n".join(f"- {x}" for x in define["needs"]) or "(none listed: judge against the purpose)"
    who = f"the role {role} ({len(held)} employee(s): {', '.join(e['name'] for e in held)})" if role else "the whole store"
    user = (f"You are the knowledge admin. Check the health of {who} in the store \"{define['title']}\" of {define['app']}. Use only what is given; do not fill gaps from your own knowledge.\n"
            f"PURPOSE: {define['purpose']}\nNEEDS:\n{needs}\nOWNERS: {', '.join(define['owners'])}\n\nCHECKS (answer each; state is ok, weak or bad):\n" + "\n".join(f"- {c}: {t}" for c, t in checks)
            + f"\n\nEVERYTHING OF THE STORE:\n{body}\n\n"
            'Reply with one JSON object only: {"checks":[{"check":"<name>","state":"ok|weak|bad","note":"<why, naming documents>"}],"fixes":["<what the owners should do>"],"summary":"<two sentences for the owners>"}')
    answer = agents.ask(ctx, s, {"harness": req.get("harness") or "", "model": req.get("model") or ""}, admin, user)
    got = _parse(str(answer), checks)
    if not got["summary"] and all(c["note"] == "not answered" for c in got["checks"]):
        raise ChakraError("runtime_error", "the admin's answer could not be read; run it again or try another model")
    key = f"{folder.name}|{role}" if role else folder.name
    row = got | {"store": folder.name, "role": role, "for": define["owners"], "admin": admin["name"], "adminRole": name, "harness": req.get("harness") or agents.DEFAULT_HARNESS,
                 "model": str(req.get("model") or "(the harness's own)"), "at": time.strftime("%Y-%m-%d %H:%M"), "cut": cut, "by": actor}
    records.save(ctx, KIND, key, row, actor, "audit")
    return {"audit": row}


def latest(ctx) -> dict[str, dict]:
    return {r["id"]: {k: v for k, v in r.items() if k != "id"} for r in records.rows(ctx, KIND)}


COMMANDS = {("knowledge", "audit"): audit}
