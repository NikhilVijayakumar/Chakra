"""A lean copy of the plot workflow (pitch to events): one step for the work of one department in one stage, one code measure and one QA sign-off per stage.

The long flow gives every specialist task its own step, then a lead's review, then two QA reviews per area. Here the stage's agreement is made by a plan round (draft, challenge, final,
agree) when the stage starts (`plotflow.stage_plan`), the department's lead does its part in one step with its specialists' skills, plain code measures the outputs, and the QA lead signs the
stage off. Fixes and audits are made on demand. Templates are new rows; the long workflow is kept (inactive) and its templates are not changed.

python scripts/plot_lean_flow.py [genre ...]            show what would be built (default: all four genres)
python scripts/plot_lean_flow.py [genre ...] --apply    back up the database, then build them (running it again changes nothing)
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

FLOWS = {"Psychological thriller": "WF011", "Action-crime thriller": "WF010", "Romantic drama": "WF012", "Romantic thriller": "WF013"}  # the long flow of each genre
SOURCE_FLOW = "WF011"


def name_of(genre: str) -> str:
    return f"Plot (lean): pitch to events · {genre}"  # ends with the genre, as the app looks for it
MARK = "lean:"  # the `source` of the templates made here
LEVELS = ("lead", "specialist", "head", "owner", "director")


def _slug(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", x.lower()).strip("-")


def plan(ctx, genre: str = "Psychological thriller") -> dict:
    wf = next(w for w in studio._rows(ctx, "workflows") if w["id"] == FLOWS[genre])
    steps = json.loads(wf["steps"])
    tpls = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    stages = {r["id"]: r for r in studio._rows(ctx, "stages")}
    order = list(dict.fromkeys(s["stage"] for s in steps))
    by = {s["key"]: s for s in steps}
    kind = lambda s: tpls[s["taskTemplateId"]]["kind"] or "work"  # noqa: E731
    keep = lambda s: kind(s) == "work" and not tpls[s["taskTemplateId"]]["title"].startswith("Review ")  # noqa: E731

    def up(key: str, seen: set) -> list[str]:  # the kept steps a dropped step stood for
        if key in seen:
            return []
        seen.add(key)
        return [key] if keep(by[key]) else [k for d in by[key]["dependsOn"] for k in up(d, seen)]

    groups: dict[tuple, list[dict]] = {}
    for s in steps:
        if keep(s):
            r = roles[tpls[s["taskTemplateId"]]["role_template_id"]]
            groups.setdefault((s["stage"], r["department"]), []).append(s)
    out = []
    for sid in order:
        mine = [(d, g) for (st, d), g in groups.items() if st == sid]
        signoff = next((tpls[s["taskTemplateId"]] for s in steps if s["stage"] == sid and kind(s) == "qa_signoff"), None)
        check = next((tpls[s["taskTemplateId"]] for s in steps if s["stage"] == sid and kind(s) == "qa_check"), None)
        out.append({"stage": sid, "name": stages[sid]["name"], "groups": mine, "signoff": signoff, "check": check})
    return {"genre": genre, "wf": wf, "steps": steps, "tpls": tpls, "roles": roles, "out": out, "up": up, "by": by}


def show(p: dict) -> None:
    total = 0
    for st in p["out"]:
        print(f"\n{st['name']}")
        for dept, g in st["groups"]:
            structured = [s for s in g if p["tpls"][s["taskTemplateId"]]["output_schema"].lstrip().startswith("{")]
            print(f"  {dept}: {len(g)} tasks -> 1 step" + (f"  ({len(structured)} with JSON output)" if structured else ""))
        total += len(st["groups"]) + 2
    print(f"\nsteps: {total} (work + one measure + one sign-off per stage); the long flow has {len(p['steps'])}")


def build(ctx, p: dict) -> dict:
    tpls, roles = p["tpls"], p["roles"]
    have = {t["title"]: t for t in studio._rows(ctx, "task_templates") if (t.get("source") or "").startswith(MARK)}
    make_t = studio._simple_add("task_templates")
    update_t = studio._simple_update("task_templates")
    new_steps: list[dict] = []
    gate: list[str] = []
    made = {"templates": 0, "steps": 0}
    keymap: dict[str, str] = {}

    def template(title: str, fields: dict) -> dict:
        req = {"actor": "plotlean", "title": title, "source": f"{MARK}{p['wf']['id']}", **fields}
        if title in have:
            return update_t(ctx, {"id": have[title]["id"], **req})["task_template"]
        made["templates"] += 1
        return make_t(ctx, req)["task_template"]

    for st in p["out"]:
        mine: list[str] = []
        stage_keys = {}
        for dept, g in st["groups"]:
            ts = [tpls[s["taskTemplateId"]] for s in g]
            rs = [roles[t["role_template_id"]] for t in ts]
            lead = next((r for r in rs if r["level"] == "lead"), min(rs, key=lambda r: LEVELS.index(r["level"]) if r["level"] in LEVELS else 9))
            skills = list(dict.fromkeys(i for r in [lead] for i in studio._split(r["skill_ids"])))
            skills += [i for t in ts for i in studio._split(t["skill_ids"]) if i not in skills]
            parts = "\n".join(f"{n}. {t['title']}: {t['objective']}" for n, t in enumerate(ts, 1))
            outs = "\n".join(f"- ## {t['title']}: {t['output_schema'] or 'text'}" for t in ts)
            title = f"{st['name']}: {dept} (one piece)" + ("" if p["genre"] == "Psychological thriller" else f" [{p['genre']}]")
            tpl = template(title, {
                "roleTemplateId": lead["id"], "stage": [st["stage"]], "genres": studio._split(ts[0]["genres"]), "skillIds": skills[:40], "tools": list(dict.fromkeys(i for t in ts for i in studio._split(t["tools"]))),
                "objective": (("Begin your answer with one line `Title: <a working title for the story>`: it names the project. If the owner gave an idea, build on it; if not, invent an original one. " if st is p["out"][0] else "")
                              + "Do all of these as one piece, in this order, then check your own work against the agreed plan of the stage and the knowledge pack before you answer. "
                              f"You carry the skills of your whole department.\n{parts}")[:12000],
                "inputSpec": "The agreed stage plan, the work of the earlier stages, and the knowledge pack.", "outputSchema": f"One section for each part, headed with its title:\n{outs}"[:8000],
                "acceptance": "\n".join(t["acceptance"] for t in ts if t["acceptance"])[:3000], "retryMax": str(max(int(t["retry_max"] or 2) for t in ts)), "runtimes": [], "kind": "", "reviews": []})
            key = f"{_slug(st['name'])}-{_slug(dept)}"
            stage_keys[dept] = key
            for s in g:
                keymap[s["key"]] = key
            deps = []
            for s in g:
                for d in s["dependsOn"]:
                    for k in p["up"](d, set()):
                        if keymap.get(k) and keymap[k] != key and keymap[k] not in deps:
                            deps.append(keymap[k])
            new_steps.append({"key": key, "taskTemplateId": tpl["id"], "dependsOn": [*gate, *deps], "stage": st["stage"]})
            mine.append(key)
        # a department waiting for one that comes later in this stage would never start: keep the earlier-first order
        pos = {k: i for i, k in enumerate(mine)}
        for s in new_steps[-len(mine):]:
            s["dependsOn"] = [d for d in s["dependsOn"] if d not in pos or pos[d] < pos[s["key"]]]
        measure = None
        if st["check"]:
            c = st["check"]
            tpl = template(f"Measure the {st['name']} outputs" + ("" if p["genre"] == "Psychological thriller" else f" [{p['genre']}]"), {"roleTemplateId": c["role_template_id"], "stage": [st["stage"]], "runtimes": ["deterministic"], "kind": "qa_check", "inputSpec": c["input_spec"],
                                                                    "outputSchema": c["output_schema"], "reviews": [new_steps[i]["taskTemplateId"] for i in range(len(new_steps) - len(mine), len(new_steps))],
                                                                    "objective": c["objective"], "genres": studio._split(c["genres"])})
            measure = f"{_slug(st['name'])}-measure"
            new_steps.append({"key": measure, "taskTemplateId": tpl["id"], "dependsOn": list(mine), "stage": st["stage"]})
        if st["signoff"]:
            sg = st["signoff"]
            new_steps.append({"key": f"{_slug(st['name'])}-signoff", "taskTemplateId": sg["id"], "dependsOn": [*mine, *([measure] if measure else [])], "stage": st["stage"],
                              "title": "Sign off the stage", "objective": ("Judge the whole stage against the plan that was agreed for it. Read the measures report, then the work. Check it against the knowledge pack "
                                                                           "(the story so far, the genre promise and craft, the checks of the stores). Give a verdict, a score, and for each problem the task it belongs to "
                                                                           "and one concrete fix. A problem is something the plan or the genre requires that is missing, wrong or weak; do not list taste.")})
            gate = [f"{_slug(st['name'])}-signoff"]
        else:
            gate = mine[-1:]
    made["steps"] = len(new_steps)
    req = {"name": name_of(p["genre"]), "app": p["wf"]["app"], "section": p["wf"]["section"], "steps": new_steps, "inputSpec": p["wf"]["input_spec"], "kind": p["wf"].get("kind") or "",
           "description": ("Plot from pitch to events, planned and checked stage by stage: each stage's plan is agreed by the people involved, each department does its part in one step, plain code measures "
                           "the outputs and the QA lead signs the stage off. QA and audit raise problems that are fixed on demand.")}
    existing = next((w for w in studio._rows(ctx, "workflows") if w["name"] == name_of(p["genre"])), None)
    if existing:
        workflows.workflow_update(ctx, {"workflowId": existing["id"], **req})
        made["workflow"] = existing["id"]
    else:
        made["workflow"] = workflows.workflow_add(ctx, req)["workflow"]["id"]
    workflows.workflow_update(ctx, {"workflowId": p["wf"]["id"], "status": "inactive"})  # the long flow stays, but the app starts the lean one
    return made


def main() -> int:
    ctx = studio_ctx(default_context())
    wanted = [a for a in sys.argv[1:] if not a.startswith("--")] or list(FLOWS)
    try:
        plans = [plan(ctx, g) for g in wanted]
        if "--apply" not in sys.argv:
            for p in plans:
                print(f"\n#### {p['genre']}")
                show(p)
            return 0
        db = studio_root(ctx) / "riddhi.sqlite"
        import sqlite3
        src, dst = sqlite3.connect(db), sqlite3.connect(str(db) + f".before-lean-plot-{__import__('time').strftime('%Y%m%d-%H%M%S')}.bak")
        src.backup(dst)
        dst.close(); src.close()
        for p in plans:
            print(p["genre"], build(ctx, p))
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
