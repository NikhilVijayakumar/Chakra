# Studio changes proposed by anyone, applied when a person approves

## Why
Dhi's HR checks find AI employees missing a skill, a template or an owner, and personas worth rewriting. Fixing one meant editing rows by hand in Samanvaya. A fix should be proposed (by a person, Dhi or an AI), reviewed, and applied in one decision, like a workflow change.

## What changes
- `change.propose` / `change.approve` (change.py): a change is a list of steps from a fixed set: `set` (allowed fields of a role template, task template or employee), `append` (one skill or tool onto skill_ids / tools), `add_skill`, `hire` (existing studio hire rules). Every step is checked when proposed and again when approved; nothing half-applies.
- The proposal is posted like a workflow change (Operations aspect, handed to a person) and listed by `project.proposals` as kind `change`.
- `dhi.hr-gaps` lists roles and task templates with no skill and the skills available.
- Dhi: Fix gaps (propose a skill for a role or template) and Plans to approve handles kind `change`.

## Limits
- `ALLOWED` (tables and fields) is code, as a security boundary. A skill added in a change cannot be appended in the same change (its id is not known yet).
- No screen yet for rewriting a persona or hiring; the steps exist.

## Added: workforce design by AI employees, as data
- `alignment.py`: fixed checks of persona, skills, tasks and expected outputs against each other (naming, output not validated, no acceptance, skill contradicts output, skill unused, persona does not prepare for the task, compound task, near-duplicate tasks, shared goals, missing responsibility). The `alignment` policy rows switch each on or off and hold its numbers and word lists, including the naming rules.
- `tool` primitive `align`, and tool rows `role_definition`, `role_tasks`, `skill_catalog`, `alignment`: evidence about one role, named by `target`. A task template names the tools it needs; `tools.run` works without a project.
- `change.py` steps `add_role` and `add_template` (skills by name, `ref` for a role added earlier in the same change); names must follow the naming rules.
- `dhi advise` reads each step's evidence from the template's tools, takes `target` (or an `RT…` id in the question), uses the final step's own output format when it is JSON, and turns a `changes` list in the final answer into a change proposal.
- `scripts/dhi_design_seed.py`: Dhi's Design team (Persona Designer, Template Expert, Alignment Reviewer, Workforce Design Lead) and the workflows "Design a role" and "Improve a role". The prompts, rules, structure and examples are task-template text: edit them in Samanvaya.

## Added: shared output templates
Output templates (policy `template` rows) and tools are the shared part; personas and task objectives stay per role. Tool primitive `policy` (row kind) and tool `output_templates` show the design team what exists; change step `add_output_template` adds one (checked by `policy.check`, the same rules as saving). The design prompts (`SHARE`) tell the team to reuse a template/tool for same-shaped tasks (QA, brainstorm, backlog, epic, story, sprint) and never copy a persona.
