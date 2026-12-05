# Specifications: asset-porting

- **OpenSpec Change ID:** `karma-virtual-studio`
- **Related:** [App registry and shared data](../../../../../../knowledge/concepts/app-registry-and-shared-data.md), [Project workspaces](../../../../../../knowledge/concepts/project-workspaces.md)

## Capability: Asset porting

### Purpose
Replace the existing agents, skills and tasks of the Karma apps with virtual employees: whatever maps to a role is ported as a role template with task templates, skills stay one shared library referenced by id, software-development skills stay where they are, and everything else is discarded with a recorded reason.

### Requirements

#### Requirement: Read-only inventory

The system SHALL list the agents, skills and tasks found in an app repository without modifying that repository.

##### Scenario: Inventory
- **GIVEN** an app repository path
- **WHEN** the inventory runs
- **THEN** every agent, skill and task found is listed with its kind, name, source file and a short description
- **AND** no file in the repository is created, changed or deleted

##### Scenario: Unreadable path
- **GIVEN** a path that does not exist
- **WHEN** the inventory runs
- **THEN** it fails with `not_found` naming the path

#### Requirement: Owner-reviewed mapping

The system SHALL hold a mapping with one row per inventoried asset giving its disposition: `role` (with app, section, department, level), `task-of` (a task template of a named role), `shared-skill`, `genre-pack`, `dev-tooling` (software-development skills that stay in their repository, not ported) or `discard` (with a reason), and SHALL NOT apply a mapping that has an asset without a disposition.

##### Scenario: Incomplete mapping
- **GIVEN** a mapping where one asset has no disposition
- **WHEN** apply is requested
- **THEN** it fails naming that asset and changes nothing

##### Scenario: Discard needs a reason
- **GIVEN** an asset marked `discard` with no reason
- **WHEN** the mapping is validated
- **THEN** validation fails naming the asset

##### Scenario: Development tooling
- **GIVEN** an inventoried OpenSpec or testing skill
- **WHEN** it is given the disposition `dev-tooling`
- **THEN** it is accepted without a reason, is not ported, is listed in the report as left in place, and the source is not changed

#### Requirement: Apply

The system SHALL apply a complete mapping by creating role templates, task templates, genre packs and shared-skill registrations in one all-or-nothing step, and SHALL record each ported task template with its source file and mark it `needs_decomposition` until it is split into atomic steps.

##### Scenario: Port
- **GIVEN** a complete mapping with two roles, five tasks, three shared skills and four discards
- **WHEN** it is applied
- **THEN** two role templates, five task templates and three skill registrations exist, each with its source recorded
- **AND** the four discards are listed in the porting report with their reasons

##### Scenario: Re-apply
- **GIVEN** a mapping already applied
- **WHEN** it is applied again
- **THEN** nothing is duplicated and the result reports zero changes

##### Scenario: Failure midway
- **GIVEN** a failure while applying
- **WHEN** the call ends
- **THEN** none of the mapping's templates exist

#### Requirement: Shared skills

The system SHALL register each ported skill once and reference it by id from every task template and role template that uses it.

##### Scenario: One skill, two roles
- **GIVEN** a skill used by two roles
- **WHEN** the mapping is applied
- **THEN** one skill registration exists and both roles reference its id

#### Requirement: Source repositories untouched

The system SHALL NOT delete or alter the source agents, skills or tasks when porting; retiring them is a separate owner action in each app.

##### Scenario: After apply
- **GIVEN** a mapping applied
- **WHEN** the source repository is compared with before
- **THEN** it is identical

#### Requirement: Porting report

The system SHALL write a porting report listing, per app, what was ported (and to which role or task template), what became a shared skill, and what was discarded with reasons.

##### Scenario: Report
- **GIVEN** an applied mapping
- **WHEN** the report is read
- **THEN** every inventoried asset appears exactly once with its disposition
