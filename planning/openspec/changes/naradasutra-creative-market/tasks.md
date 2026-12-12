# Implementation Tasks: naradasutra-creative-market

- **Status:** 1.1, 1.2, 1.3a, 1.3a2 done; 1.3 in progress

## 1. Backend
- [x] 1.1 Naradasutra CLI skeleton (`backend/`: adhara-sutra application, `meta version|status`, data folder from `NARADASUTRA_HOME` or `CHAKRA_COMMON_DATA/naradasutra`, 5 tests pass), uncommitted in the Naradasutra repo
- [ ] 1.1b `scripts/chakra-build.py` for the app (frozen CLI + manifest `cli`), added to `variants/karma/apps.json` in place of the placeholder only once there is a UI
- [x] 1.2 Copied `genres`, `direction`, `brief`, `creative`, `stepversions` (+ `storeio` for the few helpers from drafts and docstore) and the kit (`direction/`, genre packs' `pack.yaml` and `direction/`, 2.6 MB); commands `creative`, `direction`, `brief` (JSON requests); golden test against KathaSutra's own CLI: layers, compose per genre and release, skills, axes, brief defaults identical (32). `genres.py` still carries story-side functions (plots, rules); trim in 1.3 once the market code is in
- [x] 1.3a Knowledge notes, read side: `knowledge.py` trimmed of plot and per-project parts, 174 notes (shared, craft, genre packs) in the kit, step ids from `kit/workflow_stages.yaml` (snapshot, workflow order kept because badges follow it), commands `knowledge list|show|catalog|check`; golden test: catalog with badges and every note body identical to KathaSutra's
- [x] 1.3a2 Notes, write side: `notes.py` (the `note` kind of KathaSutra's assets: propose, activate, rollback, reject, history under `kit-versions`, active edits under `kit-edits`, both in the data folder), commands `note list|show|propose|activate|rollback|reject`; a new note must say where and how it is used; 4 tests
- [ ] 1.3a3 `marketcontext.knowledge_fit` (needs the market modules); KathaSutra's prompt notes (`prompt_block`, project notes) switch to a reader of the common data; Naradasutra data in the common folder is read by KathaSutra only after the reader exists
- [x] 1.3 Market modules: `market`, `marketproject`, `marketcontext`, `domainprompts`, `domainreports`, `marketplan`, `marketwork`, `ipstrategy`, `pitchopts`, `marketrelease` in Naradasutra with their tests (276 pass, the rest xfail and listed in `tests/known_stale.txt`). Commands: `market list|show|prompt|add|recommend|context|project-*|domain-*|synthesis-prompt|pitch-add|pitch-sets|pitch-read`, `market-work board|show|prompt|source|assign|deliver|review|block|save-plan|plan-report|enable-plan|flag-genre|genre-workspace|publications|channels|pitch-intake|ask|*-set|ip-*|start-from-genre|pitch-research-*`. Story-side seams: `storyview` provider (approved plot version and summary, read-only, KathaSutra supplies it, 1.3c), `pitchopts.prepare_pick` + `record_pick` replace the pick that started a plot (KathaSutra starts the plot between the two). Market and research skills copied into the kit with the MCP tool names replaced by CLI commands. Open: the `stepworkspace` test waits for the step workspace module
- [~] 1.3b Genre research with freshness: done, `refresh_due` on every research and `market due` (missing, stale, soon, fresh per genre and release type). Left: notes output (research recommendations proposed as notes through `note propose`)
- [x] 1.3d `feedback add|list|show|close` (copied module; the skills call it)
- [x] 1.3c Project research for every product: `storyreader` (read only, KathaSutra's files in `<shared>/kathasutra`: plot documents and the comics/films/games/audio/novels folders of a plot; `KATHASUTRA_DATA` overrides) is now the default provider of `storyview`; `projectresearch` (target plot, comic, film-2d/3d, game-2d/3d, audio, novel; areas = story domains for the plot, workflow steps for a product) with the owner's comment in the prompt, a reply of findings, sources, gaps, implications and `SUGGEST` lines (area, kind adapt|knowledge, change, reason, example), a hard-limit check that stores a breaking suggestion as `blocked`, the owner's answer per suggestion (adopted, rejected, open) and the list of adopted ones. Commands `market project-research-prompt|add|list|show|decide|adopted`. 295 tests pass. Left: knowledge suggestions turned into new notes (needs a note-create path), KathaSutra reading `project-research-adopted` (3.x)
- [x] 1.4 dropped: Naradasutra owns the creative and market data and starts from the kit's sample data (owner decision 2026-12-13), no import from KathaSutra
## 2. UI
- [~] 2.1 Creative direction tab in Naradasutra (layers, direction choices, skills; new version and lock). Left: layer documents, export, brief
- [~] 2.2 Market research tab (due by genre and release, prompt, saved replies, add reply). Left: market projects, domain research, IP strategy, pitches, release workspace (tuned later)
- [ ] 2.3 Replace the placeholder tile in `variants/karma/apps.json`
## 3. KathaSutra
- [ ] 3.1 `creativeview` read-only reader and golden test; the 18 callers switched
- [ ] 3.2 Remove the two screens, commands and the market terminal scope; tests green

## 4. Remove MCP from KathaSutra (owner decision: agents use the CLI only)
- [ ] 4.1 KathaSutra sessions stop writing `.mcp.json`, `opencode.json`, `.gemini/settings.json`, `.codex/config.toml`; step prompts and skills name CLI commands instead of tools (`ui/src/main/agent/session.ts`, `ui/src/main/mcp/*`: 187 tools in `tools.ts`, each backed by a CLI command)
- [ ] 4.2 Delete `ui/src/main/mcp` and its tests; ChitraKathaSutra's terminal stops passing `--mcp-config`; Vani has none

## Verification Record
| Check | Result | Notes |
|---|---|---|
| Creative, direction, brief in Naradasutra | pass | 117 pass, 27 expected failures: 26 were ported from KathaSutra where they already fail (release types film became film-2d/film-3d; listed in `tests/known_stale.txt`) and 1 waits for the market modules. Three argparse CLI tests replaced by `test_commands.py`. |
| No MCP: skills list no tools | pass | owner decision: agents work through the CLI from the step's own prompt. `tools:` removed from the 8 skill files and from `creative.skills` output; the MCP-name test replaced by `assert "tools" not in fm`; the golden test strips `tools` (the one intended difference). 117 pass, 27 expected failures. |

## 5. Readiness (go gate)
- [x] 5.1 `insight.decision-save` takes a verdict (go, hold, stop); `insight.readiness` lists, per product division, what is missing (current creative and market decision, platform and channel research) or blocked (hold, stop). Dhi shows it as Products > Ready to build.
- [ ] 5.2 Story apps (KathaSutra etc.) check `insight.readiness` before starting a build (waits for the KathaSutra move, 3.x).
