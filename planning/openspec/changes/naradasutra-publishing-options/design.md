# Design: naradasutra-publishing-options

Knowledge used: [App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md), [Project workspaces](../../../../knowledge/concepts/project-workspaces.md), [Write path](../../../../backend/knowledge/concepts/write-path.md), [Library surface](../../../../frontend/knowledge/concepts/library-surface.md).

## 1. The option record

One record per **product × channel × format**, in NaradaSutra's data folder (`publishing-options`, next to `plans`, `works`, `metrics`). A record holds:

| Group | Fields |
|---|---|
| What and where | product, channel, format (for example Steam / demo; KDP / ebook; YouTube / 16:9 master), role (primary, reach, support, direct sale), audience |
| Why | reason in one paragraph, tied to the research that supports it |
| Cost | platform fee, payout threshold and route to India, price range, what the studio must make, hours per week to keep it up, cost of tools |
| Rules | formats and limits, content and rating rules, AI rule (declare, ban, label), exclusivity, rights needed |
| Reach | API for draft, publish, schedule and analytics, or manual or CSV; access approval; quota |
| Alternatives | ids of other options that serve the same purpose, with why each is better or worse |
| Evidence | source address, date read, state (unverified, supported, partly supported, unreachable) from `channel verify` |
| Decision | state, reason, decided by, decided at, proposal id |

Decision state: `candidate` (found by research) → `proposed` (in a Dhi proposal) → `approved` or `rejected`. `approved` and `rejected` carry the person's reason. Only a person with Dhi access can reopen a decided record, which returns it to `candidate`; the earlier decision stays in a history list. A rejection never expires. Each record belongs to one division (genre × product); the same channel and format in another genre is another record. Cost fields of the studio's own cost may be unknown and are shown so.

`channels.yaml` stays as the seed list of channels; its fields move into the records (formats become one record each).

## 2. The screen

An "Options" tab in the Publishing page:
- A product picker; one row per option with channel, format, role, cost summary, rules summary, evidence date and decision state.
- A detail panel with every field above, the alternatives side by side, and the history of decisions.
- A "Send to Dhi" action on the candidates of one division (creates one proposal request for that division, below).
- In the release plan, channels and formats that are not `approved` are listed greyed with their state and reason, and cannot be selected.

## 3. The workflow

Defined in Samanvaya, Dhi app, section Commercial, name "Publishing options decision". It is run by the AI director (Virtual CEO) with the Commercial Director as owner, once per division: the input is one division's options (for example Psychological thriller × Comics).

| Step | Who | Does |
|---|---|---|
| 1 Gather | Marketing Analyst | Reads the proposed options of one division from the shared evidence file: fields, evidence dates, what is unverified |
| 2 Cost | Cost Analyst, Finance Lead | Checks fees, payouts to India and the studio's own cost and hours; flags what the studio cannot afford now |
| 3 Fit | Audience Analyst, NaradaSutra Product Owner and the product's Market Owner | Says which options reach the audience and why; names the alternatives to prefer |
| 4 Capacity | Capacity Planner, Delivery Coordinator (operations team) | Says whether the studio can deliver and keep each option up, and in what order |
| 5 Rules | Publishing Compliance Analyst, Intellectual Property Analyst | Checks rights, AI-content and rating rules and exclusivity against the work and the other options |
| 6 Challenge | Independent Reviewer | Attacks the recommendation: what rests on unverified rules or one source, and what would change it |
| 7 Recommend | Virtual CEO (director) | Writes one recommendation per option (take, reject or defer) with the reasoning of steps 2 to 6, and records disagreements |
| 8 QA | QA lead | Signs off that every option has a recommendation, a reason and a source |
| 9 Propose | Virtual CEO | Posts the proposal to a person (`proposal.post`, aspect "Commercial and Publishing") |
| 10 Decide **[H]** | any person with access to Dhi | Approves or rejects each option (a format of a platform each) and writes the reason for each; partial approval is allowed |

Steps 1 to 8 are AI tasks with the usual plan, QA and sign-off. Step 10 is the human step and ends the workflow.

## 4. The write-back

When a Dhi user decides, the decision per option (state, reason, who, when) is written to the option records. NaradaSutra checks nothing about who decided: Dhi has already checked the person's access, and NaradaSutra applies the decision as given. The path: Chakra's proposal decision handler calls a NaradaSutra command through the app's published operation (`publishing option decide`), so the Dhi side never writes NaradaSutra files directly. `_share_release_evidence` is extended to publish options and decisions read-only so Dhi can show them.

## 5. Enforcement

`publishing.save_plan` and `publishing.recommend` refuse a channel and format whose option is not `approved` and say why (the state and the person's reason). Existing plans that already use a channel keep working until they are next saved; they are listed in a one-time report.

## 6. Interface

| Operation | Owner | Purpose |
|---|---|---|
| `publishing option list` (product, state) | NaradaSutra CLI | Read options with decision state |
| `publishing option save` | NaradaSutra CLI | Create or refresh a candidate with evidence (used by W2 and M?3 results) |
| `publishing option propose` (division, option ids) | NaradaSutra CLI | Mark as proposed and ask Dhi to run the decision workflow |
| `publishing option decide` (id, decision, reason, by, proposal id) | NaradaSutra CLI | Record the person's decision; called when the proposal is decided |
| Dhi workflow "Publishing options decision" | studio | Steps 1 to 10 above |

## 7. Risks

- Records go stale as platform rules change: W2 runs every 180 days and moves a record back to `candidate` when its evidence is older.
- A person approves from an AI summary without reading sources: the proposal lists each option's evidence state and unverified claims first.
- Too many options overwhelm the person: one proposal per division, ranked, with the director's recommendation on top.
