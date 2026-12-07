"""Give the QA roles and their tasks skills, like every other employee. Idempotent. Run: python scripts/qa_skills_seed.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))
from chakra_backend import studio  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

SKILLS = {
    "qa-measurement": ("Read a QA measures report", "How to read the deterministic measures: critical failures first, then warnings; a cut-off or retried output is suspect even when it passes.",
                       "Read the measures report. Critical failures (empty, invalid JSON, cut off) come first: name the task and the measure. Then warnings (repeats, thin vocabulary, placeholders, retries, trimmed prompt). A score under 70 is rework. Never judge content from numbers alone: use the excerpt."),
    "genre-benchmark": ("Benchmark work against its genre", "Score work 0-10 for genre fit, originality, specificity and pressure against the genre rules.",
                        "Score each of: genre fit, originality, specificity, pressure. Quote the genre rules you used. A score under 6 on any is a problem: name the task, say what is wrong and give one concrete fix. List strengths too."),
    "continuity-review": ("Review continuity across outputs", "Find contradictions in names, facts, motives and timeline across the stage and the project memory.",
                          "Compare the outputs with each other and with the project memory. List every contradiction: what, where (task), and the fix. Do not invent problems; if nothing contradicts, say so."),
    "aspect-review": ("Review one aspect of the work", "Review only the work you are aimed at, against its own rubric, and name the maker of each problem.",
                      "Read only the outputs you were given. Score each rubric point 0-10 and quote the line that justifies a score under 6. Every problem names the taskId of the work it is in, what is wrong and one concrete fix, so the person who made it can act. List strengths too. Do not judge other aspects."),
    "stage-signoff": ("Sign off a stage", "Turn the measures and reviews into one verdict, a score and a list of fixes by task.",
                      "Pass only if no critical failure and the average review score is 6 or more. Otherwise rework. Every problem must name the taskId, what is wrong and the fix. Output exactly the JSON format given."),
}
WHO = {n: ["stage-signoff", "qa-measurement"] for n in ("QA Lead", *(f"{s} QA Lead" for s in ("Comics", "Game", "Film", "Novel", "Audio")))}
ASPECT = ["aspect-review", "genre-benchmark", "continuity-review", "qa-measurement"]  # every aspect QA person (name ends in " QA")


def main() -> None:
    ctx = studio_ctx(default_context())  # the studio has its own database
    try:
        have = {s["name"]: s["id"] for s in studio._rows(ctx, "skills")}
        ids = {}
        for key, (name, desc, text) in SKILLS.items():
            ids[key] = have.get(name) or studio.skill_add(ctx, {"name": name, "description": desc, "text": text})["skill"]["id"]
        for r in studio._rows(ctx, "role_templates"):
            if (r["name"] in WHO or r["name"].endswith(" QA")) and r["status"] == "active":
                want = [ids[k] for k in WHO.get(r["name"], ASPECT)]
                studio._save(ctx, "role_templates", {**r, "skill_ids": studio._join(list(dict.fromkeys([*studio._split(r["skill_ids"]), *want])))})
                for t in studio._rows(ctx, "task_templates"):
                    if t["role_template_id"] == r["id"]:
                        studio._save(ctx, "task_templates", {**t, "skill_ids": studio._join(list(dict.fromkeys([*studio._split(t["skill_ids"]), *want])))})
                print("skills ->", r["name"])
        ctx.db.commit()
    finally:
        ctx.db.close()


main()
