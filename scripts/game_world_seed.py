"""The game world beyond the story: map, genre systems, side missions, systems seeded by the story and the few named links back to it. A workflow of its own
per genre, run on a finished game script, with the same QA and the section's audit. Run after game_studio_seed.py (which resets what this adds to).

  python scripts/game_world_seed.py   then   python scripts/qa_skills_seed.py   and   python scripts/genre_flows_seed.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from game_studio_seed import GENRE_RULES, PHILOSOPHY  # noqa: E402
from plot_audit_seed import FOCUS, OUT  # noqa: E402
from plot_studio_seed import A, APP, OK, P, R, T, build_workflows, qa_people, seed_qa, t  # noqa: E402
from chakra_backend import briefs, studio, vfs, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

SECTION, SOURCE, DEPT = "Game", "game-world", "World systems"
W1, W2, W3, W4, W5, W6 = "World map", "Genre systems", "Story seeds", "Seeded systems", "Story links", "World design"
STAGES = [
    (W1, "Lay out the world the player can explore.", "Regions, places, who holds them and how they open."),
    (W2, "Design the side missions, challenges and mechanics common to the genre.", "Systems a game of this genre can reuse."),
    (W3, "Find what the story only mentions or partly uses that can grow into play.", "A ranked list of seeds, each naming its source in the story."),
    (W4, "Design the systems grown from the seeds, with their own progression.", "A design per seeded system, marked core, later or idea."),
    (W5, "Choose the few named links by which the world may change the story.", "The link list."),
    (W6, "Assemble the world design. This is the final output of the world workflow.", "The assembled world design."),
]
NEW = [
    ("World Systems Lead", "lead", [], "Own the game world beyond the story: it is rich, fits the story and never breaks it.",
     [t("Review world systems work", [W1, W2, W3, W4, W5], "Check the world work for fit with the story, reuse and scope.", "The piece and what it was asked to do.", "A verdict and a list of fixes."),
      t("Assemble the world design", [W6], "Collect map, systems, missions and links into one world design with a build priority.", "All world work.", "The world design and a list of gaps.")]),
    ("World Map Designer", "specialist", [], "Lay out the explorable world.",
     [t("Design the world map and its regions", [W1], "Give regions, places, who holds them, how they open and how they grow from the story's places.", "The game design script.", "A region list with unlock rules.")]),
    ("Side Mission Designer", "specialist", [], "Design side missions the genre expects.",
     [t("Design the side mission types", [W2], "Define reusable side missions; for each say what is genre-common and what belongs to this story, and when it is available.", "The game script and world map.", "Mission types with availability.")]),
    ("Challenge Designer", "specialist", [], "Give the player things to master.",
     [t("Design the challenges and activities", [W2], "Define repeatable challenges, their difficulty steps and rewards.", "The world map and subsystems.", "A challenge list.")]),
    ("Progression and Economy Designer", "specialist", [], "Make growth and rewards matter without breaking the story.",
     [t("Design progression and economy", [W2], "Define what the player earns, spends and grows across world content and how it is kept from trivialising story missions.", "The missions and challenges.", "A progression and economy sheet.")]),
    ("Story Seed Finder", "specialist", [], "Find the play hidden in the story.",
     [t("List the story seeds", [W3], "List what the story mentions or only partly uses that could become a system; quote its source event, and rank by value and cost.", "The game script and plot events.", "A ranked seed list.")]),
    ("Faction and Territory Designer", "specialist", [], "Grow factions, territory and rank from the story's seeds.",
     [t("Design the seeded systems", [W4], "For each chosen seed design its map, rules, progression and arc; name its source, when it is available, who must be alive or unaware, and mark it core, later or idea.", "The seeds and world map.", "A design per seeded system.")]),
    ("Story Link Designer", "specialist", [], "Join world and story at a few named points.",
     [t("Name the links from world to story", [W5], "Choose only a few links. For each give a name, the world progress needed, the story branch point it touches and what it adds (a choice, an ally, an ending). A link never removes the canon path.",
        "The seeded systems and the path map.", "The link list.")]),
    ("World Consistency Checker", "specialist", [], "Find where world content contradicts the story.",
     [t("Check the world against the story", [W5], "For each world piece check when it is available and what it assumes against the story's state; list each contradiction and its fix.", "The world work and the path map.", "A list of conflicts.")]),
]
STORY_STAGES = {  # tasks of the section that also act on the world stages
    ("Game Product Owner", "Accept a game deliverable"): [W1, W2, W3, W4, W5, W6],
    ("Game QA Lead", "Sign off the game stage"): [W1, W2, W3, W4, W5, W6],
    ("Game Section Head", "Check a game piece follows the section's method"): [W6],
    ("App Director", "Give final approval to a finished piece"): [W6],
}
SEEDS, SEEDED = ("Story Seed Finder", "List the story seeds"), ("Faction and Territory Designer", "Design the seeded systems")
LINKS, WORLD = ("Story Link Designer", "Name the links from world to story"), ("World Systems Lead", "Assemble the world design")
AFTER = {
    ("Challenge Designer", "Design the challenges and activities"): [("Side Mission Designer", "Design the side mission types")],
    ("Progression and Economy Designer", "Design progression and economy"): [("Challenge Designer", "Design the challenges and activities")],
    ("World Consistency Checker", "Check the world against the story"): [LINKS],
}
AUDITORS = [("Game World Auditor", "world", "Does the world fit the story, stay optional and say where each piece grew from and when it is open?", [SEEDED, WORLD]),
            ("Game Link Auditor", "story links", "Are the links few, named, earned by world play and harmless to the canon path?", [LINKS, WORLD])]
RULES = """# World beyond the story
- Genre systems are common to most games of the genre; seeded systems grow from what this story mentions or only partly uses and may have their own arc.
- Every piece says where it grew from, when in the story it is available and what it assumes (who is alive, who knows what).
- The world changes the story only through a few named links. A link adds; it never removes the canon path.
- The story can be finished without any world content. Mark each system core, later or idea."""
EXAMPLES = {A: "heists, informants, police heat, chases, gang territory and rank", P: "memories, places that change, obsessions to follow, unreliable people to test",
            R: "relationships beyond the couple, work and home life, shared rituals, keepsakes", T: "secrets to trade, surveillance, cover identities, trust and suspicion"}

MAX_LINKS = {A: 5, P: 3, R: 3, T: 4}


def main() -> int:
    ctx = studio_ctx(default_context())
    try:
        ctx.db.commit()
        shutil_path = studio_root(ctx) / "dharma.sqlite"
        (shutil_path.parent / "dharma.sqlite.before-game-world.bak").write_bytes(shutil_path.read_bytes())
        packs = {g["name"]: g["id"] for g in studio._rows(ctx, "genre_packs")}
        roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
        have = {s["name"]: s for s in studio._rows(ctx, "stages") if s["app"] == APP and s["section"] == SECTION}
        first = max(int(s["position"]) for n, s in have.items() if n not in [x[0] for x in STAGES])  # after the story's stages

        def upsert(cid, key, row, req):
            return (studio._simple_update(cid)(ctx, {"id": row["id"]} | req) if row else studio._simple_add(cid)(ctx, req))[key]

        def find(role, title):
            return next((x for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == roles[role]["id"] and x["title"] == title), None)

        sid = {}
        for i, (name, desc, out) in enumerate(STAGES, first + 1):
            sid[name] = upsert("stages", "stage", have.get(name), {"app": APP, "section": SECTION, "position": i, "name": name, "description": desc, "output": out})["id"]
        for name, level, genres, resp, items in NEW:
            roles[name] = upsert("role_templates", "role_template", roles.get(name), {
                "name": name, "app": APP, "section": SECTION, "department": DEPT, "level": level, "responsibility": resp, "genres": genres,
                "goalTemplate": resp[:-1] + " for {genre} stories.", "rubric": "game world", "source": SOURCE})
            for it in items:
                upsert("task_templates", "task_template", find(name, it["title"]), {
                    "roleTemplateId": roles[name]["id"], "title": it["title"], "objective": it["objective"], "inputSpec": it["input"], "outputSchema": it["output"],
                    "acceptance": OK, "stage": [sid[s] for s in it["stages"]], "genres": genres, "source": SOURCE, "kind": it["kind"]})
        for (role, title), stages in STORY_STAGES.items():
            row = find(role, title)
            upsert("task_templates", "task_template", row, {"stage": list(dict.fromkeys([*studio._split(row["stage"]), *(sid[s] for s in stages)]))})
        seed_qa(ctx, roles, qa_people(ctx, roles, SECTION, f"{SECTION} "), SECTION, SOURCE)

        skill = next(s["id"] for s in studio._rows(ctx, "skills") if s["name"] == "Audit a finished result")
        rules_skill = next(s["id"] for s in studio._rows(ctx, "skills") if s["name"] == "Game branching and ending rules")
        added = []
        for name, label, look, targets in AUDITORS:
            resp = f"Audit the finished game for {label}; point at the weak steps so the team can fix them."
            roles[name] = upsert("role_templates", "role_template", roles.get(name), {
                "name": name, "app": APP, "section": SECTION, "department": "Audit", "level": "specialist", "responsibility": resp, "genres": [],
                "skillIds": [skill, rules_skill], "goalTemplate": resp[:-1] + " for {genre} stories.", "rubric": "audit", "source": SOURCE})
            title = f"Audit the result: {label}"
            added.append(upsert("task_templates", "task_template", find(name, title), {
                "roleTemplateId": roles[name]["id"], "title": title, "objective": f"{resp} {look} {FOCUS}", "inputSpec": "The finished outputs you are aimed at, and the map of the steps.",
                "outputSchema": OUT, "acceptance": OK, "genres": [], "source": SOURCE, "kind": "audit", "reviews": [find(*x)["id"] for x in targets], "skillIds": [skill]})["id"])
        # one audit workflow serves story and world projects: an auditor with nothing to read in a project sits out (audit.start)
        wf = next(w for w in studio._rows(ctx, "workflows") if w["app"] == APP and w["name"] == "Post-audit of a game project")
        steps = [s for s in json.loads(wf["steps"]) if s["key"] != "audit-report" and s["taskTemplateId"] not in added]
        steps += [{"key": f"audit-world-{i}", "taskTemplateId": x, "dependsOn": []} for i, x in enumerate(added, 1)]
        chief = find("Game Chief Auditor", "Consolidate the game audit")
        steps.append({"key": "audit-report", "taskTemplateId": chief["id"], "dependsOn": [s["key"] for s in steps]})
        workflows.workflow_update(ctx, {"workflowId": wf["id"], "steps": steps})
        # the craft and continuity auditors read whatever was assembled, story or world
        for name in ("Game Craft Auditor", "Game Continuity Auditor"):
            for x in [x for x in studio._rows(ctx, "task_templates") if x["role_template_id"] == roles[name]["id"]]:
                upsert("task_templates", "task_template", x, {"reviews": list(dict.fromkeys([*studio._split(x["reviews"]), find(*WORLD)["id"]]))})

        build_workflows(ctx, {n: sid[n] for n, *_ in STAGES}, SECTION, "Game world from the story — {genre}", "The finished game design script (text).",
                        "The {genre} game world beyond the story, with its few named links back to it",
                        {find(*k)["id"]: [find(*x)["id"] for x in v] for k, v in AFTER.items()})
        for genre in (A, P, R, T):
            for stage, *_ in STAGES:
                vfs.write(ctx, briefs.direction_file(ctx, packs[genre], SECTION, stage),
                          f"{PHILOSOPHY}\n\n# {genre}: branching and ending rules\n{GENRE_RULES[genre]}\n\n{RULES}\n- Typical for this genre: {EXAMPLES[genre]}.\n- At most {MAX_LINKS[genre]} named links from world to story in a game of this genre.")
        for d in studio._rows(ctx, "divisions"):
            if d["app"] == APP and d["status"] == "active" and f" {SECTION} - " in d["name"]:
                print(f"  {d['name']}: +{len(studio.division_grow(ctx, {'divisionId': d['id']})['employees'])} people")
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
