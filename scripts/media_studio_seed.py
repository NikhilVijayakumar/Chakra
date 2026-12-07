"""Film, Novel and Audio as deep as Comics: stages from the approved plot, a team with genre craft, QA, auditors, a generate workflow per genre, and, when a
KathaSutra folder is given, its direction per stage. Film follows KathaSutra's treatment, screenplay, performance plan, shots; Audio its voices, soundscape,
songs and scene audio. Safe to run again.

  python scripts/media_studio_seed.py [<KathaSutra folder>]   then   qa_skills_seed.py   and   genre_flows_seed.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from comics_direction_import import FOLDER, load, rubric_text  # noqa: E402
from comics_studio_seed import seed  # noqa: E402
from plot_studio_seed import A, APP, P, R, SIGNOFF_OUT, T, t  # noqa: E402
from chakra_backend import briefs, studio, vfs  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx  # noqa: E402

INTAKE = "Plot intake"


def person(name, dept, resp, title, stage, objective, out, genres=()):
    """A specialist with one task: (name, level, department, genres, responsibility, perspective, tasks)."""
    return (name, "specialist", dept, list(genres), resp, name.lower(), [t(title, [stage], objective, "The part of the story and the earlier work.", out)])


def lead(name, dept, resp, title, stages, objective, out):
    return (name, "lead", dept, [], resp, name.lower(), [t(title, stages, objective, "The piece and what it was asked to do.", out)])


def qa_lead(section, stages):
    return (f"{section} QA Lead", "lead", "Quality assurance", [], f"Decide, for every stage of the {section.lower()} work, whether it may go on, and name who must fix what.", "quality assurance",
            [t(f"Sign off the {section.lower()} stage", stages, "Read the stage's measures and QA reviews and give a verdict, pass or rework, with a score and a list of problems each naming the task it belongs to.",
               "The QA measures report and the reviews of the stage.", SIGNOFF_OUT, "qa_signoff")])


def intake(section, dept):
    return person(f"{section} Plot Intake Specialist", dept, "Read the story and set down what must be carried.", f"List what the {section.lower()} must carry from the story", INTAKE,
                  "List the events with who, where and what changes, the cast, places, motifs and the facts that may not change.", "Events, cast, places, motifs and fixed facts.")


def common(section, owner_stages, last):
    return {(f"{section} Product Owner", f"Accept a {section.lower()} deliverable"): owner_stages,
            (f"{section} Section Head", f"Check a {section.lower()} piece follows the section's method"): [last]}


def whom(section, leads):
    return {f"{section} Section Head": f"Keep every {section.lower()} of every genre on the section's method.",
            f"{section} Product Owner": f"Own one genre's {section.lower()} from the plot to the final script."} | leads


def genre_people(section, dept, stage, jobs):
    out = [lead(f"{section} Genre Lead", dept, f"Keep the {section.lower()} true to its genre.", f"Review {section.lower()} genre work", [stage],
                "Check the genre craft work against the genre direction.", "A verdict and a list of fixes.")]
    return out + [person(f"{section} {n} Specialist", dept, resp, title, stage, obj, "A plan by scene.", genres) for n, genres, resp, title, obj in jobs]


# ---------------------------------------------------------------- Film
F2, F3, F4, F5, F6 = "Treatment", "Screenplay", "Performance plan", "Shots", "Sound cues"
FILM = dict(
    section="Film",
    stages=[(INTAKE, "Take in the story.", "What the film must carry."), (F2, "Decide how each event is treated, the sequences and the look.", "A treatment and look guide."),
            (F3, "Write the scenes.", "The screenplay of the part."), (F4, "Plan the performance beat by beat.", "Performance beats."),
            (F5, "Plan the shots with continuous movement between them.", "A shot list with movement and continuity."), (F6, "Place sound and assemble the shooting script.", "The shooting script.")],
    stage_of={("Scene Writer", "Write a scene in screenplay format"): [F3], ("Scene Writer", "Write a scene's action lines only"): [F3], ("Dialogue Polisher", "Polish one exchange"): [F3],
              ("Dialogue Polisher", "Cut a scene's dialogue by a third"): [F3], ("Shot Planner", "List the shots of a scene"): [F5], ("Shot Planner", "Pick the opening and closing image"): [F5],
              ("Location Planner", "Describe a location for the crew"): [F2], ("Location Planner", "List the props of a scene"): [F4],
              ("Screenplay Lead", "Review screenplay work"): [INTAKE, F3], ("Production Design Lead", "Review production design work"): [F2, F4, F5]} | common("Film", [INTAKE, F2, F3, F4, F5, F6], F6),
    who=whom("Film", {"Screenplay Lead": "Own the screenplay.", "Scene Writer": "Write the scenes.", "Dialogue Polisher": "Keep dialogue sharp.", "Production Design Lead": "Own the look and the shots.",
                      "Shot Planner": "Plan the shots.", "Location Planner": "Describe places and props."}),
    extra={"Screenplay Lead": [t("Assemble the screenplay", [F3], "Collect the scenes into one screenplay.", "The scene work.", "The screenplay and a list of gaps."),
                               t("Assemble the shooting script", [F6], "Collect screenplay, performance, shots and sound into one script.", "All earlier work.", "The shooting script and a list of gaps.")],
           "Production Design Lead": [t("Assemble the look guide", [F2], "Collect looks, places, colour and light into one guide.", "The design work.", "The look guide.")]},
    new=[intake("Film", "Screenplay"),
         person("Treatment Writer", "Screenplay", "Shape the film from the events.", "Write the treatment and sequences", F2, "Say how each event is shown, implied, combined or omitted, and group them into sequences with their purpose.", "A treatment with sequences."),
         person("Cinematic Look Designer", "Production design", "Set colour, light and characters' looks.", "Write the cinematic look guide", F2, "Choose palette, lighting, character looks and visual motifs.", "A look guide."),
         person("Performance Planner", "Production design", "Plan what actors do.", "Write the performance beats", F4, "For each scene give beats of action, emotion, face, body and delivery.", "Beats per scene."),
         person("Camera Movement Designer", "Production design", "Make movement continuous.", "Design camera movement and transitions", F5, "Describe the movement within and between shots so layouts flow, keeping screen direction.", "Movement per shot."),
         person("Edit Rhythm Planner", "Production design", "Set the pace of the cut.", "Plan the editing rhythm", F5, "Give shot lengths, cuts and holds, and where the scene breathes.", "A rhythm plan."),
         person("Film Continuity Specialist", "Production design", "Keep state the same across shots.", "Track state across shots", F5, "Track outfit, injury, props, position and time; list breaks and fixes.", "A state track and breaks."),
         person("Film Sound Cue Planner", "Screenplay", "Place sound on the shots.", "Place the sound cues", F6, "Mark music, effects, ambience, voice and silence on the shots.", "A cue sheet.")]
    + genre_people("Film", "Genre craft", F5, [("Action", [A], "Stage action clearly.", "Choreograph the action shots", "Break fights, chases and stunts into readable shots with consequences."),
                                              ("Suspense", [P, T, A], "Build unease on screen.", "Plan the suspense shots", "Use framing, light and what is withheld to build unease."),
                                              ("Romance", [R, T], "Show attraction.", "Stage the romantic shots", "Use distance, gaze, touch and timing.")])
    + [qa_lead("Film", [INTAKE, F2, F3, F4, F5, F6])],
    after={("Dialogue Polisher", "Polish one exchange"): [("Scene Writer", "Write a scene in screenplay format")],
           ("Dialogue Polisher", "Cut a scene's dialogue by a third"): [("Scene Writer", "Write a scene in screenplay format")],
           ("Camera Movement Designer", "Design camera movement and transitions"): [("Shot Planner", "List the shots of a scene")],
           ("Edit Rhythm Planner", "Plan the editing rhythm"): [("Shot Planner", "List the shots of a scene")],
           ("Film Continuity Specialist", "Track state across shots"): [("Shot Planner", "List the shots of a scene")]},
    assembled=[("Screenplay Lead", "Assemble the screenplay"), ("Screenplay Lead", "Assemble the shooting script")],
    auditors=[("Film Fidelity Auditor", "fidelity and coverage", "Is every event carried and nothing invented?"), ("Film Pacing Auditor", "pacing", "Does the cut build and breathe?"),
              ("Film Performance Auditor", "performance", "Are feelings playable and in character?"), ("Film Feasibility Auditor", "continuity and feasibility", "Can it be made, and does state hold?"),
              ("Film Sound Auditor", "sound", "Do sound and silence serve the scenes?")],
    keys=("screen", "film-3d"),
    docs={INTAKE: "workflow|defaults", F2: "visual-design|colour|themes|setting-design|visual-identity|character-design|environment", F3: "action-rule|themes",
          F4: "facial|lip|body|performance", F5: "shot|camera|lighting|editing|action|continuity|signature", F6: "audio|music"},
    fields={INTAKE: ["genre_treatment", "subgenres", "content_policy", "hard_limits"], F2: ["visual_identity", "casting_default", "visual_design_guideline", "color_palette", "themes", "setting_design", "hard_limits"],
            F3: ["dialogue_rule", "action_rule", "content_policy"], F4: ["dialogue_delivery", "voice_emotion"], F5: ["shot_preferences", "camera_movement", "lighting", "editing_rhythm", "action_rule", "vfx"],
            F6: ["music_direction", "sfx", "ambient_sound", "silence_use"]},
    rubrics={F2: "film_treatment", F3: "film_screenplay", F4: "film_plan", F5: "film_shots"}, craft=("direction/documents/film-3d",),
    setup=(INTAKE, F2),
)
# ---------------------------------------------------------------- Novel
N2, N3, N4, N5, N6 = "Voice and viewpoint", "Chapter outline", "Scene design", "Drafting", "Revision"
NOVEL = dict(
    section="Novel",
    stages=[(INTAKE, "Take in the story.", "What the novel must carry."), (N2, "Fix voice, point of view and the inner lives.", "A voice guide and character interiors."),
            (N3, "Outline the chapter.", "A chapter outline."), (N4, "Design the scenes.", "Scene plans."), (N5, "Write the prose.", "The draft."), (N6, "Revise and assemble.", "The final chapter text.")],
    stage_of={("Chapter Outliner", "Outline a chapter from plot beats"): [N3], ("Chapter Outliner", "Set a chapter's closing hook"): [N3], ("Chapter Drafter", "Draft a chapter from its outline"): [N5],
              ("Chapter Drafter", "Write a chapter's opening paragraph"): [N5], ("Voice Editor", "Match prose to the narrator's voice"): [N6], ("Voice Editor", "Remove repeated words and tics"): [N6],
              ("Continuity Checker", "List the facts a chapter states"): [N6], ("Continuity Checker", "Find contradictions between two chapters"): [N6],
              ("Drafting Lead", "Review drafting work"): [N5, N6], ("Novel Structure Lead", "Review structure work"): [INTAKE, N2, N3, N4]} | common("Novel", [INTAKE, N2, N3, N4, N5, N6], N6),
    who=whom("Novel", {"Drafting Lead": "Own the prose.", "Chapter Drafter": "Write the chapters.", "Voice Editor": "Keep the voice.", "Novel Structure Lead": "Own the structure.",
                       "Chapter Outliner": "Outline chapters.", "Continuity Checker": "Keep facts straight."}),
    extra={"Novel Structure Lead": [t("Assemble the voice and character guide", [N2], "Collect voice, viewpoint and interiors into one guide.", "The setup work.", "The guide.")],
           "Drafting Lead": [t("Assemble the final chapter text", [N6], "Collect the revised prose into the final text.", "The revised work.", "The final text and a list of gaps.")]},
    new=[intake("Novel", "Structure"),
         person("Narrative Voice Designer", "Structure", "Set voice and viewpoint.", "Define the voice and point of view", N2, "Choose voice, tense, point of view and narrative distance, with a short sample.", "A voice guide."),
         person("Interiority Specialist", "Structure", "Give characters an inner life.", "Write each character's inner life", N2, "Set what each thinks, hides, fears and how they would say it.", "An interior sheet."),
         person("Scene Architect", "Structure", "Design scenes with a turn.", "Plan the scenes of the part", N4, "Give each scene goal, conflict, turn, what the reader learns and what stays hidden.", "Scene plans."),
         person("Prose Dialogue Specialist", "Drafting", "Write speech and subtext.", "Write the dialogue and subtext", N5, "Write the exchanges with what is not said.", "Dialogue by scene."),
         person("Line Editor", "Drafting", "Sharpen the prose.", "Edit rhythm and clarity line by line", N6, "Tighten sentences and pace without changing events.", "The edited text.")]
    + genre_people("Novel", "Genre craft", N4, [("Action", [A], "Narrate action clearly.", "Plan the action passages", "Keep geography, consequence and pace readable in prose."),
                                               ("Suspense", [P, T, A], "Control information.", "Plan what the reader knows", "Set clues, doubts and withheld facts."),
                                               ("Romance", [R, T], "Make feeling earned.", "Plan the emotional beats", "Set approach, resistance and change between the two.")])
    + [qa_lead("Novel", [INTAKE, N2, N3, N4, N5, N6])],
    after={("Chapter Outliner", "Set a chapter's closing hook"): [("Chapter Outliner", "Outline a chapter from plot beats")],
           ("Prose Dialogue Specialist", "Write the dialogue and subtext"): [("Chapter Drafter", "Draft a chapter from its outline")],
           ("Line Editor", "Edit rhythm and clarity line by line"): [("Voice Editor", "Match prose to the narrator's voice")]},
    assembled=[("Novel Structure Lead", "Assemble the voice and character guide"), ("Drafting Lead", "Assemble the final chapter text")],
    auditors=[("Novel Fidelity Auditor", "fidelity", "Is every event carried and nothing contradicted?"), ("Novel Voice Auditor", "voice and viewpoint", "Does voice and viewpoint hold?"),
              ("Novel Pacing Auditor", "pacing", "Does the chapter pull the reader on?"), ("Novel Emotion Auditor", "emotional depth", "Is the inner life felt, not told?")],
    keys=("prose", "novel"),
    docs={INTAKE: "workflow|length|shared-story", N2: "prose-voice|point-of-view|narrative-distance|characterization|antagonist|monologue|themes|setting",
          N3: "chapter-structure|reading-rhythm|opening|ending|tension", N4: "action|stealth|crime|revelations|escalation|signature", N5: "dialogue|action|emotional|mature|visual-design", N6: "continuity|originality|rhythm"},
    fields={INTAKE: ["genre_treatment", "subgenres", "content_policy", "hard_limits"], N2: ["prose_voice", "point_of_view", "narrative_distance", "themes", "setting_design"],
            N3: ["chapter_structure", "reading_rhythm"], N4: ["action_rule", "themes"], N5: ["prose_voice", "dialogue_rule", "action_rule", "content_policy", "hard_limits"], N6: ["prose_voice", "reading_rhythm"]},
    rubrics={}, craft=("direction/documents/novel",), setup=(INTAKE, N2),
)
# ---------------------------------------------------------------- Audio
U2, U3, U4, U5, U6 = "Voices", "Soundscape", "Songs", "Audio script", "Scene sound and mix"
AUDIO = dict(
    section="Audio",
    stages=[(INTAKE, "Take in the story.", "What must be heard."), (U2, "Cast and direct the voices.", "A voice guide."), (U3, "Design themes, ambience and effects of the story.", "A soundscape."),
            (U4, "Write the songs that carry what words cannot.", "Song briefs and lyrics."), (U5, "Write the script as it is heard.", "The audio script."), (U6, "Cue, layer and mix each scene.", "The mix plan and final script.")],
    stage_of={("Voice Director", "Write voice direction for a line"): [U2], ("Voice Director", "List pronunciation notes"): [U2], ("Sound Designer", "List the sounds a scene needs"): [U6],
              ("Sound Designer", "Write an ambience bed for a place"): [U3], ("Music Spotter", "Mark where music enters and leaves a scene"): [U6], ("Music Spotter", "Choose the emotional colour of a cue"): [U6],
              ("Cue Designer", "Write a music cue brief"): [U6], ("Cue Designer", "List instruments and tempo for a cue"): [U6],
              ("Music Lead", "Review music work"): [U3, U4, U6], ("Sound Lead", "Review sound work"): [INTAKE, U2, U5, U6]} | common("Audio", [INTAKE, U2, U3, U4, U5, U6], U6),
    who=whom("Audio", {"Music Lead": "Own the music.", "Music Spotter": "Say where music goes.", "Cue Designer": "Brief the cues.", "Sound Lead": "Own sound and voice.",
                       "Sound Designer": "Design sounds and ambience.", "Voice Director": "Direct the voices."}),
    extra={"Sound Lead": [t("Assemble the voice guide", [U2], "Collect casting and direction into one guide.", "The voice work.", "The voice guide."),
                          t("Assemble the audio production script", [U6], "Collect script, cues, effects and mix into one.", "All earlier work.", "The final audio script and a list of gaps.")],
           "Music Lead": [t("Assemble the soundscape guide", [U3], "Collect themes, ambience and effects of the story.", "The soundscape work.", "The soundscape guide.")]},
    new=[intake("Audio", "Sound"),
         person("Voice Casting Specialist", "Sound", "Give each character a voice of their own.", "Cast the voices and contrast them", U2, "Give each speaker age, tone, pace and what sets them apart by ear.", "A voice sheet."),
         person("Theme Composer", "Music", "Give people and places their themes.", "Design the leitmotifs", U3, "Define a figure per key character, place or idea and how it changes.", "A motif sheet."),
         person("Foley and Effects Designer", "Sound", "Design the effects of the world.", "Set the effects language", U3, "Say how weapons, bodies, doors and machines of this story sound.", "An effects guide."),
         person("Songwriter", "Music", "Write songs only where they serve.", "Brief and write the songs", U4, "Say where a song is needed, what it carries, its voice and lyrics; none is a valid answer.", "Song briefs and lyrics."),
         person("Audio Dramatist", "Sound", "Tell the story by ear.", "Write the audio script of the part", U5, "Write dialogue, narration and sound so a listener follows without pictures.", "The audio script."),
         person("Mix Planner", "Sound", "Layer and balance.", "Plan the mix of each scene", U6, "Order the layers, keep speech clear, mark transitions, space and silence.", "A mix plan.")]
    + genre_people("Audio", "Genre craft", U6, [("Action", [A], "Make action audible.", "Plan the action sound", "Make who is where and what happens clear by ear."),
                                               ("Subjective Sound", [P], "Put the listener in the mind.", "Plan the subjective sound", "Mark what is heard only in the character's head."),
                                               ("Intimacy", [R, T], "Carry closeness in sound.", "Plan the intimate sound", "Use breath, proximity, pauses and music with restraint.")])
    + [qa_lead("Audio", [INTAKE, U2, U3, U4, U5, U6])],
    after={("Cue Designer", "Write a music cue brief"): [("Music Spotter", "Mark where music enters and leaves a scene")],
           ("Cue Designer", "List instruments and tempo for a cue"): [("Cue Designer", "Write a music cue brief")],
           ("Mix Planner", "Plan the mix of each scene"): [("Cue Designer", "List instruments and tempo for a cue"), ("Sound Designer", "List the sounds a scene needs")]},
    assembled=[("Sound Lead", "Assemble the voice guide"), ("Music Lead", "Assemble the soundscape guide"), ("Sound Lead", "Assemble the audio production script")],
    auditors=[("Audio Fidelity Auditor", "story fidelity", "Can a listener follow every event?"), ("Audio Voice Auditor", "voice contrast and emotion", "Are voices distinct and feelings carried?"),
              ("Audio Motif Auditor", "motifs and songs", "Are themes set up, varied and paid off, and do songs fit?"), ("Audio Mix Auditor", "silence and mix", "Is speech clear and silence used?")],
    keys=("sound", "audio"),
    docs={INTAKE: "production-workflow", U2: "dialogue-delivery|voice-emotion", U3: "ambient|sound-effects|themes|composition-palette|music-direction",
          U4: "songs|soundtrack", U5: "dialogue|silence|subjective", U6: "background-score|mixing|spatial|transitions|silence|intensity|choreography"},
    fields={INTAKE: ["genre_treatment", "subgenres", "content_policy", "hard_limits"], U2: ["dialogue_delivery", "voice_emotion", "dialogue_rule"],
            U3: ["music_direction", "leitmotifs", "ambient_sound", "ambient_music", "sfx"], U4: ["songs_vocals", "leitmotifs"], U5: ["dialogue_rule", "silence_use", "content_policy"],
            U6: ["bgm", "sfx", "silence_use", "ambient_sound"]},
    rubrics={}, craft=("direction/documents/audio", "knowledge/craft/audio"), setup=(INTAKE, U2, U3),
)
SECTIONS = (FILM, NOVEL, AUDIO)


def direction(kit: Path, spec: dict) -> None:
    """KathaSutra's direction of one section, per genre and stage: craft, brief fields and the genre documents whose name suits the stage."""
    sec, folder = spec["section"], spec["keys"][1]
    craft = "\n\n".join(p.read_text("utf-8").strip() for d in spec["craft"] for p in sorted((kit / d).rglob("*.md")))
    base = load(kit / "direction/base_brief.yaml").get("fixed", {})
    ctx = studio_ctx(default_context())
    for pack in studio._rows(ctx, "genre_packs"):
        if not any(d["genre_pack_id"] == pack["id"] and d["status"] == "active" and f" {sec} - " in d["name"] for d in studio._rows(ctx, "divisions")):
            continue
        fields, docs = dict(base), []
        if pack["name"] in FOLDER:
            genre = kit / "genres" / FOLDER[pack["name"]] / "direction"
            brief = load(genre / "brief.yaml")["defaults"]
            fields |= brief.get("shared", {}) | brief.get(folder, {})
            docs = [(p.name, p.read_text("utf-8").strip()) for p in sorted((genre / "documents" / folder).glob("*.md"))]
        else:  # the base brief is written for the crime thriller
            fields.pop("content_policy", None)
        for stage, *_ in spec["stages"]:
            parts = [f"# {sec} direction: {stage}", craft, "\n".join(f"- {k.replace('_', ' ')}: {str(fields[k]).strip()}" for k in spec["fields"][stage] if str(fields.get(k, "")).strip())]
            numbered = any(n[:2].isdigit() for n, _ in docs)
            parts += [text for n, text in docs if (not numbered and "review" not in n) or (numbered and re.search(spec["docs"][stage], n) and "benchmark" not in n)]
            checks = [text for n, text in docs if "benchmark" in n or "review" in n]
            if stage in spec["rubrics"]:
                checks.insert(0, rubric_text(load(kit / "evaluations" / f"{spec['rubrics'][stage]}.yaml")))
            path = briefs.direction_file(ctx, pack["id"], sec, stage)
            vfs.write(ctx, path, "\n\n".join(x for x in parts if x)[:60000])  # ponytail: a flat cap; pick documents per task if a stage ever needs more
            vfs.write(ctx, path[:-3] + ".qa.md", "\n\n".join(checks)[:20000])
    ctx.db.commit()


def main() -> int:
    kit = Path(sys.argv[1]) / "data" / "kit" if len(sys.argv) > 1 else None
    if kit and not kit.is_dir():
        raise SystemExit(f"no KathaSutra kit in {sys.argv[1]}")
    for s in SECTIONS:
        sec = s["section"]
        studio._OPEN.clear()  # seed() closes the studio database it used
        seed(sec, f"{sec.lower()}-stages", s["stages"], s["who"], s["stage_of"], s["extra"], s["new"], s["after"], s["assembled"],
             [(name, label, look, s["assembled"]) for name, label, look in s["auditors"]],
             f"The approved plot (text) that the {sec.lower()} is made from.", f"The {{genre}} {sec.lower()} from the approved plot to the final script")
    if kit:
        for s in SECTIONS:
            studio._OPEN.clear()
            direction(kit, s)
            print("direction:", s["section"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
