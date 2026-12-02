# Architecture Decision Record: splash-bavans-logo-animation

## 1. Decision Status

- **Status:** Not Required
- **Date:** 2026-12-02
- **OpenSpec Change ID:** `splash-bavans-logo-animation`
- **Decision owners:** Chakra UI maintainers
- **Related artifacts:** `proposal.md`, `design.md`, `specs/splash-wordmark/spec.md`

## 2. Decision Checkpoint

- [ ] **New decision required:** This change introduces or alters a significant architectural decision.
- [ ] **Existing decision applies:** An existing ADR governs this decision.
- [x] **No new ADR required:** The change does not introduce a significant architectural decision.

### Rationale

The change replaces the content and motion of one presentational component. It does not alter process boundaries, IPC, the CLI contract, data ownership, authentication or the gate workflow. The wordmark is static bundled markup and the reveal is scoped CSS. The decision is reversible by restoring the previous `Splash.tsx` and removing the wordmark module, so it does not warrant a durable ADR.

## 3. Traceability

- **OpenSpec Change ID:** `splash-bavans-logo-animation`
- **Related proposal:** `proposal.md`
- **Related design:** `design.md`
- **Related specifications:** `specs/splash-wordmark/spec.md`
