# Inventory of existing agents, skills and tasks (task 6.1)

Part of the change [karma-virtual-studio](proposal.md); background in [Project workspaces](../../../../knowledge/concepts/project-workspaces.md) and [App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md).

Read-only survey made 2026-12-05 of `E:\Workspace\ProductDevelopmentTools\{KathaSutra,Vani,Naradasutra}`. Nothing in those repositories was changed. Counts are from directory listings, not from parsing every file; `port.inventory` will produce the exact per-asset table.

**Order decided by the owner: KathaSutra first** (most knowledge, easiest for the owner to test and verify), then Naradasutra and Vani.

## Finding 1: three kinds of assets, not one

| Kind | What it is | Ported as employees? |
|---|---|---|
| Creative production assets | Agent skills with a persona, step managers, workers, evaluators, reviewers, feedback editors, judges, task prompts, rubrics | Yes |
| Genre and craft knowledge | Genre packs, knowledge notes, craft standards, direction documents | Yes, as genre packs and employee knowledge |
| Software-development skills | OpenSpec, TDD, git, code review, React, TypeScript, testing, security, C4, ADRs, CrewAI/Amsha design | No. They are tooling for building the apps, not studio roles. They stay where they are |

The third kind is large (Vani: about 30 of 60 shared skills plus all of `frontend`, `backend`, `qa`; KathaSutra and Naradasutra: most of their `skills/` folder). Discarding them would break development in those repositories, so the mapping gets a disposition `dev-tooling` (left untouched, not ported) next to `discard` (spec and contract updated).

## Finding 2: KathaSutra already has the studio shape

### A. Agent skill files: `data/kit/agent/skills/<area>/<step>.md`
About 151 markdown files with front matter (`name`, `description`, `area`, `step`, `tools`) and a **Persona** section (Role, Goal, Backstory). Each area follows manager, worker, evaluate, review, feedback, fix.

| Area | Files | Notes |
|---|---|---|
| story | 20 | assignments, idea, plot, characters, settings, crimes, chapters, chapter-detail, events: each a manager and a worker, plus evaluate, feedback, fix. **First slice.** |
| bible | 6 | manager, generate, evaluate, review, feedback, fix |
| improve | 6 | same pattern |
| knowledge | 8 | manager, generate, gaps, validate, evaluate, review, feedback, fix |
| comic | 12 | scenes, script, pages managers and workers |
| film | 14 | plan, treatment, screenplay, shots managers and workers |
| audio | 56 | scene and song pipelines (split, line turns, SFX, BGM, ambience, mix, lyrics, vocal) each with evaluate |
| market, research | 18, 11 | Duplicates of Naradasutra's (market and research moved there); **Naradasutra is the owner of these** |

### B. Crews: `data/crews/short_film/5_minute/`
CrewAI-style agent, task and skill files, one agent per task.

| Group | Agents and tasks | Skills (SKILL.md) |
|---|---|---|
| story/idea/feedback | 4 agents, 4 tasks (concept, crime-conflict, ending, cast-places) | 7 |
| story/plot/feedback | 5 agents, 5 tasks (crime, people, places, beats, ending) | 9 |
| bible/feedback | 4 agents, 4 tasks (cast, relationships, locations, geography) | 2 |
| judging | 4 agents, 4 tasks (interrogator, respondent, scorer, weakness finder) | none |
| judging/judges | 14 JSON rubrics (idea 7, characters, character detail, plot, settings, setting detail) | none |

Agent files already hold `role`, `goal`, `backstory`, `skills`, `max_iter`. Task files already hold a name, description with numbered steps, inputs (`context`, `current`, `findings`, `memory`) and an expected output schema: close to the planned atomic task template. Skills such as `json-only-output`, `memory-use` and `minimal-fix` repeat across groups and are the natural shared skills.

### C. Genre and craft knowledge
- `data/kit/genres/{action-crime-thriller, psychological-thriller}` (pack, direction, evaluations, stages, analysis) and `data/kit/knowledge/<genre>/...`: genre packs. The same tree exists in Naradasutra (`kit/genres`, `kit/knowledge`): see open question 1.
- `data/crews/short_film/knowledge/*.md` (9 notes): crew knowledge.
- `data/kit/writing/workflows.yaml`, `evaluations/` (38), `analysis/` (29), `adaptation/story_rubrics`: step prompts and review rubrics, source for role rubrics and task templates.
- Skills folder (creative): `story-craft`, `story-evaluation`, `story-grill`, `poetry-craft`: shared skills.
- Skills folder (dev tooling, not ported): openspec-*, test-driven-development, code-reviewer, python-engineering, crewai-development, amsha-crew-design, crew-design-review, flow-state-design, mcp-server-development, agent-skill-authoring, agent-context-and-memory, planning-and-task-breakdown, architecture and ADR skills, gherkin, c4, neat-freak, okf-knowledge, ponytail, story-truth-mcp (judged at mapping time).

## Finding 3: Naradasutra

`backend/src/naradasutra/kit/agent/skills/{market,research}` (18 + 11 files) with Role, Goal, Backstory personas; `market-workflow.yaml` defines four roles (manager, researcher, creator, reviewer) and stages (research, synthesis, direction, pitches, brief) with expected output, allowed scope and steps; `workflow_stages.yaml` lists KathaSutra step ids; `kit/direction/skills` (8); `kit/genres` (packs for psychological thriller and action crime thriller). These are creative-direction and market roles and map one to one onto a Naradasutra division.

## Finding 4: Vani

- `skills/shared` has 60 skills. About 29 are audio production skills and map to roles: audio (analysis, asset management, batch orchestration, mastering, mixing, model selection, production planning, production quality, timeline sync, voice production), character-voice-design, cinematic (music direction, sound design, spatial audio), dialogue (generation, post-processing, quality assurance), emotional-dialogue-direction, environmental-ambience, foley-design, music (generation, cue editing, quality assurance), sfx (layering, prompt engineering, quality assurance), voice (candidate generation, reference evaluation). `ffmpeg`, `audiocpp-integration` and `clarification-management` are tool or ambiguous, decided with the owner. The rest of `shared`, and all of `frontend`, `backend`, `qa`, are dev tooling.
- Vani's skills have no persona (name, description, scope only), so role, goal and backstory are written new during porting.
- Vani's tasks are code and documents, not task files: `backend/src/vani/job_graph.py` validates declarative dialogue job graphs (one operation type, `dialogue`, with `depends_on`), `dialogue_queue.py`, `execution_service.py`, plus `docs/features/*` and `docs/requirements/audio-production/*`. Task templates for Vani are derived from the feature documents, not read from task files.

## First slice: KathaSutra plot division (psychological thriller)

Idea, plot, characters, settings, crimes, chapters, chapter detail, events: the `story` area plus the idea, plot and bible crews and judges. This matches the owner's original example (pitch, setting, character bible, plot structure, chapter layout, events, with a lead per stage, specialists under them, and final reviewers).

Draft mapping rules for the slice (the owner confirms in `port_map`):
- `story/*-manager` becomes a lead role; `story/*-worker` a specialist role; `story/assignments-manager` the plot product owner; `story/evaluate`, `review` and `fix` the reviewer and editor roles of each lead's team.
- Each crews feedback agent (for example Crime Plausibility Editor) becomes a specialist role with its task as a task template.
- Judging agents (interrogator, respondent, scorer, weakness finder) become review specialists; the 14 judge rubrics become role review rubrics.
- Repeated crew skills become shared skills; `story-craft`, `story-evaluation` and `story-grill` become shared skills.
- Everything in `market` and `research` stays with Naradasutra.

## Open questions

1. The genre packs and knowledge exist in both KathaSutra `data/kit/` and Naradasutra `kit/`. Which is the source of truth for the studio? Naradasutra's change says it owns creative direction and market; the writing steps still read KathaSutra's. Needs the owner's decision before packs are registered.
2. Vani's `ffmpeg`, `audiocpp-integration` and `clarification-management`: tool, creative or dev?
3. KathaSutra story skills reference tools (`stepContext`, `draftAdd`, ...) of KathaSutra's own CLI. Ported task templates keep those references as `tools`; a runner change decides how a local model is given them.
