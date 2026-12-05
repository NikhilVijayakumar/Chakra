# Design: karma-shared-data-and-app-registry

## What is there (measured 2026-12-05)
- `appHost` gives each app `CHAKRA_COMMON_DATA=<dataRoot>/common` and `CHAKRA_APP_DATA=<dataRoot>/<slug>`; `dataRoot` is the Electron user-data `app-data` folder or `CHAKRA_APP_DATA_ROOT`.
- An app's own CLI is the manifest's `cli` inside the app folder.
- Chakra's database (`cache.db` via `chakra_backend/db.py`) holds the sheet copies and `otp`. `sync clear` deletes the rows of the sheet tables, `sync_meta`, `attendance`, `quarantine`, `project_rows`. A `user_version` bump drops every table except `otp`.
- The Electron side keeps only the Chakra CLI location (`chakra-cli.json`), which it needs before it can ask the CLI anything. That stays.
- External apps: `<userData>/external-apps.json` (this session) beside the read-only `helpers.json` seed.

## Decisions
1. **Registry tables live in the same SQLite file as the cache, but are not cache.** `app_registry(slug PK, name, version, bundled_cli, cli_path, updated)`, `external_app(id PK, name, description, command, args, cwd, url)`, `data_root(id=1, path, locked_at)`. The schema rebuild keeps tables named in a `KEEP` set (`otp` and these three); `sync clear` never lists them. A test per path (clear, rebuild) proves it. Rejected: a second file (one more thing to back up and to lose) and the sheet (a machine's paths do not belong in a shared sheet).
2. **One data path for the variant.** `data_root.path` is the folder every app receives as both `CHAKRA_COMMON_DATA` and `CHAKRA_APP_DATA` (the old per-app folder is the same folder; each app keeps to its own subfolder by convention, `naradasutra/`, `kathasutra/` ...). The default is `<userData>/karma-data`; `CHAKRA_APP_DATA_ROOT` still overrides in tests.
3. **Changing the data path is allowed only while the current folder is empty.** "Empty" means no entry other than hidden files. The CLI checks it (`registry data-set` refuses with `data_not_empty`, naming the first entry found). No copy, no move: the owner moves files by hand if they want. The first choice, when none is stored, is free. The host records the default (`<dataRoot>/common`) when the registry has none, so an existing dev install keeps its data where it is.
4. **CLI choice per app.** `cli_path` empty means the bundled CLI of the manifest. When set, the host runs that file with the manifest's arguments; if it is missing the app does not open and says which path is missing. The choice is per app, stored in the registry, injected at open: the host reads the registry through Chakra's CLI, so it cannot drift from the database.
5. **Registration is done by the host.** On start, and when apps are scanned, the host calls `registry app-register` for each installed app (slug, name, version, bundled CLI). It never overwrites `cli_path`. An app removed from the build stays in the table marked absent; its settings return if it comes back.
6. **External apps move to the registry.** The host reads and writes them through `registry external-*`. The first run after the change imports `external-apps.json` if the table is empty and renames the file `.imported`. `helpers.json` stays machine seed, shown read only, and is also listed in the registry view so Chakra "knows" it (`builtin`), without being stored.
7. **Who may call it.** Registry commands are shell only; a hosted page can neither read other apps' CLI paths nor change them. (An app's own record is injected into its environment.)

## Risks
- A hosted app that wrote to its old `<dataRoot>/<slug>` folder now has data in a place it no longer receives. Mitigation: the folder is the same one only for new installs; on first run the host moves nothing but warns in the log, and Karma has no released users yet (dev installs only).
- Schema version: adding tables needs no bump (`CREATE TABLE IF NOT EXISTS`).
