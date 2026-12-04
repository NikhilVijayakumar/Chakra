# Implementation Tasks: projects-sprints-and-timelog

- **Status:** Implemented; project creation against Google awaits the owner's hands-on test

## 1. Chakra CLI
- [x] 1.1 Google user sign-in: `google-auth-oauthlib`, `google.signin|signout|status`, secret `google_refresh_token`, `oauth_client_path`; a `DriveUser` seam (create folder, create spreadsheet, share) used by `project.create` and `attendance.initYear`; fakes for tests.
- [x] 1.2 Registry: `scope: project`, `project_id` in keys, contents Project, Roles, Members, Sprints, Backlog, Archive, TimeLog; tests.
- [x] 1.3 Per-project sync (push then pull, freshness per project); tests.
- [x] 1.4 Manager/member checks from `actorId` (creator, product owner, member, outsider); roles ops; last-product-owner and role-in-use rules; tests.
- [x] 1.5 `project.create`, members, sprint start/close, task plan/unplan/complete (atomic), time log rules; tests.
- [x] 1.6 Reports; tests.
- [x] 1.7 CLI apiVersion bump; knowledge updated.

## 2. Shell
- [x] 2.1 Contract OPS and allowlist, `actorId` injection and strip; shell-only `google.signin|signout` (blocked for apps); Settings "Connect Google account"; tests; library version bump.

## 3. Apps
- [x] 3.1 Scaffold `yojana` and `kaala` from Rita; strings en/hi/ml; About; `chakra-build.py`.
- [x] 3.2 Yojana screens; Kaala screens.
- [x] 3.3 Variant entries; App sheet rows via Arpana; build and verify in the shell against the real sheet.

## Verification Record
| Check | Result | Notes |
|---|---|---|
| Backend tests (`backend`, pytest) | 161 passed | projects, members, allocation, status, claim, master list, header extension |
| Shell tests, tsc web+node, eslint | pass | 56 vitest; `task.claim`/`task.release` added to OPS |
| Yojana, Kaala: i18n check, tsc, eslint | pass | en/hi/ml parity |
| Real Google project creation | pending | needs the owner to connect Google and test; App sheet rows for Yojana/Kaala added through the CLI (APP012, APP013) |
