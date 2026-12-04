# Implementation Tasks: karma-hosted-product-apps

- **Status:** Spec drafted, awaiting review

## 0. Karma variant and placeholder
- [x] 0.1 `variants/karma/apps.example.json` and local `apps.json` (Naradasutra placeholder only for now); build prunes apps no longer listed; `hostApp` decision still open (Karma uses the `Chakra` row).
- [x] 0.2 Placeholder app build for Naradasutra (`variants/karma/placeholders/naradasutra`). App sheet row and grants on the real sheet: pending.
## 1. Host
- [x] 1.1 Manifest `cli` ({path, args}, inside the app folder; an unusable cli means the app is not installed); per-tab persistent session; `window.chakra.app.call(group, command, payload)`; host sets CHAKRA_ACTOR, CHAKRA_APP, CHAKRA_APP_NAME, CHAKRA_APP_DATA, CHAKRA_COMMON_DATA; data under `<userData>/app-data/{common,<app>}`; tests.
- [x] 1.2 Session closes on tab close and close all (sign-out); tests with a fake connection. Orphan check on a real child process: pending with Vani.
## 2. Vani
- [ ] 2.1 Static renderer build and `chakra-app.json`; its CLI as the app CLI; verify standalone behaviour is unchanged.
## 3. KathaSutra
- [ ] 3.1 Place its 24 IPC handlers (CLI commands or the plugin route); build and verify.
## 4. ChitraKathaSutra
- [ ] 4.1 Own change: plugin main module in a `UtilityProcess`, bridge generation, `node-pty` plan.

## Verification Record
| Check | Result | Notes |
|---|---|---|
| Karma variant on scratch data | pass | signs in, lists only Naradasutra, opens the placeholder page |
