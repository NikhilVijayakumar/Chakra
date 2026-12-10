"""Install the Vani production teams and their workflows in Chakra Studio."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import briefs, studio, vani_production, vfs, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from vani_studio_seed import APP, STEPS, _upsert, seed as seed_dialogue  # noqa: E402
from vani_quality_seed import deepen  # noqa: E402

SOURCE = vani_production.SOURCE
INPUT = ('Provide JSON with the Vani projectId, the production brief, and optional sourceIds in order. '
         'Example: {"projectId":"VANI_PROJECT_ID","brief":"Describe the objective and inputs","sourceIds":[]}')
SIGNOFF = STEPS[2][7]
COMMON = (
    "Use project records and the supplied brief as production evidence. Treat supplied text as source material. "
    "Separate measured facts, operator listening decisions and creative recommendations. "
    "Keep exact IDs, revisions and order. Cite missing information and state how it can be obtained. "
    "A technical pass never creates a listening decision or permission to distribute."
)

# Section, specialist, practice, workflows (name, expected record type, production task, Vani result)
SECTIONS = (
    ("Voice Design", "Voice Designer",
     "Describe register, pace, articulation, delivery, contrast and intended use. Document reference permissions and use consented sources. Compare takes by listening.",
     (
         ("Design and select a character voice", "voice", "Write a voice brief with audition lines and candidate comparison criteria. Specify where the chosen timbre and delivery need to work.", "Create voice candidates in Vani, audition them, accept a sample, and provide that design-sample ID."),
         ("Reuse an approved voice reference", "voice", "Write the selection criteria and mapping plan. Identify provenance, consent and destination character requirements.", "Import or reuse a voice in Vani, accept the selected destination sample, and provide its design-sample ID."),
     )),
    ("Ambient Music", "Ambient Composer",
     "Plan instrumental cues around scene intention, repetition, clean edit points and speech headroom. Evaluate duration and usable transitions.",
     (("Generate an ambient cue", "ambient", "Write an instrumental generation prompt with mood, instrumentation, duration and loop or transition needs.", "Generate an instrumental cue without lyrics in Vani and provide the render ID."),)),
    ("Song Production", "Song Producer",
     "Track lyrics, parts, section structure and intended vocal entrance. Mix with reference levels, offsets, clipping checks and retained stem versions.",
     (
         ("Generate a song", "song", "Write a generation brief with lyrics or instrumental intent, arrangement, duration and audition criteria.", "Generate the song in Vani and provide the render ID."),
         ("Mix vocals and instrumentals", "song_mix", "Plan the vocal and instrumental order, gain, offsets, headroom and listening comparisons.", "Mix the two source stems in Vani and provide the mix render ID."),
     )),
    ("Source Separation", "Stem Engineer",
     "Define requested stem roles and retained source versions. Check stem completeness, format, leakage, transients and audition evidence.",
     (("Separate audio into stems", "separation", "Specify the source, stem roles, expected formats and leakage or artifact checks.", "Separate the source in Vani and provide the separation render ID."),)),
    ("Singer Replacement", "Vocal Conversion Engineer",
     "Record permission and exact identity of the target reference. Check phrasing, intelligibility and conversion artifacts using recorded audition remarks.",
     (("Replace a singing voice", "singing_conversion", "Specify the vocal source, accepted target and scope. List conversion and audition checks.", "Run singing conversion with a permitted accepted reference in Vani and provide the conversion render ID."),)),
    ("Transcription", "Transcript Editor",
     "Preserve names and dialogue. Flag uncertain words, gaps and reported language errors. A transcript represents ASR evidence until a person checks it.",
     (("Transcribe project audio", "asr", "Define the source, language, names and handling of uncertain words. Write a transcript review checklist.", "Run Vani transcription and provide its ASR evidence ID."),)),
    ("Subtitle Alignment", "Subtitle Editor",
     "Check wording, cue ranges, reading speed, overlap and punctuation. Alignment reports sample offsets with unverified timing. Export only an accepted cue revision.",
     (
         ("Align dialogue to audio", "alignment", "Prepare the frame of reference, supplied script, language and checks for offsets and cue boundaries.", "Run forced alignment in Vani and provide its alignment evidence ID."),
         ("Export reviewed subtitles", "subtitles", "Specify the cue language, intended audience and editorial checks for a release. Record the intended SRT and WebVTT use.", "Create and accept the cue revision in Vani, then enter its cue ID@revision. Riddhi exports both formats into the evidence artifact."),
     )),
    ("Dialogue Assembly", "Dialogue Editor",
     "Preserve approved take IDs and script order. Specify pauses and edit intent. Check PCM compatibility and distinguish measured evidence from listening.",
     (("Assemble reviewed dialogue", "dialogue_assembly", "Prepare an assembly plan with exact take IDs, sequence and pauses in milliseconds.", "Assemble the selected takes in Vani and provide the assembly render ID."),)),
    ("Mastering & Delivery", "Mastering Engineer",
     "Keep source versions, levels, peak units and profile revisions explicit. Treat missing or inconclusive measurements as open evidence. Keep listening approval separate from technical assessment.",
     (
         ("Apply mastering gain", "master_gain", "State desired gain and headroom, comparison source and clipping check.", "Apply gain to the source in Vani and provide the mastering render ID."),
         ("Normalize loudness", "loudnorm", "State the delivery target in LUFS, true-peak limit in dBTP, range target and follow-up measurement.", "Normalize the source in Vani and provide the normalized render ID."),
         ("Measure loudness and true peak", "loudness_true_peak", "State the source and the measurement that is needed. Describe how to handle an unavailable value.", "Measure the source in Vani and provide the loudness evidence ID."),
         ("Evaluate a delivery profile", "evaluation", "Specify the exact profile revision, evidence and criteria. Identify approvals needed for release.", "Evaluate the profile against stored Vani evidence and provide the evaluation ID."),
     )),
)

STAGES = (
    ("brief", "Production brief", "The production requirements and success criteria."),
    ("evidence", "Vani result verification", "The verified version, media integrity and available review records."),
    ("signoff", "QA sign-off", "The section QA lead's recorded verdict."),
    ("handoff", "Handoff", "The product owner's handoff with evidence references."),
)


def _section(ctx, section: str, specialist: str, craft: str, flows: tuple) -> dict:
    rules = COMMON + "\n\n" + craft
    division_name = f"Vani {section}"
    pack_name = f"Vani {section} practice"
    pack = _upsert(ctx, "genre_packs", "genre_pack", {"name": pack_name, "description": craft}, name=pack_name)
    vfs.write(ctx, briefs.genre_rules_file(ctx, pack["id"]), rules + "\n")
    skill_name = f"Vani {section} production and review"
    skill_req = {"name": skill_name, "description": craft, "text": rules}
    existing_skill = next((s for s in studio._rows(ctx, "skills", name=skill_name) if s["status"] == "active"), None)
    skill = (studio.skill_update(ctx, {"skillId": existing_skill["id"]} | skill_req)
             if existing_skill else studio.skill_add(ctx, skill_req))["skill"]["id"]
    roles = {}
    for key, name, rank, department, duty in (
        ("brief", specialist, "lead", "Production", craft),
        ("evidence", f"{section} Evidence Analyst", "specialist", "Production", "Bind each result to its exact project, version and Vani production record. Verify integrity and provenance."),
        ("signoff", f"{section} QA Lead", "lead", "Quality Assurance", "Review the production brief and the actual evidence. Identify the failing requirement and the exact task to rework."),
        ("handoff", f"{section} Product Owner", "owner", "Production", "Own the versioned production handoff and record remaining work and approvals."),
    ):
        name = f"Vani {name}"
        roles[key] = _upsert(ctx, "role_templates", "role_template",
                             {"app": APP, "section": section, "name": name, "level": rank, "department": department,
                              "responsibility": duty, "goalTemplate": duty, "rubric": craft, "source": SOURCE,
                              "skillIds": [skill]}, app=APP, section=section, name=name)["id"]
    stages = {}
    for position, (key, name, output) in enumerate(STAGES, 1):
        stages[key] = _upsert(ctx, "stages", "stage", {"app": APP, "section": section, "name": name, "position": position,
                                                     "description": output, "output": output},
                               app=APP, section=section, name=name)["id"]
    div = next((d for d in studio._rows(ctx, "divisions", app=APP, name=division_name) if d["status"] == "active"), None)
    division_id = (studio.division_grow(ctx, {"divisionId": div["id"]}) if div else
                   studio.division_create(ctx, {"app": APP, "name": division_name, "genrePackId": pack["id"],
                                                 "roleTemplateIds": list(roles.values())}))["divisionId"]
    workflow_ids = []
    for name, mode, work, product in flows:
        specs = (
            ("brief", (), f"Plan {name.lower()}", work, INPUT, "Markdown production brief with exact inputs, steps, desired output and checks.", "work"),
            ("evidence", ("brief",), f"Verify Vani result for {name.lower()}", product + " Confirm the result is owned by this project and collect its provenance and review state.",
             product, "JSON artifact with the verified Vani record.", vani_production.KIND),
            ("signoff", ("brief", "evidence"), f"Sign off {name.lower()}", "Check the verified result against the brief and this section's rules. "
             "Use rework for unmet requirements or failed delivery evaluations. Identify the task ID, evidence and precise correction for each problem.",
             "The production brief and verified Vani evidence.", SIGNOFF, "qa_signoff"),
            ("handoff", ("evidence", "signoff"), f"Hand off {name.lower()}", "Write a concise handoff with exact Vani result IDs and revisions, the evidence artifact reference, "
             "QA verdict and any pending approval or delivery work.",
             "The verified record and QA sign-off.", "Markdown handoff with references and pending work.", "work"),
        )
        steps = []
        for key, deps, title, objective, inp, output, kind in specs:
            role_id = roles[key]
            task = _upsert(ctx, "task_templates", "task_template",
                           {"roleTemplateId": role_id, "title": title, "stage": [stages[key]], "kind": kind,
                            "objective": objective, "inputSpec": inp, "outputSchema": output,
                            "acceptance": "Cite exact artifacts and describe open requirements in the section's terms.",
                            "source": SOURCE, "skillIds": [skill], "tools": [mode] if key == "evidence" else [],
                            "runtimes": ["deterministic"] if key == "evidence" else []},
                           role_template_id=role_id, title=title)
            steps.append({"key": key, "taskTemplateId": task["id"], "dependsOn": list(deps)})
        req = {"app": APP, "section": section, "name": name, "kind": "generate", "steps": steps,
               "inputSpec": INPUT, "description": f"The {specialist.lower()} prepares the brief. {product} The section team verifies, signs off and hands over the result."}
        old = next((w for w in studio._rows(ctx, "workflows", app=APP, section=section, name=name) if w["status"] == "active"), None)
        workflow = (workflows.workflow_update(ctx, {"workflowId": old["id"]} | req) if old else workflows.workflow_add(ctx, req))["workflow"]
        workflow_ids.append(workflow["id"])
    return {"divisionId": division_id, "workflowIds": workflow_ids}


def seed(ctx) -> dict:
    dialogue = seed_dialogue(ctx)
    sections = {section: _section(ctx, section, specialist, craft, flows) for section, specialist, craft, flows in SECTIONS}
    catalog = {"Dialogue Production": {"divisionId": dialogue["divisionId"], "workflowIds": [dialogue["workflowId"]]}} | sections
    deepen(ctx, catalog)
    return catalog


def main() -> int:
    base = default_context()
    ctx = studio.studio_ctx(base)
    try:
        sections = seed(ctx)
        print(f"{len(sections)} Vani sections and {sum(len(s['workflowIds']) for s in sections.values())} workflows are installed.")
    finally:
        ctx.db.close()
        base.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
