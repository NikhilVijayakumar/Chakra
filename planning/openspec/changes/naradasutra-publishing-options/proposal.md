# Change Proposal: naradasutra-publishing-options

**Status:** Draft, for owner review. Definition only; nothing is built.

## Why

NaradaSutra has a Publishing screen (works, release plan, campaign, metrics, support pages) and a channel list (`kit/channels.yaml`, 25 channels with role per product, formats, money model, an optional note, and `channel verify` for source and date). It does not hold what a decision needs: for each product, **where to publish, in which format, why, what it costs, what the alternatives are, and what rules apply**. And nothing records that a person **chose** a platform and why. Today a release plan can use any channel in the list.

The owner wants: every option laid out per product; a workflow that sends the options to Dhi; Dhi's AI director to consider them with the relevant leads, product owners and the operations team and propose which are needed; a person to approve or reject each platform and format with a reason; the reasoning kept; and only approved platforms and formats offered for release plans.

## What exists (verified 2026-12-16)

| Need | State | Where |
|---|---|---|
| Publishing screen | exists, no option comparison, no approval state | `frontend/src/renderer/features/publishing/PublishingPage.tsx` |
| Channel catalogue | thin: id, name, role per product, formats, money, note, `ai: no` | `backend/src/naradasutra/kit/channels.yaml`, `publishing.channels`, `publishing.verify` |
| Cost, why, alternatives, requirements, API and analytics, exclusivity, AI and content rules | not stored as fields; design F4 lists them | `naradasutra-publishing-workflows/design.md` |
| Research that fills the catalogue | exists as studio workflows W2, M?1 to M?3 | studio (Samanvaya) |
| Release plan, approval of one release, results, metrics | exists | `publishing.save_plan`, `publishing.approve`, `publishing.record` |
| Evidence handed to Dhi | exists, per work: revision, approved, channels, results, metrics | `publishing._share_release_evidence` |
| A proposal handed to a person to decide, with a reason | exists in Chakra | `proposal.post(ctx, aspect, title, plan)` in the "Commercial and Publishing" operational project, decided through `proposal._decide` |
| Dhi roles for the discussion | exist: Virtual CEO (director), Commercial Director, Marketing Analyst, Audience Analyst, Operations Director, Capacity Planner, Delivery Coordinator, Finance Lead, Cost Analyst, Publishing Compliance Analyst, Intellectual Property Analyst | Dhi studio roles |
| A Dhi workflow for this | does not exist (Dhi has 8 workflows, none about publishing options) | studio |
| Enforcement: only approved channels in a release plan | does not exist | `publishing.save_plan` accepts any listed channel |

## What changes

1. **Publishing options (NaradaSutra, data and screen).** One record per product × channel × format with the fields in the design. A new "Options" view in the Publishing page compares them per product, shows the evidence date and decision state, and lets a person start a proposal. W2 and M?3 fill and refresh the records.
2. **Proposal to Dhi (workflow).** A workflow in Dhi's Commercial section ("Publishing options decision") that the director runs: gather the options, discuss with the relevant leads and teams, recommend per option, and post one proposal for a person.
3. **Human decision (Chakra proposal flow).** The proposal is posted with `proposal.post` to "Commercial and Publishing". The person approves or rejects each option and writes the reason. The decision and reason are written back to NaradaSutra's option records.
4. **Only approved options are usable.** Release plans and the recommender offer approved platforms and formats only; a rejected or undecided option is shown with its reason and cannot be planned.

## Out of scope

- Publishing itself, API adapters and paid advertising (separate changes; W11 stays off).
- Changing how a release is approved (`publishing.approve` stays).
- Verifying platform rules automatically (W2 does this with a person).

## Constraints

- Data lives in the shared data folder under NaradaSutra's own folder; Dhi receives a read-only copy through the existing evidence file, never a path into NaradaSutra's files ([App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md)).
- A person decides; no model approves a platform, spends or accepts terms.
- The decision workflow is defined in Samanvaya and runs from Dhi's own project ([Project workspaces](../../../../knowledge/concepts/project-workspaces.md)).
- Unverified rules stay labelled unverified until W2 records the official page and date.

## Decisions (owner, 2026-12-16)

1. **One proposal per division** (genre × product, for example Psychological thriller × Comics), not per product or platform.
2. **Approval is per option.** A person may approve one format of a platform, several, or all, and reject the rest. Each decision carries its own reason.
3. **A rejection stands** until a person with Dhi access reopens it; it does not expire. W2's 180-day review may show new evidence beside a rejected option, but never changes its state.
4. **Cost includes the studio's own cost** (making the format, tools, hours per week) where it can be worked out; the field may be empty and is then shown as unknown.
5. **Who decides:** any person with access to Dhi. The director requests and a Dhi user approves or rejects. NaradaSutra does not decide or choose a decider; it records the decision and applies it.
