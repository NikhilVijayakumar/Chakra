"""The Game section as deep as Plot and Comics, for every genre: from the approved plot to a game design script with the canon path, branches, merges and
alternative endings. The game engine is not decided here. Makes the missing Game divisions. Safe to run again.

  python scripts/game_studio_seed.py   then   python scripts/qa_skills_seed.py   and   python scripts/genre_flows_seed.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from comics_studio_seed import seed  # noqa: E402
from plot_studio_seed import A, APP, P, R, SIGNOFF_OUT, T, t  # noqa: E402
from chakra_backend import briefs, studio, vfs  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx  # noqa: E402

S1, S2, S3, S4, S5, S6, S7 = "Plot intake", "Canon path", "Branch points", "Branches and endings", "Play design", "Sound and picture", "Game script"
STAGES = [
    (S1, "Take in the approved plot: events, cast, places, motifs and what must not change.", "An event list and the facts the game may not change."),
    (S2, "Make the whole plot playable as one path.", "The canon path: every plot event with what the player does in it."),
    (S3, "Choose where a character could really have chosen otherwise, and whose eyes the player can use.", "Branch points, the choices offered at each and the playable perspectives."),
    (S4, "Write the branches, merges and endings and track the state they change.", "Branches, choices, endings and the state each path carries."),
    (S5, "Give the events their play: rules, systems, missions and depth.", "Mechanics, checks and a play design per event."),
    (S6, "Say how the world looks and sounds on every path, with music that reacts to play.", "An environment, music and sound plan per path."),
    (S7, "Assemble the final game design script. This is the final output of the Game section.", "The assembled game design script with its path map."),
]
STORY, SYSTEMS, WORLD, GENRE = "Narrative design", "Game systems", "World and sound", "Genre craft"
RESPONSIBILITY = {
    "Game Section Head": "Keep every game of every genre on the section's method.",
    "Game Product Owner": "Own one genre's game from the plot to the design script and accept each stage.",
    "Game Narrative Lead": "Own the canon path, the branches and the endings: the story holds on every path.",
    "Branch Designer": "Design where the story branches and merges.",
    "Choice Writer": "Write the choices the player is offered and what follows them.",
    "Game Systems Lead": "Own the rules and the play: choices matter and the game is fair.",
    "Mechanics Designer": "Define the stats, checks and rules the story needs.",
    "Balance Checker": "Find choices that are always best and endings that cannot be reached.",
}
STAGE_OF = {
    ("Branch Designer", "Map the branches of a story"): [S4], ("Branch Designer", "Find the dead ends of a branch map"): [S4],
    ("Choice Writer", "Write the choices of a scene"): [S4], ("Choice Writer", "Write the outcome text of a choice"): [S4],
    ("Mechanics Designer", "Define the stats a story needs"): [S5], ("Mechanics Designer", "Set the check for a choice"): [S5],
    ("Balance Checker", "Check that no choice is always best"): [S5], ("Balance Checker", "List the endings that cannot be reached"): [S4],
    ("Game Narrative Lead", "Review narrative design work"): [S1, S2, S3, S4, S7], ("Game Systems Lead", "Review game systems work"): [S5],
    ("Game Product Owner", "Accept a game deliverable"): [S1, S2, S3, S4, S5, S6, S7],
    ("Game Section Head", "Check a game piece follows the section's method"): [S7],
}
EXTRA = {
    "Game Narrative Lead": [t("Assemble the path map", [S4], "Collect canon path, branches, merges and endings into one map; list every path and where it ends.", "The branch, choice and ending work.", "The path map."),
                            t("Assemble the game design script", [S7], "Collect story, paths, play design, picture and sound into one script and mark what is missing.", "All earlier work.", "The game design script and a list of gaps.")],
    "Game Systems Lead": [t("Assemble the play design", [S5], "Collect rules, missions and systems into one play design.", "The systems work.", "The play design and a list of gaps.")],
}
NEW = [
    ("Game Plot Intake Specialist", "specialist", STORY, [], "Read the approved plot and set down what the game has to carry.", "faithful adaptation",
     [t("List the plot events and fixed facts for the game", [S1], "List every plot event in order with who, where, why and what it changes; name cast, places, motifs and the facts that may not change.", "The approved plot.", "An event list with ids and fixed facts.")]),
    ("Canon Path Designer", "specialist", STORY, [], "Make the whole plot playable from start to its ending.", "playable story",
     [t("Turn every plot event into the canon path", [S2], "For each event say what the player does, sees and learns. Every plot event is on the path.", "The event list.", "The canon path by event id.")]),
    ("Branch Point Designer", "specialist", STORY, [], "Choose the few places where the story may turn.", "meaningful choice",
     [t("Choose the branch points", [S3], "Pick events where a character could really choose otherwise; say which choices the game offers there, which need earlier choices, and why.", "The canon path and the cast.", "Branch points with offered choices and conditions.")]),
    ("Perspective Designer", "specialist", STORY, [], "Let the story be played through the important characters.", "character point of view",
     [t("Plan the playable character perspectives", [S3], "Say which characters can be played, what each knows and sees that others do not, and which events differ through their eyes.", "The cast and canon path.", "A perspective plan per character.")]),
    ("Ending Writer", "specialist", STORY, [], "Write the endings the choices lead to.", "earned endings",
     [t("Write the canon and alternative endings", [S4], "Write each ending: the choices that lead to it, how the character's arc differs in it, and for whom it is better or worse. The number of endings follows the story.", "The branches and the cast.", "One section per ending.")]),
    ("Backstory and Subplot Writer", "specialist", STORY, [], "Add playable backstory and subplots that deepen the story.", "side stories",
     [t("Design playable backstories and subplots", [S4], "Propose side paths that explore backstory or subplots, where they open and where they return.", "The canon path and cast.", "Side paths with entry and return.")]),
    ("State Tracker", "specialist", STORY, [], "Keep what is true on every path.", "path continuity",
     [t("Track the state on every path", [S4], "For each path track who is alive, who knows what, who holds what and who trusts whom; list every merge whose state does not agree and its fix.", "Branches and endings.", "A state table and a list of broken merges.")]),
    ("Mission Designer", "specialist", SYSTEMS, [], "Turn events into things to play.", "mission design",
     [t("Design the play of each event", [S5], "For each event give goal, obstacles, ways to succeed and fail, and how deep it can be expanded.", "The path map.", "A play design per event.")]),
    ("Subsystem Designer", "specialist", SYSTEMS, [], "Design the systems reused across events.", "systems design",
     [t("Define the game's subsystems", [S5], "Define the reusable systems the story needs (for example dialogue, movement, inventory, trust) without assuming an engine.", "The path map and stats.", "A rule sheet per system.")]),
    ("Environment Designer", "specialist", WORLD, [], "Design the places the player moves through.", "playable spaces",
     [t("Describe each playable place", [S6], "Give each place its layout, paths, look and how it changes between branches.", "The places and play design.", "A sheet per place.")]),
    ("Adaptive Music Designer", "specialist", WORLD, [], "Score the game so music follows play and motif.", "adaptive score",
     [t("Plan the music for each path and state", [S6], "Give motifs and cues for calm, hidden, spotted, winning and losing, and how the motif changes per branch and ending; say where a song or silence serves.", "The path map and motifs.", "A cue list.")]),
    ("Game Sound Designer", "specialist", WORLD, [], "Give places and actions their sound.", "sound design",
     [t("Plan ambient sound, effects and voice", [S6], "List ambient sound per place, effects per action and how voices change with state.", "The places and play design.", "A sound list.")]),
    ("World and Sound Lead", "lead", WORLD, [], "Own how the game looks and sounds on every path.", "art and audio direction",
     [t("Review picture and sound work", [S6], "Check the environment, music and sound work agree with the story and each path.", "The piece and what it was asked to do.", "A verdict and a list of fixes.")]),
    ("Game Genre Lead", "lead", GENRE, [], "Keep the game true to its genre and its branching rules.", "genre direction",
     [t("Review genre play work", [S5], "Check the genre craft work against the genre's branching and ending rules.", "The piece and what it was asked to do.", "A verdict and a list of fixes.")]),
    ("Action Gameplay Designer", "specialist", GENRE, [A], "Design stealth, combat and pursuit that choices shape.", "action play",
     [t("Design the action play", [S5], "Design stealth, combat and chase for the action events, with approaches that change what follows.", "The path map.", "An action play design.")]),
    ("Investigation Gameplay Designer", "specialist", GENRE, [A, P, T], "Make clues playable and fair.", "investigation play",
     [t("Design the clue and deduction play", [S5], "Say how clues are found, missed and combined, and what each path knows.", "The path map and clues.", "A clue play design.")]),
    ("Perception Gameplay Designer", "specialist", GENRE, [P], "Make doubt something the player plays.", "unreliable perception",
     [t("Design the perception and trust play", [S5], "Say what the player sees that may not be real, how doubt builds and how the truth can be found.", "The path map.", "A perception play design.")]),
    ("Relationship System Designer", "specialist", GENRE, [R, T], "Make feelings and trust change with choices.", "relationship play",
     [t("Design the relationship system", [S5], "Define closeness and trust, what raises and breaks them, and which paths they open.", "The path map and couple.", "A relationship rule sheet.")]),
    ("Game QA Lead", "lead", "Quality assurance", [], "Decide, for every stage of the game, whether the work may go on, and name who must fix what.", "game quality assurance",
     [t("Sign off the game stage", [n for n, *_ in STAGES], "Read the stage's measures and QA reviews and give a verdict, pass or rework, with a score and a list of problems each naming the task it belongs to.",
        "The QA measures report and the reviews of the stage.", SIGNOFF_OUT, "qa_signoff")]),
]
_ = lambda r, x: (r, x)
BRANCHES, CHOICES, OUTCOMES = _("Branch Designer", "Map the branches of a story"), _("Choice Writer", "Write the choices of a scene"), _("Choice Writer", "Write the outcome text of a choice")
ENDINGS, STATE = _("Ending Writer", "Write the canon and alternative endings"), _("State Tracker", "Track the state on every path")
STATS, MISSION = _("Mechanics Designer", "Define the stats a story needs"), _("Mission Designer", "Design the play of each event")
AFTER = {
    CHOICES: [BRANCHES], OUTCOMES: [CHOICES], ENDINGS: [OUTCOMES], _("Backstory and Subplot Writer", "Design playable backstories and subplots"): [BRANCHES],
    STATE: [ENDINGS], _("Branch Designer", "Find the dead ends of a branch map"): [STATE], _("Balance Checker", "List the endings that cannot be reached"): [STATE],
    _("Mechanics Designer", "Set the check for a choice"): [STATS], _("Subsystem Designer", "Define the game's subsystems"): [STATS], MISSION: [STATS],
    _("Balance Checker", "Check that no choice is always best"): [_("Mechanics Designer", "Set the check for a choice")],
}
CANON, PATHS = _("Canon Path Designer", "Turn every plot event into the canon path"), _("Game Narrative Lead", "Assemble the path map")
PLAY, FINAL = _("Game Systems Lead", "Assemble the play design"), _("Game Narrative Lead", "Assemble the game design script")
AUDITORS = [
    ("Game Canon Auditor", "canon", "Is the whole plot playable to its ending, with nothing changed or lost on that path?", [CANON, FINAL]),
    ("Game Branch Auditor", "branches", "Does every branch rejoin or end, do merges agree in state, does the past stay true?", [PATHS, FINAL]),
    ("Game Ending Auditor", "endings", "Is each ending earned by choices, is the character arc different in each, does it answer the story's question?", [PATHS, FINAL]),
    ("Game Play Auditor", "playability", "Do choices matter, is the play varied and fair?", [PLAY, FINAL]),
    ("Game Genre Auditor", "genre direction", "Does the game feel like its genre, on every path?", [PATHS, PLAY, FINAL]),
]
PHILOSOPHY = """# How this studio branches a game
- The game contains the full plot as one complete, always playable path. Only that path must match the plot.
- The player's sets of choices decide the path. The player cannot decide everything: choices are those the narrative offers, and some paths need certain earlier choices.
- Branches leave the path at designed points and may diverge and merge. What happened before a branch stays true.
- Every branch rejoins or reaches an ending; a failed mission that restarts is not an ending. Paths rejoin only when the state agrees, or the difference is carried forward and shows.
- Better and worse endings are relative to the player's view; neither is required, nor a price. The character arc differs somewhat in each ending. The number of endings follows the story.
- The story may be played through each important character, with that character's own endings. Backstories and subplots may be branches.
- The world beyond the story (side missions, systems) changes the story only through a few named links. The story can be finished without any of it.
- No game engine is assumed."""
# drafted for the owner to correct
GENRE_RULES = {
    A: "Choices are about method, loyalty and risk (force or stealth, whom to trust, what to sacrifice). Injury, heat from the law and lost allies carry forward.",
    P: "Choices are about what to believe and whom to trust. An ending may show that an earlier perception was false, without changing what really happened.",
    R: "Choices are about honesty, closeness and what a person gives up. Feelings change gradually; no ending is won by one line at the end.",
    T: "Choices are about trust against love. A lie kept or told changes which truth can still be learned; danger and the relationship move together.",
}


def auditors_skill() -> None:
    """Audit tasks have no stage, so no stage direction: the auditors carry the branching rules as a skill."""
    studio._OPEN.clear()  # seed() closed the cached studio database
    ctx = studio_ctx(default_context())
    name = "Game branching and ending rules"
    text = "\n".join([PHILOSOPHY, "", "# By genre (use the one of your division)", *(f"- {g}: {r}" for g, r in GENRE_RULES.items())])
    sid = next((s["id"] for s in studio._rows(ctx, "skills") if s["name"] == name), None) or studio.skill_add(ctx, {"name": name, "description": name, "text": text})["skill"]["id"]
    vfs.write(ctx, briefs.skill_file(ctx, sid), text)
    for r in studio._rows(ctx, "role_templates"):
        if r["app"] == APP and r["section"] == "Game" and r["department"] == "Audit" and r["status"] == "active":
            studio._save(ctx, "role_templates", r | {"skill_ids": studio._join(list(dict.fromkeys([*studio._split(r["skill_ids"]), sid])))})
    ctx.db.commit()


def main() -> int:
    ctx = studio_ctx(default_context())
    try:
        packs = {g["name"]: g["id"] for g in studio._rows(ctx, "genre_packs")}
        divs = [d for d in studio._rows(ctx, "divisions") if d["app"] == APP and d["status"] == "active" and " Game - " in d["name"]]
        for genre in (A, P, R, T):
            if not any(d["genre_pack_id"] == packs[genre] for d in divs):
                ids = [r["id"] for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["section"] == "Game" and r["status"] == "active"
                       and r["level"] in ("owner", "lead", "specialist") and not studio._split(r["genres"])]
                studio.division_create(ctx, {"name": f"KathaSutra Game - {genre}", "app": APP, "genrePackId": packs[genre], "roleTemplateIds": ids})
                print("division:", genre)
        for genre in (A, P, R, T):
            for stage, *_rest in STAGES:
                vfs.write(ctx, briefs.direction_file(ctx, packs[genre], "Game", stage), f"{PHILOSOPHY}\n\n# {genre}: branching and ending rules\n{GENRE_RULES[genre]}")
        ctx.db.commit()
    except BaseException:
        ctx.db.close()
        raise
    seed("Game", "game-stages", STAGES, RESPONSIBILITY, STAGE_OF, EXTRA, NEW, AFTER, [CANON, PATHS, PLAY, FINAL], AUDITORS,
         "The approved plot (text) that the game is made from.", "The {genre} game from the approved plot to the game design script")
    auditors_skill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
