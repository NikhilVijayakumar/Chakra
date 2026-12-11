"""Set up the Plot section of KathaSutra's studio: its five stages, the core responsibility of each role, the stage of each task,
and the new teams (settings, crime and investigation, action, romance, psychology, events). Safe to run again.

  python scripts/plot_studio_seed.py            # change role templates, task templates and stages
  python scripts/plot_studio_seed.py --grow     # also give the live Plot divisions the people of the new roles
  python scripts/plot_studio_seed.py --rename   # also rename every active employee from the current name list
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

APP, SECTION = "kathasutra", "Plot"
A, P, R, T = "Action-crime thriller", "Psychological thriller", "Romantic drama", "Romantic thriller"
OK = "Complete, uses only the given input, consistent with the story's facts; nothing invented."

STAGES = [
    ("Pitch", "Sell the story in one breath.", "A logline and its variants that make a reader want more."),
    ("Core idea", "Fix what the story is about and what is at stake.", "A premise without holes, a stakes ladder and what the lead loses."),
    ("Bible", "Fix everything the story is made of: people, places and the genre's own craft (crime, action, romance, psychology).", "A character bible, a settings bible and a genre bible."),
    ("Plot structure", "Place the story on its structure: beats, sequences, reveals and arcs.", "The beats placed on the structure, sequences, a secrets list and a gap report."),
    ("Chapters", "Cut the structure into chapters and say what each chapter does.", "A chapter list with a purpose, viewpoint and turn for each chapter, and the detail of each."),
    ("Events", "Turn the chapters into the events themselves. This is the final output of the Plot section.", "An ordered, causally linked list of events, each tied to the bible."),
]

# role name -> core responsibility (existing roles)
RESPONSIBILITY = {
    "App Director": "Give the final yes or no on a finished piece for the whole app, and settle reviews that disagree.",
    "Creative Director": "Keep the story original and creatively strong against its genre.",
    "Marketing Director": "Make sure the story has a hook a reader or viewer wants, and say it in one line.",
    "Plot Section Head": "Keep every plot of every genre on the section's method, from pitch to events.",
    "Plot Product Owner": "Own one genre's plot from pitch to events and accept each stage when it is good enough.",
    "Pitch Lead": "Own the pitch and the core idea: the team's logline, premise and stakes are sound.",
    "Logline Writer": "Write the logline that sells the story.",
    "Premise Editor": "Make the premise whole: a lead, a want, an obstacle and no holes.",
    "Stakes Editor": "Make what the lead can lose clear, rising and personal.",
    "Character Lead": "Own the character bible: every person is complete, distinct and consistent.",
    "Psychology Specialist": "Give every character an inner life: want, wound, lie and need.",
    "Character Arc Specialist": "Plan how each character changes, act by act.",
    "Relationship Specialist": "Map who matters to whom and how it changes.",
    "Continuity Specialist": "Keep the facts of the story straight and find contradictions.",
    "Plot Lead": "Own the plot structure: beats, sequences and reveals work and the gaps are known.",
    "Structure Specialist": "Place the story's events on the plot structure and fix weak beats.",
    "Sequence Specialist": "Group events into sequences that escalate.",
    "Reveals Specialist": "Plan every secret and clue so the reveals are fair and land on time.",
}

# (role name, task title) -> stages, for tasks that already exist
STAGE_OF = {
    ("App Director", "Give final approval to a finished piece"): ["Events"],
    ("App Director", "Settle two reviews that disagree"): ["Plot structure", "Chapters", "Events"],
    ("Creative Director", "Review a story piece creatively"): ["Core idea", "Bible", "Plot structure"],
    ("Creative Director", "Judge originality against the genre"): ["Pitch", "Core idea"],
    ("Marketing Director", "Review hook and market appeal"): ["Pitch"],
    ("Marketing Director", "Write the one-line pitch"): ["Pitch"],
    ("Plot Section Head", "Check a plot follows the section's method"): ["Pitch", "Core idea", "Bible", "Plot structure", "Chapters", "Events"],
    ("Plot Section Head", "Compare a plot with the section's other genres"): ["Plot structure", "Chapters", "Events"],
    ("Plot Product Owner", "Accept a plot deliverable"): ["Pitch", "Core idea", "Bible", "Plot structure", "Chapters", "Events"],
    ("Pitch Lead", "Review pitch work"): ["Pitch", "Core idea"],
    ("Logline Writer", "Write the logline"): ["Pitch"],
    ("Logline Writer", "Write three logline variants"): ["Pitch"],
    ("Premise Editor", "Write the premise of a story"): ["Core idea"],
    ("Premise Editor", "Find the holes in a premise"): ["Core idea"],
    ("Stakes Editor", "Build the stakes ladder"): ["Core idea"],
    ("Stakes Editor", "Say what the protagonist loses if they fail"): ["Core idea"],
    ("Character Lead", "Review character development work"): ["Bible"],
    ("Psychology Specialist", "Give each character a want, wound, lie and need"): ["Bible"],
    ("Psychology Specialist", "Say what a character would never do"): ["Bible"],
    ("Character Arc Specialist", "Lay out a character's arc by act"): ["Bible"],
    ("Character Arc Specialist", "Find the moment a character changes"): ["Plot structure"],
    ("Relationship Specialist", "Map the key relationships"): ["Bible"],
    ("Relationship Specialist", "Say how a relationship changes across the story"): ["Plot structure"],
    ("Continuity Specialist", "Extract the facts of an existing story"): ["Bible"],
    ("Continuity Specialist", "Find contradictions in a fact list"): ["Bible", "Events"],
    ("Plot Lead", "Review plot work"): ["Plot structure", "Chapters", "Events"],
    ("Plot Lead", "Write the gap report"): ["Plot structure"],
    ("Structure Specialist", "Place the story's events on the plot structure"): ["Plot structure"],
    ("Structure Specialist", "Propose an improved version of each weak beat"): ["Plot structure"],
    ("Sequence Specialist", "Group the events into sequences"): ["Plot structure"],
    ("Sequence Specialist", "Check the escalation between sequences"): ["Plot structure"],
    ("Reveals Specialist", "List the secrets and when they are revealed"): ["Plot structure"],
    ("Reveals Specialist", "Check that the clues are fair"): ["Plot structure"],
}


def t(title, stages, objective, inp, out, kind="", runtimes=""):
    return {"title": title, "stages": stages, "objective": objective, "input": inp, "output": out, "kind": kind, "runtimes": runtimes}


ALL = [n for n, *_ in STAGES]
PROBLEMS = '{"type":"array","items":{"type":"object","properties":{"taskId":{"type":"string"},"what":{"type":"string"},"fix":{"type":"string"}}}}'
REVIEW_OUT = '{"type":"object","required":["scores","strengths","problems"],"properties":{"scores":{"type":"object"},"strengths":{"type":"array","items":{"type":"string"}},"problems":' + PROBLEMS + '}}'
SIGNOFF_OUT = ('{"type":"object","required":["verdict","score","summary","problems"],"properties":{"verdict":{"type":"string","enum":["pass","rework"]},"score":{"type":"integer"},'
               '"summary":{"type":"string"},"problems":' + PROBLEMS + '}}')


# new tasks for existing roles: role name -> tasks
EXTRA = {
    "Character Lead": [t("Assemble the character bible", ["Bible"], "Collect the finished work on every character into one character bible and mark what is missing.",
                         "The character work of the team.", "The character bible and a list of gaps.")],
    "Plot Product Owner": [t("Approve the final event list", ["Events"], "Decide whether the event list is complete and ready to hand to the other sections.",
                             "The event list and the lead's review.", "Approved, or a list of what to fix.")],
}

# Retired: one QA person for every stage, then ten for whole stages. Each work specialist now gets its own QA person (see qa_people).
MONOLITH_QA = ["Benchmark Analyst", "Quality Reviewer", "Metrics Analyst", "Logline QA", "Premise QA", "Stakes QA", "Character QA", "Setting QA", "Crime QA", "Continuity QA",
               "Structure QA", "Chapter QA", "Event QA"]
QA_SUFFIX = (" Specialist", " Writer", " Editor", " Designer", " Planner")


def qa_people(ctx, roles: dict, section: str = SECTION, prefix: str = "") -> list[dict]:
    """One QA person for each work specialist: the same genres, the same stage, aimed at that specialist's tasks only, with three jobs of their own:
    measure the outputs (plain code), benchmark them against the genre, review them in depth. Built from the live roles, so new genre crafts get one too."""
    out = []
    for r in list(roles.values()):
        if r["section"] != section or r["level"] != "specialist" or r["department"] in ("Quality assurance", "Audit"):
            continue
        mine = [x for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == r["id"] and x["status"] != "retired" and x["stage"] and not (x["kind"] or "").startswith("qa")]
        if not mine:
            continue
        base = next((r["name"][: -len(sfx)] for sfx in QA_SUFFIX if r["name"].endswith(sfx)), r["name"])
        out.append({"name": f"{prefix}{base} QA", "of": r, "targets": mine, "base": base})
    return out


# new roles: (name, level, department, genres, responsibility, perspective, tasks)
NEW = [
    # ---- Bible: settings (every genre)
    ("Setting Lead", "lead", "Setting development", [], "Own the settings bible: every place of the story is usable, vivid and consistent.", "places that carry the story",
     [t("Review setting work", ["Bible"], "Check the setting work of the team for use, mood and consistency.", "The piece and what it was asked to do.", "A verdict and a list of fixes."),
      t("Assemble the settings bible", ["Bible"], "Collect the finished work on every place into one settings bible and mark what is missing.", "The setting work of the team.", "The settings bible and a list of gaps.")]),
    ("Location Specialist", "specialist", "Setting development", [], "Choose the places of the story and say what happens in each.", "a location scout's eye",
     [t("List the key locations and what happens in each", ["Bible"], "Name every place the story needs and the scene or turn that happens there.", "The premise and the characters.", "A list of locations, each with its purpose."),
      t("Describe a location so a writer can use it", ["Bible"], "Give one place its layout, look, sounds and what it makes a character feel or do.", "The location and its purpose.", "A usable description of the place.")]),
    ("Atmosphere Specialist", "specialist", "Setting development", [], "Give every place its mood, weather and time, and show how it changes.", "mood and sensory detail",
     [t("Set the mood, weather and time of each location", ["Bible"], "Choose the mood, weather and time of day that suit what happens in each place.", "The locations and their purposes.", "A mood line for each location."),
      t("Say how a place changes across the story", ["Bible", "Plot structure"], "Show how a place looks or feels different at the start, the middle and the end.", "The location and the beats.", "A before and after for the place.")]),
    ("World Rules Specialist", "specialist", "Setting development", [], "Fix the period, society and rules of the world, and check places against them.", "world building",
     [t("Fix the period, rules and culture of the world", ["Bible"], "Say when and where the story is set and which laws, customs and technology apply.", "The premise.", "A one-page world sheet."),
      t("Check a place against the world's rules", ["Bible", "Events"], "Find anything in a place or event that breaks the world's rules.", "The world sheet and the place or event.", "A list of conflicts and fixes.")]),
    # ---- Bible: crime and investigation (action, psychological, romantic thriller)
    ("Crime Lead", "lead", "Crime and investigation", [A, P, T], "Own the crime bible: the crime and its investigation are plausible, fair and fit the genre.", "crime and procedure",
     [t("Review crime work", ["Bible"], "Check the crime and investigation work for plausibility and fairness to the reader.", "The piece and what it was asked to do.", "A verdict and a list of fixes."),
      t("Assemble the crime bible", ["Bible"], "Collect the crime, the investigation and the evidence into one crime bible and mark what is missing.", "The crime work of the team.", "The crime bible and a list of gaps.")]),
    ("Crime Designer", "specialist", "Crime and investigation", [A, P, T], "Design the crime: method, motive, opportunity and escape.", "criminal method and motive",
     [t("Design the crime: method, motive, opportunity", ["Bible"], "Say how the crime is done, why, and how the culprit had the chance.", "The premise and the characters.", "A crime sheet."),
      t("Check the crime is plausible", ["Bible", "Events"], "Find the parts of the crime that a reader would not believe and propose fixes.", "The crime sheet.", "A list of weak points and fixes.")]),
    ("Investigation Specialist", "specialist", "Crime and investigation", [A, P, T], "Plan who investigates, how, and what they find in what order.", "investigative procedure",
     [t("Plan the investigation step by step", ["Bible"], "Say who investigates, what they try, what they find and what blocks them.", "The crime sheet and the characters.", "An ordered list of investigation steps."),
      t("Place the clues the investigation finds", ["Bible", "Plot structure"], "Say which clue is found where and what each clue points to.", "The investigation steps and the beats.", "A clue list with places.")]),
    ("Evidence Specialist", "specialist", "Crime and investigation", [A, P, T], "Make the evidence, forensics and red herrings true to life and fair.", "forensics and evidence",
     [t("List the evidence and what it proves", ["Bible"], "Name each piece of evidence, where it is, who can find it and what it proves.", "The crime sheet.", "An evidence list."),
      t("Design the red herrings", ["Bible", "Plot structure"], "Choose false leads that are fair, tempting and later explained.", "The evidence list and the reveals.", "A list of red herrings with their explanation.")]),
    # ---- Bible: action (action-crime only)
    ("Action Lead", "lead", "Action design", [A], "Own the action bible: every fight, chase and stunt is clear, grounded and in character.", "action direction",
     [t("Review action work", ["Bible"], "Check the action work for clarity, realism and fit to the characters.", "The piece and what it was asked to do.", "A verdict and a list of fixes."),
      t("Assemble the action bible", ["Bible"], "Collect weapons, combat, stealth, martial arts and stunts into one action bible and mark what is missing.", "The action work of the team.", "The action bible and a list of gaps.")]),
    ("Weapons Specialist", "specialist", "Action design", [A], "Say which weapons are used, by whom, and how they really behave.", "firearms and weapons handling",
     [t("Choose the weapons of each character and faction", ["Bible"], "Give each fighter the weapons they would really use and why.", "The characters and their world.", "A weapon list per character."),
      t("Check how the weapons behave", ["Bible", "Events"], "Check range, reload, noise and injury so that the weapons act as they would in life.", "The weapon list and the events that use them.", "A list of errors and fixes.")]),
    ("Combat and Takedown Specialist", "specialist", "Action design", [A], "Design the takedowns and fights so they are clear and cost something.", "close combat design",
     [t("Plan the key fights and takedowns", ["Bible"], "Say who fights whom, how it starts, who wins and what it costs.", "The characters and the beats.", "A fight list with outcomes."),
      t("Say what each fight costs the fighters", ["Bible", "Events"], "Give each fight its injuries, exhaustion and later effect on the story.", "The fight list.", "A cost for each fight.")]),
    ("Stealth Specialist", "specialist", "Action design", [A], "Design the infiltration, evasion and stealth moves.", "stealth and infiltration",
     [t("Plan the infiltrations and escapes", ["Bible"], "Say how a character gets in, stays unseen and gets out, with what could go wrong.", "The locations and the characters.", "A step list for each infiltration."),
      t("List the stealth skills of each character", ["Bible"], "Say who can move unseen, how well, and what they cannot do.", "The characters.", "A skill sheet per character.")]),
    ("Martial Arts Specialist", "specialist", "Action design", [A], "Give each fighter a real fighting style with its strengths and limits.", "martial arts",
     [t("Give each fighter a fighting style", ["Bible"], "Choose a real style for each fighter and say what it does well and badly.", "The characters and their backgrounds.", "A style sheet per fighter."),
      t("Match the styles in each fight", ["Bible", "Events"], "Say how two styles meet and why one wins.", "The fight list and the style sheets.", "A style note for each fight.")]),
    ("Stunt Specialist", "specialist", "Action design", [A], "Design the chases, falls and set pieces so they are thrilling and believable.", "stunts and set pieces",
     [t("Design the set pieces", ["Bible"], "Plan each chase, crash, fall or big action scene with its place, danger and turn.", "The locations and the beats.", "A set piece list."),
      t("Check each stunt is believable", ["Bible", "Events"], "Check that a stunt could happen and name what makes it exciting.", "The set piece list.", "A list of fixes.")]),
    # ---- Bible: romance (drama and romantic thriller)
    ("Romance Lead", "lead", "Romance craft", [R, T], "Own the romance bible: the love story is felt, earned and true to the genre.", "romance direction",
     [t("Review romance work", ["Bible"], "Check the romance work for chemistry, consent and emotional truth.", "The piece and what it was asked to do.", "A verdict and a list of fixes."),
      t("Assemble the romance bible", ["Bible"], "Collect chemistry, seduction, intimacy and the charmer into one romance bible and mark what is missing.", "The romance work of the team.", "The romance bible and a list of gaps.")]),
    ("Chemistry Specialist", "specialist", "Romance craft", [R, T], "Build the attraction: the meeting, the pull and the tension between the two.", "attraction and tension",
     [t("Plan how the couple meet and what draws them together", ["Bible"], "Design the first meeting and the reasons the two are drawn together.", "The two characters.", "A meeting and an attraction sheet."),
      t("Plan the push and pull between the two", ["Bible", "Plot structure"], "Say when they come closer, pull away and why, across the story.", "The attraction sheet and the beats.", "A list of closer and apart moments.")]),
    ("Seduction Specialist", "specialist", "Romance craft", [R, T], "Design how characters woo and seduce, with power and consent clear.", "courtship and seduction",
     [t("Design how each character woos", ["Bible"], "Say how each character flirts, charms and pursues, and what it reveals about them.", "The characters.", "A wooing style for each character."),
      t("Check power and consent in each seduction", ["Bible", "Events"], "Check who holds the power and that consent is clear where it matters.", "The seduction beats.", "A list of notes and fixes.")]),
    ("Intimacy Specialist", "specialist", "Romance craft", [R, T], "Decide the love and love-making scenes: their heat, purpose and what they change.", "intimacy and heat level",
     [t("Set the heat level and the purpose of each intimate scene", ["Bible"], "For each love scene, set how open it is and what it changes between the two.", "The couple and the beats.", "A heat level and purpose for each scene."),
      t("Place the intimate scenes in the story", ["Bible", "Plot structure"], "Say where each love scene falls and what it sets up or pays off.", "The beats and the scene list.", "A placement list.")]),
    ("Charmer Specialist", "specialist", "Romance craft", [R, T], "Make the playboy, rake and charmer types true, with a wound behind the charm.", "charmer and rake archetypes",
     [t("Build the charmer: how they win people and what they hide", ["Bible"], "Give the playboy or charmer his methods, his pattern and the fear under the charm.", "The character.", "A charmer sheet."),
      t("Say what makes the charmer change or fail", ["Bible", "Plot structure"], "Say what could make the charmer fall truly or be exposed.", "The charmer sheet and the beats.", "A turning point and its cause.")]),
    ("Honeytrap Specialist", "specialist", "Romance craft", [T], "Design the honeytrap: the lure, the lie, the slip and the betrayal.", "romantic deception",
     [t("Design the honeytrap", ["Bible"], "Say who lures whom, with what lie, for what aim, and what the target feels.", "The characters and the crime sheet.", "A honeytrap sheet."),
      t("Plan the moment the lie and the love collide", ["Bible", "Plot structure"], "Choose where real feeling breaks the plan and what follows.", "The honeytrap sheet and the beats.", "A collision beat and its cost.")]),
    # ---- Bible: psychology (psychological thriller)
    ("Psychological Lead", "lead", "Psychological craft", [P], "Own the psychological bible: the mind games and disturbed minds are believable and fair.", "psychological suspense",
     [t("Review psychological work", ["Bible"], "Check the mind-game work for truth, fairness and care.", "The piece and what it was asked to do.", "A verdict and a list of fixes."),
      t("Assemble the psychological bible", ["Bible"], "Collect manipulation, perception and obsession work into one psychological bible and mark what is missing.", "The psychological work of the team.", "The psychological bible and a list of gaps.")]),
    ("Manipulation Specialist", "specialist", "Psychological craft", [P], "Design how characters control, deceive and gaslight each other.", "manipulation and control",
     [t("Design each manipulator's methods", ["Bible"], "Say how the manipulator wins trust, controls and covers their tracks.", "The characters.", "A methods sheet per manipulator."),
      t("Show how the victim's view shifts", ["Bible", "Plot structure"], "Say how the victim comes to doubt themselves, step by step.", "The methods sheet and the beats.", "A step list of the victim's doubt.")]),
    ("Perception Specialist", "specialist", "Psychological craft", [P], "Plan what the reader is told, what is hidden and what is not as it seems.", "unreliable perception",
     [t("Plan what is real and what is not", ["Bible", "Plot structure"], "Separate what truly happens from what a character believes, and plan when the gap shows.", "The premise and the beats.", "A real versus believed list."),
      t("Plan how the truth is shown", ["Plot structure"], "Choose the clues and moment where the truth breaks through.", "The real versus believed list.", "A reveal plan.")]),
    ("Obsession Specialist", "specialist", "Psychological craft", [P], "Make fears, obsessions and breakdowns specific, true and handled with care.", "abnormal psychology",
     [t("Define each character's fear or obsession", ["Bible"], "Say what the fear or obsession is, where it comes from and how it shows.", "The characters.", "A fear and obsession sheet."),
      t("Plan how the fear drives the plot", ["Bible", "Plot structure"], "Say which events the fear causes and how it grows.", "The sheet and the beats.", "A list of events it causes.")]),
    # ---- Chapters (every genre)
    ("Chapters Lead", "lead", "Chapters", [], "Own the chapter plan: every chapter has a purpose, a viewpoint and a turn, and together they carry the structure.", "chapter structure",
     [t("Review chapter work", ["Chapters"], "Check that the chapters follow the structure, each has a purpose and a turn, and the pace holds.", "The piece and what it was asked to do.", "A verdict and a list of fixes."),
      t("Assemble the chapter plan", ["Chapters"], "Collect the finished chapters and their detail into one chapter plan and mark what is missing.", "The chapter work of the team.", "The chapter plan and a list of gaps.")]),
    ("Chapter Planner", "specialist", "Chapters", [], "Cut the plot structure into chapters and say what each chapter is for.", "chapter planning",
     [t("Cut the structure into chapters", ["Chapters"], "Divide the beats and sequences into chapters, each with one purpose.", "The beats and sequences.", "A chapter list with a purpose for each."),
      t("Say who sees each chapter and what changes in it", ["Chapters"], "Give each chapter its viewpoint character, place and the turn that ends it.", "The chapter list and the bible.", "Viewpoint, place and turn for each chapter.")]),
    ("Chapter Detail Specialist", "specialist", "Chapters", [], "Give each chapter its scenes, goals and what the reader learns.", "scene detail",
     [t("Detail the scenes of a chapter", ["Chapters"], "List the scenes of one chapter with goal, conflict and outcome for each.", "One chapter and the bible.", "A scene list for the chapter."),
      t("Say what the reader learns and what stays hidden", ["Chapters", "Plot structure"], "For each chapter say which facts are shown and which are held back.", "The chapter list and the secrets list.", "A shown and hidden list for each chapter.")]),
    ("Chapter Hook Specialist", "specialist", "Chapters", [], "Make every chapter open and close so the reader goes on.", "hooks and endings",
     [t("Write the opening and closing beat of each chapter", ["Chapters"], "Give each chapter a first beat that draws in and a last beat that pushes on.", "The chapter list.", "An opening and closing beat for each chapter."),
      t("Check the pace across the chapters", ["Chapters", "Events"], "Find runs of chapters that are too slow, too fast or too alike.", "The chapter plan.", "A list of pace problems and fixes.")]),
    # ---- Quality assurance (every genre): measure, benchmark, review in depth, then the lead signs the stage off
    ("QA Lead", "lead", "Quality assurance", [], "Decide, for every stage, whether the work is good enough to go on: read the measures and the reviews, sign off or send it back, and name who must fix what.", "quality assurance",
     [t("Sign off the stage", ALL, "Read the stage's measures and QA reviews and give a verdict, pass or rework, with a score and a list of problems each naming the task it belongs to.",
        "The QA measures report and the benchmark and in-depth reviews of the stage.", SIGNOFF_OUT, "qa_signoff")]),
    # ---- Events (every genre)
    ("Events Lead", "lead", "Events", [], "Own the final event list: ordered, linked by cause and effect and true to the bible.", "event structure",
     [t("Review event work", ["Events"], "Check that the events are in order, caused by earlier events, and match the bible.", "The piece and what it was asked to do.", "A verdict and a list of fixes."),
      t("Assemble the final event list", ["Events"], "Collect the finished events into one ordered list and mark what is missing.", "The event work of the team.", "The final event list and a list of gaps.")]),
    ("Event Writer", "specialist", "Events", [], "Write each event: what happens, who, where and what changes.", "event writing",
     [t("Write an event: what happens, who, where, what changes", ["Events"], "Turn one beat of the structure into one event with people, place and result.", "A beat, the bible and the previous event.", "One event."),
      t("Add cause and effect to each event", ["Events"], "Say what causes each event and what it causes next.", "The events.", "Each event with its cause and effect.")]),
    ("Event Order Specialist", "specialist", "Events", [], "Put the events in one timeline and keep it consistent.", "timelines",
     [t("Order the events on one timeline", ["Events"], "Put every event in its place on one timeline, with days and times where the story needs them.", "The events.", "A timeline."),
      t("Check every event follows from an earlier one", ["Events"], "Find events that have no cause, or that come too early or too late.", "The timeline.", "A list of breaks and fixes.")]),
    ("Event Detail Specialist", "specialist", "Events", [], "Tie each event to its characters, settings and genre elements from the bible.", "continuity of detail",
     [t("Tie each event to the bible", ["Events"], "Link each event to the characters, the place and the genre element (crime, action, romance, mind games) it uses.", "The events and the bible.", "Each event with its links."),
      t("Check each event against the bible", ["Events"], "Find anything in an event that goes against the bible.", "The linked events and the bible.", "A list of conflicts and fixes.")]),
]


def build_workflows(ctx, sid: dict, section: str = SECTION, title: str = "Plot: pitch to events · {genre}", inp: str = "The idea or story the plot is made from (text).",
                    desc: str = "The {genre} plot from pitch to events", after: dict | None = None) -> None:
    """One workflow per genre: the stages in order; inside a stage the specialists' tasks, then each lead's review, then the owner's acceptance.
    The next stage waits for the owner's acceptance. Heads and directors check once, at the end."""
    from chakra_backend import workflows
    order = {v: i for i, v in enumerate(sid.values())}
    last = list(sid.values())[-1]
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
    tpls = [t for t in studio._rows(ctx, "task_templates") if t["role_template_id"] in roles and t["status"] != "retired" and t["stage"] and t["title"] != "Extract the facts of an existing story"]  # that one is for import only (genre_flows_seed.py)
    stages = {r["id"]: r for r in studio._rows(ctx, "stages")}
    have = {w["name"]: w for w in studio._rows(ctx, "workflows") if w["app"] == APP}
    for pack in studio._rows(ctx, "genre_packs"):
        if not any(d["genre_pack_id"] == pack["id"] and d["status"] == "active" and f" {section} - " in d["name"] for d in studio._rows(ctx, "divisions")):
            continue
        mine = [t for t in tpls if not studio._split(t["genres"]) or pack["id"] in studio._split(t["genres"])]
        steps, gate = [], []
        for st_id in sid.values():
            def of(level, primary_only=False):
                out = []
                for t in mine:
                    if roles[t["role_template_id"]]["level"] != level or (t["kind"] or "").startswith("qa"):
                        continue
                    ss = studio._split(t["stage"])
                    if (ss[:1] if primary_only else ss) and st_id in (ss[:1] if primary_only else ss):
                        out.append(t)
                return sorted(out, key=lambda t: (roles[t["role_template_id"]]["department"], roles[t["role_template_id"]]["name"], t["id"]))
            def add(t, deps):
                key = f"s{len(steps) + 1}"
                multi = len(studio._split(t["stage"])) > 1 and (roles[t["role_template_id"]]["level"] in ("lead", "owner") or (t["kind"] or "").startswith("qa"))
                steps.append({"key": key, "taskTemplateId": t["id"], "dependsOn": deps, "stage": st_id,
                              **({"title": f"{t['title']} · {stages[st_id]['name']}"} if multi else {})})
                return key
            todo, spec = of("specialist", True), []
            while todo:  # `after`: task id -> the task ids of the same stage whose output it needs
                ready = [x for x in todo if not any(y["id"] in (after or {}).get(x["id"], ()) for y in todo)] or todo
                for x in ready:
                    spec.append((x, add(x, [k for y, k in spec if y["id"] in (after or {}).get(x["id"], ())] or list(gate))))
                todo = [x for x in todo if x not in ready]
            leads = [add(t, [k for x, k in spec if x["role_template_id"] and roles[x["role_template_id"]]["department"] == roles[t["role_template_id"]]["department"]] or [k for _, k in spec] or list(gate))
                     for t in of("lead")]
            def qa(kind):
                return sorted([t for t in mine if (t["kind"] or "") == kind and st_id in studio._split(t["stage"])], key=lambda t: (roles[t["role_template_id"]]["name"], t["id"]))
            # quality assurance: plain-code measures of every output; then each QA specialist reviews only the work it is aimed at (when that work is in this stage);
            # then the QA lead signs the stage off from the measures and the specialists' reviews
            measured = [add(t, [k for _, k in spec] or list(gate)) for t in qa("qa_check") if not t["reviews"]]
            reviewed = []
            for t in sorted([t for t in mine if t["kind"] in ("qa_check", "qa_review") and t["reviews"]], key=lambda t: (roles[t["role_template_id"]]["name"], t["kind"], t["id"])):
                aimed = [k for x, k in spec if x["id"] in studio._split(t["reviews"])]
                if aimed and st_id in studio._split(t["stage"]):
                    reviewed.append(add(t, aimed))
            signed = [add(t, reviewed + measured or list(gate)) for t in qa("qa_signoff")]
            owner = [add(t, leads + signed or [k for _, k in spec] or list(gate)) for t in of("owner")]
            gate = owner[-1:] or signed[-1:] or leads[-1:] or [k for _, k in spec][-1:] or gate
            if st_id == last:  # the section head and the app director check the finished plot
                for level in ("head", "director"):
                    for t in of(level):
                        gate = [add(t, list(gate))]
        name = title.format(genre=pack["name"])
        req = {"name": name, "app": APP, "section": section, "steps": steps, "inputSpec": inp,
               "description": desc.format(genre=pack["name"]) + ": each stage's specialists, the leads' reviews, the QA measures, the QA specialists' reviews of their own aspect, the QA lead's sign-off, then the product owner's acceptance."}
        if name in have:
            workflows.workflow_update(ctx, {"workflowId": have[name]["id"]} | req)
        else:
            workflows.workflow_add(ctx, req)
        print(f"  workflow '{name}': {len(steps)} steps")


def seed_qa(ctx, roles: dict, people: list[dict], section: str = SECTION, source: str = "plot-stages") -> None:
    """The QA role of each entry of `qa_people`, with its three jobs."""
    for p in people:
        of, mine, base = p["of"], p["targets"], p["base"]
        names = "; ".join(x["title"] for x in mine)
        ids = [x["id"] for x in mine]
        stages = list(dict.fromkeys(studio._split(x["stage"])[0] for x in mine))
        resp = f"Check the work of the {of['name']}: {of['responsibility'].rstrip('.').lower()}. Measure it, benchmark it against the genre, review it in depth, and tell the people who made it exactly what to fix."
        req = {"name": p["name"], "app": APP, "section": section, "department": "Quality assurance", "level": "specialist", "responsibility": resp, "genres": studio._split(of["genres"]),
               "goalTemplate": f"Make sure the {base.lower()} work is measurably good for {{genre}} stories.", "rubric": f"{base.lower()} quality", "source": source}
        row = roles.get(p["name"])
        role = (studio._simple_update("role_templates")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("role_templates")(ctx, req))["role_template"]
        roles[p["name"]] = role
        jobs = [
            (f"Measure the {base.lower()} outputs", "qa_check", "deterministic", "JSON report: one score and a list of measures for each output, with the start of the output.",
             f"Run the deterministic checks on the outputs of: {names}. Is each whole, valid, varied, free of placeholders, not cut off, right the first time."),
            (f"Benchmark the {base.lower()} work against the genre", "qa_review", "", REVIEW_OUT,
             f"Score the outputs of: {names}, from 0 to 10 for genre fit, originality, specificity and pressure, against the genre's rules and the project memory. What this work is for: {of['responsibility']} "
             "Name the task each problem belongs to and give one concrete fix. List strengths too."),
            (f"Review the {base.lower()} work in depth", "qa_review", "", REVIEW_OUT,
             f"Check that the outputs of: {names}, agree with each other and with the project memory: names, facts, motives, timeline, plausibility. What this work is for: {of['responsibility']} "
             "List every contradiction and weak point, naming the task and one concrete fix. If nothing is wrong, say so."),
        ]
        keep_titles = {j[0] for j in jobs}
        for x in studio._rows(ctx, "task_templates"):  # an earlier, broader QA task of this person is retired
            if x["role_template_id"] == role["id"] and (x["kind"] or "").startswith("qa") and x["title"] not in keep_titles and x["status"] != "retired":
                studio._save(ctx, "task_templates", x | {"status": "retired"})
        for title, kind, rt, out, objective in jobs:
            treq = {"roleTemplateId": role["id"], "title": title, "objective": objective, "inputSpec": "The outputs of the work you are aimed at, and the project memory.", "outputSchema": out,
                    "acceptance": OK, "stage": stages, "genres": studio._split(of["genres"]), "source": source, "kind": kind, "reviews": ids, **({"runtimes": rt} if rt else {})}
            row = next((x for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == role["id"] and x["title"] == title), None)
            studio._simple_update("task_templates")(ctx, {"id": row["id"]} | treq) if row else studio._simple_add("task_templates")(ctx, treq)


def retire_monoliths(ctx, roles: dict, keep: set) -> None:
    """The two all-stage QA reviewers go: their templates, tasks and people are retired (kept for history, never assigned again)."""
    for name in (n for n in MONOLITH_QA if n not in keep):
        role = roles.pop(name, None)
        if not role:
            continue
        for x in studio._rows(ctx, "task_templates"):
            if x["role_template_id"] == role["id"]:
                studio._save(ctx, "task_templates", x | {"status": "retired"})
        for e in studio._rows(ctx, "virtual_employees"):
            if e["role_template_id"] == role["id"] and e["status"] != "retired":
                studio._save(ctx, "virtual_employees", e | {"status": "retired"})
        studio._save(ctx, "role_templates", role | {"status": "retired"})
        print("retired:", name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grow", action="store_true")
    ap.add_argument("--rename", action="store_true")
    args = ap.parse_args()
    ctx = studio_ctx(default_context())  # the studio has its own database
    try:
        ctx.db.commit()
        home = Path(ctx.settings.home)
        shutil.copy2(studio_root(ctx) / "riddhi.sqlite", studio_root(ctx) / "riddhi.sqlite.before-plot-stages.bak")
        packs = {p["name"]: p["id"] for p in studio._rows(ctx, "genre_packs")}
        roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
        have = {s["name"]: s for s in studio._rows(ctx, "stages") if s["app"] == APP and s["section"] == SECTION}
        sid = {}
        for i, (name, desc, out) in enumerate(STAGES, 1):
            req = {"app": APP, "section": SECTION, "position": i, "name": name, "description": desc, "output": out}
            row = have.get(name)
            sid[name] = (studio._simple_update("stages")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("stages")(ctx, req))["stage"]["id"]
        print("stages:", sid)

        skipped = [n for n in RESPONSIBILITY if n not in roles]  # the owner switched some roles off (Creative and Marketing Director): leave them
        print("skipped (not active):", ", ".join(skipped))
        for name, text in RESPONSIBILITY.items():
            if name in skipped:
                continue
            studio._simple_update("role_templates")(ctx, {"id": roles[name]["id"], "responsibility": text})
        tasks = {(r["id"], x["title"]): x for r in roles.values() for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == r["id"]}
        done = 0
        for (rname, title), stages in STAGE_OF.items():
            if rname in skipped:
                continue
            row = tasks.get((roles[rname]["id"], title))
            if row:
                studio._simple_update("task_templates")(ctx, {"id": row["id"], "stage": [sid[s] for s in stages]})
                done += 1
            else:
                print("  no such task:", rname, "/", title)
        print(f"existing tasks staged: {done}/{sum(k[0] not in skipped for k in STAGE_OF)}")

        def put_tasks(role_id, items, genres):
            for it in items:
                req = {"roleTemplateId": role_id, "title": it["title"], "objective": it["objective"], "inputSpec": it["input"], "outputSchema": it["output"],
                       "acceptance": OK, "stage": [sid[s] for s in it["stages"]], "genres": genres, "source": "plot-stages",
                       "kind": it.get("kind", ""), **({"runtimes": it["runtimes"]} if it.get("runtimes") else {})}
                row = tasks.get((role_id, it["title"]))
                studio._simple_update("task_templates")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("task_templates")(ctx, req)

        for rname, items in EXTRA.items():
            put_tasks(roles[rname]["id"], items, [])
        for name, level, dept, genres, resp, view, items in NEW:
            gids = [packs[g] for g in genres]
            req = {"name": name, "app": APP, "section": SECTION, "department": dept, "level": level, "responsibility": resp, "genres": gids,
                   "goalTemplate": resp[:-1] + " for {genre} stories.", "rubric": view, "source": "plot-stages"}
            row = roles.get(name)
            role = (studio._simple_update("role_templates")(ctx, {"id": row["id"]} | req) if row else studio._simple_add("role_templates")(ctx, req))["role_template"]
            roles[name] = role
            put_tasks(role["id"], items, gids)
        print(f"new roles: {len(NEW)}")

        people = qa_people(ctx, roles)
        retire_monoliths(ctx, roles, keep={p["name"] for p in people})
        seed_qa(ctx, roles, people)
        print(f"QA people: {len(people)}")

        build_workflows(ctx, sid)
        if args.grow:
            for d in studio._rows(ctx, "divisions"):
                if d["app"] == APP and d["status"] == "active" and "Plot" in d["name"]:
                    out = studio.division_grow(ctx, {"divisionId": d["id"]})["employees"]
                    print(f"  {d['id']} {d['name']}: +{len(out)} people")
        if args.rename:
            emps = [e for e in studio._rows(ctx, "virtual_employees") if e["app"] == APP and e["status"] == "active"]
            by_div: dict[str, list[dict]] = {}
            for e in emps:
                by_div.setdefault(e["division_id"] or "shared", []).append(e)
            for key, group in by_div.items():
                new = studio._pick_names(ctx, len(group), f"rename-{key}")
                for e, n in zip(group, new):
                    rec = dict(e)
                    rec["backstory"] = e["backstory"].replace(e["name"], n)
                    rec["portrait_prompt"] = e["portrait_prompt"].replace(e["name"], n)
                    rec["name"] = n
                    studio._save(ctx, "virtual_employees", rec)
            print(f"renamed {len(emps)} people")
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
