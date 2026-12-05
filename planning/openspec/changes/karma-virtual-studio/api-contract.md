# Interface and Data Contract: karma-virtual-studio

Interface between the Electron shell (named operations over IPC) and the Python CLI (`chakra studio <command>`). Same rules as the existing contract: one process per call, one JSON request on standard input, one JSON envelope `{ok, data|error, apiVersion}` on standard output, non-zero exit on failure ([Chakra CLI contract](../../../../backend/knowledge/concepts/cli-contract.md)). The apiVersion does not change: only new commands are added. Every command carries the existing `appId` and `actorId` gate fields.

## Operations

All names are `studio.<command>`; the shell exposes one named IPC operation per command and nothing else.

### Workforce

| Command | Input | Output | Errors |
|---|---|---|---|
| `template.add` / `template.update` / `template.list` | role template fields (`name`, `category`, `department`, `level`, `reportsToLevel`, `goalTemplate`, `skillIds[]`, `rubric`) | the template(s) | `validation_failed` (level, duplicate name) |
| `tasktemplate.add` / `.update` / `.list` | `roleTemplateId`, `title`, `objective`, `skillIds[]`, `inputSpec`, `outputSchema`, `acceptance`, `validationRules`, `runtimes[]`, `retryMax`, `reviewerRoleId` | the task template(s) | `validation_failed` (unknown reviewer, unknown runtime) |
| `genre.add` / `genre.update` / `genre.list` | `name`, `description`, `knowledgePath`, `parameters` | the pack(s) | `validation_failed` |
| `division.create` | `name`, `app`, `genrePackId`, `roleTemplateIds[]` | `{divisionId, employees[]}` | `validation_failed` (no lead for a department, names exhausted, missing knowledge folder); all or nothing |
| `division.list` / `division.show` | `divisionId` | division with its employees in hierarchy order | `not_found` |
| `employee.get` / `employee.update` / `employee.retire` | `employeeId`; update: `goal`, `backstory`, `reportsTo` | the employee | `validation_failed` (cycle, retired), `not_found` |

Role templates and employees also carry `app` and `section`; `template.list`, `division.show` and `employee.list` accept `app` and `section` filters. `division.create` rejects a template whose `app` differs from the division's.

Actor limits: `actorId` may be the owner (company employee id) or a virtual employee id. A virtual employee may call only `worklog.add`, `task.update` (status, attempts, output reference) and `artifact.save` for its own tasks; anything else returns `forbidden`.

### Porting

| Command | Input | Output | Errors |
|---|---|---|---|
| `port.inventory` | `app`, `repoPath` | list of `{kind, name, source, description}`; also writes the rows into content `port_map` with empty dispositions (existing rows keep theirs) | `not_found`; repository never modified |
| `port.validate` | `app` | `{complete, missing[]}` | none |
| `port.apply` | `app` | `{roles, tasktemplates, skills, discarded, changed}`; idempotent | `validation_failed` (an asset without disposition, discard without reason); all or nothing |
| `port.report` | `app` | path of the written report and its text | `not_found` if never applied |
| `skill.list` | optional `ids[]` | registered shared skills | none |

The owner edits dispositions in the `port_map` tab of `studio.xlsx` (columns `id`, `app`, `kind`, `name`, `source`, `description`, `disposition`, `target`, `reason`; dispositions `role`, `task-of`, `shared-skill`, `genre-pack`, `dev-tooling`, `discard`; only `discard` needs a reason) or through the UI later.

### Projects and work

| Command | Input | Output | Errors |
|---|---|---|---|
| `project.create` | `name`, `divisionId`, optional `allocation` | `{projectId, workbook, members}` | `validation_failed` (duplicate name) |
| `project.list` / `project.show` | `projectId`, optional `includeInactive` | project, members, sprints | `not_found` |
| `task.add` / `task.update` / `task.list` | `projectId`; task fields; `fromTemplateId` optional; `dependsOn[]` | the task(s) | `validation_failed` (cycle, unknown dependency, retired assignee, field over 30,000 characters), `project_inactive`, `forbidden` |
| `worklog.add` / `worklog.list` | `projectId`, `taskId`, run fields | the row(s) | `validation_failed`; update or delete is refused |
| `review.add` | `projectId`, `taskId` or `artifactPath`, `version`, `verdict`, `notes` | the review and the task's new `reviewStatus` | `forbidden` (not an eligible reviewer), `validation_failed` |
| `artifact.save` | `projectId`, `path` (relative to the project's artifacts folder), `content`, `reason` | `{path, version, commit}` | `validation_failed` (reason missing, path escapes the folder), `git_unavailable` |
| `artifact.history` / `artifact.read` | `projectId`, `path`, optional `version` | list of `{version, reason, at}` / the content | `not_found` |
| `sync` | optional `target` | `{results[], pushed, pendingLeft}` for local contents only | `sheets_unavailable` per content (locked file) |
| `status` | none | data folder, workbook files, dirty counts | none |

Existing project commands (`project.*`, `task.*` without the `studio.` prefix) keep their inputs and outputs unchanged.

## Data and trust boundaries

- **Ownership.** Studio data belongs to the Karma shared data folder, sub-folder `studio` (taken from the app registry). Layout: `studio/studio.xlsx` (contents `role_templates`, `task_templates`, `skills`, `port_map`, `genre_packs`, `divisions`, `virtual_employees`, `studio_projects`, `studio_project_members`), `studio/porting/report-<app>.md`, `names.json (shipped with the backend)` (name list), `studio/employees/<id>/` (portrait and knowledge), `studio/genres/<id>/` (knowledge files), `studio/projects/<id>/project.xlsx` and `studio/projects/<id>/artifacts/` (Git repository).
- **Store field.** A registry content may carry `store: "local"`. A studio project's spreadsheet id is `local:<relative path>`; ids without the prefix go to Google as before.
- **Untrusted input.** `path` values are resolved inside the project's artifacts folder and rejected if they escape it. All text is stored as plain text; every cell is written with the string data type, so text that starts with `=`, `+`, `-` or `@` is never evaluated as a formula. Template text is never executed.
- **Secrets.** None stored. Virtual employees have no credentials and cannot authenticate.
- **Sensitive content.** Artifacts are the owner's creative IP and stay on the machine; no command contacts the network.
- **Migration.** New contents and tabs are created on first use; no existing data is migrated. The cache schema gains tables for the new contents through the existing registry-driven creation.

## Open questions

- Where the shared skills library lives (one Chakra-owned folder or each app's own `skills` folder referenced by path) is decided at the inventory step, tasks 6.2. The `skills` content stores an id, name and source path either way.
- How a virtual employee actor is authenticated beyond running locally: none in this change (local process, no network); the runner change may add a per-run token if needed.
