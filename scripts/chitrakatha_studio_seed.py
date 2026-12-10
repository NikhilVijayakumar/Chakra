"""ChitraKathaSutra's studio: sections Comics, Film and Game (the Team tabs of the app), one division per genre, and a production workflow per medium
after ChitraKathaSutra's docs/product-workflow.md (sections 8 to 10). HUMAN steps (ComfyUI generation, voice, Godot runs, approvals) are never done by a model.
Safe to run again.   python scripts/chitrakatha_studio_seed.py <ChitraKathaSutra folder>
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import narada_studio_seed as studio_seed  # noqa: E402  the shared team-and-workflow builder
from chakra_backend import studio  # noqa: E402
from narada_studio_seed import HUMAN  # noqa: E402

RULES = ("KathaSutra writes; this app produces. Plot events, canon and the imported script never change: propose a change record with its reason. "
         "2D only; the look is a graphic novel with linework and cel shading unless the direction says otherwise. Obey the content policy and hard limits. "
         "Prefer library assets, held shots and reuse: new clips are expensive. You propose; only the owner approves. Never start picture or video generation: "
         "write the prompt and inputs, a person runs it. A tool limit is reported as a flag, never worked around silently.")
LOOK = {
    "Action-crime thriller": "Hard directional light, clear geography, readable action, consequences on bodies and places.",
    "Psychological thriller": "Withheld space, off-centre framing, one wrong detail, restrained colour.",
    "Romantic drama": "Faces and distance carry feeling; warm light; quiet panels and holds.",
    "Romantic thriller": "Intimacy with unease: warm foreground, cold or hidden background.",
}
OWNER = "Approval"


def section(medium: str, stages: tuple, planners: list) -> tuple:
    """(head duty, stages, roles): owner, a script department, an art department and the medium's own planners."""
    low = medium.lower()
    roles = [(f"{medium} Product Owner", "owner", "Script", f"Own one genre's {low} from import to export and approve it."),
             (f"{medium} Script Lead", "lead", "Script", f"Own the {low} script checks and change records."),
             (f"{medium} Adaptation Specialist", "specialist", "Script", "Check the imported script and propose changes with reasons."),
             (f"{medium} Art Lead", "lead", "Art", "Own the look, the assets and their consistency."),
             (f"{medium} Asset Planner", "specialist", "Art", "List needed assets and match each to the library: have, adapt or make."),
             (f"{medium} Prompt Writer", "specialist", "Art", "Write generation prompts and inputs for each needed asset."),
             (f"{medium} Operator", "specialist", "Art", "A person who runs generation and tools, and picks the results.")]
    return (f"Keep every {low} of every genre on the production method.", stages, roles + planners)


def flow(fid: str, medium: str, name: str, inp: str, middle: list) -> tuple:
    """Every medium: check the script, adapt, needs, prompts, a person makes the assets, then the medium's own steps, then approval."""
    script, assets, prompts, operator = (f"{medium} {x}" for x in ("Adaptation Specialist", "Asset Planner", "Prompt Writer", "Operator"))
    return (fid, medium, "generate", name, inp, [
        (script, "Check", "Check the imported script", "List what is missing, blocked or beyond the tools, citing item ids.", "Blockers and flags."),
        (script, "Check", "Propose adaptation changes", "For each flag propose a change record: operation, target, old, new, reason. Never leave a plot event untold.", "Change records."),
        (assets, "Needs", "List the needed assets", "Characters, looks, expressions, settings, props and audio per scene, each have, adapt or make.", "Needs board."),
        (prompts, "Assets", "Write the asset prompts", "For each asset to adapt or make: prompt, size, inputs and what must not change.", "Prompt sheet."),
        (operator, "Assets", "Make and pick the assets", "A person generates, reviews and approves assets.", "Approved asset list.", HUMAN),
    ] + middle + [(f"{medium} Product Owner", OWNER, f"Approve the {medium.lower()}", "A person accepts the result or sends it back.", "Approved or reasons.", HUMAN)])


studio_seed.APP, studio_seed.SOURCE, studio_seed.NAME = "chitrakathasutra", "chitrakatha-production", "ChitraKathaSutra"
studio_seed.DIRECTORS = (("App Director", "Give the final yes or no on a finished production and settle reviews that disagree."),)
studio_seed.SKILL = ("Produce from the script", "Rules every ChitraKathaSutra employee follows.", RULES)
studio_seed.SECTIONS = {
    "Comics": section("Comics", ("Check", "Needs", "Assets", "Pages", "Panels", "Page lettering", OWNER), [
        ("Comics Page Lead", "lead", "Pages", "Own layouts, panel briefs and lettering."),
        ("Comics Layout Planner", "specialist", "Pages", "Choose a layout per page and assign panels to slots."),
        ("Comics Panel Composer", "specialist", "Pages", "Brief the layers of each panel."),
        ("Comics Letterer", "specialist", "Pages", "Place balloons and captions from the script in reading order.")]),
    "Film": section("Film", ("Check", "Needs", "Assets", "Shot plan", "Animate", "Assemble", OWNER), [
        ("Film Shot Lead", "lead", "Shots", "Own the shot plan, timeline and playback."),
        ("Film Shot Planner", "specialist", "Shots", "Give every shot a type: held, talking, moving or effect."),
        ("Film Timeline Planner", "specialist", "Shots", "Order shots, camera, layers and audio cues.")]),
    "Game": section("Game", ("Check", "Needs", "Assets", "Extract", "Levels", "Playtest", OWNER), [
        ("Game Level Lead", "lead", "Levels", "Own the extraction, levels and behaviour."),
        ("Game Extraction Specialist", "specialist", "Levels", "Read the design and screenplay into levels, actors and interactions."),
        ("Game Level Designer", "specialist", "Levels", "Define layers, walk area, spawn and interaction points."),
        ("Game Behaviour Writer", "specialist", "Levels", "Draft the interaction logic for review.")]),
}
studio_seed.FLOWS = [
    flow("P1", "Comics", "Comic from the approved script", "The comic export: scenes, beats, pages, panels and shot briefs.", [
        ("Comics Layout Planner", "Pages", "Choose layouts and assign panels", "A layout per page from the hint and panel shapes; warn on a shape that does not fit.", "Page plan."),
        ("Comics Panel Composer", "Panels", "Write the panel composition briefs", "Per panel: layers, placement, light and space left for lettering.", "Panel briefs."),
        ("Comics Operator", "Panels", "Generate, compose and approve the panels", "A person makes and approves every panel.", "Approved panels.", HUMAN),
        ("Comics Letterer", "Page lettering", "Plan balloons and captions", "Kind, placement and reading order of every line; words unchanged from the script.", "Lettering plan."),
        ("Comics Operator", "Page lettering", "Letter the pages and export", "A person letters, previews and writes HTML, PDF or EPUB.", "Export paths.", HUMAN)]),
    flow("P2", "Film", "2D film from the approved script", "The film export: sequences, scenes, performance beats, shots, cues and runtime.", [
        ("Film Shot Planner", "Shot plan", "Type every shot", "Held, talking, moving or effect per shot with setting, characters and camera; prefer held shots and library clips.", "Shot plan with clip cost."),
        ("Film Operator", "Animate", "Record or import voice and make the clips", "A person imports one audio file per line and makes and approves clips.", "Approved clips.", HUMAN),
        ("Film Timeline Planner", "Assemble", "Write the timeline", "Order shots, layers, camera, audio cues and durations against the runtime budget.", "Timeline."),
        ("Film Operator", "Assemble", "Assemble in Godot and export", "A person plays it through and writes the video.", "Video path and notes.", HUMAN)]),
    flow("P3", "Game", "2D game from the approved design", "The game export: screenplay (missions and beats) and the master design.", [
        ("Game Extraction Specialist", "Extract", "Extract levels, actors and interactions", "List only what the design states, cite the section of every item, mark the unclear as a question.", "Extraction list with questions."),
        ("Game Level Designer", "Levels", "Define the levels", "Layers, walk area, spawn and interaction points per level.", "Level definitions."),
        ("Game Behaviour Writer", "Levels", "Draft mission and interaction logic", "Trigger, action, result and fail for each, as GDScript a person reviews.", "Draft scripts."),
        ("Game Operator", "Playtest", "Build, playtest and export", "A person runs it in Godot and records notes.", "Build path and notes.", HUMAN)]),
]
# ---- AI Film: the app's own agent operations (backend/src/chitrakatha/film/operations.py) as people and workflows, in the Film section so its Team tab shows them.
AI_STAGES = ("AI direction", "AI characters", "AI shorts", "AI render")
AI_ROLES = [("AI Film Director", "lead", "AI Film", "Own an AI film's direction, readiness and final cut."),
            ("AI Film Character Designer", "specialist", "AI Film", "Describe characters so they keep one face in every shot."),
            ("AI Film Short Planner", "specialist", "AI Film", "Split shots into parts and choose camera and lip-sync framing."),
            ("AI Film Operator", "specialist", "AI Film", "A person who runs the katha film generation and render commands.")]
# role -> the app skills (skills/film-*/SKILL.md) it follows
AI_SKILLS = {"AI Film Director": ("film-operations", "film-direction", "film-review-cut"), "AI Film Character Designer": ("film-characters",),
             "AI Film Short Planner": ("film-short-plan", "film-shot-settings", "film-lipsync"), "AI Film Operator": ("film-generate",)}


def ai_flow(fid: str, name: str, inp: str, steps: list) -> tuple:
    return (fid, "Film", "generate", name, inp, steps + [("Film Product Owner", OWNER, f"Approve: {name.lower()}", "A person accepts the result or sends it back.", "Approved or reasons.", HUMAN)])


duty, stages, roles = studio_seed.SECTIONS["Film"]
studio_seed.SECTIONS["Film"] = (duty, stages[:-1] + AI_STAGES + stages[-1:], roles + AI_ROLES)
studio_seed.FLOWS += [
    ai_flow("A1", "AI film direction setup", "The story or scene notes and the genre.", [
        ("AI Film Director", "AI direction", "Choose the AI film's look", "Genre, visual style, mood, palette, notes and each location, as input for `katha film direction-save`.", "Direction and location descriptions."),
        ("AI Film Operator", "AI direction", "Save direction and make location pictures", "A person saves it, generates the references and checks `katha film show` has no blocker.", "Readiness result.", HUMAN)]),
    ai_flow("A2", "AI film character", "The character as the story describes them and the film's direction.", [
        ("AI Film Character Designer", "AI characters", "Describe the character", "Look, age, clothes and build, plus reference picture prompts; ask for two or more pictures.", "Description and prompts."),
        ("AI Film Operator", "AI characters", "Make references and the face model", "A person generates the pictures and builds the face model.", "Reference and model files.", HUMAN)]),
    ai_flow("A3", "AI film short", "The shots of one scene, the characters and the dialogue with its audio files.", [
        ("AI Film Short Planner", "AI shorts", "Plan the parts of the short", "Parts a, b, c in order: held 0.5 to 10 s, clip 2 or 5 s, or lip-sync line 0.5 to 30 s.", "Short plan."),
        ("AI Film Short Planner", "AI shorts", "Choose the camera of each part", "Framing, angle, movement and lens from `katha film shots` only; lip-sync framings for dialogue.", "Camera per part."),
        ("AI Film Operator", "AI shorts", "Run the short and render a preview", "A person runs `katha film short-run` and its preview.", "Preview path and failed parts.", HUMAN),
        ("AI Film Director", "AI shorts", "Review the preview notes", "From the operator's notes say which parts to redo and what to change in their settings.", "Redo list.")]),
    ai_flow("A4", "AI film final render", "The finished shorts and their review notes.", [
        ("AI Film Director", "AI render", "Check the sequence is complete", "Every scene has its parts approved and in order; list what blocks the render.", "Go or blockers."),
        ("AI Film Operator", "AI render", "Render the film", "A person runs the preview and then the final render.", "Video path.", HUMAN)]),
]


def add_app_skills(app_skills: Path) -> int:
    """Give the AI Film people the app's own skill files, so their instructions are the ones the CLI enforces."""
    from chakra_backend.cli import default_context

    base = default_context()
    ctx = studio.studio_ctx(base)
    try:
        ids = {}
        for name in sorted({s for v in AI_SKILLS.values() for s in v}):
            text = (app_skills / name / "SKILL.md").read_text("utf-8").split("---", 2)[-1].strip()
            have = next((x for x in studio._rows(ctx, "skills", name=name)), None)
            ids[name] = (have or studio.skill_add(ctx, {"name": name, "description": f"ChitraKathaSutra skill {name}.", "text": text})["skill"])["id"]
        for role in studio._rows(ctx, "role_templates", app="chitrakathasutra"):
            if role["name"] not in AI_SKILLS:
                continue
            extra = [ids[s] for s in AI_SKILLS[role["name"]]]
            for cid, rows in (("role_templates", [role]), ("task_templates", studio._rows(ctx, "task_templates", role_template_id=role["id"]))):
                for row in rows:
                    studio._save(ctx, cid, row | {"skill_ids": studio._join(list(dict.fromkeys([*studio._split(row["skill_ids"]), *extra])))})
        ctx.db.commit()
        return len(ids)
    finally:
        ctx.db.close()
        base.db.close()


studio_seed.direction = lambda section, stage, genre: f"# {section}: {stage} - {genre}\n\nGenre look: {LOOK[genre]}\n\n{RULES}\n"

if __name__ == "__main__":
    # the app's skill files: its repository folder, given as the argument
    if len(sys.argv) != 2 or not (Path(sys.argv[1]) / "skills" / "film-operations").is_dir():
        raise SystemExit("usage: python scripts/chitrakatha_studio_seed.py <ChitraKathaSutra folder>")
    code = studio_seed.main()
    studio._OPEN.clear()
    print("app skills:", add_app_skills(Path(sys.argv[1]) / "skills"))
    raise SystemExit(code)
