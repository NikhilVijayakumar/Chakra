# Plot planning templates (draft for the owner's review, not yet used by Chakra)

## The idea

About 60% of every plan is the same for every project: who takes part, the order, the output format, how it is checked.
**Code writes that part.** The model fills only the part that depends on this story and this genre.

Rules every prompt below ends with (code appends them):

1. Fill the JSON. Nothing before or after it, except the `PROMPT_NOTES:` line.
2. Never restate the fixed part. Never plan work that is not listed.
3. Every statement must point at something in the input: an id, a quoted fact, or a genre rule. If you must assume, put it in `assumed`.
4. Write facts, not praise. "The caller knows the flat's layout" is a fact; "a gripping hook" is not.
5. A sentence has one idea. At most 25 words.

## Data model

| Thing | Fields | Filled by |
|---|---|---|
| Project | genre, genre rules, stages (in order), input (may be empty) | code |
| Idea | id `I1..`, title, premise, protagonist, want, pressure, stakes, hook, engine, risk | model |
| Milestone | id, stage, name, goal, done_when[] | model (stage from a fixed list) |
| Epic | id, milestone, title, goal | model |
| Story | id, epic, title, result, done_when[], steps[] | model (steps from a fixed list) |
| Sprint plan | sprint, goal, tasks[{task, story, contributes, must_use[], watch_out}], keep[], assumed[] | code lists tasks; model fills the rest |
| QA plan | checks[{task, check, how, fails_when, severity}] | code lists tasks; model fills the rest |
| Fix plan | fixes[{problem, task, change, keep[], proof}] | code lists problems; model fills the rest |
| Audit plan | probes[{between[], question, fails_when}] | model |

`severity` is one of `high`, `medium`, `low`. Ids are given by code and copied by the model.

The examples all use one story, so you can see how each level feeds the next.

---

## 1. Brainstorm: ideas (product owner)

**Fixed (code):** genre and its rules, stages, any input, the criteria: fits the genre, one protagonist, pressure that grows, can fill every stage, not a known story.

**Prompt**

> You are the product owner. Offer four ideas that differ in protagonist, setting AND source of threat. Changing only the setting is not a new idea.
> For each: what the protagonist wants, what stops them, what they lose, and the question a reader needs answered.
> `engine` is what keeps producing new trouble for the whole length. `risk` is the most likely way this idea turns dull or familiar.

**Fill**

```json
{"ideas": [{"id": "I1", "title": "", "premise": "", "protagonist": "", "want": "", "pressure": "", "stakes": "", "hook": "", "engine": "", "risk": ""}], "assumed": []}
```

**Example**

```json
{"id": "I1", "title": "Room Tone",
 "premise": "A sound archivist restoring her late brother's tapes hears her own voice on one made while she says she was abroad.",
 "protagonist": "A sound archivist, 38, who trusts recordings over memory",
 "want": "To finish the tapes for his memorial",
 "pressure": "Each cleaned tape places her closer to the night he died",
 "stakes": "Her account of that night, her sister, her job",
 "hook": "Why is her voice on a tape from a week she was not there?",
 "engine": "Every restoration step uncovers more audio; she cannot stop without leaving him unfinished",
 "risk": "Turns into plain amnesia"}
```

## 2. Brainstorm: discussion (each head and lead)

**Prompt**

> Speak only for your speciality. For every idea give one strength and the one problem that would hurt your later work most, with a change that fixes it.
> "Looks good" is not an answer. Then name the idea you would build.

```json
{"views": [{"idea": "I1", "strength": "", "problem": "", "change": ""}], "pick": "I1", "why": ""}
```

```json
{"views": [{"idea": "I1", "strength": "Evidence is physical and can be re-read",
            "problem": "If she simply forgot, the middle has nothing to solve",
            "change": "Someone had a reason to place her voice there, or to cut it"}],
 "pick": "I1", "why": "Only idea where each chapter can change what one object means"}
```

## 3. Brainstorm: selection (product owner, agreed by the heads)

**Prompt**

> Choose one. Answer every problem raised against it: changed, or kept and why.
> `frozen` lists the facts no later stage may change. Keep it to facts, at most eight.

```json
{"chosen": "I1", "idea": {}, "answers": [{"problem": "", "decision": "changed|kept", "how": ""}], "frozen": [], "rejected": [{"idea": "", "why": ""}]}
```

```json
"frozen": ["The brother is dead before page one", "The tape is dated 3 March", "She says she flew out on 1 March",
           "The sister holds the only copy of the flight booking"]
```

## 4. Milestones (project manager, with section leads; agreed by the product owner)

**Fixed (code):** the stages and what each must output. The frozen facts.

**Prompt**

> A milestone is something the reader of the plan can check, not an activity. "Protagonist and her false account fixed" is a milestone; "work on characters" is not.
> Every stage has at least one. Split a stage only when two parts can be finished and checked separately.
> `done_when` lists two to four checks that someone else can answer yes or no.

```json
{"milestones": [{"stage": "", "name": "", "goal": "", "done_when": []}]}
```

```json
{"stage": "Bible", "name": "Her account and the real week", "goal": "Both timelines of 1 to 4 March, day by day",
 "done_when": ["Every day has where she says she was and where she was", "Each gap names who can prove it"]}
```

## 5. Epics (project manager, with team leads; agreed by the product owner)

> One epic is one body of work a single team can own. A milestone has one to three.
> Do not copy the milestone's name. Two epics must not need the same output.

```json
{"epics": [{"milestone": "", "title": "", "goal": ""}]}
```

```json
{"milestone": "Bible: Her account and the real week", "title": "The week she tells", "goal": "Her version, with what she skips"}
```

## 6. Stories of an epic (project manager, with the team; agreed by the team)

**Fixed (code):** the workflow steps of the stage that no story covers yet.

> A story is a result, written as what exists when it is done. Give it the steps that produce it, from the list only.
> Every step belongs to exactly one story. A story has one to five steps.

```json
{"stories": [{"title": "", "description": "", "done_when": [], "steps": []}]}
```

```json
{"title": "Her version holds on first reading", "description": "A day-by-day account with one gap she does not notice",
 "done_when": ["No contradiction visible before chapter 8", "The gap is on 2 March"], "steps": ["Build the protagonist's timeline"]}
```

## 7. Sprint plan (team lead; checked by one teammate)

**Fixed (code):** sprint goal, stories, tasks, who does each, order, output format of each.

> Do not repeat the task list. For each task say what it must give its story, which frozen facts and earlier outputs it must use, and the one way it is most likely to go wrong with this story.
> `watch_out` must be about this story. "Be consistent" is not allowed.

```json
{"tasks": [{"task": "T014", "story": "W002", "contributes": "", "must_use": [], "watch_out": ""}], "keep": [], "assumed": []}
```

```json
{"task": "T014", "story": "W002", "contributes": "The version later chapters take apart",
 "must_use": ["tape dated 3 March", "flight 1 March"], "watch_out": "Making her evasive; she must sound certain"}
```

**Checker:** `approve` unless a task has no real `contributes`, a frozen fact is missing, or an assumption contradicts the input. Do not ask for style changes.

## 8. QA plan (QA lead; checked by one teammate)

**Fixed (code):** the sprint's outputs, the story each serves, its `done_when`.

> For each output, one to three checks that can fail. Say how you check it and what you would see if it failed.

```json
{"checks": [{"task": "T014", "check": "", "how": "", "fails_when": "", "severity": "high"}]}
```

```json
{"task": "T014", "check": "No clue to the truth before the gap", "how": "Read each day against the real timeline",
 "fails_when": "A sentence only makes sense if the reader already knows she stayed", "severity": "high"}
```

## 9. Fix plan (team lead, when QA sends work back)

> One entry per problem. Change the least that removes it. `keep` is what must survive the change. `proof` is how QA can tell.
> If a problem is wrong, say so in `change` with the reason; do not change correct work.

```json
{"fixes": [{"problem": "", "task": "", "change": "", "keep": [], "proof": ""}]}
```

## 10. Audit plan (chief auditor)

**Fixed (code):** the list of finished outputs by stage.

> Audit what QA cannot see from one sprint: contradictions between stages, promises set up and never paid, rules of the genre broken over the whole length.

```json
{"probes": [{"between": ["T014", "T090"], "question": "", "fails_when": ""}]}
```

---

## Employee tasks: where they stand (plot workflows, 11 December 2026)

208 distinct tasks:

| Part | State |
|---|---|
| Output format | All have one; 83 are checkable JSON schemas, the rest only show a shape |
| Input | One short line each (about 48 characters); 105 share the same generic sentence |
| Accepted when | Only 3 different texts; 183 share "uses only the given input, nothing invented", which fits import and audit but not inventing a plot |
| Examples | None |
| Skills | 67 tasks have none; the 19 skills in use are about 300 characters each, with no example |

What each task needs, in the same shape as above:

1. **Input:** the named outputs it reads, with the fields it uses from each.
2. **Output:** a JSON schema.
3. **Accepted when:** two to four yes or no checks for this task.
4. **Skill:** the steps to get from input to output, in order.
5. **One worked example:** a real input and a good answer, from the same example story.
