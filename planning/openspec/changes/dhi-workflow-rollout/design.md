# Rollout design

Samanvaya manages versioned definitions, role and task templates and editable communication policy. Chakra decides whether a run may start, claims work once and persists outcomes. Dhi owns advisory context and director review. Riddhi and Dharma retain their existing project pair, and Yojana carries safe titles, statuses and Dhi references. Product apps execute and review their actual product work. Smriti backs up the live data independently of source Git history. [Shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md) · [CLI](../../../../backend/knowledge/concepts/cli-contract.md) · [Host bridge](../../../../frontend/knowledge/concepts/library-surface.md)

## Current implementation

`backend/src/chakra_backend/dhiapproval.py` stores advisory requests in Dhi's SQLite database. Its fingerprint covers the exact input, company scope, execution settings, workflow steps and referenced task templates. The worker claims a queued record before creating work. `ai_decides` currently permits only unchanged local service requests. Everything ambiguous asks again. Stopping an active grant returns unstarted reusable requests to pending. A crash midpoint requires manual reconciliation before resubmission.

The notification copy and email subject/body are `notice` policies. The chat guidance is an `advice` policy. Approval card syntax stays in code. Default rows are loaded on demand. Configured advisory and reminder schedules use the same ledger. The worker claims each occurrence by updating the schedule clock and recording approval in one SQLite transaction. A later dispatch checks that the schedule is still enabled and its settings still match. Local schedule and dispatch work run before the delivery connectivity check.

Built-in Sunday availability, compliance and funding requests also use the ledger. The grant binds the rule, company scope, template or rendered deadline text, and fixed recipient where applicable. The date and Sunday prompt slot identify an occurrence without changing the grant. Dispatch rejects past occurrences or changed rules. Availability selects only linked active employees who have not reported the current week's hours. A named obligation whose recipient is unavailable does not become a group broadcast.

The live database has not been re-seeded. The current data repository is `E:\BAVANS\Dev\Data`; Smriti's separate local Git backup is `E:\BAVANS\Dev\BAVANS-Data`. The last verified earlier Dhi data backup was `24beaa6`. Restore or migrate on a copy first. Installation paths and configuration are per machine.

## Next slices

Enforce authorization at product dispatch. Add interruption reconciliation and verify authority, privacy and scope across all channels. Check product review and planning dependencies before applying the existing phase seed, since a shared kickoff path must obey the same gate. Pilot one Entertainment plot and handoff even though its producing app belongs to Software Solution. Record both business ownership and app identity explicitly. Extend existing graph queries with an artifact version relation and minimal events for waiting, completion, acceptance and rework. Plan capacity improvements after the pilot measures which wait dominates.
