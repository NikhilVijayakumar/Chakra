# Change Proposal: splash-bavans-logo-animation

## 1. Problem and Motivation

### Current Situation

The renderer splash (`frontend/src/library/renderer/Splash.tsx`) reveals the `brand` string one character at a time with an opacity/scale highlight and then calls `onDone`. `ChakraGate` owns the splash-to-boot transition and already allows a full `screens.splash` override.

Drishti now ships the BAVANS wordmark animation: `public/assets/logo/bavans-logo-motion.svg` plus the staggered reveal in `docs/mockup/BAVANS-website-mockup-v4.html` (`#letter-v` at 80ms, `#letter-b` at 240ms, `#letter-a1/a2/n/s` at 400ms, 520ms `logoIn` fade-and-rise, disabled by `prefers-reduced-motion`).

### Problem

Chakra's splash uses an unrelated letter-highlight effect. The product is branded as a BAVANS product in the mockups and brand spec, so the splash should use the BAVANS wordmark and its established motion instead of a second, inconsistent animation.

### Evidence

- Verified: `frontend/src/library/renderer/Splash.tsx` maps `brand` to letters and highlights them on a timer.
- Verified: `frontend/src/library/renderer/ChakraGate.tsx` renders `Splash` with `brand`, `tagline`, `letters`, `onDone` and does not depend on the inner animation.
- Verified: Drishti's `bavans-logo-motion.svg` contains semantic groups `letter-b`, `letter-a1`, `letter-v`, `letter-a2`, `letter-n`, `letter-s`.
- Verified: Drishti's `BAVANS-website-mockup-v4.html` applies the staggered `logoIn` keyframes and disables them for `prefers-reduced-motion`.
- Verified: `docs/mockup/assets/brand/brand-spec.md` names the "Chakra letter animation (BAVANS splash)" as the signature detail.

Relevant knowledge: [Chakra UI library surface](../../../../frontend/knowledge/concepts/library-surface.md) records the gate that sequences the splash; [Chakra frontend architecture](../../../../frontend/knowledge/architecture/electron-and-dependencies.md) confirms the renderer is presentation-only; [Library and CLI split](../../../../knowledge/concepts/library-and-cli-split.md) keeps this change inside the UI library.

## 2. Desired Outcome

The Chakra splash shows the BAVANS wordmark and plays the same staggered letter reveal as Drishti, then hands control to the existing gate.

### Goals

- [ ] Render the BAVANS wordmark in the default splash.
- [ ] Reproduce Drishti's staggered fade-and-rise reveal with the same delays and duration.
- [ ] Keep the `Splash` props and `onDone` contract, so `ChakraGate` and consumer overrides are unchanged.
- [ ] Respect `prefers-reduced-motion` by skipping the reveal and completing sooner.
- [ ] Keep the tagline visible below the wordmark.

### Success Criteria

- [ ] A splash render exposes an accessible "BAVANS" image and the configured tagline.
- [ ] The reveal uses the Drishti group order and delays.
- [ ] Reduced motion completes faster than the normal animation.
- [ ] `ChakraGate` still advances from splash to boot without modification.
- [ ] Frontend typecheck, tests and lint pass.

## 3. Scope

### In Scope

- The default `Splash` renderer and its tests.
- The BAVANS wordmark markup shipped with the renderer.
- Accessibility name and reduced-motion behavior.

### Out of Scope

- Changing the gate phase order, boot checks, login or CLI behavior.
- Changing `screens.splash`, `splashLetters` or other public props.
- Changing the BAVANS artwork or brand colors.
- Adding a general-purpose logo/theme system.

### Constraints

- No renderer asset may require a runtime file fetch or a bundler-specific import in the `tsc` library build.
- The splash must not delay `onDone` longer than the existing normal path by an unbounded amount.
- The animation must be cosmetic only; the gate transition must not depend on it.

## 4. Stakeholders and Impact

- **Primary stakeholders:** Chakra UI consumers and BAVANS product owners.
- **Affected components or capabilities:** renderer splash, its unit tests.
- **Dependencies:** React and MUI already used by the renderer.
- **Compatibility considerations:** The `Splash` prop shape and `ChakraGate` behavior remain compatible.

## 5. Proposed Direction

Embed the BAVANS wordmark as a renderer module and style its existing semantic letter groups with scoped CSS keyframes derived from Drishti. The splash keeps the same props; `brand` remains part of the public type for compatibility but the wordmark is fixed. `onDone` fires after the reveal (or after a short reduced-motion delay), preserving the gate's sequencing.

Alternatives considered: (a) load the SVG at runtime — rejected because the library build cannot resolve arbitrary `.svg` imports; (b) show `brand` text with the same motion — rejected by the accepted product direction to use the actual BAVANS wordmark; (c) add a configurable logo system — out of scope.

## 6. Requirements Overview

- REQ-001: The default splash renders the BAVANS wordmark with an accessible name.
- REQ-002: The wordmark reveals letter groups with Drishti's stagger and duration.
- REQ-003: Reduced motion disables the reveal and completes faster.
- REQ-004: The splash keeps its props and completes through `onDone`.
- REQ-005: The tagline remains visible and the gate remains unchanged.

See `specs/splash-wordmark/spec.md`.
