# Dhi workflow rollout tasks

## 1. Session handoff and current slice

- [x] Preserve original feedback, evaluated improvements, director approval policy and Dhi renderer in Dhi `c77cdfc` on `develop`.
- [x] Implement advisory start requests, director decisions, a single worker claim, and standing approval controls in Chakra and Dhi source.
- [x] Add Samanvaya Policy defaults for chat guidance, workflow approval reminders, and email subjects and bodies.
- [x] Build/typecheck the Dhi renderer and smoke-check first approval, non-director rejection, single dispatch and revocation with in-memory SQLite and a stub runner. No live execution or migration was performed.

## Verification on database copies

- Manual project start, import and story-run entry points, repository work, and the new `product_work` schedule action share the director ledger. The known Samanvaya, Yojana and Vyasa callers handle pending approvals and passed typechecking. Verify any other deployed clients before activation.
- Your Reviews shows dispatch states. A recorded advisory run can be reconciled after restart. Reminder preparation has bounded retries. Interrupted product dispatch without a confirmed result remains visible for reconciliation. The source binds execution to the request, app, companies and current definition. Runtime resource enforcement and standing grant changes are still open.
- Copied databases had two eligible directors. A plot start waited for authorization, rejected a second decision and created one project with 159 workflow tasks. A synthetic story record tested version acceptance and a separately approved novel start. A later approved version triggered the scoped handoff impact report. This used synthetic creative output and did not run the full model or timed reviewer path.
- The seed took the copied studio from eight Dhi workflows to 17. Thirteen had substantial phases. Rerunning and reopening preserved IDs and definitions. Nine new advisory definitions accept evidence in their brief. The owning-app evidence integrations are still listed below.
- Smriti skipped workflow approval, link, inbox and outbox rows for the Dhi database. A synthetic round-trip retained ordinary Dhi records and restored these four tables empty.

## 2. Finish authorization and recovery

- [x] Gate configured advisory and reminder schedules. Request approval and advance the schedule clock in one SQLite transaction. Recheck a schedule before dispatch and queue local work before trying the transport. Smoke-checked reminder approval, stale occurrence rejection, one-time reuse, and no dispatch after pausing the schedule with in-memory SQLite.
- [x] Gate built-in Sunday availability requests and compliance and funding deadline reminders. Deduplicate by occurrence, recheck the current template and record or recipient, and keep a named obligation from falling back to broadcast.
- [ ] Apply the shared gate to manual and scheduled product starts and entry points that can bypass the Dhi office. Keep existing task review and creative acceptance separate.
- [ ] Reconcile interrupted dispatch and report queue, expiry, stale definition and retry state in Dhi. Enforce approved resource, company and tool boundaries, including a change to an existing grant. Keep failed schedule requests visible with a bounded retry policy.
- [ ] Verify display and authority from Dhi and Telegram. Add safe Telegram start decisions only when the director can inspect the scope, or keep first approval in Dhi. Prove one human decision wins on competing requests and on restart.
- [x] Add and verify the Smriti rules for new workflow approval records and notification content. Apply the updated backup tooling before enabling unattended operation.

## 3. Complete Samanvaya definitions in pilot order

- [ ] Audit the eight existing advisory workflows and phase seed on a copy. Make substantive phases, task links, outputs and review questionnaires editable in Samanvaya. Keep lightweight observation proportional. Verify seeded data survives restart and that reruns preserve edits and IDs.
- [ ] W-P1 and W-P2: complete the company plan, product selection, director inputs, NaradaSutra or Vyasa evidence, budget assumptions, and review capacity.
- [ ] W-D1 and W-D2: build division planning and upstream acceptance checks from the existing Plans, Ready and graph paths.
- [ ] W-O1, W-O2, W-X1 and W-V1: consolidate blockers, improve forecasts with explicit holds and stable release IDs, use external work evidence and report accepted deliverables.
- [ ] W-R1 and W-R2: integrate release readiness and retrospective with NaradaSutra publishing, distinct publication approval, and minimum pre-release budget and licence checks.
- [ ] W-C1 and W-C2: keep Sunday commitments and Kaala actuals, then prove owning-app handover, rejection, timing and resumption with stable project IDs.
- [ ] W-H1 and W-T1: bring AI employee review into Dhi and compare model, harness and tool options using acceptance, rework, human time and cost evidence.
- [ ] Link named output and review templates where useful, finish editable notification templates and surface them in the Samanvaya editor. Keep protocol parsing and permissions in code.

## 4. Pilot, data, and follow-up

- [ ] Run an Entertainment KathaSutra plot workflow and one downstream handoff on separate copies of the Dhi and Riddhi databases. Verify that app ownership and business ownership can be distinguished and that sensitive content does not enter shared task metadata.
- [ ] Add version-aware change impact and selective rework evidence to Chakra's existing graph. Capture queued, running, waiting, accepted and retried timestamps and available resource use. Document missing evidence instead of inferring causation.
- [ ] Decide whether the pilot justifies resource scheduling or richer forecasts. Keep generalized optimization, process mining and the digital twin deferred until measurements justify them.
- [ ] After the pilot, apply the reviewed seed or migration to the live data, rebuild installed components, and verify Smriti captures the intended state. Update the Dhi catalog and both repositories' handoff records. Record the local and remote refs actually available.
