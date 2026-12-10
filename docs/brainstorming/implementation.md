# Brainstorming in Chakra

Samanvaya defines workflows and assigns AI tasks to employees managed by Riddhi. Yojana holds the project, story, sprint and plan that can receive an approved brainstorming outcome. Product apps use the shared Chakra CLI within their own studio. [Library and CLI split](../../knowledge/concepts/library-and-cli-split.md)

## Workflow assignments

Set `assigneeId` on a step when saving with `studio workflow-add` or `studio workflow-update`. Use an active Riddhi employee who holds the step’s role in the workflow’s app. An omitted or empty ID selects by role within each division. A named employee must belong to the team doing the work and, for an existing project, must be an active project member. `workflow-show` and `workflow-get` report the configured ID and the resolved employee. [CLI contract](../../backend/knowledge/concepts/cli-contract.md) · [Library surface](../../frontend/knowledge/concepts/library-surface.md)

## Brainstorming sessions

For repeatable brainstorming, set the Samanvaya workflow kind to **Brainstorming**. Define the steps and their role templates in the workflow editor, using dependencies to describe where ideas are compared, challenged or combined. The workflow shows participant tags before a run and records the employees who actually contributed after a run. Review and change future assignments in the editor. Starting the workflow resolves the saved roles against the selected team. A brainstorming run against an existing story keeps its planning status.

Use the session commands below for an ad hoc exploration where the steps are generated from the session settings.

| Studio command | Request |
| --- | --- |
| `brainstorm-start` | `projectId`, `objective`, optional `scope` and target ID, and optional session settings |
| `brainstorm-list` | `projectId` |
| `brainstorm-show` | `projectId`, `sessionId` |
| `brainstorm-feedback` | `projectId`, `sessionId`, `feedback` after consolidation in human-collaborative mode |
| `brainstorm-decide` | `projectId`, `sessionId`, `decision` (`approved` or `rejected`), `rationale`, plus `optionId` for approval |
| `plan-start` | The matching planning target, plus `brainstormingId` to use the approved decision |

`scope` defaults to `project`. Use `milestoneId`, `itemId` or `taskId` for `milestone`, `story` or `task` scope. The session links to that target. A task-level decision enters the plan for its story or the project plan for a task without a story.

Set `participantIds`, `ownerId` and temporary `roles` to select the AI employees for a topic. The role keys are `facilitator`, `challenger`, `evaluator` and `synthesizer`. Without a roster, the session picks the target’s assigned employee or lead when available, then adds peers from the project. A human decision is the default. Set `approvalPolicy` to `employee` and `decisionMakerId` to authorize an active project AI employee.

The `mode` can be `individual`, `independent`, `collaborative`, `debate` or `hybrid` (the default). Session settings include `context`, `constraints`, `evaluationCriteria`, `maximumRounds`, `tokenBudget`, `timeBudgetS` and `strategy`. For per-employee runtime settings, pass `runtimes` keyed by employee ID with `harness` and optional `model`. Strategies are `local` (LM Studio by default), `cloud-assisted`, `hybrid` and `human-collaborative`.

Run session tasks through `studio task-run` or the existing external-harness execution flow. Session status includes task IDs, output references and work-log usage. Chakra checks recorded usage before each run. Managed LM Studio calls use the remaining time and estimated token allowance. External harnesses report actual usage when available, and a run can exceed the remaining budget before Chakra sees its usage.

Approval saves the chosen option, decision rationale and recommendation version. Starting a plan with that session includes the approved approach, trade-offs and constraints, and records the final planning task ID on the session.
