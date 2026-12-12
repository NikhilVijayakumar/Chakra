# Architecture Decision Record: human-ai-handover-and-review

Knowledge: [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md), [App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md).

## 1. Decision Status
Proposed.

## 2. Decision Checkpoint
### Rationale
It fixes how AI and human work are linked and what Dharma users can see.

## 3. Context and Problem
AI tasks in Riddhi and human tasks in Dharma need a link without exposing AI data to Dharma and without a second source of truth.

## 4. Decision Drivers
Dharma stays human-only; Dhi sees both; minimal new machinery; separate stores.

## 5. Options Considered
### Option A: Two stores linked by opaque refs, task record as contract
Human task in a Dharma Yojana project; `waiting_on_human` on the AI task; fields on both.
### Option B: Shared task table across suites
One table with an assignee type.
### Option C: Event channel between apps and Dhi
Apps publish events; Dhi consumes.

## 6. Decision
Option A.

## 7. Decision Rationale
B exposes AI data to Dharma users. C adds a second source of truth to keep in sync with the task record.

## 8. Consequences
### Positive Consequences
Clean visibility; reuses projects, roles and the Backlog tab.
### Negative Consequences and Trade-offs
Two writes per handover; links can dangle.
### Risks and Mitigations
| Risk | Impact | Mitigation |
|---|---|---|
| Crash between writes | Half-linked task | Idempotent create repairs by id |
| Field drift between stores | Different columns | One field list in `contents.json` |
### Follow-up Work
Review timer, questionnaire, review screens, notifications, availability.

## 9. Implementation Guidance
Idempotent ops; whitelist the packet; role check first.

## 10. Validation and Review
Owner verifies the round trip before tests.

## 11. Reversal and Reconsideration
Reconsider if the two stores merge or a shared event bus is added.

## 12. Traceability
`proposal.md`, `design.md`, `api-contract.md`.

## Decision Summary
Link AI and human tasks by opaque refs across two stores; the task record is the contract.
