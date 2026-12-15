# Tasks: naradasutra-publishing-options

Nothing below is built. Order matters.

## 1. Data and commands (NaradaSutra backend)
- [ ] 1.1 Option record and store (`publishing-options`), migration from `channels.yaml` (one record per channel and format).
- [ ] 1.2 `option list`, `option save`, `option propose`, `option decide` with decision history.
- [ ] 1.3 `save_plan` and `recommend` accept approved options only; one-time report of existing plans that use others.
- [ ] 1.4 Extend `_share_release_evidence` with options and decisions (read-only).
- [ ] 1.5 Tests: a rejected or undecided option cannot be planned; a decision keeps its history.

## 2. Screen (NaradaSutra frontend)
- [ ] 2.1 Options tab: per-product list, detail panel, alternatives side by side, decision history.
- [ ] 2.2 "Send to Dhi" for selected candidates.
- [ ] 2.3 Release plan lists only approved options as selectable; others greyed with state and reason.

## 3. Workflow (Samanvaya, Dhi)
- [ ] 3.1 Define "Publishing options decision" in Dhi, section Commercial, with the roles and steps of the design; seed script like `narada_studio_seed.py`.
- [ ] 3.2 Post the proposal with `proposal.post` to "Commercial and Publishing"; handle the decision and call `publishing option decide`.
- [ ] 3.3 Check every step resolves to a person (`workflowShow`) and run the workflow on a copy of the data.

## 4. Filling the options
- [ ] 4.1 W2 and M?3 results are saved as candidate options with evidence (a step that calls `option save`).
- [ ] 4.2 First pass by hand for the six products; confirm the field list with the owner on one product before the rest.

## 5. Decisions needed first
- [ ] Answer the five open questions in `proposal.md`.
