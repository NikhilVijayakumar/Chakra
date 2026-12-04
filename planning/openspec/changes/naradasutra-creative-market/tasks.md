# Implementation Tasks: naradasutra-creative-market

- **Status:** Step 1.1 done, 1.2 next

## 1. Backend
- [x] 1.1 Naradasutra CLI skeleton (`backend/`: adhara-sutra application, `meta version|status`, data folder from `NARADASUTRA_HOME` or `CHAKRA_COMMON_DATA/naradasutra`, 5 tests pass), uncommitted in the Naradasutra repo
- [ ] 1.1b `scripts/chakra-build.py` for the app (frozen CLI + manifest `cli`), added to `variants/karma/apps.json` in place of the placeholder only once there is a UI
- [ ] 1.2 Copy `genres`, `paths`, `stepversions` (trimmed) and the core: creative, direction, brief; golden tests against KathaSutra output
- [ ] 1.3 Market modules (market, marketproject, marketcontext, marketplan, marketwork, marketrelease, domainprompts, domainreports, ipstrategy, pitchopts) with each story-side call resolved as in Seams 3
- [ ] 1.4 `import-from-kathasutra` command
## 2. UI
- [ ] 2.1 Naradasutra React app (prati, astra, Chakra theme and language), Creative direction screens moved
- [ ] 2.2 Market screens moved, terminal scope `market` and manager agent
- [ ] 2.3 Replace the placeholder tile in `variants/karma/apps.json`
## 3. KathaSutra
- [ ] 3.1 `creativeview` read-only reader and golden test; the 18 callers switched
- [ ] 3.2 Remove the two screens, commands and the market terminal scope; tests green

## Verification Record
| Check | Result | Notes |
|---|---|---|
