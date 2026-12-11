"""The Comics section as deep as Plot: stages from the approved plot to the comic script (after KathaSutra's comic pipeline: scenes and beats, pages and panels,
shots and lettering), a bigger team with genre crafts, one QA person per specialist with a QA lead's sign-off per stage, more auditors, one workflow per genre.
Safe to run again.   python scripts/comics_studio_seed.py   then   python scripts/qa_skills_seed.py   and   python scripts/genre_flows_seed.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from plot_studio_seed import A, APP, OK, P, R, SIGNOFF_OUT, T, build_workflows, qa_people, seed_qa, t  # noqa: E402
from plot_audit_seed import FOCUS, OUT  # noqa: E402
from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

SECTION, SOURCE = "Comics", "comics-stages"
S1, S2, S3, S4, S5, S6 = "Plot intake", "Visual identity", "Scenes and beats", "Pages and panels", "Shot script", "Lettering"
STAGES = [
    (S1, "Take in the approved plot: events, cast, places and what must not change.", "An event list, a cast and place list and the facts the comic may not change."),
    (S2, "Fix how this comic looks: characters, places, props, colour and light.", "Look sheets, setting sheets and a colour and light guide."),
    (S3, "Turn the events into comic scenes and visible beats.", "Scenes (events, objective, obstacle, turn) and beats; every event shown, implied, combined or openly omitted."),
    (S4, "Spread the beats over pages and panels so page turns do work.", "Pages and panels with purpose, shape, layout and the beats on each."),
    (S5, "Write a drawable shot for every panel.", "One shot per panel: moment, size, angle, composition, characters, setting, light, props."),
    (S6, "Letter every panel and make the final script. This is the final output of the Comics section.", "Speech, captions, sound effects and silence in reading order; the assembled comic script."),
]
SCRIPT, VISUAL, GENRE = "Script", "Visual direction", "Genre craft"

# existing roles had no responsibility written
RESPONSIBILITY = {
    "Comics Section Head": "Keep every comic of every genre on the section's method.",
    "Comics Product Owner": "Own one genre's comic from the plot to the final script and accept each stage.",
    "Comics Script Lead": "Own intake, scenes, beats and lettering: the comic tells the plot faithfully and reads well.",
    "Panel Scripter": "Break scenes into panels and write what each page says.",
    "Dialogue Editor": "Keep the dialogue short, in character and able to fit its balloons.",
    "Comics Visual Lead": "Own the look, the pages and the shots: the comic is clear and consistent to the eye.",
    "Layout Planner": "Give every page a layout that shows what matters most.",
    "Look Designer": "Fix how each character looks and how a panel is asked for from an image maker.",
}

# existing tasks: (role, title) -> stages
STAGE_OF = {
    ("Panel Scripter", "Break a scene into panels"): [S4], ("Panel Scripter", "Write the captions of a page"): [S6],
    ("Dialogue Editor", "Tighten the dialogue of a page"): [S6], ("Dialogue Editor", "Check balloon length"): [S6],
    ("Layout Planner", "Plan a page layout"): [S4], ("Layout Planner", "Choose the splash panel"): [S4],
    ("Look Designer", "Describe a character's look sheet"): [S2], ("Look Designer", "Write an image prompt for a panel"): [S5],
    ("Comics Script Lead", "Review script work"): [S1, S3, S6], ("Comics Visual Lead", "Review visual direction work"): [S2, S4, S5],
    ("Comics Product Owner", "Accept a comics deliverable"): [S1, S2, S3, S4, S5, S6],
    ("Comics Section Head", "Check a comics piece follows the section's method"): [S6],
}
# tasks added to the existing leads
EXTRA = {
    "Comics Script Lead": [t("Assemble the scene and beat breakdown", [S3], "Collect the scenes and beats into one breakdown and list every plot event with where it is shown.", "The scene and beat work.", "The breakdown and a coverage list."),
                           t("Assemble the final comic script", [S6], "Collect pages, panels, shots and lettering into one script in reading order and mark what is missing.", "All page, shot and lettering work.", "The final comic script and a list of gaps.")],
    "Comics Visual Lead": [t("Assemble the visual bible", [S2], "Collect look sheets, setting sheets, props and the colour guide into one visual bible.", "The visual identity work.", "The visual bible and a list of gaps."),
                           t("Assemble the page plan", [S4], "Collect pages and panels into one plan and check every beat is on a panel.", "The page and panel work.", "The page plan and a list of beats without a panel.")],
}
SCENES, BEATS = ("Scene Breakdown Specialist", "Break the events into comic scenes"), ("Beat Writer", "Write the beats of each scene")
ALLOC, SPLIT, LAYOUT = ("Page Turn Planner", "Allocate the beats to pages"), ("Panel Scripter", "Break a scene into panels"), ("Layout Planner", "Plan a page layout")
SHOT = ("Shot Designer", "Write the shot of every panel")
# inside one stage: the task -> what it needs first
AFTER = {
    BEATS: [SCENES], ("Colour and Light Designer", "Set the light of each scene"): [SCENES],
    SPLIT: [ALLOC], LAYOUT: [SPLIT], ("Layout Planner", "Choose the splash panel"): [ALLOC],
    ("Performance Designer", "Set the expression and pose of each character per panel"): [SHOT], ("Panel Continuity Specialist", "Track the state of people and props across panels"): [SHOT],
    ("Look Designer", "Write an image prompt for a panel"): [SHOT], ("Action Choreography Designer", "Choreograph the action across panels"): [SHOT],
    ("Evidence Staging Designer", "Stage the clues in the panels"): [SHOT], ("Romance Staging Designer", "Stage the chemistry between the couple"): [SHOT],
    ("Dialogue Editor", "Tighten the dialogue of a page"): [("Panel Scripter", "Write the captions of a page")],
    ("Dialogue Editor", "Check balloon length"): [("Dialogue Editor", "Tighten the dialogue of a page")],
    ("Caption and Sound Specialist", "Add captions, sound effects and silent panels"): [("Dialogue Editor", "Check balloon length")],
}
# new people: (name, level, department, genres, responsibility, perspective, tasks)
NEW = [
    ("Plot Intake Specialist", "specialist", SCRIPT, [], "Read the approved plot and set down what the comic has to carry.", "faithful adaptation",
     [t("List the plot events the comic must carry", [S1], "List every event of the approved plot in order, marked essential or compressible, with what depends on it.", "The approved plot.", "An ordered event list with ids."),
      t("List the cast, places and fixed facts", [S1], "Name every character and place of the plot and the facts the comic may not change.", "The approved plot.", "A cast list, a place list and fixed facts.")]),
    ("Setting Designer", "specialist", VISUAL, [], "Design the places of the comic so they stay the same from panel to panel.", "environment design",
     [t("Write the setting sheet of each place", [S2], "Give each place its layout, key objects, materials and where the light comes from.", "The place list.", "A setting sheet per place."),
      t("Design the recurring props", [S2], "Describe each prop that carries story, so it is drawn the same every time.", "The events and the cast.", "A prop sheet.")]),
    ("Colour and Light Designer", "specialist", VISUAL, [], "Set the palette, grade and lighting of the comic and of each scene.", "colour and cinematic light",
     [t("Write the colour and light guide", [S2], "Choose palette, grade and lighting rules and how they follow the emotion of the story.", "The genre direction and the events.", "A colour and light guide."),
      t("Set the light of each scene", [S3], "Give each scene its time, light source and palette.", "The scenes and the colour guide.", "A light line per scene.")]),
    ("Scene Breakdown Specialist", "specialist", SCRIPT, [], "Turn plot events into comic scenes that each change something.", "scene construction",
     [t("Break the events into comic scenes", [S3], "Group events into scenes with objective, obstacle, turn, entry and exit state; say how each event is conveyed and why any is omitted.", "The event list.", "Scenes with ids and a coverage list.")]),
    ("Beat Writer", "specialist", SCRIPT, [], "Write the beats: one visible change each.", "visual storytelling",
     [t("Write the beats of each scene", [S3], "For each scene write beats as what the reader sees and understands, one change each, marked main or connecting, with lettering intent.", "The scenes.", "Beats with ids per scene.")]),
    ("Page Turn Planner", "specialist", VISUAL, [], "Place reveals on page turns and vary the rhythm of the pages.", "page rhythm",
     [t("Allocate the beats to pages", [S4], "Decide the page count and which beats go on which page, with reveals and reversals landing on page turns or splashes.", "The scenes and beats.", "A page list with beats and the turn of each page.")]),
    ("Shot Designer", "specialist", VISUAL, [], "Give every panel one drawable moment with size, angle and composition.", "cinematic composition",
     [t("Write the shot of every panel", [S5], "For each panel give purpose, moment, shot size, angle, composition, characters, setting, light and props; vary size and angle with a reason and keep screen direction.", "The page plan and the visual bible.", "A shot per panel.")]),
    ("Performance Designer", "specialist", VISUAL, [], "Make faces, poses and body language carry the emotion.", "acting on the page",
     [t("Set the expression and pose of each character per panel", [S5], "Say what each face and body shows in each panel, in character.", "The shots and the cast.", "An expression and pose line per panel.")]),
    ("Panel Continuity Specialist", "specialist", VISUAL, [], "Keep outfits, injuries, props and positions the same from panel to panel.", "visual continuity",
     [t("Track the state of people and props across panels", [S5], "Track outfit, injury, prop and position changes and list every break with its fix.", "The shots and the visual bible.", "A state track and a list of breaks.")]),
    ("Caption and Sound Specialist", "specialist", SCRIPT, [], "Use captions, sound effects and silence only where the picture cannot do the work.", "lettering balance",
     [t("Add captions, sound effects and silent panels", [S6], "Choose speech, caption, sound effect or silence for each panel, in reading order, never repeating the picture.", "The shots and the beats.", "Lettering per panel.")]),
    ("Asset Planner", "specialist", VISUAL, [], "List what has to be made to draw the comic.", "asset-based production",
     [t("List the assets each page needs", [S6], "List characters, outfits, poses, settings, props and effects per page, marked reused or new.", "The shots and the visual bible.", "An asset list per page.")]),
    # genre crafts
    ("Comics Genre Lead", "lead", GENRE, [], "Keep the comic true to its genre's direction.", "genre direction",
     [t("Review genre craft work", [S2, S5], "Check the genre craft work against the genre direction.", "The piece and what it was asked to do.", "A verdict and a list of fixes.")]),
    ("Action Choreography Designer", "specialist", GENRE, [A], "Make every action readable panel by panel.", "action geography",
     [t("Choreograph the action across panels", [S5], "Break each fight, chase or stunt into one instant per panel with clear geography and consequences.", "The action beats and pages.", "An action plan per panel.")]),
    ("Evidence Staging Designer", "specialist", GENRE, [A, P, T], "Show clues fairly and where the reader can see them.", "visual clueing",
     [t("Stage the clues in the panels", [S5], "Say in which panel each clue or piece of evidence shows, so that lettering and crops never hide it.", "The plot's clues and the shots.", "A clue placement list.")]),
    ("Suspense Imagery Designer", "specialist", GENRE, [P, T, A], "Build unease with framing, shadow and what is left out.", "suspense and unreliable view",
     [t("Plan the suspense imagery and motifs", [S2], "Choose recurring images, framings and shadows that build unease and mark what is real and what is perceived.", "The events and the genre direction.", "A motif and framing guide.")]),
    ("Romance Staging Designer", "specialist", GENRE, [R, T], "Make attraction visible: distance, gaze and touch.", "romantic staging",
     [t("Stage the chemistry between the couple", [S5], "Plan distance, gaze and touch across their panels so the attraction builds without words.", "The romance beats and shots.", "A staging note per shared panel.")]),
    # quality assurance
    ("Comics QA Lead", "lead", "Quality assurance", [], "Decide, for every stage of the comic, whether the work may go on, and name who must fix what.", "comic quality assurance",
     [t("Sign off the comic stage", [n for n, *_ in STAGES], "Read the stage's measures and QA reviews and give a verdict, pass or rework, with a score and a list of problems each naming the task it belongs to.",
        "The QA measures report and the benchmark and in-depth reviews of the stage.", SIGNOFF_OUT, "qa_signoff")]),
]
BREAKDOWN, PAGES, FINAL, BIBLE = (("Comics Script Lead", "Assemble the scene and beat breakdown"), ("Comics Visual Lead", "Assemble the page plan"),
                                  ("Comics Script Lead", "Assemble the final comic script"), ("Comics Visual Lead", "Assemble the visual bible"))
# auditors added to the craft and continuity ones (after KathaSutra's comic analyses): (name, label, what to look for, [tasks audited])
AUDITORS = [
    ("Comics Fidelity Auditor", "fidelity", "Is every plot event carried, cause and effect kept, nothing invented?", [BREAKDOWN, FINAL]),
    ("Comics Pacing Auditor", "pacing", "Do reveals land on page turns, does density vary, is there room after a peak?", [PAGES, FINAL]),
    ("Comics Variety Auditor", "visual variety", "Do size, angle and shape vary with the beats, or run the same?", [PAGES, FINAL]),
    ("Comics Lettering Auditor", "lettering", "Is the mix of speech, caption, sound and silence right, short enough and in clear reading order?", [FINAL]),
    ("Comics Genre Auditor", "genre direction", "Does the comic look and read like its genre?", [BIBLE, FINAL]),
]


def seed(SECTION: str, SOURCE: str, STAGES: list, RESPONSIBILITY: dict, STAGE_OF: dict, EXTRA: dict, NEW: list, AFTER: dict, ASSEMBLED: list, AUDITORS: list, inp: str, desc: str) -> None:
    """One section's team, stages, QA, auditors and generate workflow per genre. `ASSEMBLED`: the (role, title) tasks the auditors read."""
    low, an = SECTION.lower(), "an" if SECTION[0] in "AEIOU" else "a"
    ctx = studio_ctx(default_context())
    try:
        ctx.db.commit()
        shutil.copy2(studio_root(ctx) / "riddhi.sqlite", studio_root(ctx) / f"riddhi.sqlite.before-{SOURCE}.bak")
        packs = {p["name"]: p["id"] for p in studio._rows(ctx, "genre_packs")}
        roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
        have = {s["name"]: s for s in studio._rows(ctx, "stages") if s["app"] == APP and s["section"] == SECTION}
        sid = {}
        for i, (name, d, out) in enumerate(STAGES, 1):
            req = {"app": APP, "section": SECTION, "position": i, "name": name, "description": d, "output": out}
            sid[name] = (studio._simple_update("stages")(ctx, {"id": have[name]["id"]} | req) if name in have else studio._simple_add("stages")(ctx, req))["stage"]["id"]

        def find(role_id, title):
            return next((x for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == role_id and x["title"] == title), None)

        def upsert(cid, key, row, req):
            return (studio._simple_update(cid)(ctx, {"id": row["id"]} | req) if row else studio._simple_add(cid)(ctx, req))[key]

        def put_task(role_id, it, genres):
            upsert("task_templates", "task_template", find(role_id, it["title"]), {
                "roleTemplateId": role_id, "title": it["title"], "objective": it["objective"], "inputSpec": it["input"], "outputSchema": it["output"], "acceptance": OK,
                "stage": [sid[s] for s in it["stages"]], "genres": genres, "source": SOURCE, "kind": it["kind"]})

        for rname, text in RESPONSIBILITY.items():
            roles[rname] = upsert("role_templates", "role_template", roles[rname], {"responsibility": text})
        for (rname, title), stages in STAGE_OF.items():
            upsert("task_templates", "task_template", find(roles[rname]["id"], title), {"stage": [sid[s] for s in stages]})
        director = find(roles["App Director"]["id"], "Give final approval to a finished piece")  # shared with other sections: add, never replace
        upsert("task_templates", "task_template", director, {"stage": list(dict.fromkeys([*studio._split(director["stage"]), sid[STAGES[-1][0]]]))})
        for rname, items in EXTRA.items():
            for it in items:
                put_task(roles[rname]["id"], it, [])
        for name, level, dept, genres, resp, view, items in NEW:
            gids = [packs[g] for g in genres]
            roles[name] = upsert("role_templates", "role_template", roles.get(name), {
                "name": name, "app": APP, "section": SECTION, "department": dept, "level": level, "responsibility": resp, "genres": gids,
                "goalTemplate": resp[:-1] + " for {genre} stories.", "rubric": view, "source": SOURCE})
            for it in items:
                put_task(roles[name]["id"], it, gids)

        people = qa_people(ctx, roles, SECTION, f"{SECTION} ")
        seed_qa(ctx, roles, people, SECTION, SOURCE)
        print(f"new roles: {len(NEW)}, QA people: {len(people)}")

        # auditors, and the section's audit workflow with all of them
        skill = next((s["id"] for s in studio._rows(ctx, "skills") if s["name"] == "Audit a finished result"), None)
        ids = {k: find(roles[k[0]]["id"], k[1])["id"] for k in ASSEMBLED}
        for name, label, look, targets in AUDITORS:
            resp = f"Audit the finished {low} work for {label}; point at the weak steps so the team can fix them."
            roles[name] = upsert("role_templates", "role_template", roles.get(name), {
                "name": name, "app": APP, "section": SECTION, "department": "Audit", "level": "specialist", "responsibility": resp, "genres": [],
                "skillIds": [skill], "goalTemplate": resp[:-1] + " for {genre} stories.", "rubric": "audit", "source": SOURCE})
            title = f"Audit the result: {label}"
            upsert("task_templates", "task_template", find(roles[name]["id"], title), {
                "roleTemplateId": roles[name]["id"], "title": title, "objective": f"{resp} {look} {FOCUS}", "inputSpec": "The finished outputs you are aimed at, and the map of the steps.",
                "outputSchema": OUT, "acceptance": OK, "genres": [], "source": SOURCE, "kind": "audit", "reviews": [ids[x] for x in targets], "skillIds": [skill]})
        auditors = [find(roles[n]["id"], x["title"]) for n in (f"{SECTION} Craft Auditor", f"{SECTION} Continuity Auditor") for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == roles[n]["id"]]
        for a in auditors:  # they read the assembled results, not the retired flat list of steps
            upsert("task_templates", "task_template", a, {"reviews": list(ids.values())})
        auditors += [find(roles[n]["id"], f"Audit the result: {label}") for n, label, *_ in AUDITORS]
        wf = next(w for w in studio._rows(ctx, "workflows") if w["app"] == APP and w["name"] == f"Post-audit of {an} {low} project")
        steps = [{"key": f"audit-{i}", "taskTemplateId": x["id"], "dependsOn": []} for i, x in enumerate(auditors, 1)]
        chief = find(roles[f"{SECTION} Chief Auditor"]["id"], f"Consolidate the {low} audit")
        steps.append({"key": "audit-report", "taskTemplateId": chief["id"], "dependsOn": [s["key"] for s in steps]})
        workflows.workflow_update(ctx, {"workflowId": wf["id"], "steps": steps})

        build_workflows(ctx, sid, SECTION, f"{SECTION} from the approved plot — " + "{genre}", inp, desc,
                        {find(roles[r]["id"], x)["id"]: [find(roles[a]["id"], b)["id"] for a, b in needs] for (r, x), needs in AFTER.items()})
        for d in studio._rows(ctx, "divisions"):
            if d["app"] == APP and d["status"] == "active" and f" {SECTION} - " in d["name"]:
                print(f"  {d['name']}: +{len(studio.division_grow(ctx, {'divisionId': d['id']})['employees'])} people")
        ctx.db.commit()
    finally:
        ctx.db.close()


def main() -> int:
    seed(SECTION, SOURCE, STAGES, RESPONSIBILITY, STAGE_OF, EXTRA, NEW, AFTER, [BREAKDOWN, PAGES, FINAL, BIBLE], AUDITORS,
         "The approved plot (text) that the comic is made from.", "The {genre} comic from the approved plot to the lettered script")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
