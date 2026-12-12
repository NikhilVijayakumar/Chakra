# Interface and Data Contract: human-ai-handover-and-review

Knowledge: [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md), [Write path](../../../../backend/knowledge/concepts/write-path.md), [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md).

## Operations

New CLI operations (allowlisted like the existing `task.*` ops; the shell supplies `actorId`).

| Operation | Input | Result | Notes |
|---|---|---|---|
| `handover.create` | `projectId`, `taskId` | `{ taskId, humanTaskRef, dharmaProjectId }` | Idempotent; sets `waiting_on_human`. Also called by `sprint.run`. Finds the Dharma project by the Riddhi project name; never creates one (`project_missing`). |
| `handover.complete` | `humanTaskRef`, `result` | `{ taskId, status }` | Writes result back; Riddhi task becomes `todo`. |
| `handover.decline` | `humanTaskRef`, `reason` | `{ recorded: true }` | Task stays waiting; event recorded. |
| `project.propose` | `aspect`, `name`, `plan`, `stage` | `{ proposalId }` | Posts the plan in the operational project for that business aspect (existing task/feedback rows, no new store). |
| `project.approve` | `proposalId`, `actorId`, `divisionId`, `roles?`, `members?` | `{ riddhiProjectId, dharmaProjectId }` | Human with editor, reviewer or an approving custom role; creates both projects, adds the approver and the chosen roles. |
| `handover.chain` | `projectId`, `taskId` | AI task, human task, link | Dhi only. |
| `task.update` (extended) | adds `progress`, `blocker`, `blockerReason`, `reviewReady`, `reviewDone` | task | Blocker needs a reason. |

New task columns, added to both stores' task tabs (headers added on ensure): `progress`, `blocker`, `blocker_reason`, `review_ready`, `review_done`, `human_task_ref` (Riddhi), `source_ref` (Dharma). New status value on a Riddhi task: `waiting_on_human`.

New column: `blocker_kind` (`human`, `ai_unavailable`, `other`) beside `blocker_reason`.

New table (both stores): `notice(id, project_id, task_id, event, created_at, sent_at)`. Event is one of `blocked:human`, `blocked:ai_unavailable`, `blocked:other`, `waiting_on_human`, `review_ready`, `resumed`. A SQLite trigger on `project_rows` inserts a row when the task's `status` or `review_ready` changes. Templates are fixed text in code, one per event, filled with project, task and reason.

Policy operations (Samanvaya): `policy.list {scope?, dataSource?}`, `policy.save {id?, scope?, kind, name, data}`, `policy.delete {id}`. Kinds: `handover` (`data.field` with `equals` or `in`), `notice` (`data.text`; also approved and rejected messages), `questionnaire` (`data.questions`: `text`, `type` of `bool`, `choice` or `text`, `options`). `dataSource: virtual` selects Riddhi's table; otherwise Dharma's.

Roles stay in Yojana: `role.add` takes `actions`, and `role.setActions {roleId, actions}` changes them. Actions the code can check: view, comment, review, edit, approve_plan, assign, manage_members. A Roles row stores them `;`-separated; empty means a reviewer.

Errors: `project_missing`, `validation_failed` (blocker without reason, task not handoverable), `forbidden` (no role), `not_found`.

## Data and trust boundaries

- Riddhi data stays in `riddhi/`, Dharma data in `dharma/`; the two link only by the opaque refs. The backend opens both; the apps never do.
- `source_ref` carries no AI data. The packet is built from the task title and the fields the handover step supplies, not from the AI project.
- Dharma-only callers get the Dharma view; the joined chain is returned only to Dhi.
- Role checks use Yojana roles per project; no operation grants access.

## Open questions

- None blocking.
- Project creation at stage start and member add reuse the existing project ops (`project.create`, member ops); they are not new here.

- Exact packet fields beyond what, evidence, options and deadline.
- Whether `handover.chain` is a separate op or a view of `task.list` filtered by link.

`project.reject {proposalId, actorId, reason}` blocks the proposal with the reason. `project.ensureOperational {actorId?}` creates missing operational projects in both stores; the actor becomes owner of a new Dharma one. Policy kinds also include `aspect` (one row per operational project) and `roleset` (`data.roles`: `{name, actions}`; the default workflow).

Review session (shared module, `review.py`; every product app calls it): `review.start {humanTaskRef, contentType?}` begins or resumes the timer, gives the task to the signed-in person, sets it to doing, returns the questions (`policy` questionnaire row named by content type, else `general`). `review.heartbeat` keeps the segment alive; `review.pause` is save and close; `review.comment {anchor?, text}` writes a `feedback` row on the AI task; `review.finish {result, answers}` closes the segment and completes the handover. A closed segment writes its hours to the project's TimeLog (Kaala). An unclosed one ends at its last heartbeat when the person returns. `handover.chains {name}` and `project.proposals` feed Dhi.

Review sheets per section and genre (data, not code): a questionnaire row is named `section` or `section:genre` (for example `comics`, `comics:horror`) and carries `anchor` (panel, scene, timestamp, section or none) and `questions`. A workflow step may name its sheet (`sheet`); the task made from the step keeps it in `review_sheet`, the person's task copies it, and `review.start` uses it. Lookup is the most specific name first (`comics:horror`, then `comics`, then `general`), and within a name the project's own row (`scope` = project id) wins over the default. One review screen per app suffices; only the content viewer differs per content type.
