"""Port the agents, skills and tasks of a Karma app into the studio as role templates, task templates, shared skills and genre packs.

`port.inventory` lists what a repository holds (read only) into the `port_map` content; the owner sets a disposition for each
asset; `port.apply` creates everything in one step, idempotently, and `port.report` says what became what. The source
repository is only ever read.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from . import briefs, studio, writes
from .errors import ChakraError

DISPOSITIONS = ("role", "task-of", "shared-skill", "genre-pack", "dev-tooling", "discard")
SKIP_DIRS = {"node_modules", "venv", ".venv", "__pycache__", "graphify-out", "build", "dist", "out", "site-packages"}
KINDS = ("agent-skill", "crew-agent", "crew-task", "crew-skill", "judge-rubric", "skill", "genre-pack")


# ---- reading a repository
def _walk(root: Path):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part.startswith(".") or part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        if p.is_file() and not rel.parts[-1].startswith("."):
            yield p, rel.as_posix()


def _front(text: str) -> dict:
    m = re.match(r"---\s*\n(.*?)\n---\s*(\n|$)", text, re.S)
    if not m:
        return {}
    try:
        data = yaml.safe_load(m.group(1))
        return data if isinstance(data, dict) else {}
    except yaml.YAMLError:
        return {}


def _yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (yaml.YAMLError, UnicodeDecodeError, OSError):
        return {}


def _line(text: object, limit: int = 240) -> str:
    return " ".join(str(text or "").split())[:limit]


def _classify(path: Path, rel: str):
    """(kind, name, description) of a file that is an agent, skill, task, rubric or genre pack; None for anything else."""
    parts, name = rel.split("/"), path.name
    if name == "SKILL.md":
        fm = _front(path.read_text("utf-8", errors="replace"))
        folder = parts[-2] if len(parts) > 1 else path.stem
        kind = "crew-skill" if "crews" in parts else "skill"
        return kind, str(fm.get("name") or folder), _line(fm.get("description"))
    if path.suffix == ".md" and "agent" in parts and "skills" in parts and len(parts) >= 3 and parts[-3] == "skills":
        fm = _front(path.read_text("utf-8", errors="replace"))
        return "agent-skill", str(fm.get("name") or f"{parts[-2]}-{path.stem}"), _line(fm.get("description"))
    if path.suffix in (".yaml", ".yml") and len(parts) > 1 and parts[-2] in ("agents", "tasks"):
        data = _yaml(path)
        body = data.get("agent" if parts[-2] == "agents" else "task")
        if not isinstance(body, dict):  # e.g. a skill's `agents/openai.yaml` interface file is not a crew member
            return None
        if parts[-2] == "agents":
            return "crew-agent", str(body.get("role") or path.stem), _line(body.get("goal"))
        return "crew-task", str(body.get("name") or path.stem), _line(body.get("description"))
    if path.suffix == ".json" and "judges" in parts:
        data = {}
        try:
            data = json.loads(path.read_text("utf-8"))
        except (ValueError, OSError):
            pass
        d = data if isinstance(data, dict) else {}
        return "judge-rubric", str(d.get("name") or d.get("id") or f"{parts[-2]}/{path.stem}"), _line(d.get("description") or d.get("question"))
    if name == "pack.yaml" and len(parts) > 2 and parts[-3] == "genres":
        data = _yaml(path)
        return "genre-pack", str(data.get("label") or data.get("id") or parts[-2]), _line(f"genre pack {data.get('id', parts[-2])}")
    return None


def inventory(ctx, req: dict) -> dict:
    app = studio._one_of(studio._t(req, "app", required=True), studio.APPS, "app")
    root = Path(studio._t(req, "repoPath", required=True))
    if not root.is_dir():
        raise ChakraError("not_found", f"no repository folder at {root}")
    only = [str(x).lower() for x in req.get("only") or []]  # optional slice: keep sources containing any of these texts
    content = ctx.registry.get("port_map")
    known = {r["source"]: r for r in studio._rows(ctx, "port_map", app=app)}
    found, new = [], 0
    for path, rel in _walk(root):
        if only and not any(o in rel.lower() for o in only):
            continue
        c = _classify(path, rel)
        if not c:
            continue
        kind, name, desc = c
        found.append({"kind": kind, "name": name, "source": rel, "description": desc})
        if rel in known:
            continue
        rec = {col: "" for col in content.columns} | {"id": writes.next_id(ctx.db, content), "app": app, "kind": kind, "name": name, "source": rel, "description": desc}
        studio._store_no_commit(ctx, content, rec)
        known[rel] = rec
        new += 1
    ctx.db.commit()
    return {"app": app, "assets": found, "added": new, "total": len(found)}


# ---- the mapping
def _target(text: str) -> dict:
    return {k.strip(): v.strip() for k, _, v in (p.partition("=") for p in text.split(";") if "=" in p)}


def _problems(ctx, app: str) -> list[dict]:
    rows = studio._rows(ctx, "port_map", app=app)
    by_id = {r["id"]: r for r in rows}
    bad = []
    for r in rows:
        d, t = r["disposition"].strip(), _target(r["target"])
        why = ""
        if not d:
            why = "no disposition"
        elif d not in DISPOSITIONS:
            why = f"unknown disposition '{d}'"
        elif d == "discard" and not r["reason"].strip():
            why = "discard needs a reason"
        elif d == "role" and not (t.get("section") and t.get("department") and t.get("level") in studio.LEVELS):
            why = "role needs target section=..;department=..;level=owner|lead|specialist"
        elif d == "task-of" and by_id.get(r["target"].strip(), {}).get("disposition") != "role":
            why = "task-of needs the id of a row whose disposition is role"
        if why:
            bad.append({"id": r["id"], "name": r["name"], "source": r["source"], "problem": why})
    return bad


def validate(ctx, req: dict) -> dict:
    app = studio._one_of(studio._t(req, "app", required=True), studio.APPS, "app")
    bad = _problems(ctx, app)
    return {"complete": not bad and bool(studio._rows(ctx, "port_map", app=app)), "missing": bad}


def apply(ctx, req: dict) -> dict:
    app = studio._one_of(studio._t(req, "app", required=True), studio.APPS, "app")
    repo = Path(studio._t(req, "repoPath", required=True)) if req.get("repoPath") else None
    rows = studio._rows(ctx, "port_map", app=app)
    if not rows:
        raise ChakraError("validation_failed", "nothing to apply: run port.inventory first")
    bad = _problems(ctx, app)
    if bad:
        b = bad[0]
        raise ChakraError("validation_failed", f"{b['name']} ({b['source']}): {b['problem']}" + (f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""))
    made = {"roles": 0, "tasktemplates": 0, "skills": 0, "genres": 0}
    c = {k: ctx.registry.get(k) for k in ("role_templates", "task_templates", "skills", "genre_packs")}
    have = {"role": {r["source"]: r for r in studio._rows(ctx, "role_templates")}, "task": {r["source"] for r in studio._rows(ctx, "task_templates")},
            "skill": {r["name"]: r for r in studio._rows(ctx, "skills")}, "genre": {r["parameters"] for r in studio._rows(ctx, "genre_packs")}}
    order = {"shared-skill": 0, "role": 1, "task-of": 2, "genre-pack": 3}
    try:
        for r in sorted((x for x in rows if x["disposition"] in order), key=lambda x: order[x["disposition"]]):
            d, t, src = r["disposition"], _target(r["target"]), r["source"]
            detail = _detail(repo, src, r["kind"])
            if d == "shared-skill":
                if r["name"] not in have["skill"]:
                    rec = {col: "" for col in c["skills"].columns} | {"id": writes.next_id(ctx.db, c["skills"]), "name": r["name"], "source_path": f"{app}:{src}",
                                                                      "description": r["description"], "status": "active"}
                    studio._store_no_commit(ctx, c["skills"], rec)
                    have["skill"][r["name"]] = rec
                    made["skills"] += 1
            elif d == "role":
                if src not in have["role"]:
                    ids = [have["skill"][s]["id"] for s in detail.get("skills", []) if s in have["skill"]]
                    rec = {col: "" for col in c["role_templates"].columns} | {
                        "id": writes.next_id(ctx.db, c["role_templates"]), "name": r["name"], "app": app, "section": t["section"], "category": t.get("category", ""),
                        "department": t["department"], "level": t["level"], "goal_template": detail.get("goal") or r["description"], "skill_ids": ";".join(ids),
                        "rubric": detail.get("backstory", ""), "source": src, "status": "active"}
                    studio._store_no_commit(ctx, c["role_templates"], rec)
                    have["role"][src] = rec
                    made["roles"] += 1
            elif d == "task-of":
                if src not in have["task"]:
                    role = next(x for x in rows if x["id"] == r["target"].strip())
                    owner = have["role"].get(role["source"])
                    if owner is None:  # the role row was applied before; find its template by source
                        raise ChakraError("validation_failed", f"the role of {r['name']} is not ported")
                    rec = {col: "" for col in c["task_templates"].columns} | {
                        "id": writes.next_id(ctx.db, c["task_templates"]), "role_template_id": owner["id"], "title": r["name"],
                        "objective": detail.get("objective") or r["description"], "output_schema": detail.get("output", ""), "tools": ";".join(detail.get("tools", [])),
                        "skill_ids": ";".join(have["skill"][s]["id"] for s in detail.get("skills", []) if s in have["skill"]),
                        "source": src, "needs_decomposition": "TRUE", "status": "active"}
                    studio._store_no_commit(ctx, c["task_templates"], rec)
                    have["task"].add(src)
                    made["tasktemplates"] += 1
            elif d == "genre-pack":
                key = json.dumps({"source": f"{app}:{src}"})
                if key not in have["genre"]:
                    rec = {col: "" for col in c["genre_packs"].columns} | {"id": writes.next_id(ctx.db, c["genre_packs"]), "name": r["name"],
                                                                         "description": r["description"], "parameters": key, "status": "active"}
                    studio._store_no_commit(ctx, c["genre_packs"], rec)
                    have["genre"].add(key)
                    made["genres"] += 1
        ctx.db.commit()
    except BaseException:
        ctx.db.rollback()
        raise
    left = sum(1 for r in rows if r["disposition"] == "dev-tooling")
    discarded = [{"name": r["name"], "source": r["source"], "reason": r["reason"]} for r in rows if r["disposition"] == "discard"]
    assets = briefs.import_assets(ctx, app, repo) if repo else {}  # skill and genre-rule text, so runs never read the repository
    return {**made, "discarded": len(discarded), "leftInPlace": left, "changed": sum(made.values()), "assets": assets}


def _detail(repo: Path | None, rel: str, kind: str) -> dict:
    """Extra fields read from the source file (when the repository path is given); the repository is never written."""
    if repo is None or not (repo / rel).is_file():
        return {}
    p = repo / rel
    if kind == "crew-agent":
        a = _yaml(p).get("agent") or {}
        return {"goal": _line(a.get("goal"), 600), "backstory": _line(a.get("backstory"), 600), "skills": [str(s) for s in a.get("skills") or []]}
    if kind == "crew-task":
        t = _yaml(p).get("task") or {}
        return {"objective": _line(t.get("description"), 1200), "output": _line(t.get("expected_output"), 1200)}
    if kind == "agent-skill":
        fm = _front(p.read_text("utf-8", errors="replace"))
        text = p.read_text("utf-8", errors="replace")
        goal = re.search(r"\*\*Goal\.\*\*\s*(.+)", text)
        back = re.search(r"\*\*Backstory\.\*\*\s*(.+)", text)
        tools = fm.get("tools") if isinstance(fm.get("tools"), list) else []
        return {"goal": _line(goal.group(1) if goal else "", 600), "backstory": _line(back.group(1) if back else "", 600), "tools": [str(x) for x in tools],
                "objective": _line(fm.get("description"), 1200)}
    return {}


def report(ctx, req: dict) -> dict:
    app = studio._one_of(studio._t(req, "app", required=True), studio.APPS, "app")
    rows = studio._rows(ctx, "port_map", app=app)
    if not rows:
        raise ChakraError("not_found", f"nothing was inventoried for {app}")
    roles = {r["source"]: r for r in studio._rows(ctx, "role_templates")}
    tasks = {r["source"]: r for r in studio._rows(ctx, "task_templates")}
    skills = {r["name"]: r for r in studio._rows(ctx, "skills")}
    lines = [f"# Porting report: {app}", "", f"{len(rows)} assets. Source repositories were not changed.", ""]
    for d in DISPOSITIONS:
        part = [r for r in rows if r["disposition"] == d]
        if not part:
            continue
        lines += [f"## {d} ({len(part)})", ""]
        for r in part:
            made = {"role": roles.get(r["source"], {}).get("id"), "task-of": tasks.get(r["source"], {}).get("id"), "shared-skill": skills.get(r["name"], {}).get("id")}.get(d)
            note = {"discard": f" - discarded: {r['reason']}", "dev-tooling": " - left in place (development tooling)"}.get(d, f" -> {made}" if made else " -> not applied yet")
            lines.append(f"- {r['name']} (`{r['source']}`){note}")
        lines.append("")
    pending = [r for r in rows if r["disposition"] not in DISPOSITIONS]
    if pending:
        lines += [f"## no disposition yet ({len(pending)})", ""] + [f"- {r['name']} (`{r['source']}`)" for r in pending] + [""]
    path = studio.studio_root(ctx) / "porting" / f"report-{app}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(lines)
    path.write_text(text, "utf-8")
    return {"path": str(path), "text": text, "assets": len(rows)}


COMMANDS = {
    ("studio", "port-inventory"): inventory, ("studio", "port-validate"): validate, ("studio", "port-apply"): apply, ("studio", "port-report"): report,
}
