# NaradaSutra: from idea to audience and back

Source material, not an approved contract. Summary of market research, publishing, analysis and the team, for any agent or person to read. Updated 2026-12-16 to split division research (NaradaSutra) from project research (inside the project).

**Status:** design only. Nothing in publishing is built.

**Sources:** `planning/openspec/changes/naradasutra-creative-market`, `planning/openspec/changes/naradasutra-publishing-workflows` (design §9 for product teams), and the NaradaSutra repository `README.md`. Items marked *suggested* are additions, not in those sources.

## 1. Where work happens: two levels

Research and planning run as Riddhi Yojana tasks: **multi-step, several AI employees each on one aspect, every task with a plan and a QA check**, like any other Yojana task. Samanvaya defines the workflows; NaradaSutra's team runs them.

| Level | Where it runs | Scope | Started by |
|---|---|---|---|
| **A. Division research** (core) | NaradaSutra's own Yojana project | One division = genre × product (for example crime thriller × comics). Plus a **common** layer shared by all divisions | The owner or Marketing Director, once per division, refreshed when stale |
| **B. Project work** | The project's own Yojana project (the plot, comic, film, game, audio or audiobook project) | One work | The project, once it is approved and started, at each stage that needs it |

NaradaSutra does **not** run project research itself. Its team does that work *inside the project*, using the plans from level A. Stages where a project asks for it (for example plot approved, comic started, film started, before release) are specified in the Samanvaya workflow for that project type, not in NaradaSutra.

```mermaid
flowchart TD
    subgraph A[A. Division research: NaradaSutra Yojana, per division and common]
        direction LR
        C1[Common creative plan<br>all divisions] --> C2[Division creative plan<br>genre x product]
        C2 --> R1[Market research]
        C2 --> R2[Publishing research<br>channels, formats, rules]
        C2 --> R3[Promotion and marketing research]
        R1 & R2 & R3 --> PL[Division publishing and marketing plan<br>plan + QA, owner approves]
    end
    subgraph B[B. Project: project's own Yojana, NaradaSutra team works inside]
        direction LR
        P1[Project market research<br>at the stages Samanvaya names] --> P2[Release plan for this work]
        P2 --> P3[Asset kit] --> P4[Publish] --> P5[Campaign]
        P4 --> P6[Analysis and retrospective]
    end
    PL --> P1
    P6 -. lessons as knowledge notes .-> A
```

- **Human gate [H]** in every workflow. No model publishes, spends money or accepts a platform's terms. Every workflow ends with **QA Lead sign-off**.
- NaradaSutra asks Dhi to review at each stage so the product is in the right shape to publish. The Dhi review screen is planned, not built (`human-ai-handover-and-review`, `dhi-workflow-rollout` W-R1/W-R2).
- Level A must be complete for a division before a project in it can plan a release. A missing or stale division plan blocks the project's release plan.
- The old workflow ids still describe the steps: R1 audience research, W2 channel review (every 180 days), W3 intake, W4 release plan, W5 asset kit, W6 publish, W7 campaign, W8 support setup, W9 retrospective. Level A covers R1, W2, D2, D3 and M?1 to M?3; level B covers W3 to W9.

### What is a workflow and what is not

**Plans and creative data are already set; creating them is not a workflow.** The common creative plan, the division direction (hook, tone, do and don't, spoiler limit) and the division publishing and marketing plan exist. Workflows D1, D4 and W1 (direction writing) were switched off; W1's research part lives on as **R1**.

**Workflows are for these kinds of work** (all in the studio, shown in Samanvaya):

| Work | Workflows | Steps | Section |
|---|---|---|---|
| Marketing and publishing R&D | **R1** genre and product audience research; **M?1** market research, **M?2** definition, **M?3** platform requirements (each of 5 products); **W2** channel rules review | 16; 30, 19, 22; 22 | Direction; product team; Publishing |
| Post-publishing analysis | **D3** analysis research; **W9** release retrospective | 17; 14 | Audience |
| Promotion without ads (first) | **D2** promotion research; **W10** promotion without paid ads: free social media, communities, collaborations, press and listings, search and store pages, free analytics, what to stop; **W7** campaign; **W8** support setup | 25; 29; 18; 13 | Audience |
| Paid advertising (later) | **W11**: defined but **switched off** until the owner confirms in writing that a budget exists; starts with that confirmation, then estimates the return, designs one small test, checks the ad platform's rules, sets spend limits and stop rules; a person approves the spend | 14 | Audience |

Release work for one project, also workflows (level B): **W3** intake, **W4** release plan, **W5** asset kit, **W6** publish and verify.

To start paid advertising: switch W11 on in Samanvaya (workflow status active) once the budget exists.

### How deep each workflow is

Each stage follows the KathaSutra plot pattern: narrow specialist tasks (one aspect each), the lead's review of the stage, then for each aspect its own QA specialist (plain-code measure, genre benchmark, in-depth review), then the stage QA lead's sign-off, then a person decides. Every task has 3 or more skills (shared, role-specific, format or review skills). Checked in the live studio after the change: 39 active NaradaSutra workflows (W11 off), no broken dependencies, no retired tasks.

| Workflow | Steps | Workflow | Steps |
|---|---|---|---|
| R1 | 16 | W6 | 10 |
| W2 | 22 | W7 | 18 |
| W3 | 11 | W8 | 13 |
| W4 | 15 | W9 | 14 |
| W5 | 18 | D2 / D3 | 25 / 17 |
| M?1 / M?2 / M?3 (each product) | 30 / 19 / 22 | Project research (each product) | 49 |

The plot workflow of KathaSutra has about 160 steps because it covers a whole story; these are shorter because a marketing plan has fewer aspects. "Brainstorm advice" workflows stay at 2 steps: they are quick consults during a brainstorming, not research.

### Level B tasks (inside the project)

| Stage (named in Samanvaya) | NaradaSutra team does | Output |
|---|---|---|
| Plot approved / project started | Project market research on top of the division research, with the owner's comment | Suggestions with reasons, plot notes with examples |
| Comic, film, game or audio started | Same, for each area of that product (panels and pacing, scenes and casting, loop and progression, score and songs) | Suggestions and notes per area |
| Ready to release | W3 intake, release plan from the division plan, asset kit, publish | Approved variants, published posts |
| After release | Campaign, analysis, retrospective | Lessons proposed as notes for level A |

The owner adapts the work in the project (KathaSutra and others). NaradaSutra never writes story data.

## 2. Market research

### What it checks and why

**Division research** (level A; per genre × product, plus common; refreshed when stale)
- What the audience likes and dislikes.
- Craft details that matter: crime thriller = the crime and its sequence; romance = the chemistry.
- What the market wants now; comparable works and hooks.
- A freshness date and a "refresh due" state (new, not built).
- Why: no project redoes the same research. Stored as knowledge notes tagged to the division, so every Karma app reads them.

**Project research** (level B; inside the project, at the stages Samanvaya names)
- Keyed by genre, release type (comic, novel, film-2d, film-3d, game-2d, game-3d, audio), the project, and the owner's comment (for example "focus on the Indian market", "the villain must stay male").
- Checks every area of the product: story = character arc, relationship, crime detail; comic = panels, pacing, art style; audio = score, songs, ambience; game = loop, progression; film = scenes, casting.
- Returns market suggestions with a reason and plot knowledge notes with examples from other works or real cases.
- Why: the owner adapts the work while it is still cheap to change.

**Checks before it says "go"** (both levels)
- Owner's hard limits in the creative guideline. A suggestion that breaks one is refused (check is new, not built).
- Audience, age, maturity rating, and which channels that removes.
- Rights: music, voice, likeness, source material.
- AI-use record and each platform's disclosure rule.
- Every claim has a source and a date. Web claims made without browsing are labelled **unverified**.

### Where to publish, in what format

| Product | Primary | Reach | Support / direct sale | Format | Watch for |
|---|---|---|---|---|---|
| Novel | Amazon KDP, Draft2Digital or Kobo, Royal Road, Wattpad, Pratilipi | Instagram, Threads, Reddit, Goodreads, BookBub, newsletter | Patreon, Ko-fi, Kickstarter (print), Gumroad | EPUB, print PDF, chapter text | KDP asks to declare AI text, images, translation; KDP Select exclusivity blocks serialising |
| Comics | Webtoon Canvas, Tapas, GlobalComix | Instagram carousel, TikTok, Reddit, X, Pinterest | Patreon, Ko-fi, Kickstarter, Gumroad | vertical strips, pages, PDF, CBZ | vertical and page layout are two files; each platform's AI and mature rules |
| Short film | Festivals (FilmFreeway), then YouTube, Vimeo | Reels, Shorts, TikTok, Letterboxd | Ko-fi, Patreon (making-of) | 16:9 master, 9:16 clips, SRT | going online first can lose festival eligibility; label realistic synthetic video |
| Full film | Festivals, aggregator, Vimeo On Demand, YouTube | trailers, press, IMDb, Letterboxd | Kickstarter or Indiegogo, Patreon | master, trailer, poster, captions, cue sheet | window order decides which later channels stay open; rights and cue sheet first |
| Game | Steam, itch.io; later Google Play, Epic, GOG | YouTube, TikTok, Reddit, Discord, Steam Next Fest | Patreon, Ko-fi, Kickstarter, itch.io | builds, demo, trailer, capsule art | wishlists before launch matter most; Steam asks to declare shipped AI content |
| Audio (background score, songs with vocals, soundtrack, ambience) | Distributor to Spotify and Apple, Bandcamp | YouTube full tracks, Shorts | Bandcamp, Ko-fi, Patreon, licensing | WAV, stems, cover art, metadata | link to the source film or game; no imitation of real artists; ACX bars unauthorised AI narration |
| Audiobook (a novel read aloud; each is its own project) | YouTube as a video with comic art (unverified: platform rules); audiobook stores (ACX bars unauthorised AI narration) | Instagram | Ko-fi, Patreon, Gumroad | Audio files, chapters, captions, video with scene changes and sound, cover art, metadata | Text rights and any publisher or exclusive-audio contract; commercial rights of the voice and image tools; a static image looping reads as low effort |

Platform rules come from third-party summaries (2026-12-08). They stay **unverified** until workflow W2 checks each on the platform's own page and dates it.

### How to improve the marketing

- Lead with the character's problem. One hook per genre: thriller = a choice with a cost; romance = the thing two people cannot say.
- Adapt one post per channel; never paste the same file everywhere.
- Say who it is for. One call to action.
- Wishlists, trailers and cover reveal before launch for games and books.
- Start small: one studio account on YouTube, Instagram, Ko-fi, itch.io, plus the work's primary channel. Add Patreon when there is something to give monthly.
- *Suggested:* test two hooks per launch; keep a launch checklist per product.

### Never do

- Reveal the twist, culprit or ending.
- Show material above the channel's audience rating.
- Buy followers or reviews, or trade rewards for ratings.
- Claim awards, numbers or quotes that do not exist.
- Use music, likeness or voice without rights.
- Let analytics change canonical story on its own.

### Other considerations

- Window order and exclusivity (festival eligibility, KDP Select).
- Payout availability for an India-based studio (UPI via Razorpay or Instamojo); check per service.
- Languages besides English (open question).
- Time zones: store UTC plus the intended zone.
- Platform quotas, token expiry, cost.
- Accessibility: captions, alt text, subtitles.

## 3. After publishing

### What is measured

- **YouTube:** views, watch time, retention, engagement, subscribers.
- **Instagram, Facebook:** reach, views, interactions, page and account insights.
- **X, TikTok, LinkedIn, Threads:** only what access and approval allow.
- **Earnings:** memberships, tips, crowdfunding, store sales, ad share, licensing (manual or CSV import).
- Every value is a dated observation with its source id. Raw values are kept apart from derived ones.

### Analyses and why

| Analysis | Why |
|---|---|
| Equal-age windows (24 h, 7 d, 30 d) | A new post is not judged against an old one |
| By platform, account, post, campaign, IP, format | Shows where the audience actually is |
| Variant and format comparison (hook, thumbnail, length, posting time) | Shows what to repeat |
| Goal vs result | Did the release do what W4 and W7 said |
| Observation vs hypothesis vs recommendation, kept separate | A guess is not read as fact |

What it changes: lessons are proposed as knowledge notes and a human activates them. They feed the next R1 and M?1. KathaSutra gets suggestions only; story canon is never changed automatically. Analytics sync is independent of publishing, so a reporting error cannot block a release.

### Platform with no API or no access: human support

- **Publish:** the system builds an export package (files, captions, checklist). The Release Operator uploads it and records the live URL.
- **Metrics:** import the platform's CSV export, or a human types the numbers. Each row is marked **manual** with its date.
- **Capability matrix** per adapter: unsupported functions are shown as unsupported, never faked as success.
- **Uncertain publish** (timeout, no answer): status goes to `NEEDS_REVIEW` and a person checks before any retry, so nothing is posted twice. Only transient failures are retried, with bounded backoff.
- Needs the owner's developer app and sign-in per platform. Passwords are never asked for.

### Build order

1. Catalogue and verified channels (W3, W2).
2. Division research and plan (level A), then release plan (W4).
3. Asset kit and publish, manual only (W5, W6).
4. Campaign, support setup, retrospective (W7, W8, W9).
5. API adapters, YouTube first: draft, publish after approval, status, analytics. A platform stays manual until M?3 confirms from the official page that its API allows it.

## 4. Roles, workflow assignment and skills

Every role template carries the shared skill of its team (Market honestly for Direction, Publishing and Audience; Research before building for the product teams) plus the specific skills below. Assignment to workflow steps is already in the seed (`FLOWS` in `narada_studio_seed.py`, `flows()` in `narada_products_seed.py`); `narada_studio_seed.py` now also gives each role its skills, and QA leads the QA skills. A check against the live studio found all 99 non-director role templates covered. The seeds were run on 2026-12-16 (backups `riddhi.sqlite.before-*.bak` beside the database). Each stage also has one QA specialist per aspect (named `<aspect> QA`), which adds about 300 employees; they have no portraits yet (14 of 687 NaradaSutra employees have one).

**Sections:** Direction, Publishing, Audience (division per genre) and one product team per product: Film, Comics, Novel, Game, Audio and Audiobook (division per genre). Each section has a Section Head and a QA Lead.

| Role (name or suffix) | Used in | Specific skills |
|---|---|---|
| Audience Research Analyst; `<P>` Audience Analyst, Comparables Analyst, Trend Analyst | R1; M?1 | Research audience and comparables; Keep an evidence ledger |
| `<P>` Revenue Analyst | M?1, M?3 | Price, fees and payouts for India; Keep an evidence ledger |
| `<P>` Format Analyst | M?1 | Keep an evidence ledger |
| `<P>` Rights Analyst; Rights and Policy Checker | M?1, M?3; W2 to W6 | Rights and AI-content rules |
| `<P>` Platform Specialist; Channel Rules Researcher | M?3; W2 | Platform rules and APIs; Keep an evidence ledger |
| `<P>` Source Verifier; Rules Verifier | M?1, M?3; W2 | Verify the sources |
| `<P>` Critical Reviewer; Release Critic | M?1 to M?3; W2, W4 | Challenge the findings |
| `<P>` Research Lead | M?1 | Keep an evidence ledger; Verify the sources |
| Creative Strategist; `<P>` Creative Planner; `<P>` Product Lead | M?2, M?3 | Write marketing direction |
| Channel Planner | W3, W4 | Plan release windows and exclusivity; Platform rules and APIs |
| Asset Lead; Copy and Asset Adapter | W5 | Adapt assets per channel |
| Campaign Planner | W7 | Plan a campaign calendar |
| Community and Support Lead | W7, W8 | Plan a campaign calendar; Price, fees and payouts for India |
| Insights Analyst; Insights Lead | W9 | Read metrics honestly |
| Release Operator (a person); Live Checker | W5, W6 | Check a live release |
| Product Owners; `<P>` Market Owner; Section Heads | approval steps | Decide go, change or stop |
| every QA Lead | measure and sign-off steps | Sign off a stage; Read a QA measures report (from `qa_skills_seed.py`) |

Other roles in the studio (App Director, Audit Lead, Business Analyst, Project Manager) are shared with other apps and are not changed here.

**What changed in the doc:** the role list I wrote earlier (14 roles, Marketing Director and so on) came from the design doc and does not match the seed; this table replaces it. The seeded names are what the studio uses.

**Runtimes:** LM Studio, Claude, Codex or Antigravity. Chakra runs the CLI harnesses with tools off and LM Studio has no browser, so a run inside Samanvaya cannot read the web. Steps that need the web are flagged and are run in the owner's own Claude Code or Codex session, between `studio task-start` and `studio task-finish`.

## 5. Open questions for the owner

6. "Project research" workflows (per product) are defined in NaradaSutra's team in Samanvaya and rebuilt from M?1 and M?2 by `product_research_seed.py`; they are started from the project's Yojana at the stages Samanvaya names. The stage-to-workflow link in each project type is not defined yet.

7. Confirm the split: division research (market, publishing, promotion, analysis) is level A in NaradaSutra; executing one release and analysing one work is level B inside the project.

1. Genres: the two thrillers plus the two romantic ones, or the four of the KathaSutra genre plan?
2. Publishing languages besides English?
3. Which accounts already exist?
4. Is any work mature (18+)? It removes several channels.
5. Are the shipped visuals and voices AI-generated? It decides audiobook and some comic channels.

## Audio and Audiobook are separate products

- **Audio** is sound made for a story or on its own: background score, songs with vocals, soundtrack, ambience, effects packs.
- **Audiobook** is a novel read aloud. Each audiobook is its own project, with its own team and divisions per genre (M61 to M63, project research).
- **Owner's starting preferences for Audiobook** (research confirms or challenges them): a female narrator like the book's lead character; no face on screen; the comic art of the story as the visuals, with scene changes, subtle motion, captions and sound rather than one image looping.
- **Validity of the YouTube route:** own text and own rights are sound; the reuse and monetisation rules, AI-label rules and tool licences are unverified until W2 and M63 record the platform's own pages. Check any publisher or exclusive-audio contract first.
- **Dhi:** Audiobook is a product in the portfolio and the product order (needs Novel and Comics), with its own domain.
