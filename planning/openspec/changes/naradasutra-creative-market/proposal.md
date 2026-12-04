# Proposal: naradasutra-creative-market

## Why
Creative direction and Market (release strategy, market research, pitches, IP strategy, publishing channels) are about *what to make and how to release it*, not about writing one plot. They live inside KathaSutra only because KathaSutra came first. Naradasutra is the Karma app meant to own them, with its own CLI and its own UI, and KathaSutra should keep only what it needs to write stories.

## What changes
- Naradasutra becomes a real app: a Python CLI (own repo, folder `E:\Workspace\ProductDevelopmentTools\Naradasutra`) and a React UI hosted in Karma, replacing the placeholder tile.
- Naradasutra owns the data of creative direction, direction (per genre choices), brief, market research and projects, release plans, domain reports, IP strategy and publishing channels. It lives in Karma's common data folder, so every Karma app can read it.
- KathaSutra loses the two screens (Creative direction, Market) and the matching commands, and gains a small read-only reader for the creative layers its writing, comic and film steps compose into prompts.

## Out of scope
- The Python port of the other KathaSutra modules to nikhi-adhara-sutra (route B of `karma-hosted-product-apps`). The new CLI is built on adhara-sutra from the start; KathaSutra keeps its own CLI.
- Changing how any prompt reads the creative layers: output must be byte-identical before and after the move.
