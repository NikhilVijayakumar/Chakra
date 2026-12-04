# Design: projects-sprints-and-timelog

## Data
Master spreadsheet (existing, synced as usual): `Project` tab (`id, name, spreadsheet_id, folder_id, creator_id, status`), a normal content with `feature: projects`. There is no master role list: roles belong to a project. People are always Chakra employees.

One spreadsheet per project, tabs:

| Tab | Columns |
|---|---|
| `Roles` | `id, name` (this project's roles, e.g. Developer, Artist; free to define, unique per project) |
| `Members` | `employee_id, role_id` (key: employee_id; each person's role in this project; who is in the project, product owner flag and allocation live in the master sheet, see below) |
| `Sprints` | `id, name, start, end, goal, status` (planned, active, closed) |
| `Backlog` | `id, title, description, role_id, assignee_id, estimate_h, priority, sprint_id, status, created_by, created_at` |
| `Archive` | Backlog columns plus `completed_at` |
| `TimeLog` | `id, task_id, employee_id, date, hours, note` |

Sprint membership is a column, not a separate board: `Backlog.sprint_id` empty means unplanned; the active sprint's tasks are the rows with that `sprint_id`. `Archive` keeps the `sprint_id` it was completed in. Only the current sprint is "live"; older sprints stay in `Sprints` and in the tags on archived rows.

## Backend
- Contents get `scope: "project"`: their sheet is the project's spreadsheet (resolved from the `Project` row) and their cache key gains `project_id`. Create, update, delete, quarantine and two-way sync reuse the existing machinery; `sync run` iterates active projects. `maxAgeSeconds` freshness is tracked per project (`project:<id>`).
- Spreadsheet creation (the only use of a Google sign-in): tested against Google, the service account has zero storage quota, so it cannot create or copy a file (403 storageQuotaExceeded), shared drives need Google Workspace (none here), and it can create only empty folders. So creation uses a person's Google account, signed in once per machine: `google.signin` (from the shell's Settings, not from apps) runs the OAuth installed-app flow with scope `drive.file`, and stores the refresh token with Chakra's other secrets (never returned to any caller). `project.create` and `attendance.initYear` with `create` then, as that account, create `Chakra Projects/<Project name>/` and `<Project name> Tracker`, share the spreadsheet with the service account as Editor (and with the creator's and product owner's emails when given), and `ensure_tab` adds the tabs and headers. From then on every read and write uses the service account only; no one signs in to read or edit. Not signed in: `signin_required`, nothing is created. New settings `oauth_client_path` (the OAuth desktop client JSON) and the secret `google_refresh_token`; new dependency `google-auth-oauthlib`; the service account scope stays `spreadsheets`.
- Permissions: the **manager** is the project's creator (`Project.creator_id`) or any member flagged `is_product_owner`. `project.create` takes an optional `productOwnerId` (an employee); if omitted the creator is also product owner. Managers alone: set or change product owners, define roles, add or remove members and give them roles, sprints, move backlog to sprint, archive others' tasks, project status. The creator stays a manager even if removed from Members and is not required to be a member. Any member: add tasks, edit own tasks, log own time. Everyone else is denied. A project always keeps at least one product owner.
- `actorId`: the shell injects the signed-in employee id into `project.*`, `task.*`, `sprint.*`, `time.*`, `report.*` and strips any renderer-supplied value. The CLI enforces roles from `actorId`. Direct CLI use by the local OS user is outside this boundary, as stated for other ops.
- Moves are atomic in the cache: `task.complete` deletes the Backlog row and inserts the Archive row in one transaction; push sends the Archive append before the Backlog delete; if a task id exists in both after a pull, Archive wins and the Backlog row is removed.
- `sprint.start` requires no other active sprint and `start<=end`; `sprint.close` returns open tasks to the backlog (`sprint_id` cleared) unless told to carry them to a named planned sprint.
- Reports are computed from the cache: `report.timesheet` (hours by person, task or sprint over a date range), `report.sprint` (planned estimate versus logged hours and counts by status).

## Apps
Both are new Electron-hosted Vite apps, scaffolded from Rita (same stack and shell integration), talking only through `window.chakra`. Each has an About page and `chakra-build.py`.
- **Yojana:** Projects (create with product owner, status), Members (people, product owner flag, role), Roles (per project), Sprints (create, start, close).
- **Kaala:** project picker, Backlog (add, edit), Sprint plan (manager: backlog to sprint), My time (daily log), Archive, Reports.

## Risks and open items
- One-time setup by an admin: create an OAuth Desktop client in the Google project and sign in once per machine; `google.status` reports what is missing.
- Files are owned by the connected Google account (its storage); if that account is removed, the files stay shared with the service account but new creation stops until another account is connected.
- `drive.file` limits the token to files Chakra created; the refresh token is a secret and is stored like the other secrets.
- Fallback with no sign-in: `link` an existing spreadsheet by id (as attendance already allows) when someone made it by hand.

## Revision: master membership, project status, allocation, claiming
- **Master data.** `project_members` (tab `ProjectMember`, key `project_id+employee_id`; `is_product_owner, allocation, status`) in the master sheet says who is in each project. "My projects" is answered from master data alone (no project sheet is opened to list them); `Project` gains `reason` and `comment`. A removed member keeps a row with status `removed` (history; frees their allocation). `projects.py` is self-contained for the per-project tabs but writes these two contents through the normal master write path, so they sync with `sync.run`. Both are `direct_write:false` (only `project.*` commands change them) and `ensure:true`; `ensure_tab` also appends missing header columns to an older sheet.
- **Status.** A project is `active` or `inactive`; inactive needs `reason` (`completed`, `on_hold`, `abandoned`) and may carry a `comment`; `project.update` (manager) sets or clears them, and an inactive project is read-only (`project_inactive`) until reopened. `project.list` returns every project of the actor with `status`, `reason`, `comment`, `allocation`; Kaala hides inactive ones by default behind a switch, Yojana shows all.
- **Allocation.** Adding a member requires `allocation`, a whole percent 25..100; changing role or product owner keeps it. `project.members` returns each person's `totalAllocation` over their active projects (a warning in Yojana above 100, not a block).
- **Claiming.** Managers assign a task to a role or a person (`role_id`, `assignee_id`); a member may take an unassigned task with `task.claim` (a task given to a role only by someone with that role; `task_taken` if it is assigned) and hand it back with `task.release` (assignee or manager).
