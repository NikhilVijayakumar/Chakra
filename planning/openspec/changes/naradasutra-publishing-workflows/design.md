# Design: Naradasutra features and workflows

Data stays in Karma's common data and Naradasutra only reads the creative products ([App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md)). Publishing states, approval and retry rules and metric rules are those of the Naradasutra `README.md` sections 8 to 10; they are not repeated here.

Platform rules below come from third-party summaries searched on 2026-12-08. They are **unverified** until checked on the platform's own page (workflow W2 does that and dates it).

## 1. Features

| # | Feature | What it holds or does | State today |
|---|---|---|---|
| F1 | Product catalogue | One record per work: IP, product type, genre, language, maturity rating, rights, AI-use record, source project, approved files | new |
| F2 | Genre research | Per genre × product, with freshness date | exists |
| F3 | Creative direction | General, per genre, per product, per genre × product: do and don't | layers exist; marketing do/don't new |
| F4 | Channel catalogue | Per channel: role, formats and limits, audience, reason, money model, AI rule, content rule, exclusivity, API or manual, last verified | new |
| F5 | Channel recommender | Ranks channels for one work from F1, F2, F4, with a reason and the rejected ones | new |
| F6 | Release plan | Order of windows, dates, price, exclusivity, calendar | partly (`market plan`) |
| F7 | Asset kit and variants | Cover, trailer, clips, captions, press kit, per channel | new |
| F8 | Publishing | API upload where allowed, else export package and recorded URL | new |
| F9 | Campaigns and community | Phases, content calendar, community posts, supporter perks | new |
| F10 | Support and earnings | Memberships, tips, crowdfunding, store sales, ad share, licensing; manual or CSV import | new |
| F11 | Analytics and lessons | Dated metrics, retrospective, lessons proposed as knowledge notes | new |

F4 is data (notes with fields), so a new channel needs no code.

## 2. Product types

| Product | Primary release | Sells it | Note |
|---|---|---|---|
| Novel | ebook, print, serial chapters, audiobook | excerpt, cover reveal, character and quote cards | exclusivity (KDP Select) blocks serialising |
| Comics | episodes (vertical scroll), issues (pages), print or PDF | panel reveal, process art | vertical and page layout are two different files |
| Short film | festival cut, then online | trailer, stills, behind the scenes | going online first can lose festival eligibility |
| Full film | festival, then aggregator or direct sale | teaser, trailer, clips, poster | needs rights and cue sheet before any distributor |
| Game | demo, then store release, then updates | gameplay clips, devlog, store page | wishlists before launch matter most |
| Audio | soundtrack, songs, ambience, audio drama | track previews, loops | **source**: own work, or from a film or game; the record links to it and needs its music and voice rights |

Short and full film are one creative release type (`film-2d`, `film-3d` in `releases.yaml`, which says not to split them). Publishing needs the split, so F1 adds `length: short | feature` and the creative layers stay as they are.

## 3. Channels

Roles: **P** primary (the work lives there), **R** reach (people find it), **S** support (fans pay), **D** direct sale.

| Product | P | R | S / D | Formats | Why and consider |
|---|---|---|---|---|---|
| Novel | Amazon KDP, Draft2Digital or Kobo, Royal Road, Wattpad, Pratilipi | Instagram, Threads, TikTok, Reddit, Goodreads, BookBub, newsletter | Patreon (early chapters), Ko-fi, Kickstarter (print edition), Gumroad, itch.io | EPUB, print PDF, chapter text | KDP asks to declare AI-generated text, images and translations |
| Comics | Webtoon Canvas, Tapas, GlobalComix | Instagram carousel, TikTok, Reddit, X, Bluesky, Pinterest | Patreon, Ko-fi, Kickstarter, Gumroad | vertical strips, pages, PDF, CBZ | check each platform's AI and mature rules first |
| Short film | festivals (FilmFreeway), YouTube, Vimeo | Reels, Shorts, TikTok, Letterboxd | Ko-fi, Patreon (making-of) | 16:9 master, 9:16 clips, SRT | label realistic synthetic video on YouTube |
| Full film | festivals, aggregator, Vimeo On Demand, YouTube | trailers everywhere, press, IMDb, Letterboxd | Kickstarter or Indiegogo, Patreon | master, trailer, poster, captions, cue sheet | window order decides which later channels stay open |
| Game | Steam, itch.io; later Google Play, Epic, GOG | YouTube, TikTok, Reddit, Discord, creator keys, Steam Next Fest | Patreon, Ko-fi, Kickstarter, itch.io | builds, demo, trailer, capsule art | Steam asks to declare shipped AI content |
| Audio | DistroKid or similar to Spotify and Apple; Bandcamp; Spotify or other audiobook routes | YouTube (full tracks, long loops), Shorts | Bandcamp, Ko-fi, Patreon, asset stores, licensing | WAV, stems, cover art, metadata | ACX bars unauthorised AI narration; no imitation of real artists |

Ways to support, offered once per studio and reused: tips (Ko-fi, Buy Me a Coffee), monthly membership (Patreon, Ko-fi, YouTube memberships), crowdfunding per project (Kickstarter, Indiegogo), direct store (Gumroad, itch.io, Ko-fi shop), India: UPI via Razorpay or Instamojo. Payout availability for an India-based studio must be checked per service.

Start small: one studio account on YouTube, Instagram, Ko-fi, itch.io, plus the one primary channel of the product being released. Add Patreon when there is something to give monthly.

## 4. Genre and product direction

Three levels, composed in order, later ones narrowing earlier ones: **general studio → genre → genre × product**.

Each holds: audience (who, age, where they are), promise, hook, visual and verbal tone, spoiler limit, content warnings, do, don't, comparable works, channel preference, evidence and date.

General do: say who it is for; lead with the character's problem; adapt per channel; declare AI use where asked; credit everyone; give one call to action.

General don't: reveal the twist, culprit or ending; show material rated above the channel's audience; buy followers or reviews; ask for ratings in exchange for rewards; post one asset unchanged everywhere; claim awards, numbers or quotes that do not exist; use music, likeness or voice without rights.

Starting points per genre (hypotheses until genre research backs them):

| Genre | Hook | Do | Don't |
|---|---|---|---|
| Action crime thriller | a choice with a cost, mid-motion | show stakes and geography | gore or weapons as the thumbnail; glorify real crime |
| Psychological thriller | one wrong detail | ask a question the audience wants to solve | explain the mind; label real disorders as the villain |
| Romantic drama | the moment two people cannot say something | show chemistry and the obstacle | sell it as a plot summary |
| Romantic psychological | tenderness with unease | state warnings plainly | present control or abuse as aspiration |

Genre packs exist only for the two thrillers; the two romantic genres need packs before W1 can run for them.

## 5. Studio team

App `naradasutra`. Sections: **Direction**, **Publishing**, **Audience**. Divisions are per genre inside a section, as in the other apps.

| Role | Level | Owns |
|---|---|---|
| Marketing Director | director | priorities, owner approvals |
| Direction, Publishing, Audience Heads | head | their section |
| Product Owner | owner | one genre's releases |
| Research Analyst | specialist | genre and channel evidence |
| Creative Strategist | lead | direction, do and don't |
| Channel Planner | lead | channels and windows |
| Copy and Asset Adapter | specialist | variants per channel |
| Rights and Policy Checker | specialist | rights, AI disclosure, ratings, platform rules |
| Release Operator (human) | specialist | uploads and records URLs |
| Community and Support Lead | lead | community, perks, supporters |
| Insights Analyst | specialist | metrics and retrospective |
| QA Lead | lead | sign-off |

## 6. Workflows

Every workflow ends with QA sign-off. **[H]** marks a human step: no model publishes, spends or accepts terms.

| ID | Workflow (kind) | Section | Steps | Input → output |
|---|---|---|---|---|
| W1 | Genre × product direction (generate) | Direction | check research freshness → research audience and comparables → write direction with do and don't → check claims against sources → **[H] approve** | genre, product → direction note |
| W2 | Channel review (audit) | Publishing | collect official rules → record formats, money, AI and content rules, source and date → mark changes → **[H] approve** | channel list → verified F4 entries |
| W3 | Work intake (import) | Publishing | read source project → record rating, rights, AI use → list missing files → **[H] confirm** | approved work → catalogue record |
| W4 | Release plan (generate) | Publishing | recommend channels → order windows → price and exclusivity → calendar → rights and policy check → **[H] approve** | work, direction → plan |
| W5 | Asset kit (generate) | Publishing | list assets per channel → draft copy → **[H] supply or approve media** → validate limits and spoilers | plan → approved variants |
| W6 | Publish (other) | Publishing | validate → **[H] publish** or run adapter → verify live → record URL; failures follow README 8.3 | variants → published posts |
| W7 | Campaign (generate) | Audience | goal and audience → phases (announce, teaser, launch, after) → content calendar → **[H] approve** → run through W5, W6 | work → campaign |
| W8 | Support setup (generate) | Audience | choose services → tiers and perks the studio can actually deliver → page copy → **[H] create accounts** | studio or IP → support plan |
| W9 | Retrospective (feedback) | Audience | import metrics → compare with goal → lessons as hypotheses → propose notes → **[H] activate** | posts → notes for W1 and KathaSutra |

Product differences are step notes inside W4 and W5 (festival window for short film, store page and demo for game, music rights for audio), not separate workflows.

Order for one work: W3 → W1 (if stale) → W4 → W5 → W6, with W7 around it and W9 after. W2 runs every 180 days, as research does; W8 runs once.

## 7. Build order, when asked

1. W3, F1, F4, W2: catalogue and verified channels.
2. W1, W4: direction and plan.
3. W5, W6 with manual publishing only.
4. W7, W8, W9.
5. API adapters, YouTube first.

## 8. Questions for the owner
1. Genres: the two thrillers plus the two romantic ones, or the four of the KathaSutra genre plan?
2. Publishing languages besides English?
3. Which accounts already exist?
4. Is any work mature (18+)? It removes several channels.
5. Are the shipped visuals and voices AI-generated? It decides audiobook and some comic channels.

## 9. Product teams and research before development (added 2026-12-08)

A head per product (Film, Game, Novel, Comics, Audio), one division per story genre. Variants (format and technique) and areas of work are data: Naradasutra `kit/products.yaml`, read by `naradasutra product list` and by `scripts/narada_products_seed.py`.

Order for a new idea, before development starts: `M?1` market research (owner decides go, change or stop) → `M?2` definition and creative direction → `M?3` platform requirements, API and analytics availability, marketing tips → development → W3 to W9.

### Runtimes

A task runs on LM Studio, Claude, Codex or Antigravity. Chakra runs the CLI harnesses with tools switched off and LM Studio has no browser, so a run inside Samanvaya cannot read the web: its claims are model memory and are labelled unverified. Web research is done by running the task in the owner's own Claude Code or Codex session, between `studio task-start` and `studio task-finish` (the brief from `task-brief`).

### Publishing pipeline (not built)

Per platform, only after M?3 confirms from official pages that the API allows it: adapter with `draft`, `publish` (after the existing approval), `status`, `analytics`; results go to the existing `release record` and `metric add`. Platforms without an API keep manual publishing and CSV import. Needs the owner's developer app and sign-in per platform. YouTube first.
