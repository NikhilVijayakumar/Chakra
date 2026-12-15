# Tasks: naradasutra-publishing-options

Nothing below is built. Order matters.

## 1. Data and commands (NaradaSutra backend)
- [x] 1.1 Option record and store (`publishing-options`), migration from `channels.yaml` (one record per channel and format).
- [x] 1.2 `option list`, `option save`, `option propose`, `option decide` with decision history.
- [x] 1.3 `save_plan` and `recommend` accept approved options only; one-time report of existing plans that use others.
- [x] 1.4 Extend `_share_release_evidence` with options and decisions (read-only).
- [x] 1.5 Tests: a rejected or undecided option cannot be planned; a decision keeps its history.

## 2. Screen (NaradaSutra frontend)
- [x] 2.1 Options tab: per-product list, detail panel, alternatives side by side, decision history.
- [x] 2.2 "Send to Dhi" for selected candidates.
- [x] 2.3 Release plan lists only approved options as selectable; others greyed with state and reason.

## 3. Workflow (Samanvaya, Dhi)
- [x] 3.1 Defined by `scripts/dhi_publishing_options_seed.py` (not run on live data yet). Cross-section views (Finance, Operations, Legal) are requested by the director through the existing Financial review, Delivery and release forecast and Compliance review workflows, because a division resolves only its own section's roles. Define "Publishing options decision" in Dhi, section Commercial, with the roles and steps of the design; seed script like `narada_studio_seed.py`.
- [x] 3.2 `publishing options-propose` and `options-decide` in `backend/src/chakra_backend/publishingoptions.py`. Post the proposal with `proposal.post` to "Commercial and Publishing"; handle the decision and call `publishing option decide`.
- [ ] 3.3 Check every step resolves to a person (`workflowShow`) and run the workflow on a copy of the data.

## 4. Filling the options
- [ ] 4.1 W2 and M?3 results are saved as candidate options with evidence (a step that calls `option save`).
- [ ] 4.2 First pass by hand for one division (Psychological thriller × Comics); confirm the field list with the owner before the other divisions.

## 5. Decisions
- [x] Answered by the owner on 2026-12-16; see `proposal.md`: one proposal per division, per-option approval, rejection stands until reopened, own cost included where known, any Dhi user decides.

Built on branch `feature/publishing-options` of NaradaSutra (worktree `Naradasutra-options`): backend `c5ff078`, frontend `270a917`. Not yet done: 3.3 run on a copy through Samanvaya and Dhi, 4.1 the W2 and M?3 steps that call `option save`, 4.2 first division by hand.
