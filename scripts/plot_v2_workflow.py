"""The plot workflow of the Psychological thriller (WF286), rewritten to the owner's design (OpenSpec change `plot-v2-only-workflow`, decisions 1-59 and 60-61).

It starts at Core idea (no Pitch, no measure step, no sign-off). Every model step names one person and one output template (`template:plot:*`, kept in Samanvaya). Steps that plain code does are
listed too, as `[code]`, so the Workflow tab explains the whole run; Chakra runs them. QA and the final audit are optional, chosen for each project in Settings.

python scripts/plot_v2_workflow.py            show every step, who does it and what it reads (changes nothing)
python scripts/plot_v2_workflow.py --apply    back up the database, then make the new roles, task templates and the workflow (running it again changes nothing)
"""
from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

WF, MARK, GENRE = "WF286", "v2:", "GP002"
ST = {"Core idea": "ST002", "Bible": "ST003", "Plot structure": "ST004", "Chapters": "ST006", "Events": "ST005"}
NEW_ROLES = {"Technology Specialist": ("specialist", "Make the technology the plot depends on: what it can do and what it cannot.", "technology"),
             "Technology QA": ("specialist", "Check the technology entries against the story and the other Bible areas.", "technology")}  # departments proposed by Claude, to be confirmed by the owner
WINDOW = {"chapter": "Window: you see the previous, the current and the next chapter.", "event": "Window: you see the previous, the current and the next event."}
NAME = {r[0]: r[2] for r in __import__("chakra_backend.plottemplatedata", fromlist=["ROWS"]).ROWS}
STEPS: list[dict] = []


def add(stage: str, key: str, title: str, who: str, objective: str = "", tpl: str = "", mode: str = "", after: list[str] | None = None, optional: str = "", note: str = "", code: bool = False) -> str:
    """One step. `who` is a role name (a model step) or `code`; `mode` is `whole` (one answer), `items` (one entry at a time) or a window; `optional` names the project setting that turns it on."""
    prev = [s["key"] for s in STEPS if s["stage"] == stage][-1:]
    STEPS.append({"stage": stage, "key": key, "title": title, "who": "code" if code else who, "code": code, "objective": objective, "tpl": tpl, "mode": mode, "after": prev if after is None else after,
                  "optional": optional, "note": note})
    return key


def code(stage: str, key: str, title: str, objective: str, after: list[str] | None = None, optional: str = "") -> str:
    return add(stage, key, f"[code] {title}", "code", objective, after=after, optional=optional, code=True)


REVIEW_OUT = ("A review in plain markdown, with these headings in this order: `## Code findings` (what the code measures and the graph analysis found, each with the entry it is in), "
              "`## Judgement` (each problem you find yourself: name the entry, say what is wrong, say what to change), `## Verdict` (one line: pass, or rework with the entries to rework). "
              "A final audit also gives each score from 1 to 5 under `## Scores`, one per line as `name: score`. Do not write entries of the template.")
REVIEW_OK = "Each problem names the entry it is in and what to change; nothing is invented; the review ends with a verdict."
READ = "Read the output by its template and list every problem; one repair call goes to the person for the parts that have a problem."
GRAPH = ("Build the candidate graph from the output and run the analyzers. Then a separate model call links the items by meaning, removes aliases and duplicates, identifies and corrects entities; "
         "code checks each link and verifies the result against the ledger. Accept the version.")
FIX = "One fix round. Code opens a task for the person of each area named in an issue, and only for the entries with an issue. Rebuild, analyse again, accept."

# ---- Core idea
add("Core idea", "core-idea", "Core idea", "Premise Editor", "Write the stage output with the Core idea template: premise, genre, subgenre, theme, protagonist, villain, stakes and psychology. If no idea was given, make an original one "
    "from the genre knowledge and state it plainly. Everything you write must fit the genre promise.", "template:plot:core-idea", "whole")
code("Core idea", "core-read", "Read the Core idea output", READ)
code("Core idea", "core-graph", "Build, link and accept the Core idea graph", GRAPH)

# ---- Bible
B = "Bible"
code(B, "bible-analyse", "Analyse the accepted graph", "Analyse the Core idea graph and hand the analysis data to the Bible.", after=["core-graph"])
# character: the plan, then three separate steps added together
add(B, "character-plan", "Character plan", "Character Lead", "List every character the story needs, from the idea and its analysis data: one line each with the role and why the story needs them. Do not write the characters.", "", "whole")
add(B, "character-details", "Characters: details and arc", "Character Arc Specialist", "For each character on the plan, one at a time: who they are and how they change across the story.", "template:plot:bible-character", "items")
add(B, "character-psychology", "Characters: psychology", "Psychology Specialist", "For each character, one at a time: their psychology, based on the idea and the character details.", "template:plot:bible-psychology", "items")
add(B, "character-relationship", "Characters: relationships", "Relationship Specialist", "List the bonds between the characters, then write each one at a time, based on the idea and what is known of each person.", "template:plot:bible-relationship", "items")
# setting: the plan, then three separate steps
add(B, "setting-plan", "Setting plan", "Setting Lead", "List every location the story takes place in, from the core idea, for example an office, then a home, then a garage. Only the places the story uses. Do not write them.", "", "whole", after=["bible-analyse"])
add(B, "location", "Locations", "Location Specialist", "For each location on the plan, one at a time: what the place is and why the story needs it.", "template:plot:bible-location", "items")
add(B, "world-rules", "Locations: world rules", "World Rules Specialist", "For each location, one at a time: the world of that place, based on the story. What kind of place it is and what it needs to work.", "template:plot:bible-world-rules", "items")
add(B, "atmosphere", "Locations: atmosphere", "Atmosphere Specialist", "For each location, one at a time: how it feels, according to its world rules and the story.", "template:plot:bible-atmosphere", "items")
# psychological craft
add(B, "manipulation", "Manipulation", "Manipulation Specialist", "List the holds one person has over another, then write each one at a time.", "template:plot:bible-manipulation", "items", after=["bible-analyse"])
add(B, "obsession", "Obsession", "Obsession Specialist", "List the obsessions that drive the story, then write each one at a time.", "template:plot:bible-obsession", "items", after=["bible-analyse"])
add(B, "perception", "Perception", "Perception Specialist", "List the distorted views people hold, then write each one at a time.", "template:plot:bible-perception", "items", after=["bible-analyse"])
# crime: three teams in order, each building on the one before
add(B, "crime-design", "Crime: design", "Crime Designer", "List the crimes, then design each one at a time: how it happens, what happens and when it happens.", "template:plot:bible-crime-design", "items", after=["bible-analyse"])
add(B, "crime-evidence", "Crime: evidence", "Evidence Specialist", "For each crime design, make the evidence in detail, one piece at a time, and how it leads to the crime.", "template:plot:bible-crime-evidence", "items")
add(B, "crime-investigation", "Crime: investigation", "Investigation Specialist", "For each crime, work out how it is solved: connect the evidence and detail out the whole crime in depth, on top of the design and the evidence. This is the final crime output.",
    "template:plot:bible-crime-investigation", "items")
add(B, "technology", "Technology", "Technology Specialist", "List the technology the plot depends on, then write each one at a time.", "template:plot:bible-technology", "items", after=["bible-analyse"])
work = [s["key"] for s in STEPS if s["stage"] == B and not s["code"]]
code(B, "bible-read", "Read the Bible output", READ, after=work)
code(B, "bible-graph", "Build, link and accept the Bible graph", GRAPH)
QA = [("character", "Character QA"), ("psychology", "Psychology QA"), ("relationship", "Relationship QA"), ("location", "Location QA"), ("world rules", "World Rules QA"), ("atmosphere", "Atmosphere QA"),
      ("manipulation", "Manipulation QA"), ("obsession", "Obsession QA"), ("perception", "Perception QA"), ("crime design", "QA Lead"), ("crime evidence", "QA Lead"),
      ("crime investigation", "Investigation QA"), ("technology", "Technology QA")]
qa = [add(B, f"qa-{a.replace(' ', '-')}", f"QA: {a}", who, f"Check the {a} entries against the idea, the analysis data and the entries before them. Code findings come first; judge the rest. Name each problem and the entry it is in.",
          "", "whole", after=["bible-graph"], optional="qa") for a, who in QA]
code(B, "bible-fix", "Fix round and accept", FIX, after=qa, optional="qa")

# ---- Plot structure
P = "Plot structure"
code(P, "structure-analyse", "Analyse the accepted graph", "Analyse the Bible graph and hand the analysis data to the Plot structure.", after=["bible-graph"])
add(P, "plot-sequence", "Plot structure: sequence", "Sequence Specialist", "Sequence the story from the idea and the Bible: the stretches in order, from the opening to the end.", "template:plot:plot-structure", "whole")
add(P, "plot-reveals", "Plot structure: reveals and suspense", "Reveals Specialist", "On the sequence: when to reveal what, and how the suspense is managed across the stretches.", "template:plot:plot-structure", "whole")
add(P, "plot-structure", "Plot structure: structure", "Structure Specialist", "Structure it: finish the stretches with their purpose, what they develop and what they carry, from the sequence and the reveals.", "template:plot:plot-structure", "whole")
code(P, "structure-read", "Read the Plot structure output", READ)
code(P, "structure-graph", "Build, link and accept the Plot structure graph", GRAPH)
add(P, "qa-plot-structure", "QA: plot structure", "Reveals QA", "Check the whole structure against the idea, the Bible and the analysis data. Code findings come first; judge the rest.", "", "whole", after=["structure-graph"], optional="qa")
code(P, "structure-fix", "Fix round and accept", FIX, optional="qa")

# ---- Chapters (no QA)
C = "Chapters"
code(C, "chapters-analyse", "Analyse the accepted graph", "Analyse the Plot structure graph and hand the analysis data to the Chapters.", after=["structure-fix", "structure-graph"])
add(C, "chapter-plan", "Chapters: plan", "Chapter Planner", "For each plot structure section, one at a time, write its chapters. " + WINDOW["chapter"], "template:plot:chapters", "items", note=WINDOW["chapter"])
add(C, "chapter-hook", "Chapters: hook", "Chapter Hook Specialist", "For each chapter, one at a time, write its hook. " + WINDOW["chapter"], "template:plot:chapters", "items", note=WINDOW["chapter"])
add(C, "chapter-detail", "Chapters: detail", "Chapter Detail Specialist", "For each chapter, one at a time, write its detail. " + WINDOW["chapter"], "template:plot:chapters", "items", note=WINDOW["chapter"])
code(C, "chapters-read", "Read the Chapters output", READ)
code(C, "chapters-graph", "Build, link and accept the Chapters graph", GRAPH)

# ---- Events (final audit, optional)
E = "Events"
code(E, "events-analyse", "Analyse the accepted graph", "Analyse the Chapters graph and hand the analysis data to the Events.", after=["chapters-graph"])
add(E, "event-order", "Events: order", "Event Order Specialist", "For every chapter, one chapter at a time, add its events in order. " + WINDOW["chapter"], "template:plot:events", "items", note=WINDOW["chapter"])
add(E, "event-detail", "Events: detail", "Event Detail Specialist", "Expand each event, one at a time. " + WINDOW["event"], "template:plot:events", "items", note=WINDOW["event"])
code(E, "events-read", "Read the Events output", READ)
code(E, "events-graph", "Build, link and accept the Events graph", GRAPH)
AUD = ("Creative Auditor", "Psychological Auditor", "Story Auditor", "Continuity Auditor", "Crime Auditor")
aud = [add(E, f"audit-{w.split()[0].lower()}", f"Final audit: {w}", w, "Audit the events and the whole story as a whole, given the analysis data. Raise each problem with the event it is in. Give a score from 1 to 5 for suspense, "
           "emotion and pacing, each with its reason.", "", "whole", after=["events-graph"], optional="audit") for w in AUD]
code(E, "events-fix", "Fix round and accept the final version", "One fix round, one by one: only the events with an issue. Rebuild, analyse again, accept the final version.", after=aud, optional="audit")


def check(ctx) -> dict:
    roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == "kathasutra" and r["status"] == "active"}
    names = sorted({s["who"] for s in STEPS if not s["code"]})
    missing = [n for n in names if n not in roles and n not in NEW_ROLES]
    stages = {r["id"] for r in studio._rows(ctx, "stages")}
    assert all(i in stages for i in ST.values()), "a stage id is gone"
    keys = [s["key"] for s in STEPS]
    assert len(keys) == len(set(keys)), "two steps share a key"
    for s in STEPS:
        bad = [a for a in s["after"] if a not in keys]
        assert not bad, f"{s['key']} waits for {bad}"
    return {"roles": roles, "missing": missing, "new": [n for n in names if n not in roles]}


def show(ctx) -> int:
    c = check(ctx)
    for stage in ST:
        print(f"\n== {stage}")
        for s in (x for x in STEPS if x["stage"] == stage):
            tail = f"  [{s['optional']}: optional]" if s["optional"] else ""
            print(f"  {s['key']:<24} {s['who']:<26} {s['mode'] or '':<6} {s['tpl'].replace('template:plot:', ''):<26} after {','.join(s['after']) or '-'}{tail}")
    print(f"\n{len(STEPS)} steps, {sum(s['code'] for s in STEPS)} of them code; model steps: {sum(not s['code'] for s in STEPS)}")
    print("roles to create:", c["new"] or "none")
    if c["missing"]:
        print("ROLES NOT FOUND:", c["missing"])
        return 1
    return 0


def apply(ctx) -> dict:
    c = check(ctx)
    if c["missing"]:
        raise SystemExit(f"roles not found: {c['missing']}")
    roles, made = dict(c["roles"]), {"roles": 0, "templates": 0}
    for name in c["new"]:
        level, goal, dept = NEW_ROLES[name]
        row = studio._simple_add("role_templates")(ctx, {"name": name, "app": "kathasutra", "section": "Plot", "department": dept.title(), "level": level, "goalTemplate": goal,
                                                         "responsibility": goal, "genres": [GENRE], "skillIds": [], "rubric": dept, "source": f"{MARK}{WF}"})["role_template"]
        roles[name] = row
        made["roles"] += 1
    have = {t["title"]: t for t in studio._rows(ctx, "task_templates") if (t.get("source") or "").startswith(MARK)}
    steps = []
    for s in STEPS:
        step = {"key": s["key"], "dependsOn": s["after"], "stage": ST[s["stage"]], "title": s["title"], "objective": s["objective"]}
        if s["note"] or s["mode"] or s["optional"]:
            step["note"] = " ".join(x for x in (s["note"], {"items": "One entry at a time.", "whole": "One answer."}.get(s["mode"], ""), f"Optional: the project setting `{s['optional']}` turns it on." if s["optional"] else "") if x)
        if s["tpl"]:
            step["template"] = NAME[s["tpl"]]  # Samanvaya finds a template by its name, not its id
        if s["code"]:
            req = {"actor": "plotv2", "title": s["title"], "roleTemplateId": roles["QA Lead"]["id"], "stage": [ST[s["stage"]]], "genres": [GENRE], "runtimes": ["deterministic"], "objective": s["objective"],
                   "source": f"{MARK}{WF}", "outputSchema": "A report from code.", "kind": ""}
        else:
            review = s["title"].startswith(("QA:", "Final audit:"))  # a review is not an entry of a template
            req = {"actor": "plotv2", "title": s["title"], "roleTemplateId": roles[s["who"]]["id"], "stage": [ST[s["stage"]]], "genres": [GENRE], "objective": s["objective"], "runtimes": [],
                   "source": f"{MARK}{WF}", "inputSpec": "The idea, the analysis data of the stage before and the knowledge pack.", "kind": "",
                   "outputSchema": REVIEW_OUT if review else "The entries of the output template, one section for each.",
                   "acceptance": REVIEW_OK if review else "Every required field of the template is filled, in the layout the template gives."}
        if s["title"] in have:
            t = studio._simple_update("task_templates")(ctx, {"id": have[s["title"]]["id"], **req})["task_template"]
        else:
            t = studio._simple_add("task_templates")(ctx, req)["task_template"]
            made["templates"] += 1
        step["taskTemplateId"] = t["id"]
        steps.append(step)
    workflows.workflow_update(ctx, {"workflowId": WF, "steps": steps})
    made["steps"] = len(steps)
    return made


def main() -> int:
    ctx = studio_ctx(default_context())
    try:
        if "--apply" not in sys.argv:
            return show(ctx)
        db = studio_root(ctx) / "riddhi.sqlite"
        src, dst = sqlite3.connect(db), sqlite3.connect(str(db) + f".before-plot-v2-workflow-{time.strftime('%Y%m%d-%H%M%S')}.bak")
        src.backup(dst)
        dst.close(); src.close()
        print(apply(ctx))
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
