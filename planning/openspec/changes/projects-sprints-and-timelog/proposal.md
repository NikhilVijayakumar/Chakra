# Change Proposal: projects-sprints-and-timelog

## 1. Problem and motivation
Bavans teams (product owners, developers, artists and others) have no shared place to plan work and log time. Rita covers attendance only. Work is planned and tracked outside Chakra, so nothing ties people, tasks, sprints and hours together, and Chakra's Google-Sheets-first model is not used for it.

## 2. Desired outcome
Two new Chakra-hosted apps over Chakra's existing Sheets-backed CLI, with every change going through the CLI:

- **Yojana** (plan): create a project (a Drive folder and one spreadsheet per project), choose its product owner, add members (people from the system), define the project's own roles and give them out, define sprints (start, end, goal) and start or close them.
- **Kaala** (time): add tasks to the backlog, plan the sprint (backlog to sprint), log time per day against a task, complete a task into the archive, and see reports.

Chakra gains the project, sprint, task and time-log operations, backed by one spreadsheet per project.

## 3. Scope
In scope:
- CLI: project registry content, creating each project's Drive folder and spreadsheet through a one-time Google sign-in, with all reading and writing afterwards done by the service account, per-project contents (members, backlog, archive, sprints, time log), role-based write rules, task moves, sprint start and close, reports, sync (two-way, offline-safe, quarantine as today).
- Shell: inject the signed-in employee as `actorId` for project operations; allowlist the new ops; a Settings action "Connect Google account" for the one-time sign-in; version bump of contract.
- Apps: new repos `yojana` and `kaala` scaffolded from Rita's stack (Electron shell hosting, Vite renderer, prati, astra, i18n en/hi/ml, About page, `scripts/chakra-build.py`).
- Variant `apps.json`/example entries; App sheet rows for the two apps (data, done through Arpana).

Out of scope: task comments, attachments, notifications, burndown charts beyond planned versus logged hours, Karma-variant product apps, per-project Drive permissions beyond sharing the spreadsheet with members.

## 4. Success criteria
- Someone creates a project in Yojana and names its product owner (not necessarily themselves); a folder and a spreadsheet appear in the connected Google account's Drive with the tabs below, shared with the creator and the product owner.
- The creator or the product owner defines roles for that project only (for example Developer, Artist) and adds people with those roles; a developer cannot start a sprint, the creator or product owner can.
- A task added in Kaala reaches the Backlog tab after sync; planning it into a sprint, logging time and completing it (move to Archive) are all reflected in the sheet.
- Reports match the Time log rows.
- Backend tests cover roles, moves, sprint rules, sync order and reports; frontend tests cover the new ops; manual run in the shell succeeds against the real sheet.

## 5. Knowledge consulted
[Library and CLI split](../../../../knowledge/concepts/library-and-cli-split.md), [Standalone consumers](../../../../knowledge/concepts/standalone-consumers.md), [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md), [Write path](../../../../backend/knowledge/concepts/write-path.md), [Library surface](../../../../frontend/knowledge/concepts/library-surface.md), new: [Project workspaces](../../../../knowledge/concepts/project-workspaces.md), [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md).
