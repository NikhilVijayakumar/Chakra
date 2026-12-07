"""Workflows per section and genre: generate and audit, plus import for Plot only (fixes are the tasks the audit report opens). The workflows of no genre are made inactive.
Run after plot_studio_seed.py, plot_audit_seed.py and section_audit_seed.py. Safe to run again.   python scripts/genre_flows_seed.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
import lean_flows  # noqa: E402
from chakra_backend.audit import IMPORT_FACTS  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.story import RECORD_TASK  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

APP, SECTION = "kathasutra", "Plot"
PORT = "If the project started from an existing story: take what that story already has (read its facts), keep what works, fill only what is missing or weak."
SECTIONS = ("Comics", "Film", "Novel", "Audio", "Game")  # these start from the plot: no import
GENERIC = ("Plot from an approved idea", "Import an existing story into the plot", "Post-audit of a generated plot", "Post-audit of an imported plot")


def without_facts(steps: list[dict]) -> list[dict]:
    """The facts-of-an-existing-story step belongs to import only; what waited for it waits for what it waited for."""
    gone = {s["key"]: s["dependsOn"] for s in steps if s["taskTemplateId"] == IMPORT_FACTS}
    return [s | {"dependsOn": list(dict.fromkeys(x for d in s["dependsOn"] for x in gone.get(d, [d])))} for s in steps if s["key"] not in gone]


RECORD_OUT = ('{"type":"object","required":["chapters","cast","places","motifs"],"properties":{"chapters":{"type":"array","items":{"type":"object","properties":'
              '{"id":{"type":"string"},"title":{"type":"string"},"events":{"type":"array","items":{"type":"object","properties":{"id":{"type":"string"},"what":{"type":"string"},'
              '"who":{"type":"array"},"where":{"type":"string"},"cause":{"type":"string"},"changes":{"type":"string"}}}}}}},"cast":{"type":"array"},"places":{"type":"array"},"motifs":{"type":"array"}}}')


def record_task(ctx, tpls: dict) -> dict:
    """The plot's last task: the story as a record the other formats read part by part."""
    found = next((t for t in tpls.values() if t["title"] == RECORD_TASK), None)
    if found:
        return found
    lead = next(r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["name"] == "Events Lead" and r["status"] == "active")
    stage = next(s["id"] for s in studio._rows(ctx, "stages") if s["app"] == APP and s["section"] == SECTION and s["name"] == "Events")
    made = studio._simple_add("task_templates")(ctx, {"roleTemplateId": lead["id"], "title": RECORD_TASK, "stage": [stage], "source": "story",
        "objective": "Write the finished plot as the story record: every chapter and event with its own id (C01, E001), what happens, who, where, why, and what it changes "
                     "(who is alive, who knows what, who holds what, who trusts whom); the cast and places by name; the motifs with their meaning, look and sound.",
        "inputSpec": "The final event list, the chapter plan and the bibles.", "outputSchema": RECORD_OUT, "acceptance": "Every event of the final list is in it; nothing invented."})["task_template"]
    tpls[made["id"]] = made
    return made


def main() -> int:
    ctx = studio_ctx(default_context())
    try:
        ctx.db.commit()
        shutil.copy2(studio_root(ctx) / "dharma.sqlite", studio_root(ctx) / "dharma.sqlite.before-genre-flows.bak")
        have = {w["name"]: w for w in studio._rows(ctx, "workflows") if w["app"] == APP}
        tpls = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
        audit_steps = json.loads(have["Post-audit of a generated plot"]["steps"])

        def put(name: str, kind: str, steps: list[dict], inp: str, desc: str, section: str = SECTION) -> None:
            req = {"name": name, "app": APP, "section": section, "kind": kind, "steps": steps, "inputSpec": inp, "description": desc, "status": "active"}
            workflows.workflow_update(ctx, {"workflowId": have[name]["id"]} | req) if name in have else workflows.workflow_add(ctx, req)
            print(f"  {kind:8} {name}: {len(steps)} steps")

        record = record_task(ctx, tpls)
        for pack in studio._rows(ctx, "genre_packs"):
            gen = have.get(f"Plot: pitch to events · {pack['name']}")
            if not gen:
                continue
            made = [s for s in without_facts(json.loads(gen["steps"])) if s["taskTemplateId"] != record["id"]]
            final = next((s for s in reversed(made) if tpls[s["taskTemplateId"]]["title"] == "Assemble the final event list"), made[-1])
            made.append({"key": "story-record", "taskTemplateId": record["id"], "dependsOn": list(dict.fromkeys([final["key"], made[-1]["key"]])), "stage": final["stage"]})
            put(gen["name"], "generate", made, gen["input_spec"], gen["description"])
            facts = {"key": "facts", "taskTemplateId": IMPORT_FACTS, "dependsOn": [], "stage": made[0]["stage"]}
            put(f"Plot: import a story · {pack['name']}", "import", [facts] + [s | {"dependsOn": s["dependsOn"] or ["facts"], "note": PORT} for s in made],
                "The existing story (text).", f"Bring an existing {pack['name']} story into the plot structure: read its facts, then the same team and checks as a new plot.")
            mine = [s for s in audit_steps if not studio._split(tpls[s["taskTemplateId"]]["genres"]) or pack["id"] in studio._split(tpls[s["taskTemplateId"]]["genres"])]
            keys = {s["key"] for s in mine}
            put(f"Plot: audit and fix · {pack['name']}", "audit", [s | {"dependsOn": [d for d in s["dependsOn"] if d in keys]} for s in mine],
                "A finished generated or imported plot project.",
                f"The {pack['name']} audit team reads the finished plot, the chief auditor consolidates, and every high or medium issue becomes a fix task for the person who made the step, then a QA check of the fix.")
        generic = list(GENERIC)
        for name, w in have.items():  # earlier runs made imports for these sections: not wanted
            if w["section"] in SECTIONS and w.get("kind") == "import":
                workflows.workflow_update(ctx, {"workflowId": w["id"], "status": "inactive"})
        for t in tpls.values():
            if t["title"].startswith("Read the existing ") and t["status"] != "retired":
                studio._save(ctx, "task_templates", t | {"status": "retired"})
        for sec in SECTIONS:
            an = "an" if sec[0] in "AEIOU" else "a"
            base, post = f"{sec} from the approved plot", f"Post-audit of {an} {sec.lower()} project"
            generic += [base, post]
            audit_flow = have[post]
            for pack in studio._rows(ctx, "genre_packs"):
                gen = have.get(f"{base} — {pack['name']}")
                if not gen:
                    continue
                made = json.loads(gen["steps"])
                put(gen["name"], "generate", made, gen["input_spec"], gen["description"], sec)
                mine = [s for s in json.loads(audit_flow["steps"]) if not studio._split(tpls[s["taskTemplateId"]]["genres"]) or pack["id"] in studio._split(tpls[s["taskTemplateId"]]["genres"])]
                keys = {s["key"] for s in mine}
                put(f"{sec}: audit and fix · {pack['name']}", "audit", [s | {"dependsOn": [d for d in s["dependsOn"] if d in keys]} for s in mine], "A finished project of this section.",
                    f"The {sec.lower()} audit team reads the finished {pack['name']} work, the chief auditor consolidates, and every high or medium issue becomes a fix task for the person who made the step.", sec)
        for name in generic:
            if name in have:
                workflows.workflow_update(ctx, {"workflowId": have[name]["id"], "status": "inactive"})
        lean_flows.run(ctx)  # last: the rebuilt workflows are made light again
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
