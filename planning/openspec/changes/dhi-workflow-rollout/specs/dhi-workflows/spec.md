## ADDED Requirements

### Requirement: Director approval precedes workflow execution

Chakra SHALL require a decision by an authenticated human director before the first execution of a workflow within a defined company and execution scope. Each later run SHALL follow the director's selected mode, expiration, boundaries and mandatory checkpoints. Without an applicable authorization the run waits for a decision. Material scope or definition changes require a new decision.

#### Scenario: A workflow is requested for the first time

- **WHEN** Dhi or a product app receives a first request, including from a schedule
- **THEN** it records the scope for review and waits for a director before creating executable work or calling a model

#### Scenario: A director changes future approval behavior

- **GIVEN** a director has approved a workflow scope and selected a mode
- **WHEN** a later matching request arrives or the director stops the grant
- **THEN** the service asks every time, applies conditional escalation, or uses standing approval as configured
- **AND** after a stop it requires a fresh decision for any run that has not been authorized individually or started

#### Scenario: A repeated or competing decision arrives

- **WHEN** two requests answer the same pending decision or the worker restarts
- **THEN** Chakra records a single decision and prevents duplicate dispatch
- **AND** an interrupted dispatch is visible and can be reconciled before another run starts

### Requirement: Workflows and communication use editable definitions

Samanvaya SHALL expose the active Dhi workflows, task and role templates, planning and output templates, review questionnaires, and configurable chat guidance, notification text and email subject and body. Chakra SHALL enforce authorization, input validation and the approval-card protocol independently of editable templates. Local status and Dhi or Telegram notifications SHALL refer to the same run and decision where a channel supports that action.

#### Scenario: A director reviews an approved production workflow

- **GIVEN** a product workflow includes a mandatory review checkpoint
- **WHEN** the run reaches that checkpoint under standing approval
- **THEN** it waits for the owning-app review and resumes or returns the correct step after the decision
- **AND** Yojana holds safe tracking metadata and a reference to private work

### Requirement: Dhi reports impact using provenance

Dhi SHALL show direct and indirect effects using approved artifact version links and identify missing evidence. The analysis SHALL preserve company access boundaries and require authorized product work before applying rework. Use Chakra's existing graph and run evidence. [Shared data](../../../../../../knowledge/concepts/app-registry-and-shared-data.md) · [CLI contract](../../../../../../backend/knowledge/concepts/cli-contract.md) · [Host IPC](../../../../../../frontend/knowledge/concepts/library-surface.md)

#### Scenario: An upstream plot changes after handoff

- **WHEN** a director compares two approved artifact versions
- **THEN** Dhi shows the affected open and completed work separately and identifies missing provenance
