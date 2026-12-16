# Interface contract

The existing Chakra CLI JSON request and response envelope applies. The Dhi renderer calls named bridge operations. The host supplies trusted app and actor identity. [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md) · [UI library boundary](../../../../frontend/knowledge/concepts/library-surface.md)

| Operation | Implemented advisory contract |
| --- | --- |
| `dhi advise` | Accepts workflow, question, optional product, company, harness, model and web flag. Returns `approval` with `id` and `status` (`pending`, `queued` or `dispatching`). It no longer returns a model recommendation synchronously. Results appear in the usual recommendation list after dispatch. |
| `dhi review-list` | Returns `items` and optional standing approvals. A director with Dhi access can see advisory start requests and standing grants. Existing task review items retain their shape. |
| `dhi review-decide` | Start items use `projectId: start`, approval `taskId`, decision `approve`, `reject` or `stop_standing`, optional `comment`, and mode `ask_every_time`, `ai_decides` or `one_time`. The first two decisions compare against pending state. Stop turns future matching requests back to review. Existing task review behavior is separate. |
| `chakra dhi bot` | Queues due advisory and reminder schedules before polling Telegram. Claims approved requests and rechecks authorization, company, schedule revision and any workflow fingerprint before dispatch. Initial notification asks directors to open Dhi. Existing Telegram task decisions are unchanged. |

Schedule identity and configuration are part of the approved fingerprint. Each occurrence is claimed by advancing the schedule clock in the same transaction that creates or reuses its approval request. Editing or disabling the schedule invalidates queued work from its previous revision.

Built-in Sunday availability and deadline notifications use the same review items and modes. The worker records one occurrence per date (and per reminder slot for Sunday), validates the approved scope and rule on delivery, and rejects stale prompts. No external interface or schedule configuration is needed for these jobs.

## Product start contract

When Dhi is active, `studio project-start`, `studio workflow-run`, and `studio repo-work` return `{approval: {id, status}}`. Manual HR and research starts use the same gate. The original requester can call `studio workflow-start-status` with `{approvalId}` to retrieve the current state and, after dispatch, the original project and task result. When Dhi is absent from a standalone installation, these operations return their immediate result as before.

The director reviews the producing app, business company, workflow identity, and requested inputs in Dhi. Chakra also binds the approval to planning configuration and the definition revision. A configured `product_work` schedule names an existing studio project and an active workflow in that project's division. The copied-data rehearsal verified that the schedule waits for approval and creates one story. Schedule settings, company and target are checked before dispatch. First approvals are entered in Dhi. Telegram and email carry a prompt to open the review screen.

Relevant contracts are the [shared data model](../../../../knowledge/concepts/app-registry-and-shared-data.md), [CLI envelope](../../../../backend/knowledge/concepts/cli-contract.md), and [host bridge](../../../../frontend/knowledge/concepts/library-surface.md).
