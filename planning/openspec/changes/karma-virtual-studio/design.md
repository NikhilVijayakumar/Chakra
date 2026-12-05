# Design: karma-virtual-studio

> **Revised 2026-12-05 (owner decision): each app owns its studio.** Chakra is the engine: it provides the `chakra studio ...` commands and keeps no
> studio user interface. Every app (KathaSutra, ChitraKathaSutra, Vani, NaradaSutra) owns its own employees, divisions and workflows and draws its own
> screens, calling the commands through the Chakra bridge; Chakra adds the calling app to every request and a command may only touch that app's data.
> KathaSutra's divisions are one per medium and genre (plot, comics, film, novel, game, each in its genres). Market and creative decisions belong to
> NaradaSutra, not KathaSutra. The Chakra shell's Studio tab was removed. Section 5 below and the studio-views spec describe what an app's screens
> must offer, not a Chakra screen.


## 1. Overview

### Purpose
Add a local, Excel-backed virtual studio to Chakra by extending what exists: the spreadsheet protocol, the registry-driven contents and cache, and the project-management code.

### Scope
Backend: local store, registry `store` field, studio contents, `studio.py`, a workspace parameter for `projects.py`, commands. Frontend: none in Chakra; each app draws its own studio screens. Not in scope: model execution, benchmarks, portrait generation, review flows (see proposal).

### Design Principles
- Reuse before writing: no second project manager, no second sync engine.
- Data over code: roles, tasks and genres are rows and files.
- Local files are the source of record for studio data; the SQLite cache is the working copy, as today ([Write path](../../../../backend/knowledge/concepts/write-path.md)).
- Long text lives in files, rows hold references.

## 2. Context and Constraints

### Current State
- `sheets.SheetsClient` protocol (7 methods) with `GoogleSheets` as sole implementation; `cli.py` builds the context with one client.
- `sync.run` takes one `spreadsheet_id` from settings and iterates all registry contents; `_push`, `_merge`, `_replace` use only `ctx.sheets`.
- `projects.py` (806 lines) holds the project rules; tabs `TABS`, `BACKLOG`; projects are rows of master content `projects`, members of `project_members`; people come from `employees`; creation uses `ctx.drive`; `_mirror` writes a project index to Google.
- Knowledge: [Project workspaces](../../../../knowledge/concepts/project-workspaces.md), [App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md), [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md).

### Constraints
- Technical: Windows primary; process per call; PyInstaller build must include `openpyxl`.
- Security and privacy: no network; path containment; formula injection safe.
- Performance: workbooks stay small (hundreds of rows); openpyxl load per call is acceptable; large logs are a later concern.
- Compatibility: company projects and all existing commands unchanged.

### Existing Decisions and Conventions
[CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md) applies. No existing ADR covers a non-Google store; see `adr.md`.

## 3. Requirements and Traceability

| Spec | Design Element | Verification |
|---|---|---|
| local-studio-store: protocol, selection, safe writes | `LocalSheets`, `RoutingSheets`, `store` field, `sync.run` per-content sheet id | Unit tests on `LocalSheets`; sync test with no Google settings |
| virtual-workforce | contents in `contents.json`; `studio.py` division generator | Unit tests with temp data folder |
| studio-projects | `Space` parameter in `projects.py`; extra tabs and columns | Existing project tests unchanged; new studio project tests |
| virtual-workforce: app and section, actor | `app` and `section` columns; actor table in `studio.py` | Unit tests per scenario |
| asset-porting | `porting.py`, `port_map` content, report | Tests over a fixture repository; repository unchanged check |
| studio-views | Studio tab; named IPC operations | Component tests; manual run |

## 4. Architecture and Design

### Architectural Approach
1. **`LocalSheets(root)`** implements `SheetsClient` over `.xlsx`. A spreadsheet id `local:<rel>` maps to `<root>/<rel>`. Each call opens the workbook, performs the operation and saves through a temporary file then `os.replace`; `OSError` or `PermissionError` becomes `ChakraError("sheets_unavailable", "<file> is locked or unwritable")`. Cells are written as strings; text starting with `= + - @` is forced to a string type.
2. **`RoutingSheets(google, local)`** is the object placed in `ctx.sheets`. It picks the client by the id prefix. `service_email()` and Google-only calls delegate to Google. Result: `sync._push/_merge/_replace` and `projects.py` need no change for routing.
3. **Registry `store`.** `contents.json` entries may set `"store": "local"` with a `workbook` (relative path). `sync.run` computes the spreadsheet id per content (`local:<workbook>` or the settings id) and no longer raises `config_missing` unless a Google content is actually in the target set. A new `studio.sync` command targets only local contents.
4. **Studio contents** (all `store: local`, writable, with `id_prefix`): `role_templates` (RT), `task_templates` (TT), `skills` (SK), `port_map`, `genre_packs` (GP), `divisions` (DIV), `virtual_employees` (VE), `studio_projects` (SPRJ), `studio_project_members`. Relations use the existing `relations` mechanism (employee to division and template; template to role). `virtual_employees` is deliberately not `employees`, so `auth` (which reads the content named in `contents.json` `auth.content`) never sees them.
5. **Workspace parameter for projects.** `projects.py` functions take a `Space` (a small dataclass): `{projects_content, members_content, people_content, uses_drive, extra_backlog_columns, extra_tabs}`. `COMPANY` reproduces today's values; `STUDIO` points to the studio contents, `uses_drive=False`, adds the execution columns and tabs `WorkLog` and `Reviews`. Existing entry points call with `COMPANY`; `studio` commands call the same functions with `STUDIO`. `_person`, `create`, `_prepare_tabs`, `_mirror` read from the space instead of module constants. `_mirror` and the Drive index do nothing for studio.
6. **Division generation** (`studio.py`): validate templates (every specialist's department has a lead; exactly one owner), load names from `names.json (shipped with the backend)` excluding used names, build employee rows (goal from `goalTemplate` with `{genre}` and `{role}`; backstory from a fixed template with genre and role), write all rows in one cache transaction (all or nothing), create `studio/employees/<id>/` folders last and remove them on failure.
7. **Artifacts.** Per project `studio/projects/<id>/artifacts/` is a Git repository created at project creation. `artifact.save` validates the path, writes the file, runs `git add` and `git commit -m "<path>: <reason>"` (with the identity set for the repository), and returns the commit. `artifact.history` parses `git log --follow`. Git runs without a shell; arguments are lists.
8. **Porting** (`porting.py`): `port.inventory` walks the app repository read only (agents, `skills` folder, task definitions; the exact patterns come from the inventory step, tasks 6.1) and fills content `port_map` (one row per asset, `disposition` empty). The owner fills dispositions (`role`, `task-of`, `shared-skill`, `discard`) in the workbook. `port.apply` validates completeness, then in one cache transaction creates role templates, task templates (flagged `needs_decomposition`, source recorded) and `skills` rows, keyed by the asset id so a second apply changes nothing, and writes `studio/porting/report-<app>.md`. Source repositories are opened read only and never written.
9. **Actor limits.** `studio.py` checks the actor against a small table (command → allowed for virtual employee when task owner equals actor) before any write. The owner (company employee) is unrestricted. A reviewer may not be the task's own assignee.
10. **App and section.** `role_templates` and `virtual_employees` gain `app` and `section` columns; `division.create` enforces app equality; list commands filter on them. The org chart groups by section.
11. **Frontend.** A Studio tab in the shell like the External apps tab: division list, org chart (CSS tree from reports-to), profile drawer. Named IPC operations map 1:1 to `studio.*` commands; the main process sets the app identity ([Chakra UI library surface](../../../../frontend/knowledge/concepts/library-surface.md)).

### Components and Responsibilities
| Component | Responsibility | Dependencies |
|---|---|---|
| `sheets.py` `LocalSheets`, `RoutingSheets` | Local workbook IO and routing | `openpyxl`, `os` |
| `sync.py` | Per-content spreadsheet id | registry `store` |
| `contents.json` | Studio contents | none |
| `studio.py` | Templates, divisions, employees, tasks, work log, reviews, artifacts | `projects.py`, `writes`, `git` |
| `projects.py` | Project rules over a `Space` | `sheets`, `db` |
| `porting.py` | Inventory, mapping validation, apply, report | `studio.py`, filesystem (read only on sources) |
| `commands.py` | `studio` group dispatch | `studio.py`, `porting.py` |
| App screens (in each app) | Chart, profile, edits | Chakra bridge `studio.*` operations |

### Interfaces and Contracts
See `api-contract.md`.

### Key Workflows
Create division → create project from division (members written to cache, workbook tabs ensured locally) → add tasks from templates (cache) → `studio.sync` pushes dirty rows to workbooks → later changes: runner writes work-log rows; reviewers write review rows and verdicts.

## 5. Data and State Management

- Source of record: workbooks under `studio/`; working copy: SQLite cache tables created by the registry for the new contents; project rows in `project_rows` as today.
- Concurrency: one process per call; two overlapping processes are serialized by the existing SQLite write lock; a workbook replace is atomic.
- Work log is append only (enforced in `studio.py`); `sync` stamp rules are unchanged.
- Recovery: deleting the cache loses only unpushed edits; workbooks are pulled back as today. Git history is independent of the cache.
- Schema evolution: tabs gain missing header columns when ensured, as for company projects.

## 6. Error Handling and Resilience

| Failure Scenario | Expected Behavior | Recovery or Mitigation |
|---|---|---|
| Workbook open in Excel | `sheets_unavailable` naming the file; rows stay dirty | Close Excel; next sync pushes |
| Crash during save | Old or new complete file | Temporary file removed on next open |
| Names exhausted | `validation_failed`, nothing created | Owner adds names |
| Git missing | `git_unavailable`, nothing written | Install Git |
| Division generation fails midway | Cache transaction rolled back; folders removed | Re-run |
| Corrupt workbook | `sheets_unavailable` with the file; no overwrite | Restore from backup; cache still holds rows |

## 7. Security and Privacy

No network. Paths contained to the artifacts folder (resolve then check prefix). Formula injection avoided by string-typed cells. No credentials introduced; virtual employees cannot sign in. Logs never include artifact contents.

## 8. Quality Attributes

| Attribute | Constraint | Design Response | Verification |
|---|---|---|---|
| Reliability | Locked file must not lose data | Dirty flag plus atomic replace | Locked-file test |
| Compatibility | Company flow unchanged | Default `Space` = today; routing by prefix | Existing tests |
| Maintainability | No duplicated project code | `Space` parameter | Review of diff size in `projects.py` |

## 9. Testing and Verification Strategy

### Behavioral Verification
Every scenario in `specs/` has at least one test, listed in `tasks.md`.

### Test Strategy
- Unit: `LocalSheets` (round trip, ensure tab, locked file via a held handle, injection), division generator, cycle and dependency checks, path containment.
- Integration: `studio.sync` with no Google settings; studio project create with the real cache in a temp folder; company project tests unchanged.
- Contract: command envelopes against `api-contract.md`.
- UI: component tests for the chart (hierarchy, missing portrait, retired) and profile.

### Testability
Context factory already injects `sheets`; tests inject `RoutingSheets(fake_google, LocalSheets(tmp))`. Data folder is a temp dir.

### Verification Evidence
Test run output; build of the executable including `openpyxl`; a manual run on Windows with no Google settings.

## 10. Implementation and Migration Considerations

Order: store and routing → registry `store` and sync → contents and division generator → `Space` refactor with existing tests green → studio project features → artifacts → commands → UI. The `Space` refactor is the riskiest step and is done with the existing project tests as the safety net before any studio code uses it. Add `openpyxl` to `pyproject.toml` and the PyInstaller spec.
