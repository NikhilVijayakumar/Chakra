# Interface and Data Contract: projects-sprints-and-timelog

All ops use the existing envelope. `actorId` is added by the shell, never by the app. Project ops need `projectId` except `project.list` and `project.create`.

| Op | Who | Payload | Result |
|---|---|---|---|
| `google.status` | any | none | `{signedIn, account?, clientConfigured}` (never returns the token) |
| `google.signin` / `google.signout` | shell only (not callable by apps) | none | opens the browser OAuth flow (`drive.file`); stores or deletes the refresh token |
| `project.list` | any | none | projects the actor is a member of, with their role |
| `project.create` | any | `{name, productOwnerId?, link?: spreadsheetId}` | `{projectId, spreadsheetId, folderId}`; caller is creator, `productOwnerId` defaults to the caller |
| `role.list` / `role.add` / `role.rename` / `role.remove` | manager (list: member) | `{projectId, name}` | role rows; removing a role in use is refused |
| `project.members` / `project.setMember` / `project.removeMember` | manager (read: member) | `{projectId, employeeId, roleId?, isProductOwner?}` | member rows; the last product owner cannot be removed or unflagged |
| `sprint.list` / `sprint.create` / `sprint.update` | manager (list: member) | `{projectId, name, start, end, goal}` | sprint rows |
| `sprint.start` / `sprint.close` | manager | `{projectId, sprintId, carryTo?}` | sprint row, moved task count |
| `task.list` | member | `{projectId, scope: backlog|sprint|archive, sprintId?}` | rows |
| `task.add` / `task.update` | member (update: manager or task creator or assignee) | `{projectId, record}` | row |
| `task.plan` | manager | `{projectId, taskIds[], sprintId}` | updated rows (`sprint_id` set) |
| `task.unplan` | manager | `{projectId, taskIds[]}` | rows with `sprint_id` cleared |
| `task.complete` | manager or assignee | `{projectId, taskId}` | archive row (moved) |
| `time.log` | member (own) | `{projectId, taskId, date, hours, note}` | row |
| `time.list` / `time.delete` | member (own; manager all) | `{projectId, from, to, employeeId?}` | rows |
| `report.timesheet` | member (manager: all people) | `{projectId, from, to, groupBy: person|task|sprint}` | `{groups:[{key,hours}], total}` |
| `report.sprint` | member | `{projectId, sprintId}` | `{estimate, logged, byStatus}` |
| `sync.run` | any | adds per-project sync; `projectId?` limits it | as today |

Errors reuse existing codes plus `project_forbidden` (not a member, or not a manager for a manager-only op), `last_product_owner`, `role_in_use`, `signin_required` (no Google account connected, nothing is created), `sprint_conflict` (another active sprint or bad dates). Hours must be 0 < h <= 24 and a person's hours per day may not exceed 24.

Knowledge: [Project workspaces](../../../../knowledge/concepts/project-workspaces.md), [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md), [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md), [Library surface](../../../../frontend/knowledge/concepts/library-surface.md).
