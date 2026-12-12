# Design: human-ai-handover-and-review

Knowledge: [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md), [Write path](../../../../backend/knowledge/concepts/write-path.md), [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md), [Project workspaces](../../../../knowledge/concepts/project-workspaces.md), [App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md).

## 1. Overview
### Purpose
Hand a step between AI and a human and back, and carry progress and blockers to Dhi, using the task record as the only contract.
### Scope
Backend task fields and handover ops; Dhi read view. Review timer, questionnaire, review screens, notifications, availability: later changes.
### Design Principles
Reuse `needs_person`, the project `Backlog` tab and project roles. Two stores, linked by opaque ids. One contract, no event channel.

## 2. Context and Constraints
### Current State
`delivery.sprint_run` skips a `needs_person` task and reports `waiting`. Studio (Riddhi) projects use `studioprojects` over the same `projects.P` tabs (Backlog, Archive, Sprints). Dharma projects use `projects` with a Google Sheet. `feedback` is a studio content (one `text` row per comment).
### Constraints
Dharma stays human-only. Data stays in `<data>/<suite>/<app>/`. Implement first, verify with the owner, then add tests.
### Existing Decisions and Conventions
Write path (cache transaction, push order), quarantine, per-project roles, `actorId` from the shell.

## 3. Requirements and Traceability
| Requirement or Spec Reference | Design Element | Verification Approach |
|---|---|---|
| Task waits on a human | `handover.create`, called from `sprint_run` where it now reports `waiting` | Run a sprint with a `human` task |
| Self-contained human task | Dharma project with the Riddhi project's name (no auto-create); packet; `source_ref` | Open it as a Dharma-only user |
| Completion resumes AI | `handover.complete` writes result, sets `todo` | Complete and re-run |
| Progress and blockers | Extended `task.update`; Dhi reads the fields | Set a blocker, view in Dhi |
| Visibility | Per-suite reads; `handover.chain` for Dhi | Check each user type |
| Roles | Yojana role check on `handover.complete` | Try without a role |

## 4. Architecture and Design
### Architectural Approach
A new `handover.py` in the backend beside `delivery.py`. It opens the studio store and the Dharma project and moves a small record between them. No new store.
### Components and Responsibilities
| Component | Responsibility | Dependencies |
|---|---|---|
| `handover.py` | create, complete, decline, chain | `studioprojects`, `projects`, `studio` |
| `delivery.sprint_run` | calls `handover.create` for a person-task | `handover` |
| Task tabs | new columns, `waiting_on_human` | `contents.json` |
| Dhi views | joined chain, blockers | ops above |
### Interfaces and Contracts
See `api-contract.md`.
### Key Workflows
0. AI operations team → `project.propose` in the operational project → human `project.approve` (choose default workflow or specific roles, add humans) → both projects created.
1. Run reaches a person-task → `handover.create` → Dharma project found by name (refused with `project_missing` if absent) → task added → Riddhi task `waiting_on_human`.
2. Human completes → `handover.complete` → result written → Riddhi task `todo`.
3. Decline → recorded, state unchanged, Dhi told.

## 5. Data and State Management
Riddhi task: `todo`/`doing`/`done` plus `waiting_on_human`, `human_task_ref`. Dharma task: `source_ref`. `progress`, `blocker`, `blocker_reason`, `review_ready`, `review_done` on both. Review comments stay in `feedback` (one row per comment, `task_id`). Riddhi project → Dharma project is matched by identical name; no mapping column. Projects are created at product or stage start through the existing project ops, with the logged-in Dhi user as default member.

### Deterministic notices
A `AFTER INSERT/UPDATE` trigger on `project_rows` (`tab='Backlog'`) compares old and new `json_extract(data,'$.status')` and `$.review_ready` and inserts one `notice` row only on a change. The trigger does no sending; SQLite cannot reach Telegram. The bot tick (`chakra dhi bot`) drains `notice`, groups rows by project and event, renders the fixed template and calls `dhi.notify_all`, then sets `sent_at`. No AI agent is involved, and a notice survives a restart because it is a row. `dhiwatch.digest` stays as the daily catch-all.
Open point: Dharma company projects pull rows from Google Sheets; a pull must not queue notices, so the trigger fires only for local writes (`is_dirty=1`).

## 6. Error Handling and Resilience
| Failure Scenario | Expected Behavior | Recovery or Mitigation |
|---|---|---|
| No Dharma project with that name | Handover refused (`project_missing`); Riddhi task unchanged | a proposal is posted in the operational project; project created after a human approves |
| Human task deleted | Chain flags a dangling link | Dhi shows it; director decides |
| Complete called twice | Second call is a no-op | Idempotent on `humanTaskRef` |
| Crash between the two writes | Human task exists, Riddhi task not waiting | Next `create` finds it by id and repairs |

## 7. Security and Privacy
Roles per project: editor, reviewer, viewer, or custom. `project.approve` is refused for AI callers and for viewers; custom roles carry their own review, edit and approve flags set at creation.
`source_ref` is opaque. The packet is built from supplied fields only. Role check before `complete`/`decline`. Joined view only for Dhi callers.

## 8. Quality Attributes
| Attribute | Requirement or Constraint | Design Response | Verification |
|---|---|---|---|
| Reliability | No duplicate human task | Idempotent create | Repeat a run |
| Privacy | No AI data in Dharma | Packet whitelist | Inspect a Dharma task |

## 9. Testing and Verification Strategy
### Behavioral Verification
Owner verifies the round trip first (project preference). Tests follow after verification.
### Test Strategy
Backend tests for create, complete, decline, idempotency and role refusal, after owner sign-off.
### Testability
Handover logic takes stores from `ctx`, so tests use copies of the data folder.
### Verification Evidence
Run output and the Dharma task view.

## 10. Implementation and Migration Considerations
### Implementation Order
Fields → `handover.create` → `complete`/`decline` → role check → `chain` → Dhi view.
### Migration and Rollout
New columns are added when tabs are ensured; existing rows read as before.
