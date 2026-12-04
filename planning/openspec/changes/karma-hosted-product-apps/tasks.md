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
- [x] 4.1 ChitraKathaSutra hosted as is with the same route as KathaSutra (`ui/chakra/entry.ts`, handlers unchanged, own Node process instead of a UtilityProcess). New host piece: a shim `BrowserWindow` whose printToPDF/capturePage the host renders in a hidden window of its own session (no script, file/data URLs only), so its PDF and page-image export works. Paths `ai-film` and `library` point into the app's data folder.
- [ ] 4.2 ChitraKathaSutra live check with a built backend (projects, exports, terminal, ComfyUI work) and its port (route B): not run, no backend on this machine.

## Verification Record
| Check | Result | Notes |
|---|---|---|
| Karma variant on scratch data | pass | signs in, lists only Naradasutra, opens the placeholder page |
| Vani in Karma on scratch data | pass | tile listed for the granted user; page loads; `status` true; project created and listed through the hosted module; data in `<app-data>/vani`; one module process while open, none after the tab closes. Needed `pip install -e backend` in Vani's venv (the package was not installed there, so standalone Vani failed the same way). |
| Frontend tests | pass | 67 |
| KathaSutra in Karma on scratch data | pass | tile listed; UI renders; app:version, settings get/set (saved under the Karma app-data folder), terminal launchers, runs, jobs answer; film:call says not_configured; unknown channel refused; module process ends with the tab. Not run: terminal start, jobs and run events (need a built film backend); dialogs only in unit tests. |
| Frontend tests | pass | 72 |
| ChitraKathaSutra in Karma on scratch data | pass | tile listed; UI renders (ComfyUI online); app:version, settings, launchers answer; katha:call says not_configured; module process ends with the tab; nothing written next to the apps folder. Host PDF and PNG rendering proven with a throwaway app (PDF `%PDF-` 14 KB, PNG header correct, non-html file refused, app tabs unaffected). Not run: the 239 handlers beyond a few, export through its own channels, terminal start. |
| Frontend tests | pass | 73 |
| KathaSutra follows Chakra theme and language | pass | published @nikhilvijayakumar/astra and prati replace the local ones (typecheck, 334 tests pass); in Karma, theme light/dark and en/hi/ml switch live from the Chakra window; own theme toggle hidden when hosted. Menu and Settings translated; other texts fall back to English. |
| ChitraKathaSutra follows Chakra theme and language | pass | same change as KathaSutra: published astra/prati (typecheck, 658 tests pass); theme and en/hi/ml switch live in Karma; menu and main Settings labels translated, rest English. |
| Vani follows Chakra theme and language | pass | correction: Vani is already React on prati and astra (no rewrite needed). Published libraries swapped in (typecheck, 27 tests pass after build); in Karma theme light/dark and en/hi/ml switch live. Only the React-rendered parts translate (connection line, accept/reject, running); the static HTML shell stays English. Vani changes left uncommitted next to the user's own WIP. |
| Helper apps (ComfyUI, audio.cpp) in Karma | pass | per-machine variants/karma/helpers.json (gitignored, example committed) copied beside variant.json; Helpers view in the launcher (shown only when the file has entries) with Start, Stop, status, log; shell-only IPC (apps refused); process tree killed on Stop and on quit. Live: audiocpp_server.exe started and stopped; ComfyUI .bat started, reached running by its URL probe, stopped. Note: if the URL already answers (ComfyUI already running outside Karma) the helper shows Running without owning that process; Stop does not end it. audio.cpp started with --ui, no log lines and no probe URL yet (port unknown). |
