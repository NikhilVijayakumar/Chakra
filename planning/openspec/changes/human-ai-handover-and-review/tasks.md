# Implementation Tasks: human-ai-handover-and-review

## Task Planning Rules
Implement first and verify with the owner before adding tests. Branch `feature/human-ai-handover-and-review-contract`.

## 1. Preparation and Baseline
- [x] 1.1 Confirmed: separate stores (company vs virtual data source). Correction: Riddhi has Yojana but no Kaala; AI time is the studio `worklog`. Human time stays in Dharma Kaala.
- [x] 1.2 Branch `feature/human-ai-handover-and-review-contract` created from `develop`.

## 2. Implementation Slice: handover
- [x] 2.1 Added to `projects.BACKLOG` (both suites): `progress`, `blocker_reason`, `review_ready`, `review_done`, `link_ref`; `waiting_on_human` added to `STATUSES`. Deviations: the existing `blocked` status is the blocker flag (no separate column); one `link_ref` replaces `human_task_ref`/`source_ref`; empty-reason refusal for `blocked` is deferred because existing callers (`execution`, `planning`) set `blocked` without a reason. Existing 115 project and studio tests pass.
- [x] 2.2 `handover.py`: `create` (idempotent, Dharma project matched by the Riddhi project's name, `project_missing` if none, packet, `source_ref`).
- [x] 2.3 Call `create` from `delivery.sprint_run` for a person-task.
- [x] 2.4 (role check: member, not viewer) `complete` and `decline`, with the Yojana role check.
- [x] 2.5 Extend `task.update` for progress and blocker (reason required).
- [x] 2.5a Add `blocker_kind`; set it where runs block today (`execution.py`, `lmstudio.py`, `planning.py`) and for any AI failure (`ai_unavailable`, raw error as reason, no classification); those blocks resume on their own.
- [x] 2.5b `notice` table and the `project_rows` trigger in both stores (schema bump); fixed templates per event; the bot tick drains, groups and sends; `dhiwatch.digest` kept.
- [x] 2.5c Telegram retry (`dhiretry.py`: Retry, Another harness, model list) and internet tracking (`net.py`, checked once per bot round). Built; the live Telegram flow is not yet verified by the owner.
- [x] 2.6 `chain` for Dhi.
- [x] 2.6a Rules as data: `policy.py` and the `policy` table in both databases hold handover rules (`needs_person`), message templates and questionnaires; roles stay in Yojana (the Roles tab gained `actions`, `role.add` takes them, `role.setActions`); allowlisted (`policy.*`). Samanvaya screen to edit them is a later change in that repo.
- [x] 2.7 At product or stage start, create the project in both Yojanas under the release code or temporary name, with the logged-in Dhi user as default member and a prompt to add others; the Dhi operations team can add a user later. Done as `proposal.py`: `project.propose`, `project.approve` (roles = default `roleset` row or custom `{name, actions}`; approver is owner and first member; extra members optional), `project.reject`, `project.ensureOperational`. Aspects and the default role set are `policy` rows (`aspect`, `roleset`). Dharma projects are local (no workbook).
- [x] 2.7a Seed one default operational project per business aspect (strategy, operations, commercial and publishing, marketing, technology and R&D, finance, legal and compliance, funding) plus Director, Review and Status update (general company items only; product review and status stay in each product project), in Riddhi Yojana and Dharma Yojana; `project.propose` and `project.approve` (human with editor, reviewer or an approving custom role), with role choice: default workflow (reviewer) or specific editor/reviewer/viewer/custom roles. Done as `proposal.py`: `project.propose`, `project.approve` (roles = default `roleset` row or custom `{name, actions}`; approver is owner and first member; extra members optional), `project.reject`, `project.ensureOperational`. Aspects and the default role set are `policy` rows (`aspect`, `roleset`). Dharma projects are local (no workbook).
- [x] 2.8 Dhi lists all projects; project detail opens only in its corresponding app. Done: `handover.projects` (counts per side, matched by name) and the Dhi "All projects" tab; no detail is shown.

## 3. Integration and Cross-Cutting Work
- [x] 3.1 Allowlist the ops in the shell; bump the contract version.
- [x] 3.2 Dhi view: All projects tab with counts, expandable per-project chains (`handover.chains`), and a Plans to approve tab (`project.proposals`, approve with default or custom roles and extra members, reject).

## 4. Final Verification
- [ ] 4.1 Owner verifies the round trip and the visibility rules.
- [ ] 4.2 Then add tests for create, complete, decline, idempotency, role refusal.

## 5. Documentation and Handover
- [ ] 5.1 Update `dhi/docs/workflows/human-ai-handover.md` and the knowledge bundles.

## 6. Review, Merge, and Archive
- [ ] 6.1 Review, merge to `develop`, archive the change.

## Verification Record
| Check | Command or Evidence | Result | Notes |
|---|---|---|---|
| Unit tests | Not yet (owner verifies first) | Not Run | |
| Integration / acceptance tests | Round trip by owner | Not Run | |
| Build and static checks | Actual command or report | Not Run | |
| Specification coverage | Requirement-to-evidence mapping | Not Verified | |
| Other applicable checks | Actual command or report | Not Run | |

## Completion Summary
Not started.
