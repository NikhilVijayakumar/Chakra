# Specifications: local-studio-store

- **OpenSpec Change ID:** `karma-virtual-studio`
- **Related:** [App registry and shared data](../../../../../../knowledge/concepts/app-registry-and-shared-data.md), [Write path](../../../../../../backend/knowledge/concepts/write-path.md), [Quarantine](../../../../../../backend/knowledge/concepts/quarantine.md)

## Capability: Local studio store

### Purpose
Studio data is held in local Excel workbooks, edited offline-first through the existing cache and sync rules, without any Google service.

### Requirements

#### Requirement: Local workbook behind the spreadsheet protocol

The system SHALL provide a spreadsheet client that reads, updates, appends, deletes rows and ensures tabs in `.xlsx` files, with the same behavior as the Google client for the operations sync and projects use.

##### Scenario: Ensure a tab
- **GIVEN** a workbook without a tab `Backlog`
- **WHEN** the tab is ensured with a header
- **THEN** the tab exists with that header in row 1 and the call reports it was created
- **AND** ensuring it again reports it already existed and changes nothing

##### Scenario: Round trip
- **GIVEN** rows appended to a tab, one then updated and one deleted
- **WHEN** the tab is read
- **THEN** the rows are returned as text, in order, with the update applied and the deleted row gone

#### Requirement: Store selection per content and per project

The system SHALL let each registry content, and each studio project, name a `local` or Google store, and SHALL route every read and write to the named store.

##### Scenario: Local contents never touch Google
- **GIVEN** no Google service account and no `spreadsheet_id` setting
- **WHEN** a studio sync runs
- **THEN** it succeeds against the local workbooks
- **AND** no `config_missing`, `signin_required` or network error is raised

##### Scenario: Company contents unchanged
- **GIVEN** a company content with no store named
- **WHEN** sync runs
- **THEN** it uses the Google master spreadsheet exactly as before

#### Requirement: Location

The system SHALL keep studio workbooks under a `studio` folder of the Karma shared data folder from the app registry, and SHALL NOT use any hardcoded path.

##### Scenario: Data folder moved while empty
- **GIVEN** the owner changed the shared data folder while it was empty
- **WHEN** the studio is next used
- **THEN** workbooks are created under the new folder

#### Requirement: Safe writes

The system SHALL write a workbook by saving a temporary file and replacing the original, and SHALL report a locked or unwritable workbook as `sheets_unavailable` while keeping unpushed rows dirty.

##### Scenario: Workbook open in Excel
- **GIVEN** a workbook open in Excel so that it cannot be replaced
- **WHEN** a sync pushes dirty rows
- **THEN** the content is reported as not synced with a message naming the file
- **AND** the rows stay dirty and the original file is unchanged
- **AND** the next sync after Excel closes pushes them

##### Scenario: Interrupted write
- **GIVEN** the process stops during a write
- **WHEN** the workbook is next opened
- **THEN** it holds either the complete old content or the complete new content

#### Requirement: Cell limits

The system SHALL reject a field longer than 30,000 characters with `validation_failed` and SHALL keep long artifacts in files referenced by path.

##### Scenario: Oversized field
- **GIVEN** a task with a 40,000 character input
- **WHEN** it is saved
- **THEN** the save fails naming the field and the limit

## Quality Requirements

#### Requirement: No outbound traffic

The system SHALL make no network call while executing any `chakra studio` command.

##### Scenario: Offline
- **GIVEN** the computer is offline
- **WHEN** any studio command runs
- **THEN** it behaves as when online
