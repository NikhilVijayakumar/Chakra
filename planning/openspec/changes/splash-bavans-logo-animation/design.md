# Design: splash-bavans-logo-animation

## 1. Overview

### Purpose

Replace the default splash's unrelated letter-highlight effect with the BAVANS wordmark and the reveal motion already established in Drishti, without changing the gate sequence or public props.

### Scope

- `frontend/src/library/renderer/Splash.tsx`
- The bundled BAVANS wordmark module
- `frontend/src/library/renderer/Splash.test.tsx`
- Renderer exports if a new module is exported

### Design Principles

- Presentation-only renderer: no CLI, main-process or data access.
- Reuse the approved brand artwork instead of redrawing it.
- Reduced motion is a first-class path, not a fallback.
- Keep the existing public surface stable.

## 2. Context and Constraints

### Current State

`Splash.tsx` owns a timer that highlights each letter and then calls `onDone`. `ChakraGate.tsx` renders `Splash` during the `splash` phase and switches to `boot` in `onDone`. The renderer is a React/MUI component library compiled by `tsc` (`tsconfig.lib.json`), so `.svg` imports are not resolvable at library build time.

### Constraints

- Technical: ship the wordmark as a typed TypeScript module rather than an imported `.svg` asset.
- Security and privacy: no new data or external requests.
- Performance: the wordmark is a single static inline SVG; the reveal is CSS-only.
- Compatibility: keep `SplashProps`, `ChakraGate` and `screens.splash` unchanged.
- Operational: none; no migration or configuration.

### Existing Decisions and Conventions

The library is presentation-only ([library surface](../../../../frontend/knowledge/concepts/library-surface.md)) and sits in the renderer behind the gate ([frontend architecture](../../../../frontend/knowledge/architecture/electron-and-dependencies.md)). No existing ADR conflicts with a local CSS reveal.

## 3. Requirements and Traceability

| Requirement or Spec Reference | Design Element | Verification Approach |
|---|---|---|
| REQ-001 | `BavansLogo` markup and accessible name | Component test queries role `img` / name `BAVANS` |
| REQ-002 | Scoped CSS keyframes and group delays | Inspect shipped CSS; component test with fake timers |
| REQ-003 | Reduced-motion media query and shorter timer | Existing timing comparison test |
| REQ-004 | Unchanged `SplashProps`; single `onDone` timer | Existing `ChakraGate` tests and splash timing test |
| REQ-005 | Tagline rendered below the logo | Component test asserts tagline text |

## 4. Architecture and Design

### Architectural Approach

Embed the approved wordmark markup in the renderer and animate its existing semantic groups (`#letter-v`, `#letter-b`, `#letter-a1`, `#letter-a2`, `#letter-n`, `#letter-s`) with a scoped stylesheet injected by the splash. The splash owns completion timing and calls `onDone`.

### Components and Responsibilities

| Component | Responsibility | Dependencies |
|---|---|---|
| `Splash.tsx` | Compose wordmark and tagline; time `onDone`; inject scoped CSS | React, MUI, wordmark module |
| `bavansLogo.ts` | Export the static wordmark markup | none |
| `Splash.test.tsx` | Verify wordmark, tagline and reduced-motion timing | Vitest, Testing Library |

### Interfaces and Contracts

The only interface is the existing `Splash` component contract described in `api-contract.md`. No new IPC or CLI contract is introduced.

### Key Workflows

1. Gate enters `splash` and renders `Splash`.
2. Splash injects the scoped stylesheet and renders the wordmark.
3. Each letter group animates in with its delay.
4. The sprite completes; the splash timer calls `onDone`.
5. Gate moves to `boot`.

## 5. Data and State Management

Not applicable. The splash holds no persistent state; the only state is the timer.

## 6. Error Handling and Resilience

| Failure Scenario | Expected Behavior | Recovery or Mitigation |
|---|---|---|
| Animation never finishes visually | `onDone` still fires from the timer | Timer is independent of CSS completion |
| Reduced motion is requested | Animation is skipped, timer is short | Media query plus shorter timeout |
| Multiple splash mounts | Each mount clears its timer on unmount | `useEffect` cleanup |

## 7. Security and Privacy

No material impact. The wordmark is static, bundled markup with no scripts, external URLs or user data.

## 8. Quality Attributes

| Attribute | Requirement or Constraint | Design Response | Verification |
|---|---|---|---|
| Accessibility | Wordmark has an accessible name; reduced motion respected | `role="img"`/`aria-label` from the SVG plus reduced-motion CSS | Component test and CSS inspection |
| Performance | Lightweight, no layout thrash | Inline static SVG, CSS transform/opacity only | Inspection |
| Maintainability | Single source for the wordmark markup | Dedicated `bavansLogo.ts` module | Review |
| Compatibility | Props and gate unchanged | Keep `SplashProps` and `ChakraGate` untouched | Existing gate tests |

## 9. Testing and Verification Strategy

### Behavioral Verification

Cover the wordmark render, tagline, reduced-motion speed and gate hand-off.

### Test Strategy

- Component/unit tests with Vitest and Testing Library (jsdom).
- Existing `ChakraGate` tests for the splash-to-boot seam.
- Typecheck and lint for the library build.

### Testability

`prefers-reduced-motion` is injected via `window.matchMedia`, matching the existing test pattern. Fake timers drive `onDone`.

### Verification Evidence

Record test output, typecheck and lint results in `verification.md`.

## 10. Implementation and Migration Considerations

### Implementation Order

1. Add the wordmark module.
2. Rework `Splash.tsx`.
3. Update tests.
4. Run typecheck, tests and lint.

### Migration and Rollout

No migration. Consumers receive the new splash automatically; `screens.splash` remains the opt-out.

### Documentation and Operations

Update the frontend knowledge log if the splash behavior becomes a durable library fact.

## 11. Architecture Decision Checkpoint

- **New ADR required:** No
- **Related ADRs:** None
- **Decision rationale or checkpoint reference:** Reusing approved brand artwork with scoped CSS is local, reversible and does not alter system boundaries. See `adr.md`.

## 12. Risks, Trade-offs, and Open Questions

### Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Wordmark markup drifts from the Drishti source | Visual inconsistency | Store the copied source path and date; treat as a brand asset |
| Timer and CSS duration diverge | Blank splash or truncated reveal | `onDone` timer is slightly longer than the longest animation |

### Trade-offs

Embedding the markup duplicates the Drishti asset inside Chakra. This is accepted because the library build cannot import arbitrary SVG files, and the wordmark is stable brand artwork.

### Open Questions

None.

## 13. Traceability

- **OpenSpec Change ID:** `splash-bavans-logo-animation`
- **Proposal:** `proposal.md`
- **Specifications:** `specs/splash-wordmark/spec.md`
- **ADRs:** `adr.md`
- **Tasks:** `tasks.md`
- **Related existing architecture and documentation:** `frontend/knowledge/concepts/library-surface.md`, `frontend/knowledge/architecture/electron-and-dependencies.md`

## 14. Design Readiness Review

- [x] The design addresses the approved proposal and applicable specifications.
- [x] Component responsibilities and boundaries are clear.
- [x] Relevant interfaces, contracts, and workflows are defined.
- [x] Applicable data, failure, security, and quality concerns are addressed.
- [x] Testing and verification approaches are defined.
- [x] Existing architectural decisions and team conventions are respected.
- [x] The ADR checkpoint is complete.
- [x] Risks and unresolved questions are explicit.
- [x] The design is sufficiently detailed to derive implementation tasks.

**Status:** Ready for task breakdown
