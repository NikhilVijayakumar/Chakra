# Change Proposal: karma-virtual-studio

> **Revised 2026-12-05 (owner decision): each app owns its studio.** Chakra is the engine: it provides the `chakra studio ...` commands and keeps no
> studio user interface. Every app (KathaSutra, ChitraKathaSutra, Vani, NaradaSutra) owns its own employees, divisions and workflows and draws its own
> screens, calling the commands through the Chakra bridge; Chakra adds the calling app to every request and a command may only touch that app's data.
> KathaSutra's divisions are one per medium and genre (plot, comics, film, novel, game, each in its genres). Market and creative decisions belong to
> NaradaSutra, not KathaSutra. The Chakra shell's Studio tab was removed. Section 5 below and the studio-views spec describe what an app's screens
> must offer, not a Chakra screen.


## 1. Problem and Motivation

### Current Situation
Karma's apps (KathaSutra, ChitraKathaSutra, Vani, NaradaSutra) produce a creative product through agents, skills and tasks, but the owner has no view of, or control over, the workflow: the agents are generic, tasks are large, and nothing shows who does what, who reviews whom, or what happened while the owner was away. Chakra's project management (projects, sprints, backlog, archive, time log) is built for real people and keeps everything in Google Sheets and Drive (see [Project workspaces](../../../../knowledge/concepts/project-workspaces.md) and [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md)). The only spreadsheet client is `GoogleSheets`; creating a project needs a connected Google account.

### Problem
The owner wants to run Karma like a studio of named virtual employees (owner, leads, specialists) with persistent identity, a place in a hierarchy, their own knowledge and shared skills, doing small tasks that a local model in LM Studio can finish unattended, with every artifact versioned and every result reviewed by a lead, then by an advanced agent, then by the owner. Today there is no data model for employees, teams or genre-specific departments, no way to run Chakra's project management locally with those employees, and no view of the workforce.

### Evidence
- `backend/src/chakra_backend/sheets.py` defines a `SheetsClient` protocol of seven methods with `GoogleSheets` as its only implementation; `sync.py` and `projects.py` use only that protocol (verified by reading both files).
- `projects.create` calls `ctx.drive.require()` and creates a Drive folder and spreadsheet; project members must be rows of the `employees` content, which holds real people with logins.
- `contents.json` has one master spreadsheet (`spreadsheet_id` setting); `sync.run` raises `config_missing` without it.
- Assumption (owner stated, not verified here): existing agents, skills and tasks live in the Karma apps' repositories (each has a `skills` folder per the repo layout notes); this change's inventory step reads them.

## 2. Desired Outcome

A virtual studio foundation that stores all of its data locally, models the workforce, and lets Chakra run its existing project-management methodology with virtual employees as the members, without Google.

### Goals
- [ ] Spreadsheet data of the studio lives in local `.xlsx` files inside Karma's shared data folder; nothing in the studio flow contacts Google.
- [ ] Role templates and genre packs generate a division of named employees with a reporting hierarchy.
- [ ] A studio project is created from a division's employees, using the same tabs and rules as a company project, plus execution-ready task fields.
- [ ] Artifacts are versioned with a recorded reason for each change.
- [ ] The owner sees the hierarchy and each employee's profile in Chakra.

### Success Criteria
- [ ] With no Google account or service account configured, the owner can create a division, create a studio project from it, add tasks, and see them after restarting Chakra.
- [ ] Company projects and sync behave exactly as before.
- [ ] A task row carries every field needed for a later local-model run (objective, inputs, output schema, acceptance, validation, runtime eligibility, reviewer, retry limit).

## 3. Scope

### In Scope
- A local spreadsheet client behind the existing `SheetsClient` protocol and per-content store selection (`local` or Google).
- Registry contents for role templates, task templates, genre packs, divisions and virtual employees (kept separate from the real `employees` content).
- Division creation from templates: names, reporting lines, goals, backstories filled from templates, portrait fields (path, seed, prompt) reserved.
- Studio projects: members are virtual employees; tabs as in company projects plus work-log and review tabs; no Drive.
- Artifact versioning with a change reason (a Git repository per studio project).
- `chakra studio ...` commands, scoped per calling app. The apps draw the screens (organization chart, employee profile); Chakra has no studio UI.
- Each role template and employee belongs to one Karma app and one section of that app.
- Porting: the existing agents, skills and tasks of the Karma apps are replaced by virtual employees. What maps to a role is ported as a role template with its task templates; skills stay one shared library, referenced by id; genre knowledge becomes genre packs; software-development skills (OpenSpec, TDD, git, review and so on) stay in their repositories untouched as `dev-tooling`; everything else is discarded and listed with the reason. The owner reviews the mapping before it is applied. KathaSutra is ported first (see [inventory](inventory.md)), then Naradasutra and Vani.
- Actor rule: a virtual employee is the actor of its own work (work-log rows, task output and status), within limits set in the specs.

### Out of Scope
Each of these is a follow-up change, listed so this one stays one logical change:
- `karma-studio-lmstudio-runner`: executing atomic tasks on LM Studio, the sequential queue, checkpoints, unattended runs and the overnight report.
- `karma-studio-benchmark`: comparing local models per task and writing the task-to-model eligibility map.
- `karma-studio-portraits`: batch portrait generation (ComfyUI, Juggernaut XL) writing into the reserved fields.
- `karma-studio-review`: lead, advanced-agent and owner review flows over the same data.
- Rewriting the ported tasks into smaller atomic steps for local models (porting keeps each task as is, marked for decomposition; the benchmark change drives the decomposition).
- Moving the company projects or any existing data off Google.

### Constraints
- Local only for studio data; per-machine paths come from the data folder in the app registry, never hardcoded (see [App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md)).
- Windows is the primary platform; an open workbook locks the file there.
- One process per CLI call and the JSON envelope contract stay ([Chakra CLI contract](../../../../backend/knowledge/concepts/cli-contract.md)).
- The skills library is shared: employees reference skills, they do not copy them.

## 4. Stakeholders and Impact

- **Primary stakeholder:** the owner, who is also the only human reviewer.
- **Affected components:** backend (store selection, `sheets.py`, `sync.py`, `projects.py`, new `studio.py`, `contents.json`, `commands.py`), each app's own frontend (screens over the commands); Chakra's shell has no studio screen.
- **Dependencies:** `openpyxl` (new backend dependency; present in the development environment); Git on the PATH for artifact versioning; the app registry's data folder.
- **Compatibility:** apiVersion and every existing command unchanged; new commands only.

## 5. Proposed Direction

Add a local `.xlsx` implementation of the existing spreadsheet protocol and let each content (and each project) name its store. Reuse the project-management code by giving it a workspace definition (which contents hold projects, members and employees; whether Drive is used; extra tab columns) instead of writing a second project manager. Model the workforce as templates plus data, so adding a genre means adding a pack, not code. Alternatives considered:
- *Plain SQLite or OKF files only, no Excel.* Simpler, but the owner asked for Excel as the human-visible, editable copy, and the existing sync code already treats the sheet as the shared medium.
- *A second project manager for the studio.* Rejected: duplicates about 800 lines and diverges from the Dharma methodology the owner wants to keep.

## 6. Requirements Overview

| ID | Requirement | Expected Outcome | Priority |
|---|---|---|---|
| REQ-001 | Local `.xlsx` store behind the spreadsheet protocol | Studio sync reads and writes local files | Must |
| REQ-002 | Studio works with no Google configuration | No `config_missing` or sign-in prompt for studio commands | Must |
| REQ-003 | Role templates, task templates, genre packs | Data defines roles and tasks; a genre is a pack | Must |
| REQ-004 | Division creation generates named employees with a hierarchy | Each employee has a lead; owner of the division is the root | Must |
| REQ-005 | Virtual employees separate from real employees | No virtual person can log in or appear in attendance | Must |
| REQ-006 | Studio projects from a division | Same tabs and rules as company projects, local only | Must |
| REQ-007 | Execution-ready task fields | A later runner needs no schema change | Must |
| REQ-008 | Versioned artifacts with reasons | History shows what changed and why | Must |
| REQ-009 | Organization chart and employee profile views | Owner sees hierarchy, goal, backstory, skills, assignments | Should |
| REQ-010 | Locked-workbook tolerance | A write to an open workbook fails safely and retries later | Must |
| REQ-011 | Employee belongs to an app and a section of it | Org chart and queries filter by app and section | Must |
| REQ-012 | Port existing agents, skills and tasks as employees | Mapped assets become role and task templates; the rest is discarded with reasons | Must |
| REQ-013 | Virtual employee as actor with limits | An employee records its own work and cannot approve it | Must |

## 7. Risks and Open Questions

### Risks
| Risk | Impact | Mitigation or Investigation |
|---|---|---|
| Excel holds the workbook open | A write fails; unattended runs stall | Cache stays the live store; failed push keeps rows dirty and is reported; retry on next sync |
| Cell size limit (32,767 characters) | Long artifacts do not fit in a cell | Artifacts are files, rows hold paths and short fields only |
| Refactoring `projects.py` regresses company projects | Existing users affected | Existing project tests run unchanged before and after the refactor |
| Name pool exhausted or duplicated | Confusing org chart | Names unique within the studio; command fails clearly when the pool is empty |
| Backstory text is generic when template-filled | Profiles feel samey | Backstory is editable; richer generation is a later improvement |

### Assumptions
- Local models run with 40k context as the owner tested; this change does not depend on it.
- One studio per machine, one active IP project at a time.

### Decisions taken (owner, 2026-12-05)
- Employees are mapped to an app and a section of the app; the acting identity of a run is the virtual employee doing the work.
- One employee per genre division (not one persistent employee across genres).
- Porting is part of this change; assets that map to a role are ported, the rest discarded. Skills remain shared.

### Open Questions
- [x] Where are the existing agents, skills and tasks, and in what format? Answered by `inventory.md` (KathaSutra, Naradasutra, Vani surveyed; ChitraKathaSutra not yet).
- [ ] Genre packs and knowledge exist in both KathaSutra `data/kit/` and Naradasutra `kit/`: which is the source of truth for the studio? (`inventory.md`, question 1)
- [ ] Do the ported skills move into one shared library folder owned by Chakra's studio, or stay in each app's skills folder and are referenced there? Decide at the inventory step with the real layout in view.

## 8. Acceptance Summary

- [ ] All spec scenarios under `specs/` pass.
- [ ] Existing backend tests pass unchanged.
- [ ] A studio project can be created and used offline with no Google settings present.
- [ ] Every existing agent, skill and task of the inventoried apps is either ported to a role or listed as discarded with a reason.

## 9. Traceability

- **OpenSpec Change ID:** `karma-virtual-studio`
- **Proposed branch:** `feature/karma-virtual-studio-local-workforce`
- **Related existing specifications:** `planning/openspec/changes/projects-sprints-and-timelog`, `planning/openspec/changes/karma-shared-data-and-app-registry`
- **Related ADRs:** `adr.md` in this change
- **Knowledge cited:** [App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md), [Project workspaces](../../../../knowledge/concepts/project-workspaces.md), [Write path](../../../../backend/knowledge/concepts/write-path.md), [Chakra UI library surface](../../../../frontend/knowledge/concepts/library-surface.md)

## 10. Readiness Review

- [x] Problem and motivation are clear.
- [x] Goals and success criteria are observable.
- [x] Scope and non-goals are explicit.
- [x] Dependencies and constraints are identified.
- [x] Assumptions and open questions are visible.
- [x] Consistent with existing specifications.

**Status:** Ready for specification and design
