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
