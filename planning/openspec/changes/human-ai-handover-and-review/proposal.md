# Change Proposal: human-ai-handover-and-review

Scope of this change: the **handover contract** only (build-order steps 1-3 of the BAVANS handover spec, `dhi/docs/workflows/human-ai-handover.md`). The shared review module, per-app review screens, Dhi notifications and availability planning are separate later changes.

## 1. Problem and Motivation

### Current Situation
Riddhi (AI employees, Studio projects) and Dharma (human employees, Yojana plan and Kaala time) are separate suites with separate data. A Studio sprint run already stops at a task that needs a person (`delivery.needs_person`, reported as `waiting: "<title>: needs you"`), tasks carry `review_status`, and a `feedback` content tracks a correction loop (`open`, `in_progress`, `submitted`, `applied`, `escalated`). Nothing connects a waiting AI task to a human task, and nothing tells Dhi why work is stuck.

### Problem
- No state or link says "this AI task is waiting on that human task", so a human step cannot be created, tracked or resumed.
- Apps have no way to report progress, a blocker with a reason, or review readiness to Dhi. Dhi cannot read app internals and there is no agreed channel.
- A human who has no Riddhi access must still be able to do the step, so a Dharma task cannot expose AI project data.
- Review time and feedback cannot be recorded against the reviewer without manual entry afterwards.

### Evidence
Verified in code (`backend/src/chakra_backend/delivery.py`, `contents.json`, `projects.py`): `needs_person`, `review_status`, `reviewer_role_id` and `reviews` on task templates, the `feedback` content, per-project roles and `project_members`, and the existing `projects-sprints-and-timelog` change (Yojana plans, Kaala logs time against tasks). Not found: a `waiting_on_human` state, a blocker field, or any cross-suite task reference. Assumption, to be confirmed in design: Yojana and Kaala in Dharma and in Riddhi are separate stores.

## 2. Desired Outcome

### Goals
- [ ] A Riddhi task can wait on a human and resume when the human finishes.
- [ ] The human side is a self-contained Dharma task, assigned to the person who opens it, with no AI data exposed.
- [ ] Apps report progress and blockers to Dhi through one contract, the task record.

### Success Criteria
- [ ] A task that `needs_person` creates a linked Dharma task and the Riddhi task shows `waiting_on_human` with the reference.
- [ ] Completing the Dharma task writes the human result back and the Riddhi task is runnable again.
- [ ] An app sets `status`, `progress` and `blocker` (with reason) on its task, and Dhi shows them without reading app internals.
- [ ] A Dharma-only user sees the human task and nothing from Riddhi.
- [ ] A Dhi user sees the AI task, the human task and the link together.

## 3. Scope

### In Scope
- Task fields: `status` value `waiting_on_human`, `progress`, `blocker`, `blocker_reason`, `review_ready`, `review_done`, `human_task_ref` (Riddhi side), `source_ref` (Dharma side, opaque).
- CLI operations to create the human task from a waiting AI task, to complete it and write the result back, and to read both sides for Dhi.
- Role check on the human side from Yojana roles (Dharma) and the equivalent for AI (Riddhi); access granted only manually in the relevant Yojana.
- Dhi read view of the joined chain (AI step, human step, AI step).

### Out of Scope
- Review timer and time segments in Kaala (next change).
- Questionnaire templates and builder (next change).
- Review screens in product apps (one change per app).
- Telegram or email notification on handover, availability negotiation, sprint creation, decline and overdue alerts (later changes).
- Google Sheets mirror (off unless the user turns it on).

### Constraints
- Dharma stays human-only: the human task is a packet and carries no AI project data, only an opaque reference.
- The two suites keep separate stores; they link by reference, never by shared rows.
- Live data stays under `<data>/<suite>/<app>/`; never write at the data root.
- AI never approves its own authority; consequential approvals stay human (see the spec's authority table).
- Follow the existing write path, sync and quarantine behavior; the project's own write rules apply.
- Per the project preference, implement first and verify with the user before adding automated tests.

## 4. Stakeholders and Impact

- **Primary stakeholders:** human directors and reviewers (Dharma, Dhi users); AI employees (Riddhi).
- **Affected components or capabilities:** Chakra backend delivery and projects, task contents, Studio projects, Dhi views, Yojana role checks.
- **Dependencies:** `projects-sprints-and-timelog` (Yojana, Kaala); `karma-virtual-studio` (Riddhi Studio).
- **Compatibility considerations:** new columns only, headers added to existing tabs on ensure; existing tasks read as before.

## 5. Proposed Direction

Use the existing task record as the single contract between apps and Dhi: apps write status, progress and blocker; Dhi writes new or changed tasks. A waiting AI task and its human task link by opaque reference in both directions, and completion writes the result back. Alternatives considered: a separate event channel between apps and Dhi (rejected: a second source of truth to keep in sync) and sharing one task table across suites (rejected: exposes AI data to Dharma users). Detailed choices go to design and ADR.

## 6. Requirements Overview

| ID | Requirement | Expected Outcome | Priority |
|---|---|---|---|
| REQ-001 | A task needing a person enters `waiting_on_human` and references a human task | Riddhi task shows the link and state | Must |
| REQ-002 | A human task exists in Dharma, self-contained, assigned to whoever opens it | No AI data visible in Dharma | Must |
| REQ-003 | Completing the human task writes the result back and unblocks the AI task | AI task runnable again | Must |
| REQ-004 | Apps write progress and blocker (with reason) on their task | Dhi shows them | Must |
| REQ-005 | Dhi shows both sides and the link; other apps see AI only; Dharma sees human only | Visibility matches the suite rules | Must |
| REQ-006 | Role in Yojana gates who may act on a task; access granted manually only | Unauthorised actors are refused | Should |

## 7. Risks and Open Questions

### Risks
| Risk | Impact | Mitigation or Investigation |
|---|---|---|
| Cross-suite link goes stale if one side is deleted | Orphaned waiting task | Link is by id; Dhi flags dangling links |
| Two Yojana/Kaala stores drift in schema | Fields differ per suite | One field list shared by both, defined in the contract |
| `feedback` and the new human task overlap | Duplicate review records | Design decides whether review feedback reuses `feedback` |

### Assumptions
- Yojana and Kaala exist separately in Dharma and Riddhi, as stated by the owner; not yet verified in code.
- `needs_person` is the right trigger for the handover; other triggers from the spec are added later.

### Decisions (owner, resolved)
- **Suites:** Dharma is a suite of apps, not a project. Humans plan in Dharma's Yojana and log time in Dharma's Kaala. AI plans in Riddhi's own Yojana and tracks its tasks there. The human part of AI work is a project in Dharma Yojana.
- **State:** only `waiting_on_human` on the task row. No `feedback` status for it (a status there would also need its own comment).
- **Projects:** there is no universal project in Dharma or Riddhi. Each product gets its own project under its release code or temporary name, and a publish product gets a new project at each stage (plot, then novel, then comics, and so on). The Dharma Yojana project has the same name as the Riddhi Yojana project it serves. Other Dhi activities get their own relevant projects in both. A project is created at the start of the product or stage, not on demand during a handover; creating one in any other case needs a human's approval first.
- **Operational project:** one default operational project per business aspect (for example finance, legal) exists in Riddhi Yojana and in Dharma Yojana (the only standing exception to "no universal project"). Each holds the discussion between AI and humans about that aspect. Several per aspect may be needed later; one per aspect is the starting point. To create a project, the AI operations team posts a plan there; the project starts only after a human approves.
- **Roles:** a human is a reviewer by default. When a project is created, Dhi asks whether to use the default workflow or specific roles, and whether to add other humans with roles. Default roles: **editor** (edit and review), **reviewer** (review and add comments), **viewer** (see everything). Editor and reviewer may approve a project plan; viewer may not. A project may define custom roles, and Dhi asks at creation whether a custom role may review, edit or approve.
- **Members:** Dharma Yojana adds the human who logs into Dhi to the project by default and asks whether to add other employees. Later, anyone can ask the Dhi operations team to add a user to a project.
- **Visibility:** people with Dhi access see all projects in Dhi. A project's detail (for example a CEO project) is visible only in its corresponding app.
- **Review feedback** reuses the existing `feedback` content: one comment is one row linked by `task_id` (`text` is the comment). Threading is not native; a thread column is out of scope.
- **First apps to get a review screen (later changes):** Dhi, NaradaSutra, KathaSutra.

### Initial operational projects (per suite)
One per business aspect, taken from the Dhi brainstorming: strategy, operations, commercial and publishing, marketing, technology and R&D, finance, legal and compliance, funding. Three more: **Director** (director decisions and approvals), **Review** (general items a director or another business aspect needs reviewed to run the company; never product review, which lives in the product's own project) and **Status update** (general progress and blocker reports for running the company, with Telegram or mail follow-ups; product status stays in the product project). The list is data, so projects can be added later.

### Open Questions
- None blocking. Names of the aspect projects can change; the list is data.

## 8. Acceptance Summary

- [ ] The handover round trip works for one `needs_person` task end to end.
- [ ] Visibility rules hold for Dharma-only, Riddhi-only and Dhi users.
- [ ] Apps' progress and blockers are visible in Dhi without reading app internals.
- [ ] The role check refuses an unauthorised actor.

## 9. Traceability

- **OpenSpec Change ID:** `human-ai-handover-and-review`
- **Proposed branch:** `feature/human-ai-handover-and-review-contract`
- **Related issues or references:** `dhi/docs/workflows/human-ai-handover.md`
- **Related existing specifications:** `planning/openspec/changes/projects-sprints-and-timelog`, `karma-virtual-studio`
- **Related ADRs:** none yet
- **Knowledge consulted:** [Project workspaces](../../../../knowledge/concepts/project-workspaces.md), [App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md), [Project sheets](../../../../backend/knowledge/concepts/project-sheets.md), [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md), [Write path](../../../../backend/knowledge/concepts/write-path.md)

## 10. Readiness Review

- [x] The problem and motivation are clear.
- [x] Goals and success criteria are observable.
- [x] Scope and non-goals are explicit.
- [x] Important stakeholders, constraints, and dependencies are identified.
- [x] Assumptions and unresolved questions are visible.
- [ ] The proposal is consistent with existing specifications (Yojana/Kaala split in Riddhi not yet verified).
- [ ] Significant ambiguities have been challenged and resolved, or explicitly recorded.
- [x] The change has a stable OpenSpec ID.

**Status:** Draft
