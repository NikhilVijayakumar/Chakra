# Specifications: human-ai-handover-and-review

## 1. Specification Overview

- **OpenSpec Change ID:** `human-ai-handover-and-review`
- **Purpose:** An AI task that needs a person waits, a self-contained human task exists in Dharma Yojana, and the result returns to the AI task.
- **Related proposal:** `proposal.md`
- **Related design:** `design.md`

Knowledge: [Project sheets](../../../../../../backend/knowledge/concepts/project-sheets.md), [Write path](../../../../../../backend/knowledge/concepts/write-path.md), [Project workspaces](../../../../../../knowledge/concepts/project-workspaces.md), [App registry and shared data](../../../../../../knowledge/concepts/app-registry-and-shared-data.md).

---

## 2. Capability: handover

### Purpose
Move a step between AI and a human and back, and let apps report progress and blockers to Dhi, with the task record as the contract.

### Scope
The Riddhi task, the Dharma Yojana task, the link and result write-back, progress and blocker fields, and visibility. Review timer, questionnaire, review screens, notifications and availability planning are excluded.

### Requirements

#### Requirement: A task that needs a person waits on a human

The system SHALL set a Riddhi task that `needs_person` to `waiting_on_human` and create a linked human task, instead of reporting it only as `waiting` in the sprint run.

##### Scenario: Sprint run reaches a human step
- **GIVEN** a Riddhi sprint whose next ready task `needs_person`
- **WHEN** the sprint runs
- **THEN** the task becomes `waiting_on_human` with `human_task_ref` set
- **AND** the run continues with other ready tasks and does not run this one

##### Scenario: Handover is repeated
- **GIVEN** a task already `waiting_on_human` with a live human task
- **WHEN** the sprint runs again
- **THEN** no second human task is created

#### Requirement: The human task is self-contained and lives in Dharma Yojana

The system SHALL create the human task in the Dharma Yojana project that has the same name as the Riddhi project, with `source_ref` an opaque reference and a packet (what is needed, evidence, options, deadline) and no AI project data.

##### Scenario: Matching project exists
- **GIVEN** a Dharma project with the same name as the Riddhi project
- **WHEN** a task is handed over
- **THEN** the task is added to that project's backlog

##### Scenario: No matching project
- **GIVEN** no Dharma project has the Riddhi project's name
- **WHEN** a task is handed over
- **THEN** no project is created automatically
- **AND** the handover is refused with `project_missing`
- **AND** a project proposal is posted in the operational project for a human to approve

##### Scenario: Product stage start
- **GIVEN** a publish product reaching a new stage (plot, novel, comics)
- **WHEN** the stage starts
- **THEN** a new project with the product's release code or temporary name and the stage is created in both Riddhi Yojana and Dharma Yojana

#### Requirement: Projects start only after human approval

The system SHALL keep one default operational project per business aspect in Riddhi Yojana and in Dharma Yojana, let the AI operations team post a project plan in the matching aspect, and create or start the project only after a human with the editor or reviewer role (or a custom role allowed to approve) approves it.

##### Scenario: Plan approved
- **GIVEN** a project plan posted by the AI operations team in the operational project
- **WHEN** a human approves it
- **THEN** the project is created in both Yojanas under the plan's name and starts

##### Scenario: Viewer cannot approve
- **GIVEN** a posted plan
- **WHEN** a human with only the viewer role tries to approve it
- **THEN** the action is refused (`forbidden`)

##### Scenario: Custom role at creation
- **GIVEN** a project being created with a custom role
- **WHEN** the creator defines the role
- **THEN** the creator is asked whether it may review, edit and approve plans, and the answers are stored with the role

##### Scenario: Plan not approved
- **GIVEN** a posted plan
- **WHEN** no human approves it
- **THEN** no project is created and no work starts

#### Requirement: Project members and roles

The system SHALL add the human who logs into Dhi to the Dharma project by default, ask whether to add other employees, and allow the Dhi operations team to add a user later.

##### Scenario: Default member
- **GIVEN** a person logged into Dhi creates or starts a project
- **WHEN** the Dharma project is created
- **THEN** that person is a member and is asked whether to add other employees

##### Scenario: Roles at project creation
- **GIVEN** a project being created
- **WHEN** the creator chooses the default workflow
- **THEN** humans are reviewers by default
- **WHEN** the creator chooses specific roles
- **THEN** each added human gets the chosen role: editor (edit and review), reviewer (review and add comments) or viewer (see everything), or a custom role defined for that project

##### Scenario: Reviewer limits
- **GIVEN** a human with the reviewer role
- **WHEN** they try to edit the reviewed work
- **THEN** the action is refused (`forbidden`)

##### Scenario: Add a member later
- **GIVEN** an existing project
- **WHEN** the Dhi operations team adds a user
- **THEN** the user becomes a member of that project only

##### Scenario: Dharma user without Riddhi access
- **GIVEN** a person with Dharma access only
- **WHEN** they open the human task
- **THEN** they see the packet and `source_ref` only, never Riddhi data

#### Requirement: Completing the human task resumes the AI task

The system SHALL write the human result back to the Riddhi task and make it runnable again when the human task is completed.

##### Scenario: Human finishes
- **GIVEN** a `waiting_on_human` task and its human task
- **WHEN** the human task is completed with a result
- **THEN** the Riddhi task is `todo` again with the result recorded and the link kept for history

##### Scenario: Human task is cancelled or declined
- **GIVEN** a `waiting_on_human` task
- **WHEN** the human task is declined or cancelled
- **THEN** the Riddhi task stays `waiting_on_human` and the decline is recorded for Dhi to report

#### Requirement: Apps report progress and blockers on the task

The system SHALL let an app set `progress`, `blocker` and `blocker_reason`, `review_ready` and `review_done` on its own task, and let Dhi read them.

##### Scenario: App reports a blocker
- **GIVEN** a task in an app
- **WHEN** the app sets `blocker` with a reason
- **THEN** Dhi shows the task as blocked with that reason

##### Scenario: Blocker without a reason
- **WHEN** an app sets `blocker` with an empty reason
- **THEN** the write is refused with `validation_failed`

#### Requirement: Blocked states have a cause

The system SHALL record why a task is `blocked` as `blocker_kind`: `human` (waiting on a person), `ai_unavailable` (the AI could not work, for any reason: a usage limit, no internet, a client or local model down) or `other`, with the raw error kept as `blocker_reason` for the record. The system SHALL NOT try to tell the AI failures apart, and a notice SHALL say only that the task is blocked, naming no cause.

##### Scenario: AI cannot work
- **GIVEN** a model run that fails for any reason
- **WHEN** the task cannot run
- **THEN** the task is `blocked` with `blocker_kind` `ai_unavailable` and the error text as the reason

##### Scenario: AI works again
- **GIVEN** a task blocked as `ai_unavailable`
- **WHEN** the next run can proceed
- **THEN** the task runs again without a person

##### Scenario: No internet
- **GIVEN** the internet is down
- **WHEN** a notice is queued
- **THEN** it stays in the outbox and is sent when the connection returns

#### Requirement: Retry a blocked AI task from Telegram

The system SHALL attach Retry and Another harness buttons to the blocked notice of AI tasks, and report in a fixed text which tasks resolved and which are still blocked.

##### Scenario: Retry as before
- **GIVEN** a blocked notice for AI tasks
- **WHEN** the person taps Retry
- **THEN** the blocked tasks are reopened and the sprint runs again, and the reply lists resolved and still-blocked tasks

##### Scenario: Another harness
- **GIVEN** a blocked notice
- **WHEN** the person taps Another harness, then picks an available harness, then one of its models
- **THEN** the blocked tasks run on that harness and model, and the reply lists resolved and still-blocked tasks

#### Requirement: Internet availability

The system SHALL check internet reachability once per bot round, send and read nothing while it is down, keep messages in the outbox, and send one message when it returns saying how long it was down.

#### Requirement: Deterministic notification

The system SHALL notify the right humans by Telegram or mail, with a fixed template and without any AI agent, whenever a task enters `blocked` or `waiting_on_human`, or becomes `review_ready`.

##### Scenario: Task becomes blocked
- **GIVEN** a task whose status changes to `blocked`
- **WHEN** the change is saved
- **THEN** exactly one notice is queued, using the template for that `blocker_kind`, and it is sent by the bot service

##### Scenario: No change, no notice
- **GIVEN** a task already `blocked`
- **WHEN** an unrelated field of the task is saved
- **THEN** no new notice is queued

##### Scenario: Many tasks blocked at once
- **GIVEN** a limit that blocks many tasks in one run
- **WHEN** the notices are sent
- **THEN** they are grouped into one message per project and cause, not one per task

#### Requirement: Visibility follows the suites

The system SHALL show Dharma human tasks only in Dharma, AI tasks only in Riddhi and other apps, and both, with the link, only in Dhi. A person with Dhi access SHALL see all projects in Dhi, while a project's detail (for example a CEO project) SHALL be visible only in its corresponding app.

##### Scenario: Dhi joined view
- **GIVEN** an AI task waiting on a human task
- **WHEN** a Dhi user opens the chain
- **THEN** AI step, human step and link appear together

#### Requirement: Rules are data

The system SHALL read handover rules, message templates (blocked, approved, rejected, review ready) and questionnaires from a `policy` table edited in Samanvaya, in each of Dharma's and Riddhi's databases. A project's own row SHALL override the default for that project. Roles SHALL NOT be duplicated there: a project's roles and the `actions` each allows live in its Roles tab in Yojana, separately in Dharma and Riddhi. The code SHALL know only the list of actions it can check.

##### Scenario: Role defined in Yojana
- **GIVEN** a role in a project's Roles tab listing `view;review`
- **WHEN** a member with that role acts
- **THEN** the system allows exactly view and review

##### Scenario: Role with no actions
- **GIVEN** a role or a member with no listed actions
- **WHEN** they act
- **THEN** they may view, comment and review

##### Scenario: Unknown action
- **WHEN** a role is saved with an action the code does not check
- **THEN** the save is refused and the known actions are listed

##### Scenario: New handover rule without code
- **GIVEN** a handover rule naming a task field and a value
- **WHEN** a task matches it
- **THEN** the task is handed to a person

##### Scenario: Questionnaire
- **GIVEN** a questionnaire saved for a content type with true/false, choice and text questions
- **WHEN** a review of that content type starts
- **THEN** those questions are asked

#### Requirement: Roles gate who may act

The system SHALL allow a person to act on a human task only if their Yojana role permits it, and access SHALL be granted only manually in the relevant Yojana.

##### Scenario: Unauthorised actor
- **GIVEN** a person with no role on the Dharma project
- **WHEN** they try to complete the human task
- **THEN** the system refuses the action (`forbidden`)
