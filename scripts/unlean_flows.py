"""Undo lean_flows' merging: every step is one task template again, so every task has one goal.

lean_flows folded several tasks into one step (title "X (+1 more)", "Review the work: ...", "Measure the stage's outputs") and listed the others in `covers`.
This gives each covered task its own step back: the same stage, the same dependencies; an Assemble task waits for the pieces it was merged with, a review waits
for the work it reviews (all of the merged step's inputs if that cannot be told), and what waited for the merged step waits for all of its parts.
Only workflows of the given sections (default Plot) are changed; running it again changes nothing.   python scripts/unlean_flows.py [Section ...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402


def split_steps(steps: list[dict], tpls: dict) -> list[dict]:
    expand: dict[str, list[str]] = {}   # an old step key -> the keys that now do its work
    owner: dict[str, str] = {}          # task template id -> the step that does it
    out: list[dict] = []

    def deps_of(s: dict) -> list[str]:
        return list(dict.fromkeys(k for d in s["dependsOn"] for k in expand.get(d, [d])))

    for s in steps:
        deps = deps_of(s)
        covers = list(dict.fromkeys(c for c in s.get("covers", []) if c in tpls and c != s["taskTemplateId"]))
        base = {k: v for k, v in s.items() if k not in ("title", "objective", "output", "covers", "dependsOn")}
        if not covers:
            out.append(s | {"dependsOn": deps})
            expand[s["key"]], owner[s["taskTemplateId"]] = [s["key"]], s["key"]
            continue
        parts = []
        for tid in covers:
            parts.append(base | {"key": f"{s['key']}-{tid}", "taskTemplateId": tid, "dependsOn": deps})
        keep = base | {"key": s["key"], "dependsOn": deps}
        for p in parts + [keep]:
            t = tpls[p["taskTemplateId"]]
            if t["kind"] == "qa_review":  # a review waits for the work it reviews
                mine = [owner[r] for r in studio._split(t["reviews"]) if r in owner]
                if mine:
                    p["dependsOn"] = list(dict.fromkeys(mine))
        if (tpls[s["taskTemplateId"]]["title"]).startswith("Assemble"):
            keep["dependsOn"] = list(dict.fromkeys(deps + [p["key"] for p in parts]))
        out += parts + [keep]
        for p in parts + [keep]:
            owner[p["taskTemplateId"]] = p["key"]
        expand[s["key"]] = [p["key"] for p in parts] + [s["key"]]
    return out


def run(ctx, sections: tuple[str, ...]) -> None:
    tpls = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    for w in studio._rows(ctx, "workflows"):
        if w["status"] != "active" or w["section"] not in sections:
            continue
        steps = json.loads(w["steps"])
        new = split_steps(steps, tpls)
        if new != steps:
            workflows.workflow_update(ctx, {"workflowId": w["id"], "steps": new})
            print(f"  {w['name']}: {len(steps)} -> {len(new)} steps")


def main() -> int:
    ctx = studio_ctx(default_context())
    try:
        db = studio_root(ctx) / "riddhi.sqlite"
        ctx.db.commit()
        (db.parent / "riddhi.sqlite.before-unlean.bak").write_bytes(db.read_bytes())
        run(ctx, tuple(sys.argv[1:]) or ("Plot",))
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
