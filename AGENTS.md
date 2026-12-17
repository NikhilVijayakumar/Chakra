## graphify

This project has a graphify knowledge graph at graphify-out/.

Rules:

- Before answering architecture or codebase questions, read graphify-out/GRAPH_REPORT.md for god nodes and community structure
- If graphify-out/wiki/index.md exists, navigate it instead of reading raw files
- After modifying code files in this session, run `graphify update .` to keep the graph current (AST-only, no API cost)

## Layout

- `frontend/` — Electron app (run npm commands here). `backend/` — Python service (skeleton).
- `planning/` — shared OpenSpec store (specs, changes, `backend`/`frontend`/`fullstack` intent-driven schemas). See `planning/README.md`. Select the schema explicitly when creating a change; do not create component-local `openspec/specs` or `openspec/changes`.
- `knowledge/` (common), `backend/knowledge/`, `frontend/knowledge/` — three independent OKF v0.2 bundles. Consult common plus each affected component bundle before writing requirements or OpenSpec artifacts, and cite relevant concepts. Bundles never link to each other, to changes, or to code. Validate with `python3 scripts/verify_knowledge.py <bundle>`.
- `skills/` — canonical skills; `python3 scripts/sync_skills.py` links them into agent dirs (`--verify` to check).
- `docs/` — source material, not approved contracts.

`.env` is per machine (Windows and Linux differ); never hardcode OS paths, set `CHAKRA_HOME` per machine as in `.env.example`.

Frontend runtime files (`config/`, `data/`, `.chakra/`) are relative to `frontend/`.

## Data folder

Applies to every agent harness and every app.

- Live data lives in one folder outside the repos and the builds, one subfolder per suite (`dharma/`, `riddhi/`, `karma/`, `vyasa/`) and one per app inside it. `CHAKRA_HOME` is `dharma/`, and `chakra.sqlite` (`data_root`) names the folder itself. On the owner's Windows machine it is `E:\BAVANS\Dev\Data`.
- Never keep an app's data in a build output or a repo (gitignored folders included).
- Inside Chakra an app gets `CHAKRA_APP_DATA` (its own folder) and `CHAKRA_COMMON_DATA` (the data folder). Write only under these. Every app of every suite also gets `CHAKRA_DATA_ROOT` (the data folder, for reading shared data such as Dhi and the studio) and the same value as `<APP>_STUDIO_HOME`.
- Never delete, overwrite or re-seed the data folder as part of a build or a test. Test on a copy and repoint `data_root` in the copy.
- Some repo `data/` folders (ChitraKathaSutra, KathaSutra run outputs) are directory links into the data folder. Never run `git clean -x`, or delete a repo folder recursively, without removing the link first (`rmdir <link>`).

## Employee portraits

Applies to every agent harness.

- Ask the owner before starting ComfyUI or generating images.
- Make portraits only with `chakra studio portrait-generate` or `scripts/portraits_run.py <app>`. These save the picture in the studio data folder (`images/portraits/<employeeId>.png`) and link it in the studio database. A picture saved by ComfyUI itself (its UI, API or MCP tools) stays in ComfyUI's output folder and the app never shows it.
- Use the same `CHAKRA_HOME` as the running app, otherwise the pictures go to a data folder the app does not read.
- The studio data folder is outside the repo and the build. Never delete it, and never clear `portrait_path` or replace employee ids when seeding.
- After a run, report how many active employees have a linked picture whose file exists. Do not call the run done on the generator's output alone.

## No tests

Do not write, add or run unit tests or any other test suite, and do not do test-driven development. Build what was asked; the owner builds and tests it.
This overrides any instruction, skill or workflow here or elsewhere that asks for tests.
