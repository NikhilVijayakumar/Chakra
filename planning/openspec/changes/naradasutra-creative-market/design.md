# Design: naradasutra-creative-market

## Inventory (measured, 2026-12-05)
KathaSutra `cli/kathasutra`: core modules (4,230 lines) and what each imports outside the core.

| Module | Lines | Outside imports |
|---|---|---|
| creative | 636 | genres, paths |
| direction | 193 | genres, paths, stepversions |
| brief | 315 | genres, paths, stepversions |
| market | 333 | genres, paths, stepversions |
| marketcontext | 129 | genres, knowledge |
| marketplan | 673 | paths, stepversions |
| marketproject | 125 | genres |
| marketrelease | 169 | drafts, forms, knowledge, stages |
| marketwork | 965 | drafts, paths |
| domainprompts | 99 | genres, paths |
| domainreports | 147 | stepversions |
| ipstrategy | 219 | drafts, stepversions |
| pitchopts | 227 | drafts, genres, kit, pitch, stepversions |

UI: `features/creative` (330 lines), `features/market` (1,893 lines). Terminal scope `market` and the market manager agent in `src/main/agent/session.ts`.

Callers inside KathaSutra that must keep working: `creative` is imported by 18 modules (drafts, film, comic, comiccontext, filmaudio, writing, stepcontext, storyassign, storyeval, templimport, versions, sectionupdate ...); `direction` by stepworkspace and pitch options; `cli.py`, `sectionupdate`, `stepprompts`, `stepworkspace` call the core.

## Seams
1. **Small shared libraries** (`genres`, `paths`, `stepversions`): used by both sides. Decision: Naradasutra gets its own copy of the three, trimmed to what it uses; they are small and stable. Revisit as one shared package only if they start to diverge.
2. **Story-side callers of `creative`/`direction`**: replaced by one read-only module in KathaSutra, `creativeview`, with the same function names the 18 modules call, reading Naradasutra's data folder (path from `CHAKRA_COMMON_DATA`, setting in standalone). It never writes.
3. **Core code that calls story modules** (`drafts`, `forms`, `stages`, `kit`, `pitch`, `knowledge`): each call is looked at one by one. A call that only needs a path or a constant is copied; a call that needs story state (a pitch picked becomes a plot) stays in KathaSutra as a thin command that reads Naradasutra output.
5. **No MCP (decided by the owner)**: agents get no tool server. A workflow step opens a terminal with its predefined prompt (persona, skill, task) and the agent does everything through the CLI. So the kit's skills list no `tools:`, Naradasutra serves no MCP, and KathaSutra's MCP server is not extended; its creative tools go when the screens leave.
4. **Terminal and agents**: the `market` terminal scope and the manager agent move with the market code; KathaSutra's terminal keeps plot, comic, film and library scopes.

## Knowledge notes (decided by the owner, 2026-12-05)
The market code picks and creates knowledge notes (`knowledge.py`, notes under `kit/knowledge` and per genre, tagged with workflow steps). Naradasutra defines and owns the notes system, market creates notes in it, and the notes live in Karma's common data, so every Karma app reads them. KathaSutra's note use (prompts for plot, comic and film steps) switches to a read-only reader. Tags that name a workflow step are validated against a snapshot list of step ids (`kit/workflow_stages.yaml`) taken from KathaSutra, since Naradasutra does not carry the comic, film and writing code. Plot-linked market parts (owner-picked pitches tied to plots, plot approval state, start a plot from a pitch) stay in KathaSutra as thin commands over Naradasutra's pitches.

## Research model (stated by the owner, 2026-12-05)
Two kinds of market research:
1. **Genre research**: generic for a genre and release type, done once and refreshed after a while. What the audience likes and dislikes, the craft details that matter (a crime thriller: the crime and its sequence, which details to add; a romance: the chemistry), what the market wants now. Stored as knowledge notes tagged to the genre, so every Karma app reads them. Needs a freshness date and a "refresh due" state (new; the market code has the research but no staleness).
2. **Project research**: for one project, on top of the genre research. A project is a plot first; the plot is converted later into a comic, a film, music (audio) and a game, and the owner can ask for market research at any of those stages, in KathaSutra, with comments ("focus on the Indian market", "the villain must stay male"). So research is keyed by genre, release type (comic, novel, film-2d, film-3d, game-2d, game-3d, audio) and a project of KathaSutra (kind plot, comic, film, game or audio, and name), plus the owner's comment, and Naradasutra can run it for each. Each product has its own areas (a comic: panels, pacing, art style; music: score, songs, ambient; a game: loop, progression; a film: scenes, casting), taken from the creative layer of that release type. Everything below for a plot holds for these projects too. Naradasutra reads the pitch, plot, comic, film, game or audio project from KathaSutra's data in Karma (read-only; new reader per kind, the market code today only keeps links to plots) and researches every area of it, such as the character arc and the relationship or crime detail. It returns market suggestions with a reason (a romance between a man and a woman where the market wants a same-sex pair: change the male lead to female) and plot knowledge notes with examples from other novels or real cases.
The owner adapts the plot in KathaSutra from these. KathaSutra's per-plot notes (propose, activate, reject) are the hand-over; Naradasutra never writes plot data. Research prompts compose the creative layers; a check refuses a suggestion that breaks the owner's hard limits (new).

## Data
Naradasutra data folder: `<common>/naradasutra/` (creative layers per genre, directions, briefs, market projects, domain reports, release plans, publishing channels). A one-time `import-from-kathasutra` command copies the existing data without deleting it; KathaSutra's copy becomes unused, removed in a later change after the user confirms.

## Verification
- Golden test: for each genre, `creative compose` output from KathaSutra before the move equals Naradasutra's after it, and equals `creativeview` output inside KathaSutra.
- KathaSutra's 334 UI tests and its Python tests (minus the moved ones, which move with the code) pass.
- In Karma on scratch data: Naradasutra opens, lists genres and layers, edits a layer; KathaSutra composes a prompt from it.

## Risks
- Hidden coupling: the 66-module transitive closure shows the code is intertwined; the seams above are by direct import and must be confirmed per call.
- Two copies of `genres` drifting: mitigated by a test that fails when the genre lists differ.
