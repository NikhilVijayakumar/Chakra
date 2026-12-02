# Specifications: splash-bavans-logo-animation

## ADDED Requirements

### Requirement: BAVANS wordmark is rendered

The default splash SHALL render the BAVANS wordmark as an image with the accessible name `BAVANS`, and SHALL keep the configured tagline visible below it. See [Chakra UI library surface](../../../../../../frontend/knowledge/concepts/library-surface.md).

#### Scenario: Default splash renders the wordmark

- **GIVEN** a consumer renders `ChakraGate` without a `screens.splash` override
- **WHEN** the splash phase is displayed
- **THEN** an image role named `BAVANS` is present
- **AND** the configured tagline is present

#### Scenario: Consumer override is unaffected

- **GIVEN** a consumer supplies `screens.splash`
- **WHEN** `ChakraGate` enters the splash phase
- **THEN** the consumer's splash is rendered instead of the default wordmark

### Requirement: Staggered letter reveal

The wordmark SHALL reveal each semantic letter group with the Drishti stagger and motion: a 520ms fade-and-rise in which the group moves from 6px below with zero opacity to its resting position with full opacity. The `letter-v` group starts at 80ms, `letter-b` at 240ms, and `letter-a1`, `letter-a2`, `letter-n` and `letter-s` at 400ms.

#### Scenario: Wordmark reveals in the established order

- **GIVEN** the default splash is displayed with normal motion
- **WHEN** the reveal runs
- **THEN** the V group starts before the B group
- **AND** the B group starts before the A/N/S groups
- **AND** each group moves from 6px lower with zero opacity to its resting position with full opacity

### Requirement: Reduced motion

When `prefers-reduced-motion: reduce` matches, the splash SHALL disable the letter animation and SHALL call `onDone` sooner than in the normal path. See [Chakra frontend architecture](../../../../../../frontend/knowledge/architecture/electron-and-dependencies.md).

#### Scenario: Reduced motion completes faster

- **GIVEN** the user prefers reduced motion
- **WHEN** the splash mounts
- **THEN** no letter-group animation is applied
- **AND** `onDone` is called before the normal animation would finish

#### Scenario: Reduced-motion assistive view

- **GIVEN** the user prefers reduced motion
- **WHEN** the splash is inspected
- **THEN** the `BAVANS` image and the tagline are still exposed
- **AND** no motion is required to perceive them

### Requirement: Splash completion contract is preserved

`Splash` SHALL keep accepting `brand`, `tagline`, optional `letters` and `onDone`, and SHALL call `onDone` exactly once per mount after the reveal. `ChakraGate` SHALL advance to the boot phase without modification.

#### Scenario: Gate advances after the reveal

- **GIVEN** the default splash is mounted
- **WHEN** the reveal completes
- **THEN** `onDone` is called once
- **AND** `ChakraGate` moves to the boot phase

#### Scenario: Consumer splash override still advances

- **GIVEN** a consumer supplies `screens.splash`
- **WHEN** the consumer calls the provided `onDone`
- **THEN** `ChakraGate` moves to the boot phase
