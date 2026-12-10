# Vani work in Riddhi

## ADDED Requirements

### Requirement: Section workflow teams

The shared Studio SHALL expose all active Vani production sections to Samanvaya inside Riddhi. Each section SHALL have its own active team, and every workflow step SHALL resolve to its assigned role and employee.

#### Scenario: Start a song mix in Riddhi

- **GIVEN** the Vani sections have been installed
- **WHEN** a Riddhi user opens Samanvaya and starts a workflow in Vani's Song Production division
- **THEN** its distinct production, evidence, QA and handoff tasks appear with their assignees

### Requirement: Verify product evidence

New workflows SHALL write a production brief, accept the exact Vani result from the operator, verify its project, category and available audio or source integrity, and hold QA and handoff until verification passes. A cue export SHALL carry evidence of acceptance for the exact cue revision.

#### Scenario: Mismatched evidence

- **GIVEN** a ready evidence task and a render ID for the wrong Vani operation
- **WHEN** the operator submits that ID
- **THEN** the task remains available for a corrected ID and QA is held

[Write path](../../../../../../backend/knowledge/concepts/write-path.md)
