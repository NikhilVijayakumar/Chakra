# Implementation Tasks: karma-hosted-product-apps

- **Status:** Spec drafted, awaiting review

## 0. Karma variant and placeholder
- [x] 0.1 `variants/karma/apps.example.json` and local `apps.json` (Naradasutra placeholder only for now); build prunes apps no longer listed; `hostApp` decision still open (Karma uses the `Chakra` row).
- [x] 0.2 Placeholder app build for Naradasutra (`variants/karma/placeholders/naradasutra`). App sheet row and grants on the real sheet: pending.
## 1. Host
- [ ] 1.1 Manifest v2 `cli`; per-tab persistent session; `window.chakra.app.call`; environment set by the host; tests.
- [ ] 1.2 Close on tab close and on sign-out; no orphan process; tests.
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
