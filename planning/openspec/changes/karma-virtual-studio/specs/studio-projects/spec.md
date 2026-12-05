# Specifications: studio-projects

- **OpenSpec Change ID:** `karma-virtual-studio`
- **Related:** [Project workspaces](../../../../../../knowledge/concepts/project-workspaces.md), [Project sheets](../../../../../../backend/knowledge/concepts/project-sheets.md), [Write path](../../../../../../backend/knowledge/concepts/write-path.md)

## Capability: Studio projects

### Purpose
Run Chakra's project-management rules (members and roles, sprints, backlog, archive, time log) for a creative project whose members are virtual employees, entirely locally, with execution-ready tasks, a work log, reviews and versioned artifacts.

### Requirements

#### Requirement: Create a studio project from a division

The system SHALL create a studio project from a division, with the division's employees as members, the division owner as Product Owner, no Drive folder and no Google call.

##### Scenario: Create
- **GIVEN** a division of twelve employees and no Google configuration
- **WHEN** a studio project is created
- **THEN** the project exists with twelve members, each with the role of their role template
- **AND** its workbook exists locally with tabs Roles, Members, Sprints, Backlog, Archive, TimeLog, WorkLog and Reviews

##### Scenario: Duplicate name
- **GIVEN** a studio project named `Thriller One`
- **WHEN** another with the same name is created
- **THEN** it fails with `validation_failed`

##### Scenario: Retired employees excluded
- **GIVEN** a division with a retired employee
- **WHEN** a project is created
- **THEN** the retired employee is not a member

#### Requirement: Same rules as company projects

The system SHALL apply to studio projects the same rules as company projects: one active sprint, backlog and archive, status changes, inactive projects read-only, managers define roles and members.

##### Scenario: Second active sprint
- **GIVEN** a studio project with an active sprint
- **WHEN** another sprint is started
- **THEN** it fails exactly as for a company project

##### Scenario: Company projects unaffected
- **GIVEN** an existing company project
- **WHEN** any project command runs
- **THEN** results and stored rows are as before this change

#### Requirement: Execution-ready tasks

The system SHALL store on each studio task, in addition to the company task fields: task template id, depends-on task ids, input artifact references with versions, output schema, acceptance criteria, validation rules, runtime eligibility, retry limit, attempts, assigned runtime and model, reviewer employee and review status.

##### Scenario: Task from a template
- **GIVEN** a task template and an assigned employee
- **WHEN** a task is created from the template
- **THEN** the objective, schema, acceptance, validation, eligibility, retry limit and reviewer are copied onto the task

##### Scenario: Dependency on a missing task
- **GIVEN** a task naming a depends-on id that does not exist
- **WHEN** it is saved
- **THEN** it fails with `validation_failed`

##### Scenario: Dependency cycle
- **GIVEN** task A depends on B
- **WHEN** B is set to depend on A
- **THEN** it fails with `validation_failed`

#### Requirement: Completion is not approval

The system SHALL keep task `status` (todo, doing, blocked, done) separate from `review_status` (none, pending, approved, rejected), and SHALL NOT treat a `done` task as approved canon.

##### Scenario: Done but unreviewed
- **GIVEN** a task marked done
- **WHEN** the project's approved artifacts are listed
- **THEN** the task's artifact is not listed

#### Requirement: Work log

The system SHALL append a work-log row for each recorded run with employee, task, runtime, model, input versions, output reference, validation result, retries, duration, tokens when known, blockers and time.

##### Scenario: Append
- **GIVEN** a task
- **WHEN** a run is recorded
- **THEN** one row is appended and earlier rows are not changed

##### Scenario: Log is append only
- **GIVEN** an existing work-log row
- **WHEN** an update or delete of it is requested
- **THEN** the call fails with `validation_failed`

#### Requirement: Versioned artifacts with reasons

The system SHALL keep a project's artifacts as files in a Git repository inside the project folder and SHALL record each save as a commit whose message states what changed and why.

##### Scenario: Save a revision
- **GIVEN** an artifact at version 1
- **WHEN** it is saved with the reason "protagonist fear aligned to pitch"
- **THEN** a new commit exists with that reason and the earlier version remains readable

##### Scenario: Reason required
- **GIVEN** a save without a reason
- **WHEN** it is requested
- **THEN** it fails with `validation_failed`

##### Scenario: Git unavailable
- **GIVEN** Git is not on the PATH
- **WHEN** an artifact save is requested
- **THEN** it fails with a message saying Git is required and nothing is written

#### Requirement: Review records

The system SHALL record each review (reviewer, task or artifact, version, verdict, notes) as a row of the Reviews tab and SHALL set the task's `review_status` from the latest verdict.

##### Scenario: Reject
- **GIVEN** a task pending review
- **WHEN** the reviewer records `rejected` with notes
- **THEN** the task's review status is `rejected` and the notes are readable from the task

##### Scenario: Reviewer must be eligible
- **GIVEN** a reviewer who is not the task's named reviewer, a lead of the task's department, or the owner
- **WHEN** they record a review
- **THEN** it fails with `forbidden`

#### Requirement: Offline-first

The system SHALL store studio project rows in the cache first and write the workbook on the next sync, as company projects do.

##### Scenario: Locked workbook
- **GIVEN** the project workbook is open in Excel
- **WHEN** a task is added and sync runs
- **THEN** the task is kept as dirty and reported as unsynced, and is written by a later sync
