# Spec: project-workspaces

## Requirements
- R1 Creating a project creates a Drive folder and one spreadsheet with tabs Roles, Members, Sprints, Backlog, Archive, TimeLog, records it in the master `Project` tab with the creator, flags the chosen product owner (the creator when none is chosen) and shares the spreadsheet with the creator and the product owner.
- R2 Managers (the creator and product owners) alone set product owners, define roles, add or remove members and give them roles, and change sprints, the sprint plan, archive moves of others' tasks and project status; any member adds tasks and logs their own time; others are denied everything.
- R2a Roles exist only inside their project; members are Chakra employees; a project always has a product owner; a role in use cannot be removed.
- R3 Backlog and Archive rows carry `sprint_id`; at most one sprint is active; starting requires `start<=end`.
- R4 Completing a task moves it to Archive atomically and survives a failed push (no loss, no duplicate after the next sync).
- R5 Closing a sprint returns unfinished tasks to the backlog or carries them to a named sprint.
- R6 Time entries are 0<h<=24, a day totals at most 24 hours per person; reports equal the sum of entries.
- R7 All writes are local-first (dirty) and pushed by sync; offline use works; conflicts go to quarantine.
- R8 The shell injects `actorId`; an app cannot supply or override it.
- R9 Creating files needs a connected Google account: without one, `project.create` fails with `signin_required` and creates nothing; with one, folder and spreadsheet are created as that account, shared with the service account, and from then on all access is by the service account alone. The refresh token is never returned or logged. Apps cannot call `google.signin`.

## Scenarios
- Asha creates "Atlas" and names Ravi product owner: folder `Atlas/` and sheet appear; Ravi is flagged; Asha can still add members and roles though she is not a member. A developer added later can add a task but `sprint.start` returns `project_forbidden`; Ravi unflagging himself while he is the only product owner returns `last_product_owner`.
- Task T plans into S1, 3 h logged by a developer, completed: Backlog no longer has T, Archive has T with `sprint_id=S1`, report for S1 shows 3 h.
- Push fails after the Archive append: next sync pulls both, keeps Archive, deletes the Backlog row.

## Revision requirements
- R10 Who is in a project (product owner flag, allocation, status) is master data; listing a user's projects needs no project sheet; a removed member leaves a `removed` row.
- R11 A project is active or inactive; inactive needs a reason (completed, on_hold, abandoned) and may have a comment; an inactive project rejects changes except by a manager reopening it.
- R12 A new member needs an allocation, a whole percent from 25 to 100; the total over a person's active projects is reported.
- R13 A manager may assign a task to a role or a person; a member may claim an unassigned task (role-restricted when the task has a role) and release their own.
- R14 Kaala shows only the user's active projects unless the user switches on inactive ones.

## Revision scenarios
- Dev is allocated 50 % to Atlas and 30 % to Beta: `project.members` shows 80; marking Beta inactive (abandoned) makes it 50. Adding Outsider without an allocation, or with 24, 101 or 50.5, is refused.
- Artie claims the Logo task (role Artist); Dev is refused (`project_forbidden`); a task Artie already holds returns `task_taken` to Dev.
- Ravi sets Atlas inactive (on_hold, "client paused"): adding a task returns `project_inactive`, lists still read, and Kaala hides Atlas until "Show inactive projects" is on.
