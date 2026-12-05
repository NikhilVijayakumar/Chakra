# Specifications: virtual-workforce

- **OpenSpec Change ID:** `karma-virtual-studio`
- **Related:** [Project workspaces](../../../../../../knowledge/concepts/project-workspaces.md), [Write path](../../../../../../backend/knowledge/concepts/write-path.md)

## Capability: Virtual workforce

### Purpose
Describe the studio's people as data: generic role templates, genre packs applied to them, and the named employees and hierarchy that result.

### Requirements

#### Requirement: Role templates

The system SHALL store role templates with an id, name, category, department, level (`owner`, `lead` or `specialist`), reporting level, goal template, shared skill ids and a review rubric.

##### Scenario: Create a template
- **GIVEN** a valid template with level `specialist` and department `Character`
- **WHEN** it is created
- **THEN** it receives an id with the prefix `RT` and appears in the list

##### Scenario: Invalid level
- **GIVEN** a template with level `manager`
- **WHEN** it is created
- **THEN** the call fails with `validation_failed` naming the allowed levels

#### Requirement: Task templates

The system SHALL store task templates owned by a role template with objective, skill ids, input description, output schema, acceptance criteria, validation rules, runtime eligibility, retry limit and reviewer role.

##### Scenario: Reviewer must exist
- **GIVEN** a task template naming a reviewer role that does not exist
- **WHEN** it is created
- **THEN** it fails with `validation_failed`

##### Scenario: Runtime eligibility values
- **GIVEN** a task template with eligibility `lmstudio;claude`
- **WHEN** it is saved
- **THEN** it is stored; an unknown runtime name is rejected naming the known ones (`lmstudio`, `claude`, `codex`, `agy`, `opencode`)

#### Requirement: Genre packs

The system SHALL store genre packs (id, name, description, knowledge folder, parameters) and SHALL keep the knowledge itself as files in the pack's folder, not in cells.

##### Scenario: Missing knowledge folder
- **GIVEN** a pack whose knowledge folder does not exist
- **WHEN** a division is created from it
- **THEN** the call fails naming the folder

#### Requirement: Division creation

The system SHALL create a division from a genre pack, an app and a set of role templates, generating one virtual employee per template with a name, a lead and a goal.

##### Scenario: Generate a division
- **GIVEN** templates with one `owner`, three `lead` and eight `specialist` roles and a genre pack
- **WHEN** a division is created
- **THEN** twelve employees are created, the owner reports to nobody, each lead reports to the owner and each specialist to a lead of its department
- **AND** each employee's goal is the template goal filled with the genre and role

##### Scenario: Specialist without a lead
- **GIVEN** a specialist template whose department has no lead template in the set
- **WHEN** a division is created
- **THEN** the call fails with `validation_failed` and creates nothing

##### Scenario: Division is all or nothing
- **GIVEN** a failure after some employees were generated
- **WHEN** the call ends
- **THEN** no employee, no division and no portrait folder remains

#### Requirement: Names

The system SHALL give every employee an Indian first name and an Indian last name from an owner-editable name list in the studio folder, unique within the studio. The shipped list contains female names; the owner may replace it.

##### Scenario: Unique names
- **GIVEN** a name list with enough names
- **WHEN** two divisions are created
- **THEN** no full name appears twice

##### Scenario: Name list exhausted
- **GIVEN** fewer unused names than employees requested
- **WHEN** a division is created
- **THEN** it fails saying how many more names are needed and creates nothing

#### Requirement: Virtual employees are not users

The system SHALL keep virtual employees in their own content and SHALL NOT allow them to sign in, appear in attendance, or be matched as company employees.

##### Scenario: Login attempt
- **GIVEN** a virtual employee named like a real employee
- **WHEN** authentication looks up the person
- **THEN** only the company `employees` content is searched

#### Requirement: Profile fields

The system SHALL store for each employee: id, name, division, role template, reports-to, goal, backstory, status, knowledge folder, portrait path, portrait seed and portrait prompt; the last three MAY be empty until portraits are generated.

##### Scenario: Empty portrait
- **GIVEN** a new employee
- **WHEN** the profile is read
- **THEN** portrait fields are empty and the call succeeds

##### Scenario: Reports-to cycle
- **GIVEN** employees A reporting to B
- **WHEN** B is set to report to A
- **THEN** the update fails with `validation_failed`

#### Requirement: Shared skills

The system SHALL reference skills by id from templates and employees and SHALL NOT copy skill content into employee data.

##### Scenario: Skill referenced twice
- **GIVEN** two templates referencing skill `arc-evaluation`
- **WHEN** the skill changes
- **THEN** both resolve to the new version without editing either template

#### Requirement: App and section

The system SHALL record for each role template an app (`kathasutra`, `chitrakathasutra`, `vani`, `naradasutra`) and a section of that app, and each employee SHALL inherit both from the role template and the division's app.

##### Scenario: Filter by section
- **GIVEN** employees in sections `Plot` and `Character` of `kathasutra`
- **WHEN** the employees are listed with app `kathasutra` and section `Character`
- **THEN** only the Character employees are returned

##### Scenario: Unknown app
- **GIVEN** a role template with app `foo`
- **WHEN** it is created
- **THEN** it fails with `validation_failed` naming the known apps

##### Scenario: Division app mismatch
- **GIVEN** a division for `vani` and a role template for `kathasutra`
- **WHEN** the division is created
- **THEN** it fails with `validation_failed` and creates nothing

#### Requirement: One employee per division

The system SHALL create a separate employee for each role in each genre division, even when two divisions use the same role template.

##### Scenario: Two genres
- **GIVEN** the same templates used for a thriller and a romance division
- **WHEN** both divisions are created
- **THEN** each division has its own employees with different names and ids, and changing one does not change the other

#### Requirement: Employee as actor

The system SHALL accept a virtual employee as the actor of a studio command, and SHALL limit it to: appending work-log rows for its own tasks, updating the status, attempts and output reference of its own tasks, and saving artifacts for its own tasks. It SHALL NOT let a virtual employee record a review of its own work, change reporting lines, edit templates, retire employees or change project membership.

##### Scenario: Own work
- **GIVEN** a task assigned to employee E
- **WHEN** E (as actor) appends a work-log row and sets status `done`
- **THEN** both succeed and the row names E

##### Scenario: Someone else's task
- **GIVEN** a task assigned to employee F
- **WHEN** E (as actor) updates it
- **THEN** the call fails with `forbidden`

##### Scenario: Self review
- **GIVEN** E completed a task
- **WHEN** E (as actor) records a review of it
- **THEN** the call fails with `forbidden`

##### Scenario: Owner unrestricted
- **GIVEN** the owner as actor
- **WHEN** any studio command is run
- **THEN** it is allowed subject only to its own validation

#### Requirement: Retire an employee

The system SHALL mark an employee `retired` without deleting the row, and a retired employee SHALL NOT receive new tasks.

##### Scenario: Assign to retired
- **GIVEN** a retired employee
- **WHEN** a task is assigned to them
- **THEN** the call fails with `validation_failed`
