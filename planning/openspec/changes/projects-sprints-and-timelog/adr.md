# ADR: projects-sprints-and-timelog
- Decision 1: one spreadsheet per project, project registry in the master sheet. Rationale: managers and members of different projects stay separate; the master sheet stays small.
- Decision 2: create folders and spreadsheets as a person's Google account (one-time OAuth sign-in per machine, `drive.file`) and share them with the service account, which does all later access. Tested: the service account has no storage quota (create and copy fail, 403), no shared drives exist, so service-account-only creation is impossible without Workspace. Consequence: an OAuth client and one admin sign-in; a refresh token stored as a secret.
- Decision 3: sprint as a column (`sprint_id`) plus a Sprints tab, no per-sprint sheets. Consequence: simple queries; old sprints live in archive tags.
- Decision 4: permissions enforced in the CLI from a shell-injected `actorId`. Managers are the project's creator plus members flagged product owner; the creator is not forced to be product owner. Consequence: apps cannot spoof it; local CLI use stays trusted.
- Decision 4a: roles are defined per project in the project's `Roles` tab, not in the master sheet. People stay Chakra employees. Consequence: no cross-project role admin; each project names its own roles.
- Decision 5: split in two apps by audience: Yojana (manager setup), Kaala (daily work and sprint plan).
