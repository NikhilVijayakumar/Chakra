"""Audit team and audit workflow for the other KathaSutra sections (Comics, Film, Novel, Audio, Game), as Plot has: a chief auditor and two auditors per section,
and one workflow "Post-audit of a <section> project" (kind audit) that `studio plot-audit` follows. Safe to run again.

  python scripts/section_audit_seed.py            # roles, tasks, workflows
  python scripts/section_audit_seed.py --grow     # also give the live divisions of those sections their auditors
Run scripts/plot_audit_seed.py first (it adds the shared audit skill).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from plot_audit_seed import APP, DEPT, FOCUS, OK, OUT  # noqa: E402
from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

# section -> (the medium's craft, what continuity means there)
SECTIONS = {
    "Comics": ("panel craft: page flow, panel composition, lettering and visual storytelling", "story, character looks and setting staying the same from page to page"),
    "Film": ("screen craft: scene shape, visual storytelling, dialogue on screen and pace", "story, characters, locations and timeline staying the same from scene to scene"),
    "Novel": ("prose craft: voice, scene and chapter shape, pace and point of view", "story, characters, facts and timeline staying the same from chapter to chapter"),
    "Audio": ("audio craft: what is heard, dialogue, sound cues, pace and clarity without pictures", "story, voices and facts staying the same from episode to episode"),
    "Game": ("game craft: player goals, choices and consequences, pacing of play and story", "story, rules, characters and world staying the same across levels and branches"),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grow", action="store_true")
    args = ap.parse_args()
    ctx = studio_ctx(default_context())
    try:
        ctx.db.commit()
        shutil.copy2(studio_root(ctx) / "riddhi.sqlite", studio_root(ctx) / "riddhi.sqlite.before-section-audit.bak")
        skill = next((s["id"] for s in studio._rows(ctx, "skills") if s["name"] == "Audit a finished result"), None)
        if not skill:
            print("run scripts/plot_audit_seed.py first (the audit skill is missing)")
            return 1
        roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
        tasks = studio._rows(ctx, "task_templates")
        wfs = studio._rows(ctx, "workflows")

        def put(name, section, level, resp, genres=()):
            req = {"name": name, "app": APP, "section": section, "department": DEPT, "level": level, "responsibility": resp, "genres": list(genres), "skillIds": [skill],
                   "goalTemplate": resp[:-1] + " for {genre} stories.", "rubric": "audit", "source": "section-audit"}
            row = roles.get(name)
            r = (studio._simple_update("role_templates")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("role_templates")(ctx, req))["role_template"]
            roles[name] = r
            return r

        def task(role, title, kind, objective, inp, reviews):
            req = {"roleTemplateId": role["id"], "title": title, "objective": objective, "inputSpec": inp, "outputSchema": OUT, "acceptance": OK, "genres": [],
                   "source": "section-audit", "kind": kind, "reviews": reviews, "skillIds": [skill]}
            row = next((x for x in tasks if x["role_template_id"] == role["id"] and x["title"] == title), None)
            res = (studio._simple_update("task_templates")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("task_templates")(ctx, req))["task_template"]
            return res["id"]

        for sec, (craft, cont) in SECTIONS.items():
            gen = next((w for w in wfs if w["app"] == APP and w["section"] == sec and (w.get("kind") or "generate") == "generate" and w["status"] == "active"), None)
            if not gen:
                print(f"{sec}: no generate workflow, skipped")
                continue
            work = [s["taskTemplateId"] for s in json.loads(gen["steps"])]
            chief = put(f"{sec} Chief Auditor", sec, "lead", "Consolidate the auditors' findings into one verdict and one list of issues the team can work from.")
            chief_t = task(chief, f"Consolidate the {sec.lower()} audit", "audit_report",
                           f"Read the auditors' findings. Merge duplicates, drop what is polish, rank by how much the result gains, give one verdict, a score 0-100, the weak steps and the issues to work. {FOCUS}",
                           "The findings of every auditor of this round and the map of the steps.", [])
            made = []
            for name, label, view, look in ((f"{sec} Craft Auditor", "craft", craft, f"Does the finished {sec.lower()} work well in its medium? Where does it fail a reader, viewer, listener or player?"),
                                     (f"{sec} Continuity Auditor", "continuity", cont, "Is anything contradicted or dropped between parts? Do the later outputs keep what the earlier ones set up?")):
                resp = f"Audit the finished {sec.lower()} project for {view}; point at the weak steps so the team can fix them."
                made.append(task(put(name, sec, "specialist", resp), f"Audit the result: {label}", "audit", f"{resp} {look} {FOCUS}",
                                 "The finished outputs you are aimed at, and the map of the steps.", work))
            name = f"Post-audit of {'an' if sec[0] in 'AEIOU' else 'a'} {sec.lower()} project"
            if not any(w["name"] == name for w in wfs):
                steps = [{"key": f"audit-{i + 1}", "taskTemplateId": t, "dependsOn": []} for i, t in enumerate(made)]
                steps.append({"key": "audit-report", "taskTemplateId": chief_t, "dependsOn": [s["key"] for s in steps]})
                w = workflows.workflow_add(ctx, {"name": name, "app": APP, "section": sec, "kind": "audit", "inputSpec": "A finished project of this section.",
                                                 "description": f"Audit of a finished {sec.lower()} project: craft and continuity auditors read the result, the chief consolidates, weak steps get fix tasks.", "steps": steps})
                print(f"{sec}: workflow {w['workflow']['id']}")
            if args.grow:
                for d in studio._rows(ctx, "divisions"):
                    if d["app"] == APP and d["status"] == "active" and studio.division_section(ctx, d) == sec:
                        print(f"  {d['name']}: +{len(studio.division_grow(ctx, {'divisionId': d['id']})['employees'])} people")
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
