# Implementation Tasks: karma-hosted-product-apps

- **Status:** Spec drafted, awaiting review

## 0. Karma variant and placeholder
- [x] 0.1 `variants/karma/apps.example.json` and local `apps.json` (Naradasutra placeholder only for now); build prunes apps no longer listed; `hostApp` decision still open (Karma uses the `Chakra` row).
- [x] 0.2 Placeholder app build for Naradasutra (`variants/karma/placeholders/naradasutra`). App sheet row and grants on the real sheet: pending.
## 1. Host
- [x] 1.1 Manifest `cli` ({path, args}, inside the app folder; an unusable cli means the app is not installed); per-tab persistent session; `window.chakra.app.call(group, command, payload)`; host sets CHAKRA_ACTOR, CHAKRA_APP, CHAKRA_APP_NAME, CHAKRA_APP_DATA, CHAKRA_COMMON_DATA; data under `<userData>/app-data/{common,<app>}`; tests.
- [x] 1.2 Session closes on tab close and close all (sign-out); tests with a fake connection. Orphan check on a real child process: pending with Vani.
## 2. Vani
- [x] 2.1 Vani hosted as is (route A): `scripts/chakra-build.py` in Vani builds a static page, a `window.vani` shim generated from its preload, its own `cli-process.cjs` as the host-run `main` module and a manifest with `main`; Vani's tracked sources are untouched. Standalone behaviour unchanged by construction (no edits); not re-run.
- [ ] 2.2 Vani port (route B): backend to nikhi-adhara-sutra, UI to React with prati and astra, then `cli` instead of `main`; theme, language, sign-in and splash from Chakra.
## 3. KathaSutra
- [x] 3.1 KathaSutra hosted as is: its main logic (`ui/chakra/entry.ts`, 24 handlers unchanged) bundled with esbuild and run by the host with an `electron` shim (`main.electron`), events to the page, host dialogs, dispose on close; renderer and node-pty/ccusage staged by `scripts/chakra-build.py`. KathaSutra has no git repository: files are new, uncommitted.
- [ ] 3.2 KathaSutra port (route B) and a live check with a built film backend (terminal start, jobs, run events): not run, no backend on this machine.
## 4. ChitraKathaSutra
- [ ] 4.1 Own change: plugin main module in a `UtilityProcess`, bridge generation, `node-pty` plan.

## Verification Record
| Check | Result | Notes |
|---|---|---|
| Karma variant on scratch data | pass | signs in, lists only Naradasutra, opens the placeholder page |
| Vani in Karma on scratch data | pass | tile listed for the granted user; page loads; `status` true; project created and listed through the hosted module; data in `<app-data>/vani`; one module process while open, none after the tab closes. Needed `pip install -e backend` in Vani's venv (the package was not installed there, so standalone Vani failed the same way). |
| Frontend tests | pass | 67 |
| KathaSutra in Karma on scratch data | pass | tile listed; UI renders; app:version, settings get/set (saved under the Karma app-data folder), terminal launchers, runs, jobs answer; film:call says not_configured; unknown channel refused; module process ends with the tab. Not run: terminal start, jobs and run events (need a built film backend); dialogs only in unit tests. |
| Frontend tests | pass | 72 |
