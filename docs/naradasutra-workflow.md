# NaradaSutra: from idea to audience and back

Source material, not an approved contract. Summary of market research, publishing, analysis and the team, for any agent or person to read. Updated 2026-12-16 to split division research (NaradaSutra) from project research (inside the project).

**Status:** design only. Nothing in publishing is built.

**Sources:** `planning/openspec/changes/naradasutra-creative-market`, `planning/openspec/changes/naradasutra-publishing-workflows` (design §9 for product teams), and the NaradaSutra repository `README.md`. Items marked *suggested* are additions, not in those sources.

## 1. Where work happens: two levels

Research and planning run as Riddhi Yojana tasks: **multi-step, several AI employees each on one aspect, every task with a plan and a QA check**, like any other Yojana task. Samanvaya defines the workflows; NaradaSutra's team runs them.

| Level | Where it runs | Scope | Started by |
|---|---|---|---|
| **A. Division research** (core) | NaradaSutra's own Yojana project | One division = genre × product (for example crime thriller × comics). Plus a **common** layer shared by all divisions | The owner or Marketing Director, once per division, refreshed when stale |
| **B. Project work** | The project's own Yojana project (the plot, comic, film, game or audio project) | One work | The project, once it is approved and started, at each stage that needs it |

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
- The old workflow ids still describe the steps: W1 direction, W2 channel review (every 180 days), W3 intake, W4 release plan, W5 asset kit, W6 publish, W7 campaign, W8 support setup, W9 retrospective. Level A covers W1 and W2; level B covers W3 to W9.

### Level A tasks (division and common)

| Task | Employees and aspects | Output |
|---|---|---|
| Common creative plan | Creative Strategist (rules for every division), Research Analyst (shared audience and policy facts), Rights and Policy Checker (rights, AI disclosure, rating), QA Lead | Studio-wide do and don't, hard limits |
| Division creative plan | Research Analyst (audience, comparables, craft details), Creative Strategist (hook, tone, spoiler limit, do and don't), QA Lead | Direction note per genre × product |
| Division market research | Research Analyst (what audience likes and dislikes, what the market wants now), Insights Analyst (comparable results) | Genre research notes with freshness date |
| Division publishing research | Channel Planner (channels and windows), Rights and Policy Checker (platform rules, AI and content rules), Research Analyst (official pages, dated) | Verified channel entries, formats and limits |
| Division promotion and marketing research | Creative Strategist (hooks), Copy and Asset Adapter (formats per channel), Community and Support Lead (support options) | Promotion options and do and don't |
| Division analysis research | Insights Analyst (which metrics and comparisons matter per channel), Channel Planner (which platforms give API analytics, which need CSV or manual entry), QA Lead | Analysis plan: metrics, windows, manual fallbacks |
| Division publishing and marketing plan | Channel Planner, Product Owner, Rights and Policy Checker, QA Lead; **[H] owner approves** | Plan that projects in this division reuse |

The exact split of tasks and employees is a proposal; Samanvaya defines the final steps.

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
| Audio | Distributor to Spotify and Apple, Bandcamp, audiobook routes | YouTube full tracks, Shorts | Bandcamp, Ko-fi, Patreon, licensing | WAV, stems, cover art, metadata | link to the source film or game; no imitation of real artists; ACX bars unauthorised AI narration |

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

What it changes: lessons are proposed as knowledge notes and a human activates them. They feed the next W1 and M?1. KathaSutra gets suggestions only; story canon is never changed automatically. Analytics sync is independent of publishing, so a reporting error cannot block a release.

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

## 4. Roles

14 roles in three sections (**Works at**: A = division research in NaradaSutra Yojana, B = inside a project's Yojana; the A/B column is a proposal): **Direction**, **Publishing**, **Audience**. Divisions are per genre inside each section.

| Role | Level | Works at | Does | Why it exists |
|---|---|---|---|---|
| Marketing Director | director | A, B | Sets priorities, owner approvals | One owner of what is released and when |
| Direction Head | head | A | Runs research and creative direction | Keeps them under one lead |
| Publishing Head | head | A, B | Runs channels, plans, uploads | Keeps release work in one place |
| Audience Head | head | B | Runs campaigns, community, metrics | Owns what happens after launch |
| Product Owner | owner | A, B | One genre's releases | One accountable person per genre |
| Research Analyst | specialist | A, B | Genre and channel evidence with sources and dates | Facts first, so direction is not guesswork |
| Creative Strategist | lead | A | Writes direction, do and don't | Turns evidence into rules |
| Channel Planner | lead | A, B | Picks channels, orders windows, price | Window order can close later channels |
| Copy and Asset Adapter | specialist | A, B | Variants of copy and media per channel | Each platform needs its own format and tone |
| Rights and Policy Checker | specialist | A, B | Rights, AI disclosure, rating, platform rules | Blocks costly mistakes before upload |
| Release Operator | human | B | Uploads, accepts terms, records URLs | Only a person may publish or accept terms |
| Community and Support Lead | lead | A, B | Community plan, perks, supporters | Audience care and fan funding need a steady hand |
| Insights Analyst | specialist | A, B | Metrics, comparisons, retrospective | Turns numbers into lessons labelled as hypotheses |
| QA Lead | lead | A, B | Signs off every workflow | Last check before anything moves on |

Product teams (Film, Game, Novel, Comics, Audio) have one head each, with a division per story genre. They run M?1 to M?3 before development. Variants and areas of work are data in the NaradaSutra `kit/products.yaml`.

**Runtimes:** LM Studio, Claude, Codex or Antigravity. Chakra runs the CLI harnesses with tools off and LM Studio has no browser, so a run inside Samanvaya cannot read the web. Web research runs in the owner's own Claude Code or Codex session, between `studio task-start` and `studio task-finish`.

## 5. Open questions for the owner

0. Confirm the split: division research (market, publishing, promotion, analysis, plans) is level A in NaradaSutra; executing one release and analysing one work is level B inside the project. Confirm or correct the employee-per-task assignments in the level A table; they are a proposal until Samanvaya defines them.

1. Genres: the two thrillers plus the two romantic ones, or the four of the KathaSutra genre plan?
2. Publishing languages besides English?
3. Which accounts already exist?
4. Is any work mature (18+)? It removes several channels.
5. Are the shipped visuals and voices AI-generated? It decides audiobook and some comic channels.
