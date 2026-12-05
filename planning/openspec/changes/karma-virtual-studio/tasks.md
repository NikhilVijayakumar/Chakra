# Tasks: karma-virtual-studio

Follow test-driven development: write the failing test from the named scenario, make it pass, refactor. Branch: `feature/karma-virtual-studio-local-workforce`. Run backend tests from `backend/` (`pytest`). Do not tick a task before its tests have run and passed.

Knowledge: [Project workspaces](../../../../knowledge/concepts/project-workspaces.md), [Write path](../../../../backend/knowledge/concepts/write-path.md), [Chakra UI library surface](../../../../frontend/knowledge/concepts/library-surface.md).

## 1. Local store (local-studio-store)
- [ ] 1.1 Test then implement `LocalSheets`: ensure tab (created / existed), round trip read, update, append, delete. Add `openpyxl` to `pyproject.toml` and the PyInstaller build.
- [ ] 1.2 Test then implement atomic save and `sheets_unavailable` on a locked file (hold the file open in the test); dirty rows stay dirty.
- [ ] 1.3 Test then implement string-typed cells (formula-looking text) and the 30,000 character field limit.
- [ ] 1.4 Test then implement `RoutingSheets` (prefix `local:`), wire it in `cli.py`; Google calls unchanged.
- [ ] 1.5 Registry `store` and `workbook` fields; `sync.run` per-content spreadsheet id; no `config_missing` when only local contents are targeted; test with no Google settings and the company path unchanged.
- [ ] 1.6 Resolve the studio folder from the app registry data folder (no hardcoded path); test with a moved empty data folder.
- [ ] 1.7 Test: no network call during studio commands (patch sockets to fail).

## 2. Workforce (virtual-workforce)
- [ ] 2.1 Add contents `role_templates`, `task_templates`, `genre_packs`, `divisions`, `virtual_employees` to `contents.json` with relations and required fields; verify the cache tables are created and `auth` never reads `virtual_employees`.
- [ ] 2.2 Template commands with validation (level, reviewer exists, runtime names).
- [ ] 2.3 Name list: ship `names.json` (female Indian first and last names, enough for several divisions), loader, uniqueness, exhaustion error.
- [ ] 2.4 Division generator: hierarchy rules, goal and backstory templates, all-or-nothing, missing knowledge folder error.
- [ ] 2.5 Employee get, update (goal, backstory, reports-to with cycle check), retire; retired excluded from assignment.
- [ ] 2.6 Reserved portrait fields accepted empty.
- [ ] 2.7 `app` and `section` on role templates and employees; filters; division app mismatch error; one employee per division scenario.
- [ ] 2.8 Actor limits: virtual employee own-task rule, no self review, owner unrestricted (tests per scenario in `virtual-workforce`).

## 3. Studio projects (studio-projects)
- [ ] 3.1 Baseline: run the existing project tests and record they pass.
- [ ] 3.2 Introduce `Space` in `projects.py` with `COMPANY` defaults; existing tests must stay green unchanged.
- [ ] 3.3 `STUDIO` space: contents `studio_projects` and `studio_project_members`, no Drive, no index mirror, extra backlog columns, tabs `WorkLog` and `Reviews`.
- [ ] 3.4 `studio.project.create` from a division (members and roles from templates, retired excluded, duplicate name error, local workbook with all tabs).
- [ ] 3.5 Execution-ready task fields; create from template; dependency existence and cycle checks.
- [ ] 3.6 Status versus review status; approved-artifact listing excludes unreviewed done tasks.
- [ ] 3.7 Append-only work log.
- [ ] 3.8 Review records and eligibility (`forbidden`).
- [ ] 3.9 Artifact save, history, read via Git (reason required, path containment, `git_unavailable`).
- [ ] 3.10 Locked project workbook keeps rows dirty and syncs later.

## 4. Commands (api-contract)
- [ ] 4.1 `studio` group in `commands.py` for every command in `api-contract.md`, with the existing gate fields.
- [ ] 4.2 Contract tests: envelope shape, error codes, unknown command.
- [ ] 4.3 `studio.status` and `studio.sync` (local contents only).

## 5. App-owned studio (studio-views, revised)
- [x] 5.1 Remove the Chakra shell's Studio tab, panel, hook and texts (done 2026-12-05).
- [ ] 5.2 Bridge: `studio.*` operations are app scoped (main adds the app and the signed-in employee); a command may only read or change data whose `app` is the calling app (tests: another app's division, employee, project and workflow are `not_found`).
- [ ] 5.3 Complete the operation list the apps need (divisions, employees, projects, tasks, work log, workflows, `taskRun`).
- [ ] 5.4 Per-app screens (organization chart, employee profile, task run) are built in each app, KathaSutra first, one division per medium and genre.

## 6. Porting (asset-porting)
- [x] 6.1 Survey, read only, of KathaSutra, Naradasutra and Vani: locations, formats and counts are recorded in `inventory.md` (done 2026-12-05). Still to do inside this task: settle the exact file patterns `port.inventory` uses (agent skill markdown with a Persona section, crews agent, task and skill yaml and SKILL.md, judge JSON).
- [ ] 6.2 Decide the shared skills location (open question in the proposal) and record it in `design.md` and `api-contract.md`.
- [ ] 6.3 Contents `skills` and `port_map`; test then implement `port.inventory` on a fixture repository (read only, repository unchanged, unreadable path error).
- [ ] 6.4 Test then implement `port.validate` and `port.apply` (incomplete mapping, discard reason, all or nothing, idempotent re-apply, one skill shared by two roles, `needs_decomposition` flag).
- [ ] 6.5 `port.report` and the report file; every asset appears exactly once.
- [ ] 6.6 Run the inventory on KathaSutra first, starting with the plot slice (`story` area, idea, plot and bible crews, judges). Hand the mapping to the owner for dispositions, apply, review the report with the owner, then run the plot division end to end as the first real test.
- [ ] 6.7 Repeat 6.6 for the rest of KathaSutra (bible, improve, knowledge, comic, film, audio), then Naradasutra, then Vani, then ChitraKathaSutra (not yet surveyed).

## 7. Verification and documentation
- [ ] 7.1 Run the full backend test suite and the frontend tests; record results, including skipped.
- [ ] 7.2 Build the executable and confirm `openpyxl` is bundled; run a studio flow on Windows with no Google settings.
- [ ] 7.3 Add concepts to the OKF bundles (common: virtual studio; backend: local studio store and the ADR as a decision; frontend: Studio view); run `python scripts/verify_knowledge.py` on each bundle and `verify_knowledge_references.py` on this change's files.
- [ ] 7.4 Run `graphify update .` after code changes.
- [ ] 7.5 Code review of the diff (`/code-review`), fix findings.

## Completion criteria
All scenarios in `specs/` covered by passing tests; existing backend tests pass unchanged; a studio project works with no Google configuration; knowledge bundles validate.
