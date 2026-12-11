"""Set up the audit team of KathaSutra's Plot section: auditors who judge a finished plot (made here or imported), apart from the team that made it and from QA.
Safe to run again.

  python scripts/plot_audit_seed.py            # roles, tasks, skills
  python scripts/plot_audit_seed.py --grow     # also give the live Plot divisions their auditors
Then, per project:  studio plot-audit {projectId}   (see backend/src/chakra_backend/audit.py)
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

APP, SECTION, DEPT = "kathasutra", "Plot", "Audit"
OK = "Complete, uses only the given input, consistent with the story's facts; nothing invented."
ISSUES = ('{"type":"array","items":{"type":"object","properties":{"taskId":{"type":"string"},"severity":{"type":"string","enum":["high","medium","low"]},'
          '"what":{"type":"string"},"fix":{"type":"string"},"alsoUpdate":{"type":"array","items":{"type":"string"}}}}}')
OUT = ('{"type":"object","required":["verdict","score","summary","weakSteps","issues"],"properties":{"verdict":{"type":"string","enum":["pass","fix"]},"score":{"type":"integer"},'
       '"summary":{"type":"string"},"weakSteps":{"type":"array","items":{"type":"object","properties":{"taskId":{"type":"string"},"why":{"type":"string"}}}},"issues":' + ISSUES + '}}')
FOCUS = ("Audit the FINISHED RESULT as a reader or a producer would meet it, not every step: an audit is not a deep review. Polish and wording are out of scope. "
         "Also say which steps look weak (use the task ids of the step map; retries, cut-offs and open notes hint at trouble). "
         "Every issue names the taskId whose output must change, how bad it is (high: the result breaks or fails its genre; medium: clearly weak; low: polish, will not be worked), "
         "what is wrong and one concrete fix; `alsoUpdate` lists other task ids whose output must change to match that fix. If the result is good enough, verdict pass and no issues.")

FINAL = ("Events Lead", "Assemble the final event list")
BIBLES = {"character": ("Character Lead", "Assemble the character bible"), "settings": ("Setting Lead", "Assemble the settings bible"), "chapters": ("Chapters Lead", "Assemble the chapter plan")}
# (role, genre lead the genres come from or None, what they audit, [(role, task title) the audit is aimed at], one line on what to look for)
AUDITORS = [
    ("Creative Auditor", None, "creative direction: is the story original, fresh and emotionally alive",
     [("Logline Writer", "Write the logline"), ("Premise Editor", "Write the premise of a story"), BIBLES["character"], FINAL],
     "Is the idea fresh for its genre, does the voice hold, would it move a reader? Does the final result keep the promise of the logline and premise?"),
    ("Marketing Auditor", None, "marketing direction: does the story have a hook and an audience",
     [("Logline Writer", "Write the logline"), ("Logline Writer", "Write three logline variants"), ("Stakes Editor", "Build the stakes ladder"), FINAL],
     "Would a reader or viewer want this from one line? Who is it for? Do the stakes and the final result deliver what the hook sells?"),
    ("Story Auditor", None, "story direction: structure, pace and cause and effect of the whole",
     [("Structure Specialist", "Place the story's events on the plot structure"), ("Plot Lead", "Write the gap report"), BIBLES["chapters"], FINAL],
     "Does the whole story build, turn and pay off? Where does it sag or rush? Is every event caused? Are the gaps found in the gap report really closed?"),
    ("Character Auditor", None, "character direction: are the people alive and does the result keep them true",
     [BIBLES["character"], ("Relationship Specialist", "Map the key relationships"), ("Character Arc Specialist", "Lay out a character's arc by act"), FINAL],
     "Do the people change in the final result as the bible promised? Does anyone act against their want, wound or lie without reason?"),
    ("Setting Auditor", None, "world direction: do places and rules carry the story",
     [BIBLES["settings"], FINAL],
     "Do the events use the places as the settings bible says? Do any break the world's rules?"),
    ("Continuity Auditor", None, "continuity direction: do the stages agree with each other",
     [BIBLES["character"], BIBLES["settings"], BIBLES["chapters"], FINAL, ("Continuity Specialist", "Find contradictions in a fact list")],
     "Do names, facts, motives and the timeline agree between the bibles, the chapter plan and the final events? Name each contradiction and the stage that is wrong."),
    ("Crime Auditor", "Crime Lead", "crime direction: is the crime fair, plausible and solved well",
     [("Crime Lead", "Assemble the crime bible"), FINAL],
     "Can the crime be done as described? Are the clues fair? Does the investigation in the final events follow the crime bible?"),
    ("Action Auditor", "Action Lead", "action direction: is the action clear, varied and believable",
     [("Action Lead", "Assemble the action bible"), FINAL],
     "Are the set pieces distinct, readable and escalating? Does the final result use the action bible?"),
    ("Romance Auditor", "Romance Lead", "romance direction: is the love story felt and earned",
     [("Romance Lead", "Assemble the romance bible"), FINAL],
     "Does the attraction build, test and pay off? Is the chemistry on the page, not just stated?"),
    ("Psychological Auditor", "Psychological Lead", "psychology direction: does the mind game work on the reader",
     [("Psychological Lead", "Assemble the psychological bible"), FINAL],
     "Do manipulation, perception and obsession build as the bible plans? Is the reader kept unsure in the right places?"),
]
SKILLS = {"audit-final-result": ("Audit a finished result", "Judge the finished result as a whole, name weak steps, report only what a reader would feel; polish is out of scope.",
                                 "Read the final outputs you were given and the map of steps. Judge the result, not the steps one by one. Name only problems a reader would feel; skip wording. "
                                 "For each problem give the taskId whose output must change, a severity, what is wrong, one concrete fix, and the other tasks that must change with it. Pass when it is good enough.")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grow", action="store_true")
    args = ap.parse_args()
    ctx = studio_ctx(default_context())  # the studio has its own database
    try:
        ctx.db.commit()
        shutil.copy2(studio_root(ctx) / "riddhi.sqlite", studio_root(ctx) / "riddhi.sqlite.before-plot-audit.bak")
        packs_n = {p["id"]: p for p in studio._rows(ctx, "genre_packs")}
        roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
        titles = {(r["id"], x["title"]): x["id"] for r in roles.values() for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == r["id"] and x["status"] != "retired"}
        have_sk = {s["name"]: s["id"] for s in studio._rows(ctx, "skills")}
        sk = {k: have_sk.get(v[0]) or studio.skill_add(ctx, {"name": v[0], "description": v[1], "text": v[2]})["skill"]["id"] for k, v in SKILLS.items()}
        reuse = [have_sk[n] for n in ("Benchmark work against its genre", "Review continuity across outputs") if n in have_sk]

        def put(name, level, resp, view, genres, skills):
            req = {"name": name, "app": APP, "section": SECTION, "department": DEPT, "level": level, "responsibility": resp, "genres": genres, "skillIds": skills,
                   "goalTemplate": resp[:-1] + " for {genre} stories.", "rubric": view, "source": "plot-audit"}
            row = roles.get(name)
            role = (studio._simple_update("role_templates")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("role_templates")(ctx, req))["role_template"]
            roles[name] = role
            return role

        def task(role, title, kind, objective, inp, ids, genres):
            req = {"roleTemplateId": role["id"], "title": title, "objective": objective, "inputSpec": inp, "outputSchema": OUT, "acceptance": OK, "genres": genres,
                   "source": "plot-audit", "kind": kind, "reviews": ids, "skillIds": [sk["audit-final-result"]]}
            row = next((x for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == role["id"] and x["title"] == title), None)
            studio._simple_update("task_templates")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("task_templates")(ctx, req)

        chief = put("Chief Auditor", "lead", "Consolidate the auditors' findings into one verdict and one list of issues the team can work from.", "the whole result", [], [sk["audit-final-result"]])
        task(chief, "Consolidate the audit", "audit_report",
             "Read the auditors' findings. Merge duplicates, drop what is polish or not a real problem, rank by how much the result gains, and give one verdict, a score 0-100, the weak steps and the issues to work. " + FOCUS,
             "The findings of every auditor of this round and the map of the steps.", [], [])
        for name, lead, view, targets, look in AUDITORS:
            genres = studio._split(roles[lead]["genres"]) if lead and lead in roles else []
            if lead and lead not in roles:
                print(f"  {name}: no role {lead}, skipped")
                continue
            miss = [f"{r} / {t}" for r, t in targets if r not in roles or (roles[r]["id"], t) not in titles]
            if miss:
                print(f"  {name}: no such work {miss}")
            ids = [titles[(roles[r]["id"], t)] for r, t in targets if r in roles and (roles[r]["id"], t) in titles]
            resp = f"Audit the finished plot for {view}; point at the weak steps so the team can fix them."
            role = put(name, "specialist", resp, view.split(":")[0], genres, [sk["audit-final-result"], *reuse])
            task(role, f"Audit the result: {view.split(':')[0]}", "audit", f"{resp} {look} {FOCUS}", "The finished outputs you are aimed at, and the map of the steps.", ids, genres)
        print(f"auditors: {len(AUDITORS)} + chief")
        if args.grow:
            for d in studio._rows(ctx, "divisions"):
                if d["app"] == APP and d["status"] == "active" and "Plot" in d["name"]:
                    print(f"  {d['id']} {d['name']}: +{len(studio.division_grow(ctx, {'divisionId': d['id']})['employees'])} people")
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
