# Architecture Decision Record: karma-virtual-studio

## 1. Decision Status

- **Status:** Proposed
- **Date:** 2026-12-05
- **OpenSpec Change ID:** `karma-virtual-studio`
- **Decision owners:** Owner
- **Related artifacts:** `proposal.md`, `design.md`, `specs/`

## 2. Decision Checkpoint

- [x] **New decision required:** Chakra gains a second, local spreadsheet store alongside Google, and its project code becomes workspace-parameterized.
- [ ] **Existing decision applies**
- [ ] **No new ADR required**

### Rationale
Existing decisions ([CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md), [persistent Adhara session](../../../../backend/knowledge/decisions/persistent-adhara-session.md)) cover process model only. Nothing records that Google is the sole shared store or how a second store coexists.

## 3. Context and Problem

Studio data must be fully local, human-editable in Excel, and managed with the same project methodology as company projects. The sync and project code assume one Google spreadsheet client.

## 4. Decision Drivers

- Local only, no Google dependency for the studio
- Human-visible and editable data (Excel)
- Reuse of the proven sync, quarantine and project rules
- Company flow unchanged
- Reliability when Excel holds a file

## 5. Options Considered

### Option A: Local `.xlsx` client behind the existing protocol, per-content store, `Space`-parameterized projects
- **Advantages:** Reuses sync, quarantine, cache, project rules; small diff in sync; Excel stays the editable copy.
- **Disadvantages:** Touches `projects.py` (refactor risk); workbook locking on Windows.
- **Risks and constraints:** Needs `openpyxl`; mitigated by atomic replace, dirty flag and existing tests.

### Option B: Drop spreadsheets for the studio; SQLite plus OKF files only
- **Advantages:** No locking, no new dependency.
- **Disadvantages:** Loses the Excel view the owner wants; needs a different edit surface; does not reuse sync.
- **Risks and constraints:** Diverges from Dharma methodology data shape.

### Option C: Copy the project manager into a separate studio module
- **Advantages:** No risk to company projects.
- **Disadvantages:** About 800 duplicated lines that drift apart.
- **Risks and constraints:** Two project managers to maintain.

## 6. Decision

Option A. `LocalSheets` and `RoutingSheets` implement and wrap the existing `SheetsClient`; registry contents name `store: local`; `projects.py` takes a `Space`. Company defaults reproduce current behavior exactly.

## 7. Consequences

- Positive: one project manager, two stores; studio works offline and without Google; the same pattern can later host other local contents.
- Negative: `openpyxl` becomes a dependency and is bundled in the executable; a locked workbook defers pushes.
- Follow-ups: runner, benchmark, portraits and review changes build on these contents; revisit the store if workbooks grow too large for per-call loading.

## 8. Review

- [x] Alternatives considered
- [x] Consequences recorded
