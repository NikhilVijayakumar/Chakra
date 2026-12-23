"""The output templates of the plot stages, as Samanvaya records (spec `plot-v2-only-workflow`, decisions 14, 22, 23, 26, 31).

Each template is one row of `policy` of kind `template` (Samanvaya's Output templates): a markdown structure of sections, each with a heading and a hint on what goes under it. The plot
templates add what code needs to read an output into the graph: for every section its `id`, `kind`, `store`, `cardinality` and `fields`, and for every field its state, type, links and a hint.
Nothing else in Chakra holds these: the rows are seeded here once, after that Samanvaya owns them (the owner edits them there).

The hints are written for the model that fills the template in; they are not part of its answer. A section is one entry per `###` heading; a field is a `name: value` line (the layout `plotstores.parse` reads).
The Bible (Psychological thriller) has one template for each area, each done by its own specialist: character, psychology, relationship; location, world rules, atmosphere; manipulation, obsession, perception; crime design, crime evidence, crime investigation; technology. Emotion, pacing and suspense have templates that are optional and skipped for now.
"""
from __future__ import annotations

CHILD = r"^[^#;\n]{1,80}#[A-Za-z0-9][\w.-]{0,23}$"  # a child of an entry, from another entry: `Anna#M3` (the parent's name, `#`, the identifier that is unique inside that parent)
REF = {"event": r"^E\d+$", "chapter": r"^(CH|Ch)\d+$", "character": r"^[A-Za-z][\w .'-]{1,60}$", "setting": r"^[A-Za-z][\w .'-]{1,60}$", "intent": r"^[A-Za-z][\w .'-]{1,80}$",
       "technology": r"^[A-Za-z][\w .'-]{1,60}$", "crime": r"^[A-Za-z][\w .'-]{1,80}$", "relationship": r"^[A-Za-z][\w .'-]{1,80}$", "evidence": r"^[A-Za-z][\w .'-]{1,80}$",
       "psychological": r"^[A-Za-z][\w .'-]{1,80}$", "sequence": r"^[^;\n]{2,120}$", "entity": r"^[^;\n]{1,80}$"}  # a sequence is named like "Act one: the night shift", so its name may hold more than a character's
CHILD_KINDS = ("milestone", "fact", "setup", "beat", "motif", "capability", "constraint", "transition", "knowledge", "explanation", "dependency")  # the children the owner named (plot-template-engine, E2)
REF.update({k: CHILD for k in CHILD_KINDS})
STATUS = ["planned", "established", "unknown", "proposed", "disputed", "withheld", "superseded"]
ROLES = ["protagonist", "villain", "other"]


def f(state: str, type_: str, hint: str, **kw) -> dict:
    return {"state": state, "type": type_, **kw, "hint": hint}


def num(state: str, hint: str) -> dict:
    return f(state, "number", hint, min=1, max=5)


def sec(id_: str, kind: str, store: str, card: str, hint: str, fields: dict) -> dict:
    return {"id": id_, "heading": id_, "level": 2, "slot": True, "kind": kind, "store": store, "cardinality": card, "hint": hint, "fields": fields}


CARRIES = f("required", "weights", "every genre, subgenre and theme of the story with a number from 0 to 3, for example `Trust 2; Identity 3; Domestic noir 1`. 0 means it is not here, 3 means it is central. Name all of them: a 0 is an answer.", ref="intent")
ROLE = f("required", "enum", "protagonist, villain or other.", values=ROLES)

CORE = [
    sec("premise", "premise", "plot", "1..1", "One entry. The seed of the whole story, in plain words.", {
        "title": f("required", "text", "the story's proper title: short and specific to this story, not a genre label. It replaces the working title the project was started with."),
        "statement": f("required", "text", "what happens and to whom, in two or three sentences. No backstory."),
        "pressure": f("required", "text", "what forces the protagonist to act now: the thing that cannot wait."),
        "hook": f("required", "text", "why a reader wants the next page: a question the story must answer.")}),
    sec("theme", "theme", "intent", "1..n", "At least one. A theme is what the story says about life, not a topic.", {
        "statement": f("required", "text", "what the story says about this theme, as a claim a reader could argue with.")}),
    sec("subgenre", "subgenre", "intent", "1..n", "One entry for each subgenre the story leans on.", {
        "statement": f("optional", "text", "how this subgenre shapes the story: its tone, its rules, what it adds.")}),
    sec("genre", "genre", "intent", "1..1", "One entry. The main genre this story promises the reader.", {
        "statement": f("optional", "text", "what the reader is promised by this genre, in one sentence.")}),
    sec("protagonist", "character", "character", "1..n", "At least one. Whoever carries the story.", {
        "role": ROLE, "want": f("required", "text", "what they are trying to get, in concrete terms."), "lose": f("required", "text", "what they lose if they fail.")}),
    sec("villain", "character", "character", "1..n", "At least one. The force against the protagonist: a person, a group or a system.", {
        "role": ROLE, "want": f("required", "text", "what they are trying to get, in concrete terms.")}),
    sec("stakes", "stakes", "plot", "1..1", "One entry. What is at risk.", {
        "lose": f("required", "text", "the one loss that matters most if the protagonist fails.")}),
    sec("psychology", "mind", "psychological", "0..n", "Optional. Only for a person whose inner wound drives the story.", {
        "holder": f("optional", "ref", "the character this belongs to, by name.", ref="character"),
        "wound": f("optional", "text", "the past hurt that shaped them."), "lie": f("optional", "text", "the false belief they live by because of it.")})]

T = "text"
LOC = lambda hint: f("required", "ref", hint, ref="setting")
WHO = lambda hint, st="required": f(st, "ref", hint, ref="character")
# The Psychological thriller Bible: one template per area, each done by its own specialist. Character, setting and crime are each built in steps, every step reading the one before.
BIBLE = {
    # character: first the people, then their psychology, then their relationships (each separate, added together)
    "character": sec("character", "character", "character", "1..n", "One entry per person on the Character Lead's plan. Write them one at a time, the main people first. Who they are, what they want and how they change: their inner life and their bonds come in the next steps.", {
        "role": ROLE, "want": f("required", T, "what they are trying to get, in concrete terms."),
        "details": f("required", T, "who they are: background, manner, what they look like to others, what they are good and bad at."),
        "arc": f("required", T, "how they change across the story: where they start, what pushes them, where they end."),
        "embodies": f("optional", "reflist", "the themes this person stands for, by name, separated by `;`.", ref="intent")}),
    "psychology": sec("psychology", "mind", "psychological", "1..n", "One entry per person from the character step. Their inner life, based on the idea.", {
        "holder": WHO("the character this is about, by name."), "wound": f("required", T, "the past hurt that shaped them."),
        "lie": f("required", T, "the false belief they live by because of it."), "belief": f("required", T, "what they believe now that the story will test."),
        "trigger": f("optional", T, "what pushes them to act against their own interest.")}),
    "relationship": sec("relationship", "relationship", "relationship", "1..n", "One entry per bond between the characters, based on the idea and their psychology.", {
        "with": f("required", "reflist", "the characters in it, by name, separated by `;`.", ref="character"),
        "state": f("required", T, "how things stand between them when the story opens."),
        "pull": f("optional", T, "what holds them together or drives them apart.")}),
    # setting: first the places the story uses, then what each place is, then how it feels
    "location": sec("location", "place", "setting", "1..n", "One entry per place on the Setting Lead's plan, from the core idea, for example an office, then a home, then a garage. Only the places the story uses.", {
        "description": f("required", T, "what the place is, in plain words."),
        "why": f("required", T, "why the story needs this place.")}),
    "world rules": sec("world rules", "rule", "setting", "1..n", "One entry per location. The world of that place, based on the story: what kind of place it is and what it needs to work.", {
        "location": LOC("the location, by name."), "kind": f("required", T, "what kind of place it is, for example what kind of office."),
        "needs": f("required", T, "what it needs to work: people, tools, routines."), "rules": f("required", T, "what can and cannot be done there, and who decides.")}),
    "atmosphere": sec("atmosphere", "atmosphere", "setting", "1..n", "One entry per location. How it feels, according to its world rules and the story.", {
        "location": LOC("the location, by name."), "mood": f("required", T, "the feeling of the place, in a sentence."),
        "senses": f("required", T, "what is seen, heard and smelled there."), "shift": f("optional", T, "how the feeling changes as the story goes on.")}),
    # psychological craft, each its own specialist
    "manipulation": sec("manipulation", "manipulation", "psychological", "0..n", "One entry per hold one person has over another.", {
        "by": WHO("who manipulates, by name."), "on": WHO("who is manipulated, by name."), "method": f("required", T, "how it is done, step by step."),
        "hold": f("required", T, "what keeps the target from leaving."), "tell": f("optional", T, "what a careful reader could notice.")}),
    "obsession": sec("obsession", "obsession", "psychological", "0..n", "One entry per obsession that drives the story.", {
        "holder": WHO("who is obsessed, by name."), "object": f("required", T, "what or who it is about."),
        "shows": f("required", T, "how it shows in what they do."), "cost": f("required", T, "what it costs them and others.")}),
    "perception": sec("perception", "perception", "psychological", "0..n", "One entry per distorted view someone holds.", {
        "holder": WHO("whose view it is, by name."), "sees": f("required", T, "what they believe they see."), "truth": f("required", T, "what is really so."),
        "source": f("required", T, "why they see it wrongly."), "breaks": f("optional", T, "what makes the view fall apart.")}),
    # crime: design, then evidence, then investigation; each builds on the one before; the investigation is the final output
    "crime design": sec("crime design", "crime", "crime", "1..n", "One entry per crime. Only the design: how it happens, what happens and when.", {
        "what": f("required", T, "what happens, who is hurt."), "how": f("required", T, "how it is carried out, step by step."),
        "when": f("required", T, "when it happens, in the story's own time."), "where": LOC("where it happens, by name."),
        "culprit": WHO("who does it, by name.", "optional"), "motive": f("optional", T, "why.")}),
    "crime evidence": sec("crime evidence", "evidence", "crime", "1..n", "One entry per piece of evidence, in detail. Every one leads to a crime from the design.", {
        "of": f("required", "ref", "the crime it points to, by name.", ref="crime"), "detail": f("required", T, "what it is, in detail: what it looks like and where it is."),
        "leads": f("required", T, "what it shows about the crime, and what it does not."), "found": f("optional", T, "where and by whom it is found, if the story knows.")}),
    "crime investigation": sec("crime investigation", "investigation", "crime", "1..n", "One entry per crime. How it is solved: connect the evidence and detail out the whole crime in depth, on top of the design and the evidence. This is the final crime output.", {
        "solves": f("required", "ref", "the crime it solves, by name.", ref="crime"), "connects": f("required", "reflist", "the evidence it connects, by name, separated by `;`.", ref="evidence"),
        "path": f("required", T, "how an investigator gets from the first clue to the answer, step by step."),
        "account": f("required", T, "the whole crime told in depth: what, how, when, who and why, with every connection."),
        "gaps": f("optional", T, "what stays unknown or open.")}),
    "technology": sec("technology", "term", "technology", "0..n", "One entry per device, system or method the plot depends on.", {
        "capability": f("required", T, "what it can do."), "limit": f("optional", T, "what it cannot do, which the plot can use.")})}
BIBLE_ACCEPT = {"character": ["every character has a role and a want"], "psychology": ["every entry names its character"], "relationship": ["every bond names its characters"],
                "location": ["every place says why the story needs it"], "world rules": ["every entry names its location"], "atmosphere": ["every entry names its location"],
                "manipulation": ["every hold names who and on whom"], "obsession": ["every obsession names its holder"], "perception": ["every view says what is true"],
                "crime design": ["every crime says what, how and when"], "crime evidence": ["every piece of evidence names its crime"],
                "crime investigation": ["every investigation names the evidence it connects"], "technology": ["every technology says what it can do"]}

JOURNEY = ["ordinary world", "call to adventure", "refusal of the call", "meeting the mentor", "crossing the first threshold", "tests allies and enemies", "approach to the inmost cave", "ordeal",
           "reward", "the road back", "resurrection", "return with the elixir"]  # the stages of the Hero's Journey, as the product knowledge "Craft: Plot structure: Hero s journey" names them
STRUCTURE = [sec("sequence", "sequence", "plot", "1..n", "Write the whole journey in order, from the opening to the end, shaped as the Hero's Journey: one or more stretches of story for each stage, in the order of the journey. "
                 "Each stretch is one entry. Use as many as the story needs; a stage the story skips is still named by one short stretch that says how the story passes it.", {
    "order": f("required", "number", "1, 2, 3 ... in story order."),
    "journey stage": f("required", "enum", "which stage of the Hero's Journey this stretch is: " + ", ".join(JOURNEY) + ".", values=JOURNEY),
    "purpose": f("required", "text", "what this stretch does to the story: what has changed by its end."),
    "develops": f("optional", "reflist", "the themes this stretch works on, by name, separated by `;`.", ref="intent"),
    "events": f("deferred", "reflist", "filled in later from the events.", ref="event"),
    "setting": f("optional", "ref", "the main place of this stretch, by name.", ref="setting"),
    "arc": f("optional", "reflist", "the characters whose change this stretch moves, by name, separated by `;`.", ref="character"),
    "arc stage": f("optional", "text", "where their change stands, for example: denial, doubt, break, new belief."),
    "intensity": num("optional", "1 to 5. How hard this stretch hits."),
    "carries": CARRIES})]

CHAPTERS = [sec("chapter", "chapter", "plot", "1..n", "First list every chapter from the plot summary, then write them one by one, in order. Each chapter turns the story.", {
    "order": f("required", "number", "1, 2, 3 ..."),
    "purpose": f("required", "text", "what this chapter must do for the story."),
    "viewpoint": f("required", "ref", "whose eyes the reader sees it through (a character's name).", ref="character"),
    "turn": f("required", "text", "what changes by the end of the chapter: a fact, a choice, a relationship."),
    "detail": f("required", "text", "what happens in the chapter, scene by scene, with who, where and what is learned."),
    "hook": f("required", "text", "the open question or push that makes the reader go on."),
    "events": f("deferred", "reflist", "filled in later from the events.", ref="event"),
    "setting": f("optional", "ref", "the main place of the chapter, by name.", ref="setting"),
    "emotion": f("optional", "text", "the feeling the chapter leaves, in one or two words."),
    "emotion level": num("optional", "1 to 5. How strong that feeling is."),
    "intensity": num("optional", "1 to 5. How hard the chapter hits."),
    "tension": num("optional", "1 to 5. How much is unresolved at its end."),
    "carries": CARRIES,
    "state": f("optional", "text", "where the chapter stands: planned, written or changed.")})]

EVENTS = [sec("event", "event", "plot", "1..n", "First list every event from the chapters, then write them one by one, in story order. An event is one thing that happens, with a cause.", {
    "order": f("required", "number", "1, 2, 3 ... in story order."),
    "chapter": f("required", "ref", "the chapter it belongs to.", ref="chapter"),
    "participants": f("required", "reflist", "who is in it, by name, separated by `;`.", ref="character"),
    "setting": f("optional", "ref", "where it happens, by name.", ref="setting"),
    "cause": f("optional", "reflist", "the earlier events that make this one happen. Leave empty if it starts a chain.", ref="event"),
    "story time": f("optional", "text", "when it happens in the story's own time."),
    "presented": f("optional", "number", "the chapter number where the reader sees it."),
    "discovered": f("optional", "number", "the chapter number where the reader learns it happened, if later than it is shown."),
    "reveal": f("optional", "text", "what the reader or a character learns here."),
    "clue": f("optional", "text", "what is planted here that a later event will use."),
    "hook": f("optional", "text", "what this event leaves open."),
    "status": f("optional", "enum", "planned, established, unknown, proposed, disputed, withheld or superseded.", values=STATUS),
    "emotion": f("optional", "text", "the feeling of the event, in one or two words."),
    "emotion level": num("optional", "1 to 5."),
    "intensity": num("optional", "1 to 5."),
    "carries": CARRIES,
    "detail": f("required", "text", "what happens, in depth: the action, what each person does and says, what changes."),
    "uses": f("optional", "reflist", "the technology it uses, by name.", ref="technology"),
    "evidences": f("optional", "reflist", "the crime facts it shows evidence of, by name.", ref="crime"),
    "learns": f("optional", "reflist", "the crime facts a character learns here, by name.", ref="crime"),
    "interacts": f("optional", "ref", "the relationship it plays out, by name.", ref="relationship"),
    "changes": f("optional", "reflist", "the relationships it changes, by name.", ref="relationship")})]

# optional, skipped for now: the lead explains in its own words; a number goes with the explanation. One template for each level (the chapters, the events, the plot structure) holds what the reader
# feels, how fast it moves and what the reader waits for, each with its reason (they were three templates: emotion, pacing, suspense)
def _evaluation(unit: str, what: str) -> list[dict]:
    return [sec(f"{unit} evaluation", "evaluation", "evaluation", "0..n", f"One entry for each {what}. Say what the reader feels, how fast it moves and what the reader waits for, each with its reason, in a few sentences.", {
        "about": f("required", "text", f"the {what} this is about."),
        "emotion": f("required", "text", "what the reader feels here, and how it differs from the one before."),
        "emotion because": f("required", "text", "what makes the reader feel it: a line, an action, a loss."),
        "emotion level": num("optional", "1 to 5, with the reason in `emotion because`."),
        "pace": f("required", "text", "how fast the story moves here, and what slows or speeds it."),
        "pace because": f("required", "text", "why this pace suits this place in the story."),
        "pace level": num("optional", "1 to 5, with the reason in `pace because`."),
        "suspense": f("required", "text", "the open question the reader is holding here."),
        "suspense because": f("required", "text", "what keeps it open: a clue withheld, a threat, a delay."),
        "suspense level": num("optional", "1 to 5, with the reason in `suspense because`.")})]


EVAL_CHAPTER, EVAL_EVENT, EVAL_STRUCTURE = _evaluation("chapter", "chapter"), _evaluation("event", "event"), _evaluation("sequence", "stretch of the plot structure")


# which step of its stage writes each field of a chapter or an event (the steps of the owner's design, decisions 41 and 42); a field with no step is written by the stage's only step
for _n, _st in {"order": "plan", "purpose": "plan", "viewpoint": "plan", "turn": "plan", "events": "plan", "setting": "plan", "hook": "hook"}.items():
    CHAPTERS[0]["fields"][_n]["step"] = _st
for _n, _f in CHAPTERS[0]["fields"].items():
    _f.setdefault("step", "detail")
for _n in ("order", "chapter", "participants", "setting", "cause", "story time", "presented", "discovered"):
    EVENTS[0]["fields"][_n]["step"] = "order"
for _n, _f in EVENTS[0]["fields"].items():
    _f.setdefault("step", "detail")


def row(slug: str, name: str, stage: str, layer: str, sections: list[dict], acceptance: list[str], guidance: str, **extra) -> tuple[str, str, str, dict]:
    return (f"template:plot:{slug}", "template", name, {"format": "markdown", "app": "kathasutra", "product": "plot", "stage": stage, "layer": layer, "guidance": guidance,
                                                         "refSyntax": REF, "sections": sections, "acceptance": acceptance, **extra})


ROWS = [
    row("core-idea", "Plot: Core idea", "Core idea", "concept", CORE, ["one premise", "at least one theme, protagonist and villain"],
        "Written whole by the Core idea lead. If no idea was given, make an original one from the genre knowledge and state it plainly."),
    *(row("bible-" + a.replace(" ", "-"), f"Plot: Bible, {a}", "Bible", "world", [BIBLE[a]], BIBLE_ACCEPT[a], f"Written by the {a} specialist, one entry at a time, after listing every entry first.", area=a) for a in BIBLE),
    row("plot-structure", "Plot: Plot structure", "Plot structure", "structure", STRUCTURE, ["every theme is developed by a sequence or beat", "every stage of the Hero's Journey has at least one stretch, in the order of the journey"],
        "The journey, written whole in one step by the Plot structure lead, shaped as the Hero's Journey."),
    row("chapters", "Plot: Chapters", "Chapters", "chapters", CHAPTERS, ["every chapter ends on a hook", "every chapter declares what it carries"],
        "The Chapters lead lists all the chapters from the plot summary, then writes them one by one."),
    row("events", "Plot: Events", "Events", "events", EVENTS, ["every event has a cause or is marked as a start", "every event declares what it carries"],
        "The Events lead lists all the events from the chapters, then writes them one by one."),
    row("chapter-evaluation", "Plot: Chapter evaluation", "Chapters", "evaluation", EVAL_CHAPTER, ["each chapter says what is felt, how fast it moves and what the reader waits for, each with its reason"],
        "Optional, skipped for now. The lead explains in its own words.", optional=True, enabled=False),
    row("event-evaluation", "Plot: Event evaluation", "Events", "evaluation", EVAL_EVENT, ["each event says what is felt, how fast it moves and what the reader waits for, each with its reason"],
        "Optional, skipped for now. The lead explains in its own words.", optional=True, enabled=False),
    row("plot-structure-evaluation", "Plot: Plot structure evaluation", "Plot structure", "evaluation", EVAL_STRUCTURE, ["each stretch says what is felt, how fast it moves and what the reader waits for, each with its reason"],
        "Optional, skipped for now. The lead explains in its own words.", optional=True, enabled=False)]


# A shared field group (task 6.0): defined once here, included by a section with `Include: <name>` on its Store line. `{kind}` is the including section's own kind (an event is ordered against events).
GROUPS = {
    "temporal": [
        ("precision", "required", {"type": "enum", "values": ["exact", "approximate", "range", "unknown"], "hint": "How well the time is known. exact: the time is as written. approximate: close to what is written. range: somewhere from `day` to `end day`. unknown: the story does not say; then say what it comes before or after, when its place in time matters."}),
        ("day", {"state": "conditional", "when": "precision=exact|approximate|range"}, {"type": "number", "min": -10000, "max": 10000, "hint": "The story day. Day 1 is the first day of the story, Day 0 the day before it, Day -1 the day before that, and so on."}),
        ("time of day", "optional", {"type": "text", "hint": "The time on that day as HH:MM, when it matters."}),
        ("end day", "optional", {"type": "number", "min": -10000, "max": 10000, "hint": "The last story day, when this lasts more than one day or is a range."}),
        ("end time of day", "optional", {"type": "text", "hint": "The end time as HH:MM, when it matters."}),
        ("before", "optional", {"type": "reflist", "ref": "{kind}", "hint": "What this comes before, as written for that kind, separated by `;`. Write it only where the times above do not already give the order."}),
        ("during", "optional", {"type": "reflist", "ref": "{kind}", "hint": "What this happens within, separated by `;`."}),
        ("overlaps", "optional", {"type": "reflist", "ref": "{kind}", "hint": "What this overlaps in time, separated by `;`. Write it on one of the two only."}),
        ("simultaneous with", "optional", {"type": "reflist", "ref": "{kind}", "hint": "What happens at the same time, separated by `;`. Write it on one of the two only."}),
    ],
}
