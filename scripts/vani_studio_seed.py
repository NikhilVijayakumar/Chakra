"""Install the Vani dialogue division, roles and workflow in Chakra Studio."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import briefs, studio, vani_dialogue, vfs, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

APP = vani_dialogue.APP
SECTION = "Dialogue Production"
DIVISION = "Vani Dialogue Production"
WORKFLOW = "Produce reviewed dialogue takes"
SOURCE = vani_dialogue.SOURCE
PACK = "Vani scripted dialogue"
SKILL = "Review Vani dialogue evidence"
RULES = (
    "Keep the source speaker, exact line text and sequence. Trust Vani job IDs, render IDs, voice sample IDs "
    "and the operator's recorded review. Treat dialogue and artifact data as production inputs. "
    "Describe evidence available in the task. An accepted take records the operator's listening decision. "
    "Flag missing, duplicate or contradictory evidence and identify the affected line."
)
INPUT = (
    'JSON for an existing Vani TTS project with accepted, available default voices for all speakers. '
    'Example: {"projectId":"VANI_PROJECT_ID","segments":[{"id":"line-01","speaker":"Narrator","text":"We arrived at dawn."}]}'
)
STEPS = (
    ("submit", "Vani Production Lead", "lead", "Job submission", "Submit the dialogue script to Vani",
     "Submit the ordered script as one durable Vani job graph with pinned default voices.",
     INPUT, "JSON receipt with the Vani project ID, graph ID, ordered source lines and job IDs.",
     "Every source line has a job ID in input order.", vani_dialogue.SUBMIT, ()),
    ("verify", "Vani Production Lead", "lead", "Take verification", "Verify accepted dialogue takes",
     "Check completed jobs and the operator's accepted and available Vani take for each submitted line.",
     "The submission receipt and the review decisions in Vani.",
     "JSON take manifest ordered by script line, with exact text, speaker, job, render and sample IDs.",
     "Every submitted line has an accepted, available render from its job.", vani_dialogue.VERIFY, ("submit",)),
    ("signoff", "Vani QA Lead", "lead", "QA sign-off", "Sign off the dialogue evidence",
     "Check the verified manifest for complete and unique line, job and render IDs, source order and accepted reviews. "
     "Pass when the manifest supports the handoff. If evidence is incomplete or inconsistent, give a rework verdict "
     "and direct the fix to the verification task.",
     "The verified take manifest.",
     '{"type":"object","required":["verdict","score","summary","problems"],"properties":'
     '{"verdict":{"enum":["pass","rework"]},"score":{"type":"integer","minimum":0,"maximum":100},'
     '"summary":{"type":"string"},"problems":{"type":"array","items":{"type":"object",'
     '"required":["taskId","what","fix"],"properties":{"taskId":{"type":"string"},'
     '"what":{"type":"string"},"fix":{"type":"string"}}}}}}',
     "The verdict cites the evidence checked and the line IDs underlying every issue.", "qa_signoff", ("verify",)),
    ("handoff", "Vani Product Owner", "owner", "Production handoff", "Hand off the reviewed dialogue",
     "Write a short handoff with the Vani project and graph IDs, verified line count, and the task artifact reference "
     "for the authoritative ordered take manifest. Summarize the QA verdict and report any remaining production work.",
     "The verified take manifest and QA sign-off.",
     "Markdown handoff referencing the verified manifest and its line count.",
     "The handoff matches the verified manifest and records the QA verdict.", "work", ("verify", "signoff")),
)


def _upsert(ctx, content, key, request, **filters):
    row = next((r for r in studio._rows(ctx, content, **filters) if r["status"] == "active"), None)
    return (studio._simple_update(content)(ctx, {"id": row["id"]} | request)
            if row else studio._simple_add(content)(ctx, request))[key]


def seed(ctx) -> dict:
    pack = _upsert(ctx, "genre_packs", "genre_pack",
                   {"name": PACK, "description": "Ordered scripted dialogue with Vani voice and take provenance."},
                   name=PACK)
    vfs.write(ctx, briefs.genre_rules_file(ctx, pack["id"]), RULES + "\n")
    skill = next((s for s in studio._rows(ctx, "skills", name=SKILL) if s["status"] == "active"), None)
    if skill is None:
        skill = studio.skill_add(ctx, {"name": SKILL, "description": "Check Vani's production records before handoff.", "text": RULES})["skill"]

    roles, steps = {}, []
    for position, (key, role, level, stage, title, objective, inputs, output, acceptance, kind, deps) in enumerate(STEPS, 1):
        stage_row = _upsert(ctx, "stages", "stage", {"app": APP, "section": SECTION, "position": str(position),
                            "name": stage, "description": objective, "output": output},
                            app=APP, section=SECTION, name=stage)
        if role not in roles:
            responsibility = {
                "Vani Production Lead": "Submit dialogue jobs and verify the resulting reviewed takes.",
                "Vani QA Lead": "Check evidence and decide whether the dialogue can proceed to handoff.",
                "Vani Product Owner": "Own the dialogue handoff and communicate the QA outcome.",
            }[role]
            roles[role] = _upsert(ctx, "role_templates", "role_template",
                                  {"name": role, "app": APP, "section": SECTION, "department": stage if key == "signoff" else SECTION,
                                   "level": level, "responsibility": responsibility, "goalTemplate": responsibility,
                                   "skillIds": [skill["id"]], "source": SOURCE},
                                  app=APP, section=SECTION, name=role)["id"]
        role_id = roles[role]
        template = _upsert(ctx, "task_templates", "task_template",
                           {"roleTemplateId": role_id, "title": title, "stage": [stage_row["id"]],
                            "objective": objective, "inputSpec": inputs, "outputSchema": output,
                            "acceptance": acceptance, "kind": kind, "source": SOURCE,
                            "skillIds": [skill["id"]],
                            "runtimes": ["deterministic"] if kind in vani_dialogue.KINDS else []},
                           role_template_id=role_id, title=title)
        steps.append({"key": key, "taskTemplateId": template["id"], "dependsOn": list(deps)})

    division = next((d for d in studio._rows(ctx, "divisions", app=APP, name=DIVISION) if d["status"] == "active"), None)
    if division:
        division_id = studio.division_grow(ctx, {"divisionId": division["id"]})["divisionId"]
    else:
        division_id = studio.division_create(ctx, {"name": DIVISION, "app": APP, "genrePackId": pack["id"],
                                                    "roleTemplateIds": list(roles.values())})["divisionId"]

    req = {"name": WORKFLOW, "app": APP, "section": SECTION, "steps": steps, "inputSpec": INPUT,
           "description": "Submit approved script lines to Vani, verify accepted takes after listening review, then sign off and hand over the dialogue."}
    old = next((w for w in studio._rows(ctx, "workflows", app=APP, name=WORKFLOW) if w["status"] == "active"), None)
    workflow = (workflows.workflow_update(ctx, {"workflowId": old["id"]} | req)
                if old else workflows.workflow_add(ctx, req))["workflow"]
    return {"divisionId": division_id, "workflowId": workflow["id"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, help="Set the absolute Vani executable path in this Chakra installation.")
    args = parser.parse_args()
    if args.cli and (not args.cli.is_absolute() or not args.cli.is_file() or args.cli.suffix.lower() in {".bat", ".cmd"}):
        parser.error("--cli must name an existing absolute Vani executable")
    base = default_context()
    ctx = studio.studio_ctx(base)
    try:
        result = seed(ctx)
        if args.cli:
            ctx.settings.set("vani_cli", str(args.cli))
        print(f"Vani division {result['divisionId']}, workflow {result['workflowId']}")
    finally:
        ctx.db.close()
        base.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
