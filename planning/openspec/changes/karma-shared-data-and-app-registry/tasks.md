# Implementation Tasks: karma-shared-data-and-app-registry

- **Status:** Drafted 2026-12-05, implementation starting

## 1. Chakra CLI (backend)
- [ ] 1.1 Tables `app_registry`, `external_app`, `data_root`; schema rebuild keeps them; `sync clear` leaves them; tests for both
- [ ] 1.2 Commands `registry app-register|app-list|app-set-cli|data-get|data-set|external-list|external-save|external-remove` with the empty-folder rule; tests
## 2. Host (frontend main)
- [ ] 2.1 Read the registry; register installed apps at start; inject data path and CLI (override with check) per app
- [ ] 2.2 External apps read and written through the registry; one-time import of `external-apps.json`
- [ ] 2.3 Shell-only IPC for app settings and data location; refused for pages
## 3. Shell UI
- [ ] 3.1 App settings (CLI choose/reset, data path read only); Karma data location (change only when empty); strings in en/hi/ml
## 4. Docs and apps
- [ ] 4.1 Document the data rule (OKF, own subfolder, others' data readable) in Chakra knowledge; note for each app repo
- [ ] 4.2 Build `--dev`, hands-on check of clear cache, CLI choice, data move refusal
