"""Make the workflows lighter: one step where several did the same sitting's work. Templates and people are not changed, only the workflows' steps.

Per stage: one person's tasks become one step (they check their own work in it); the reviews of one department become one review; the plain-code measures
become one; the owner accepts once, at the end (each stage still has its QA sign-off); the section head's and director's repeat approvals go.
genre_flows_seed.py runs this at its end; running it again changes nothing.   python scripts/lean_flows.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.story import RECORD_TASK  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

ALONE = (RECORD_TASK, "Extract the facts of an existing story")  # other code looks for these by themselves
CRAFT = tuple(f"{s} Craft Auditor" for s in ("Comics", "Film", "Novel", "Audio", "Game"))  # their ground is covered by the pacing, variety, lettering and play auditors


def lean(steps: list[dict], tpls: dict, roles: dict, wanted: set) -> list[dict]:
    steps = [dict(s) for s in steps]
    by = {s["key"]: s for s in steps}
    role = {k: roles[tpls[s["taskTemplateId"]]["role_template_id"]] for k, s in by.items()}

    def drop(key: str) -> None:
        gone = by.pop(key)
        for s in by.values():
            if key in s["dependsOn"]:
                s["dependsOn"] = list(dict.fromkeys([d for d in s["dependsOn"] if d != key] + gone["dependsOn"]))

    owners = [s["key"] for s in steps if role[s["key"]]["level"] == "owner"]
    for k in [s["key"] for s in steps if role[s["key"]]["level"] in ("head", "director")] + owners[:-1]:
        if len(by) > 1:
            drop(k)

    def group(s: dict):
        t, r = tpls[s["taskTemplateId"]], role[s["key"]]
        kind = t["kind"] or "work"
        if kind == "qa_check":
            return ("measure", s.get("stage", ""))
        if kind == "qa_review":
            made = studio._split(t["reviews"])
            return ("review", s.get("stage", ""), roles[tpls[made[0]]["role_template_id"]]["department"] if made and made[0] in tpls else r["department"])
        if kind == "work" and r["level"] in ("lead", "specialist") and t["title"] not in ALONE and not t["title"].startswith("Read the existing") and not t["output_schema"].lstrip().startswith("{"):
            return ("work", s.get("stage", ""), r["id"])
        return None

    def reaches(a: str, b: str, direct: bool) -> bool:
        """Does `b` wait for `a`? With direct=False only through a third step."""
        seen, todo = set(), [d for d in by[b]["dependsOn"] if direct or d != a]
        while todo:
            d = todo.pop()
            if d == a:
                return True
            if d not in seen:
                seen.add(d)
                todo += by[d]["dependsOn"]
        return False

    clusters: dict = {}
    for s in [s for s in steps if s["key"] in by]:
        g = group(s)
        if g:
            clusters.setdefault(g, []).append(s["key"])
    for g, keys in clusters.items():
        while len(keys) > 1:
            first, rest, left = keys[0], keys[1:], []
            members = [first]
            for k in rest:  # joining must not make a step wait for itself
                if any(reaches(m, k, False) or reaches(k, m, False) for m in members):
                    left.append(k)
                else:
                    members.append(k)
            if len(members) > 1:
                join(g[0], members, by, tpls, wanted)
            keys = left

    done, out = set(), []
    order = [s["key"] for s in steps if s["key"] in by]
    while order:  # a step comes after the steps it waits for
        k = next(k for k in order if all(d in done for d in by[k]["dependsOn"]))
        order.remove(k)
        done.add(k)
        out.append(by[k])
    return out


def join(what: str, members: list[str], by: dict, tpls: dict, wanted: set) -> None:
    def rank(k):  # the step that stays: the one that assembles, else the one an auditor reads
        t = tpls[by[k]["taskTemplateId"]]
        return (not t["title"].startswith("Assemble"), t["id"] not in wanted, members.index(k))

    keep = min(members, key=rank)
    s, mine = by[keep], [tpls[by[k]["taskTemplateId"]] for k in members]
    deps = list(dict.fromkeys(d for k in members for d in by[k]["dependsOn"] if d not in members))
    covers = [t["id"] for t in mine if t["id"] != s["taskTemplateId"]]
    for k in members:
        covers += by[k].get("covers", [])
    if what == "work":
        title = tpls[s["taskTemplateId"]]["title"]
        s["title"] = f"{title} (+{len(members) - 1} more)"
        s["objective"] = "Do all of these in one sitting, and check your own work before you answer:\n" + "\n".join(f"- {t['title']}: {t['objective']}" for t in mine)
        s["output"] = "One section for each:\n" + "\n".join(f"- {t['title']}: {t['output_schema']}" for t in mine)
    elif what == "review":
        made = list(dict.fromkeys(tpls[i]["title"] for t in mine for i in studio._split(t["reviews"]) if i in tpls))
        s["title"] = f"Review the work: {'; '.join(made)}"[:110]
        s["objective"] = (f"Review in one pass the outputs of: {'; '.join(made)}. Score genre fit, originality, specificity and pressure from 0 to 10; check names, facts, motives, "
                          "timeline and agreement with the project memory. Name the task each problem belongs to and give one concrete fix. List strengths too.")
    else:
        s["title"] = "Measure the stage's outputs"
    s["dependsOn"] = deps
    s["covers"] = list(dict.fromkeys(covers))
    for k in members:
        if k != keep:
            by.pop(k)
            for x in by.values():
                if k in x["dependsOn"]:
                    x["dependsOn"] = list(dict.fromkeys(keep if d == k else d for d in x["dependsOn"]))


def run(ctx) -> None:
    tpls = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    wanted = {i for t in tpls.values() if (t["kind"] or "").startswith("audit") for i in studio._split(t["reviews"])}
    before = after = 0
    for w in studio._rows(ctx, "workflows"):
        if w["status"] != "active" or w["section"] == "HR":
            continue
        steps = json.loads(w["steps"])
        if w.get("kind") == "audit":
            gone = {s["key"] for s in steps if roles[tpls[s["taskTemplateId"]]["role_template_id"]]["name"] in CRAFT}
            new = [s | {"dependsOn": [d for d in s["dependsOn"] if d not in gone]} for s in steps if s["key"] not in gone]
        else:
            new = lean(steps, tpls, roles, wanted)
        before, after = before + len(steps), after + len(new)
        if new != steps:
            workflows.workflow_update(ctx, {"workflowId": w["id"], "steps": new})
    print(f"lean: {before} steps -> {after} over all active workflows")


def main() -> int:
    ctx = studio_ctx(default_context())
    try:
        db = studio_root(ctx) / "riddhi.sqlite"
        (db.parent / "riddhi.sqlite.before-lean.bak").write_bytes(db.read_bytes())
        run(ctx)
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
