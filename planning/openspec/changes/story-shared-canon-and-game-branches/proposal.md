# Change Proposal: story-shared-canon-and-game-branches

**Status:** Draft, for the owner to correct. Lines marked *(proposed)* are suggestions the owner has not confirmed.

## 1. Problem and Motivation

### Current Situation
The virtual studio has one division per section and genre, each with its own team and generate and audit workflows. Plot also has an import workflow. A project belongs to one division. See [Project workspaces](../../../../knowledge/concepts/project-workspaces.md) and [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md).

### Problem
A story is made across divisions, but nothing connects them:
- A Comics, Film, Novel, Audio or Game project gets only the text pasted when it is started.
- A task reads only earlier work of its own project, so no format sees the plot's step data or another format's work.
- Plot output is mostly free text: events have no shared identity that other formats can attach detail to.
- The Game section cannot express branches, merges or alternative endings.
- Comics, Film, Novel, Audio and Game have an "import existing work" workflow that should not exist.

### Evidence
- `briefs.build` collects earlier work from the task's own dependencies in the same project (verified by reading the code).
- `workflows.project_start` takes one division and refuses a workflow of another section (verified).
- Project input is limited to 25,000 characters (`workflows.MAX_INPUT`, verified).

## 2. Desired Outcome

One story is worked on by many divisions. The plot is its source of truth; every other format adds depth to it, and the game also explores around it.

### Goals
- [ ] A story groups the projects of all divisions that work on it.
- [ ] The plot is handed over once and then frozen.
- [ ] Later formats can read the plot and each other's approved work.
- [ ] Each division improves its own work with its own workflow, team, QA and audit.
- [ ] The game contains the whole plot and adds branches and alternative endings.

### Success Criteria
- [ ] A comics task's prompt contains the plot events, cast and motifs it works on, without pasting.
- [ ] A frozen plot cannot be changed by any later project.
- [ ] A game's canon path covers every plot event, and every branch either rejoins or reaches an ending.

## 3. Scope

### 3.1 Story and handover
```
Story
 +- Plot (frozen at handover): events, state changes, motifs, cast, places
 +- Novel   -+
 +- Comics   |  own workflow, team, QA and audit
 +- Film     |- each reads the frozen plot
 +- Audio    |  and may read other formats' approved work
 +- Game    -+
```
- Only the plot starts from an idea or an imported story. Every other format starts from the story.
- Formats may be made in any order after the handover, and reworked later when more data exists. Rework is optional, never forced.
- A division changes only its own work.
- Detail added by one format is an idea, not a fact: others may use it or not.
- Only approved work is shared.
- The plot is never reopened: there is no plot version 2, because every other product would then be bound to release again. A hole found later is handled inside the format that finds it.

### 3.1a Build one part at a time
- No step takes a pasted plot or script. Work reads the story record.
- A format is not made in one run. The owner picks a part (one event, one chapter or one plot section) and only that part is built, checked and approved before the next.
- Each format workflow therefore has three kinds of step: **setup** (once per story, for example looks and motifs), **per part** (repeated), and **assembly and audit** (when the owner chooses).
- A part reads what it needs: its own events, the cast and places in them, the setup, and how the earlier parts ended.

### 3.2 What each format adds to an event
| Format | Depth it adds |
|---|---|
| Plot | what happens, who, why, and what changes |
| Novel | inner life, motive, voice; fuller than the plot, not necessarily the most detailed |
| Comics | what is seen, moment by moment |
| Film | movement, timing and continuity between layouts |
| Audio | score, ambient sound, effects, voice, silence, song; its own format and a layer film and game draw on |
| Game | rules and play depth between events, and other paths; seconds of film may be hours of play |

### 3.3 Shared records
- **Event:** stable id, what happens, who, where, cause, and what it changes (who is alive, who knows what, who holds what, who trusts whom).
- **Motif:** meaning, look, sound, where it appears and how it changes.
- **Cast and places.**

Each task states what it reads and receives only that; the whole story does not fit a local model's context.

### 3.4 Philosophy of game branches and alternative endings
The game includes the full plot story as one complete path. Only that path has to match the plot.

**Choices**
1. The player's sets of choices decide the path: some lead along canon, others to a different ending.
2. The player cannot decide everything. Choices are those the game narrative offers, designed to fit the world, the environment and the idea of each alternative ending.
3. Some paths open only when certain choices have been made.
4. Branches leave canon at designed points and may diverge and merge.

**Endings**

5. Better and worse are relative to the player's point of view. An ending need not be either, and need not carry a price; that depends on the story.
6. The character arc is somewhat different in each ending.
7. The number of endings is not fixed. It follows the game world and its characters.

**Perspectives**

8. The story may be told from each important character's point of view, chosen by the player, with alternative endings per character. Comics and film could do this too; it suits games especially.
9. Backstories and subplots can be explored as branches.

**Per genre**

10. Each genre adds its own branching and ending rules on top of these.

**Quality rules** *(proposed, not yet confirmed)*
- Canon is always playable from start to the plot's ending.
- What happened before a branch stays true.
- Every branch rejoins or reaches an ending; a failed mission that restarts is not an ending.
- Paths rejoin only when the state matches, or the difference is carried forward and still shows.

### 3.4a Games per genre
- Every genre gets a **game story** (narrative, branches, endings). It does not depend on an engine.
- The engine is outside KathaSutra: the owner chooses Unreal, Godot or another per game.

### 3.4b Game world beyond the story
The player can explore the whole game world through sub-missions, challenges and systems without touching the story.

| Layer | What it is | Reuse |
|---|---|---|
| Story | canon path, branches, endings | one story |
| Genre world systems | side missions, challenges and mechanics common to the genre | most games of that genre |
| Story-seeded systems | systems grown from something the story mentions or only partly uses | this game; may later move to the genre set |

Example: a crime story has a gangster who points to gang territory in one mission. The game builds a territory map with gang wars and a way to become gang leader, with its own progression.

- A seeded system names the story element it grew from and may then have its own arc.
- World progress may change the story, but only through a few named links *(confirmed)*. Everything else leaves story state alone.
- *(proposed)* World content never contradicts the story: each says when in the story it is available (before, between or after events) and who must still be alive or unaware.
- *(proposed)* The story can be finished without any world content.

### 3.5 Game workflow *(proposed)*
| Stage | Who |
|---|---|
| Map the canon path | narrative designer |
| Choose branch points | branch designer, character specialist |
| Write branches and endings | branch and choice writers |
| Rules and play depth per event | systems, mechanics and level designers |
| Sound and picture per branch, music that reacts to play | audio and visual designers |
| Check state, rejoins and reachability | code checks and QA |
| Judge whether endings are earned | auditors |

### 3.6 Judging improvement
- Code can check: facts agree with the plot, clues come before reveals, no one knows something too early, merges are valid, every ending is reachable, motifs are set up before they pay off.
- Code cannot check: more emotional, more fun, better. *(proposed)* Compare old and new without saying which is new, use several judges, accept only if the code checks pass and the new one clearly wins.
- Picture and sound choices are proposals until the owner has seen or heard them.

### In Scope
Sections 3.1 to 3.6, and removing the import workflows of Comics, Film, Novel, Audio and Game.

### Out of Scope
- Generating images, audio, video or a playable game.
- The choice of game engine: it is outside KathaSutra. The owner chooses it per game.
- Pushing format discoveries back into a frozen plot.

### Constraints
- Local models with limited context (40,000 tokens by default).
- The studio keeps its data locally; an app sees only its own studio.

## 4. Stakeholders and Impact
- **Primary stakeholders:** the owner.
- **Affected components:** backend studio (projects, workflows, task prompts, audit, seed scripts), the Samanvaya screens, KathaSutra's divisions. See [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md) and [Write path](../../../../backend/knowledge/concepts/write-path.md).
- **Dependencies:** the change `karma-virtual-studio`; comics stages and direction already built (not yet committed).
- **Compatibility:** existing single-division projects keep working.

## 5. Proposed Direction
Build in this order, checking each with a real story before the next:
1. The story and the event, motif, cast and place records; Plot produces them and hands over.
2. Plot to Comics: comics tasks read and add to the records.
3. Code checks on facts and state.
4. Novel, Film, Audio.
5. Game story for every genre: Game divisions, branches and endings.
6. Compare-and-accept for rework.

Alternative considered: give every task all earlier data. Rejected: it does not fit the context and lowers quality.

## 6. Requirements Overview
| ID | Requirement | Expected Outcome | Priority |
|---|---|---|---|
| REQ-001 | Story across divisions | Projects of all formats belong to one story | Must |
| REQ-002 | Frozen plot handover | One source of truth | Must |
| REQ-003 | Event, motif, cast and place records | Formats attach detail to the same ids | Must |
| REQ-004 | Tasks declare what they read | Prompts hold only what is needed | Must |
| REQ-005 | No import outside Plot | Other formats start from the story | Must |
| REQ-006 | Game branches, merges, endings | Canon plus alternatives that obey 3.4 | Should |
| REQ-009 | Game world beyond the story | Genre and story-seeded systems that leave the story intact | Should |
| REQ-010 | Build by part | One event, chapter or section at a time; no pasted input | Must |
| REQ-007 | State and consistency checks | Contradictions found by code | Should |
| REQ-008 | Compare-and-accept rework | Changes are kept only when better | Could |

## 7. Risks and Open Questions
| Risk | Impact | Mitigation |
|---|---|---|
| Plot events as free text cannot be shared reliably | Later formats drift | Change the plot's event stage to produce records, first |
| Branches and character perspectives multiply | Cost, thin writing | Designed branch points, early rejoin, add perspectives one at a time |
| Model merges contradicting paths | Broken story that reads well | State changes on events, checked by code |
| Judges prefer longer, louder text | Story drifts over rounds | Code checks, blind comparison, owner approval |

### Decided by the owner (2026-12-07)
- No plot version 2.
- No price is required for an ending; no fixed number of endings.
- Choices are predefined by the game narrative.
- Genres add their own branching and ending rules.
- Every genre gets a game story; the engine is out of scope.

### Open Questions
- [ ] Are the four quality rules in 3.4 right?
- [ ] What are each genre's branching and ending rules?

## 8. Acceptance Summary
- [ ] One story run from plot handover into comics, with the comics team reading plot records.
- [ ] No later project can alter the handed-over plot.
- [ ] The five import workflows are gone.

## 9. Traceability
- **OpenSpec Change ID:** `story-shared-canon-and-game-branches`
- **Proposed branch:** `feature/story-shared-canon-and-game-branches`
- **Related changes:** `karma-virtual-studio`
- **Related ADRs:** none yet

## 10. Readiness Review
Close to ready: the remaining *(proposed)* lines and open questions need the owner's answer.
