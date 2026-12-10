# Vani dialogue production

## ADDED Requirements

### Requirement: Start a Vani dialogue workflow

Samanvaya SHALL list a Dialogue Production workflow for Vani. Starting it SHALL assign submit, take verification, QA sign-off, and handoff tasks to the division's active virtual employees.

#### Scenario: Approved script and configured voices

- **GIVEN** a Vani TTS project with accepted available defaults for every speaker and an ordered script
- **WHEN** the submission task runs
- **THEN** the exact ordered lines are submitted as a single Vani graph
- **AND** a retry for unchanged input references the same graph and jobs

### Requirement: Verify actual takes before handoff

The workflow SHALL require completed jobs and accepted, available takes in Vani before the QA employee reviews evidence. QA SHALL record a verdict using the Studio sign-off and the production owner SHALL produce an ordered take manifest after QA passes.

#### Scenario: Pending, rejected or missing take

- **GIVEN** a submitted graph with unfinished jobs or a take without an accepted and available Vani render
- **WHEN** verification runs
- **THEN** it reports the affected line and the required next action
- **AND** verification remains runnable and the downstream tasks wait

[App registry and shared data](../../../../../../knowledge/concepts/app-registry-and-shared-data.md)
