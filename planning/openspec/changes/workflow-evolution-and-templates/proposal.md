# Change Proposal: workflow-evolution-and-templates

## 1. Problem and Motivation
Workflows are data (Samanvaya edits steps, stages, assignees) but nothing audits them, nothing lets Dhi propose a change, a good output cannot become a template, and the signals that show where a step is too hard for a model (failures, retries, cut-off answers, "what confused me" notes) are not combined.

## 2. Desired Outcome
- A workflow can be audited against a checklist kept as data, and against measured difficulty.
- Dhi (or any AI) can propose a change to a workflow; a person approves it; only then is it applied.
- A saved output becomes a template (fixed headings and text, slots to fill) that a workflow step names; the task's output description then carries that structure, so a small model fills slots instead of inventing structure.
- A difficulty score per task template and model, and per template section, from the run logs.
- No code change is needed to add a checklist item, change a weight, add a template or add a step.

## 3. Scope
In: `policy` kinds `checklist`, `difficulty`, `template`; ops `workflow.difficulty`, `workflow.audit`, `workflow.propose`, `workflow.approve`, `template.fromRun`, `template.skeleton`, `template.check`; step key `template`; Samanvaya audit button, template picker and policy kinds; Dhi "Plans to approve" handles workflow changes.
Out: AI-written suggestions inside the audit (Dhi composes proposals from the findings); running a model slot by slot; actions that create Yojana items from a template slot; scheduled audits.

## 4. Decisions
- Reuse the project-plan proposal route: a proposal is a Riddhi task in the `Operations` operational project, handed to a person; `approve_plan` in the Dharma project gates it.
- A proposal is validated by the workflow's own rules before anyone is asked.
- Template extraction is deterministic (headings, JSON keys, a table's header row); a person refines the row in Samanvaya.
- Difficulty weights are a `policy` row. A confusion note counts against a section when it quotes the section's heading.

## 5. Traceability
OpenSpec Change ID: `workflow-evolution-and-templates`. Related: `human-ai-handover-and-review`.
