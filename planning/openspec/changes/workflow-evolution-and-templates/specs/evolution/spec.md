## ADDED Requirements

### Requirement: Workflow audit
The system SHALL compare a workflow with the `checklist` rows of `policy` (and report steps that are hard for a model, lack an output structure, or lack a review sheet).
#### Scenario: Missing area
- **GIVEN** a workflow with no step matching the marketing checklist item
- **WHEN** it is audited
- **THEN** a `missing` finding names marketing with the item's suggestion

### Requirement: Workflow change needs a person
The system SHALL let an AI propose add, change or remove step edits, SHALL validate them with the workflow's own rules, and SHALL apply them only after a person with the right to approve plans approves.
#### Scenario: Unauthorised approval
- **WHEN** a person who is not a member with `approve_plan` approves
- **THEN** it is refused and the workflow is unchanged

### Requirement: Output templates
The system SHALL keep a template as a `policy` row (sections with fixed headings and text, and slots), build one from a saved output, add it to a step's task output description when a step names it, and report which fixed headings an answer lacks.

### Requirement: Difficulty score
The system SHALL compute, per task template and model, a score from failures, retries, cut-off answers, warnings and confusion notes using weights from `policy`, and attribute confusion notes to template sections.

### Requirement: Static structure, dynamic data
The system SHALL keep in a template the parts that stay the same (fixed headings and text) apart from the data that changes: a `{{name}}` placeholder (whose source is `ai`, `task:<field>` or `tool:<name>`) or a slot (a part the model writes). A template built from several outputs of the same step SHALL fix what all of them share, turn a `Key: value` line whose value differs into `Key: {{key}}`, and make any other differing part a slot.
#### Scenario: Two outputs
- **GIVEN** two outputs with the same Rules section and different Genre lines
- **WHEN** a template is built from both
- **THEN** Rules is fixed text and Genre is `Genre: {{genre}}`

### Requirement: A template brings its skills and information
The system SHALL let a template name skills and read-only information tools (`epics`, `stories`, `tasks`, `feedback`, `memory`). A task whose step names the template SHALL carry the structure, receive those skills and the tools' information in its brief, and a person's task SHALL carry the structure in its packet, so a person or an AI uses the same template.
