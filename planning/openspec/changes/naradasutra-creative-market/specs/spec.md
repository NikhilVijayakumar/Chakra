# Naradasutra: creative direction and market

## Requirement: Naradasutra owns creative direction and market data
The system SHALL keep creative layers, directions, briefs, market projects, domain reports, release plans, IP strategy and publishing channels in Naradasutra's data folder under Karma's common data.

#### Scenario: KathaSutra reads, never writes
- GIVEN creative layers edited in Naradasutra
- WHEN KathaSutra composes a prompt for a step
- THEN the prompt contains the layers as Naradasutra stores them and KathaSutra has written nothing to that folder

## Requirement: Prompts do not change
The system SHALL produce, for every genre and release type, the same composed creative text after the move as before.

#### Scenario: Golden composition
- GIVEN the data of the existing KathaSutra install
- WHEN `creative compose` runs in Naradasutra and in KathaSutra's reader
- THEN both outputs equal the output recorded before the move
