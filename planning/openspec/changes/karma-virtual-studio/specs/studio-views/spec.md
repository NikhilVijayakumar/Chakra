# Specifications: studio-views

- **OpenSpec Change ID:** `karma-virtual-studio`
- **Related:** [Chakra UI library surface](../../../../../../frontend/knowledge/concepts/library-surface.md), [App registry and shared data](../../../../../../knowledge/concepts/app-registry-and-shared-data.md)

> **Revised 2026-12-05 (owner decision): each app owns its studio.** Chakra is the engine: it provides the `chakra studio ...` commands and keeps no
> studio user interface. Every app (KathaSutra, ChitraKathaSutra, Vani, NaradaSutra) owns its own employees, divisions and workflows and draws its own
> screens, calling the commands through the Chakra bridge; Chakra adds the calling app to every request and a command may only touch that app's data.
> KathaSutra's divisions are one per medium and genre (plot, comics, film, novel, game, each in its genres). Market and creative decisions belong to
> NaradaSutra, not KathaSutra. The Chakra shell's Studio tab was removed. Section 5 below and the studio-views spec describe what an app's screens
> must offer, not a Chakra screen.

## Capability: Studio views

### Purpose
Give the owner a visual management interface over the workforce data: the hierarchy of a division and the profile of each employee.

### Requirements

#### Requirement: Studio tab

The Chakra shell SHALL show a Studio tab beside the existing tabs, reaching the CLI only through named operations.

##### Scenario: Open
- **GIVEN** the owner is signed in
- **WHEN** the Studio tab is opened
- **THEN** the divisions are listed, or an empty state offers to create one

##### Scenario: No arbitrary commands
- **GIVEN** the renderer
- **WHEN** it needs studio data
- **THEN** it calls only the fixed studio operations, never a free command line

#### Requirement: Organization chart

The Studio tab SHALL show a division as a tree: the owner at the top, leads below, each lead's specialists beneath, each node showing portrait (or an initials placeholder), name, role and the number of specialists for a lead.

##### Scenario: Chart of a division
- **GIVEN** a division of one owner, three leads and eight specialists
- **WHEN** it is opened
- **THEN** twelve nodes appear in three levels matching reports-to

##### Scenario: Missing portrait
- **GIVEN** an employee with no portrait
- **WHEN** the chart renders
- **THEN** an initials placeholder shows and nothing errors

##### Scenario: Retired
- **GIVEN** a retired employee
- **WHEN** the chart renders
- **THEN** the node is hidden unless the owner chooses to show retired employees

#### Requirement: Employee profile

Selecting a node SHALL show the employee's goal, backstory, role, reports-to, skills (by id), knowledge folder, current assignments and recent work-log rows of the open project.

##### Scenario: Profile with assignments
- **GIVEN** an employee with two open tasks in the open studio project
- **WHEN** the profile opens
- **THEN** both tasks are listed with status and review status

##### Scenario: No project open
- **GIVEN** no studio project is open
- **WHEN** a profile opens
- **THEN** the static fields show and the assignment list says no project is open

#### Requirement: Editing

The owner SHALL be able to edit an employee's goal, backstory and reports-to from the profile, with the CLI's validation errors shown unchanged.

##### Scenario: Cycle rejected
- **GIVEN** the owner sets a lead to report to their own specialist
- **WHEN** they save
- **THEN** the CLI's message is shown and nothing changes

#### Requirement: Data location display

The Studio tab SHALL show the folder holding studio data, read only, and SHALL NOT offer to change it (the Karma data location setting does that).

##### Scenario: Show
- **GIVEN** the Studio tab
- **WHEN** opened
- **THEN** the folder path appears
