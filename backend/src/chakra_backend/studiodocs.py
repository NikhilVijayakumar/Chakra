"""Markdown for the studio: one OKF concept per employee, task and skill, a bundle of them on disk, the project memory, and a workflow
shown step by step (stage, who, what goes in and out, in what order).

A concept is a markdown file with front matter (type, title, description, status, generated) and `# Section` headings. Employees link to
their tasks and skills, tasks link to their skills and the people who do them; links are relative, so the folder is a self-contained OKF bundle.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import portraits, studio, studioprojects, vfs
from .errors import ChakraError

KINDS = {"employee": ("Employee", "employees"), "task": ("Task", "tasks"), "skill": ("Skill", "skills")}
PROFILE = {
    "okf_version": "0.2", "description": "Chakra studio bundle: the people, tasks and skills of one app's virtual studio.",
    "required_fields": ["type", "title", "description", "status", "generated"], "status_values": ["draft", "stable", "deprecated"],
    "types": {"Employee": "employees", "Task": "tasks", "Skill": "skills"}, "actor_pattern": "^(human:[a-z0-9._-]+|process:[a-z0-9._-]+|[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)$",
    "forbidden_text": [], "max_lines": 400,
}
MEMORY = "memory.md"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _q(text: str) -> str:
    return '"' + " ".join(str(text).split()).replace('"', "'") + '"'


def _doc(kind: str, title: str, description: str, status: str, tags: list[str], body: str) -> str:
    head = ["---", f"type: {KINDS[kind][0]}", f"title: {_q(title)}", f"description: {_q(description)}",
            f"status: {status}", f"tags: [{', '.join(tags)}]", f"generated: {{ by: process:chakra-studio, at: {_now()} }}", "---", ""]
    return "\n".join(head) + body.strip() + "\n"


def _links(items: list[tuple[str, str, str]]) -> str:
    """Bullet list of `(label, folder, id)` as relative links."""
    return "\n".join(f"- [{label}](../{folder}/{i}.md)" for label, folder, i in items) or "- None."


def _roles(ctx) -> dict:
    return {r["id"]: r for r in studio._rows(ctx, "role_templates")}


def employee_md(ctx, emp_id: str) -> tuple[str, str]:
    prof = studio.employee_get(ctx, {"employeeId": emp_id})["employee"]
    boss = next((e for e in studio._rows(ctx, "virtual_employees") if e["id"] == prof["reports_to"]), None)
    boss_link = f"[{boss['name']}]({boss['id']}.md)" if boss else "Nobody."
    prompt = prof.get("portrait_prompt") or portraits.build_prompt(prof, prof.get("role_name", ""))
    stages = "\n".join(f"- {'**Active**' if s['active'] else 'Not active'} · {s['position']}. {s['name']} ({s['tasks']} tasks): {s['description']}" for s in prof["stages"]) or "- None."
    body = (f"# Summary\n{prof['name']} is the {prof.get('role_name') or prof['department']} of the {prof['section']} section"
            f"{'' if prof['active'] else ' (not active)'}. Department: {prof['department']}. Level: {prof['level']}.\n\n"
            f"# Core responsibility\n{prof['responsibility'] or 'Not written yet.'}\n\n# Goal\n{prof['goal']}\n\n# Backstory\n{prof['backstory']}\n\n"
            f"# Reports to\n{boss_link}\n\n# Stages\n{stages}\n\n"
            f"# Tasks\n{_links([(t['title'], 'tasks', t['id']) for t in prof['tasks']])}\n\n"
            f"# Skills\n{_links([(s['name'], 'skills', s['id']) for s in _skill_rows(ctx, prof['skills'])])}\n\n"
            f"# Portrait prompt\n{prompt}\n\n# Portrait image\n{prof['portrait_path'] or 'Not generated yet.'}\n")
    return prof["name"], _doc("employee", prof["name"], f"{prof.get('role_name') or prof['department']}: {prof['responsibility'] or prof['goal']}",
                              "stable" if prof["active"] else "deprecated", ["employee", prof["section"].lower(), prof["level"]], body)


def _skill_rows(ctx, names: list[str]) -> list[dict]:
    return [s for s in studio._rows(ctx, "skills") if s["name"] in names]


def task_md(ctx, task_id: str) -> tuple[str, str]:
    t = studio._get(ctx, "task_templates", task_id, "task template")
    role = _roles(ctx).get(t["role_template_id"], {})
    stages = {s["id"]: s for s in studio._rows(ctx, "stages")}
    mine = [stages[i] for i in studio._split(t["stage"]) if i in stages]
    skills = {s["id"]: s for s in studio._rows(ctx, "skills")}
    ids = list(dict.fromkeys([*studio._split(t["skill_ids"]), *studio._split(role.get("skill_ids", ""))]))
    who = [e for e in studio._rows(ctx, "virtual_employees") if e["role_template_id"] == t["role_template_id"] and e["status"] == "active"]
    rev = _roles(ctx).get(t["reviewer_role_id"], {})
    body = (f"# Objective\n{t['objective'] or t['title']}\n\n# Done by\n{role.get('name', 'Nobody')} ({len(who)} {'person' if len(who) == 1 else 'people'}): "
            + (", ".join(f"[{e['name']}](../employees/{e['id']}.md)" for e in who[:8]) or "nobody yet") + "\n\n"
            f"# Stages\n" + ("\n".join(f"- {s['position']}. {s['name']}" for s in mine) or "- None.") + "\n\n"
            f"# Input\n{t['input_spec'] or 'None given.'}\n\n# Expected output\n{t['output_schema'] or 'None given.'}\n\n# Acceptance\n{t['acceptance'] or 'None given.'}\n\n"
            f"# Skills\n{_links([(skills[i]['name'], 'skills', i) for i in ids if i in skills])}\n\n# Reviewed by\n{rev.get('name', 'Nobody')}\n")
    return t["title"], _doc("task", t["title"], t["objective"] or t["title"], "stable" if t["status"] == "active" else "deprecated", ["task", role.get("section", "").lower()], body)


def skill_md(ctx, skill_id: str) -> tuple[str, str]:
    s = studio._get(ctx, "skills", skill_id, "skill")
    text = (vfs.read(ctx, f"skills/{s['id']}.md") or "").strip()
    if text.startswith("---"):  # the ported file's own front matter is dropped, ours replaces it
        text = text.split("---", 2)[-1].strip()
    roles = [r for r in studio._rows(ctx, "role_templates") if s["id"] in studio._split(r["skill_ids"])]
    tasks = [t for t in studio._rows(ctx, "task_templates") if s["id"] in studio._split(t["skill_ids"])]
    body = (f"# Summary\n{s['description'] or s['name']}\n\n# Instructions\n{text or 'No text yet (run asset-import).'}\n\n"
            f"# Used by roles\n" + ("\n".join(f"- {r['name']}" for r in roles) or "- None.") + f"\n\n# Used by tasks\n{_links([(t['title'], 'tasks', t['id']) for t in tasks])}\n")
    return s["name"], _doc("skill", s["name"], s["description"] or s["name"], "stable" if s["status"] == "active" else "deprecated", ["skill"], body)


def doc_get(ctx, req: dict) -> dict:
    """The markdown of one employee, task template or skill: `{kind, id}`."""
    studio._gate(ctx, req)
    kind = studio._one_of(studio._t(req, "kind", required=True), tuple(KINDS), "kind")
    title, md = {"employee": employee_md, "task": task_md, "skill": skill_md}[kind](ctx, studio._t(req, "id", required=True))
    return {"kind": kind, "id": req["id"], "title": title, "markdown": md}


def docs_export(ctx, req: dict) -> dict:
    """Write the OKF bundle of one app (its active people, their tasks and skills) under studio/okf/<app>/."""
    studio._owner(ctx, req)
    app = studio._one_of(studio._t(req, "app") or getattr(ctx, "scope", None) or "", studio.known_apps(ctx), "app")
    root = studio.studio_root(ctx) / "okf" / app
    emps = [e for e in studio._rows(ctx, "virtual_employees") if e["app"] == app and e["status"] == "active"]
    tasks = {t["id"] for e in emps for t in studio.employee_get(ctx, {"employeeId": e["id"]})["employee"]["tasks"]}
    skills = {s["id"] for t in tasks for s in studio._rows(ctx, "skills") if s["id"] in studio._split(studio._get(ctx, "task_templates", t, "task")["skill_ids"])}
    skills |= {s["id"] for r in _roles(ctx).values() if r["app"] == app for s in studio._rows(ctx, "skills") if s["id"] in studio._split(r["skill_ids"])}
    made = {"employees": {e["id"]: employee_md(ctx, e["id"]) for e in emps}, "tasks": {i: task_md(ctx, i) for i in sorted(tasks)}, "skills": {i: skill_md(ctx, i) for i in sorted(skills)}}
    root.mkdir(parents=True, exist_ok=True)
    (root / "profile.json").write_text(json.dumps(PROFILE, indent=2), "utf-8")
    (root / "log.md").write_text(f"# Knowledge log\n\n## {_now()[:10]}\n\nExported by chakra studio.\n", "utf-8")
    for folder, items in made.items():
        d = root / folder
        d.mkdir(exist_ok=True)
        for old in d.glob("*.md"):
            old.unlink()
        for i, (_, md) in items.items():
            (d / f"{i}.md").write_text(md, "utf-8")
        (d / "index.md").write_text(f"# {folder.title()}\n\n" + "\n".join(f"- [{t}]({i}.md)" for i, (t, _) in items.items()) + "\n", "utf-8")
    (root / "index.md").write_text(f"---\nokf_version: \"0.2\"\n---\n\n# {app} studio\n\nThe people, tasks and skills of the {app} virtual studio.\n\n"
                                   + "\n".join(f"- [{f.title()}]({f}/) - {len(v)} files." for f, v in made.items()) + "\n", "utf-8")
    return {"folder": str(root), "employees": len(emps), "tasks": len(tasks), "skills": len(skills)}


# ---- project memory: one markdown file in the project's artifacts, appended to by people and by finished tasks
def _me(req: dict) -> dict:
    return {k: req[k] for k in ("appId", "actorId", "taskId") if k in req}  # an assignee saves a file only for their own task


def memory_read(ctx, req: dict) -> str:
    try:
        return studioprojects.artifact_read(ctx, _me(req) | {"projectId": req.get("projectId"), "path": MEMORY})["content"]
    except ChakraError as e:
        if e.code == "not_found":
            return ""
        raise


def memory_get(ctx, req: dict) -> dict:
    return {"content": memory_read(ctx, req)}


def memory_add(ctx, req: dict) -> dict:
    """Add one note to the project's memory: `{projectId, text, by?}`. Later tasks of the project read it in their brief."""
    text = " ".join(studio._t(req, "text", required=True, limit=1200).split())
    cur = memory_read(ctx, req) or "# Project memory\n\nWhat the team has decided and finished, newest last.\n\n"
    line = f"- {_now()[:10]} {studio._t(req, 'by', limit=80) or 'owner'}: {text}\n"
    out = studioprojects.artifact_save(ctx, _me(req) | {"projectId": req.get("projectId"), "path": MEMORY, "content": cur.rstrip("\n") + "\n" + line, "reason": "memory"})
    return {"path": out["path"], "version": out["version"]}


COMMANDS = {("studio", "doc-get"): doc_get, ("studio", "docs-export"): docs_export, ("studio", "memory-get"): memory_get, ("studio", "memory-add"): memory_add}
