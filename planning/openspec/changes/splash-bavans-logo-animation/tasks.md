# Implementation Tasks: splash-bavans-logo-animation

- **OpenSpec Change ID:** `splash-bavans-logo-animation`
- **Status:** Implemented, pending review and merge
- **Related artifacts:** `proposal.md`, `specs/splash-wordmark/spec.md`, `design.md`, `adr.md`, `verification.md`
- **Knowledge references:** [Chakra UI library surface](../../../../frontend/knowledge/concepts/library-surface.md), [Chakra frontend architecture](../../../../frontend/knowledge/architecture/electron-and-dependencies.md), [Library and CLI split](../../../../knowledge/concepts/library-and-cli-split.md)

## Task Planning Rules

- Organize work into logical phases and implementation slices.
- Map tasks to relevant requirements, scenarios, design elements, or the ADR.
- Prefer small tasks that produce independently verifiable progress.
- Use test-first development where applicable.
- Do not mark a task complete without implementation and verification evidence.

---

## 1. Preparation and Baseline

- [x] 1.1 Review the proposal, specification, design and ADR checkpoint.
- [x] 1.2 Inspect the existing splash, gate, tests and Drishti wordmark source.
- [x] 1.3 Confirm the working branch follows project Git policy and includes the change ID. (`feature/splash-bavans-logo-animation`)
- [x] 1.4 Record the baseline frontend test result before the change. (14 splash/gate tests passed)

## 2. Implementation Slice: Wordmark asset

**Traceability:** REQ-001; scenarios "Default splash renders the wordmark", "Consumer override is unaffected".

- [x] 2.1 Add the BAVANS wordmark as a typed renderer module so the `tsc` library build does not depend on a `.svg` loader. (`frontend/src/library/renderer/bavansLogo.ts`)
- [x] 2.2 Confirm the module preserves the semantic letter groups and the `role="img"` / `aria-label="BAVANS"` accessible name.

## 3. Implementation Slice: Staggered reveal

**Traceability:** REQ-002, REQ-003, REQ-004, REQ-005; scenarios "Wordmark reveals in the established order", "Reduced motion completes faster", "Gate advances after the reveal", "Reduced-motion assistive view".

- [x] 3.1 Add or update the splash test to assert the wordmark, tagline and reduced-motion timing; confirm it fails for the intended reason.
- [x] 3.2 Rework `Splash.tsx` to render the wordmark, keep the tagline and inject scoped reveal CSS with Drishti's group delays.
- [x] 3.3 Keep `SplashProps` unchanged and call `onDone` once after the reveal; use a shorter timer under reduced motion.
- [x] 3.4 Run the splash and gate tests and confirm they pass. (15 passed)

## 4. Integration and Cross-Cutting Work

- [x] 4.1 Verify `ChakraGate` still renders the default splash and advances to boot without modification.
- [x] 4.2 Verify `screens.splash` still overrides the default.
- [x] 4.3 Verify accessibility and reduced-motion behavior.

## 5. Final Verification

- [x] 5.1 Run `npm run typecheck`.
- [x] 5.2 Run the frontend test suite. (40 passed)
- [x] 5.3 Run `npm run lint`. (0 errors; existing warnings)
- [x] 5.4 Verify each in-scope specification requirement and scenario.
- [x] 5.5 Record commands, outcomes and unverified checks in `verification.md`.

## 6. Documentation and Handover

- [x] 6.1 Update the frontend knowledge log if the splash behavior is a durable library fact.
- [x] 6.2 Record deviations and follow-up work.
- [x] 6.3 Prepare the change summary with requirement-to-evidence links.

## 7. Review, Merge, and Archive

- [x] 7.1 Review the diff and confirm all in-scope requirements are addressed.
- [x] 7.2 Merge into `develop` only after required review and verification. (merge commit `3458cc2`)
- [x] 7.3 Confirm integration before archiving the OpenSpec artifacts.
- [ ] 7.4 Archive the change and preserve traceability.

---

## Verification Record

| Check | Command or Evidence | Result | Notes |
|---|---|---|---|
| Unit tests | `npm test` | Passed | 6 files, 40 tests |
| Integration / acceptance tests | `ChakraGate.test.tsx` within `npm test` | Passed | Splash-to-boot seam intact |
| Build and static checks | `npm run typecheck`, `npm run build:lib`, `npm run lint` | Passed | Lint 0 errors; pre-existing warnings |
| Specification coverage | `verification.md` requirement-to-evidence table | Verified | REQ-001..REQ-005 |
| Other applicable checks | `openspec validate`, `verify_knowledge.py` | Passed | Change valid; knowledge clean |

## Completion Summary

- **Implementation status:** Complete; pending review and merge
- **Requirements verified:** REQ-001 through REQ-005
- **Outstanding failures or risks:** Packaged Electron visual and screen-reader walkthrough not performed (recorded in `verification.md`)
- **Known deviations:** `brand` and `letters` remain in `SplashProps` for compatibility but the default splash uses the fixed BAVANS wordmark
- **Pull request:** Not created
- **Archive status:** Not Archived
