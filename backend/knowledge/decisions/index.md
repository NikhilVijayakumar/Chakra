# Decisions
- [CLI process per call](cli-process-per-call.md) - Python CLI owns data and secrets; JSON stdio; Sheets source, SQLite cache.
- [Persistent adhara session](persistent-adhara-session.md) - one long-lived adhara-sutra session driven by the adhara bridge; supersedes process-per-call for the library.
