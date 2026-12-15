# Interface contract

The existing Chakra CLI JSON request and response envelope applies. The Dhi renderer calls named bridge operations. The host supplies trusted app and actor identity. [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md) · [UI library boundary](../../../../frontend/knowledge/concepts/library-surface.md)

| Operation | Implemented advisory contract |
| --- | --- |
| `dhi advise` | Accepts workflow, question, optional product, company, harness, model and web flag. Returns `approval` with `id` and `status` (`pending`, `queued` or `dispatching`). It no longer returns a model recommendation synchronously. Results appear in the usual recommendation list after dispatch. |
| `dhi review-list` | Returns `items` and optional standing approvals. A director with Dhi access can see advisory start requests and standing grants. Existing task review items retain their shape. |
| `dhi review-decide` | Start items use `projectId: start`, approval `taskId`, decision `approve`, `reject` or `stop_standing`, optional `comment`, and mode `ask_every_time`, `ai_decides` or `one_time`. The first two decisions compare against pending state. Stop turns future matching requests back to review. Existing task review behavior is separate. |
| `chakra dhi bot` | Claims queued advisory requests and rechecks authorization, company and workflow fingerprint before dispatch. Initial notification asks directors to open Dhi. Existing Telegram task decisions are unchanged. |

Approval modes and source state do not extend to product app starts yet. Define their host and CLI contract before implementing those callers. Pending cases include structured scope and resource limits, scheduled trigger identity, conflict and recovery states, stale approval handling and authenticated Telegram approval with sufficient review context. Record these in the same change as the endpoints settle.
