# Variants

One Chakra build ships every variant here; you run each one separately as its own application.

| Variant | Application | Status |
|---|---|---|
| `dharma` | Dharma (internal tools) | current |
| `karma` | Karma (product development tools) | temporary: same apps as Dharma |

Each folder holds:

- `apps.example.json` (committed): the structure, with example paths.
- `apps.json` (**gitignored, per machine**): copy the example and fill in this machine's **full paths**. Paths and build scripts differ by OS and machine, so nothing in it is relative or shared. A variant without an `apps.json` is skipped.

```json
{ "name": "Dharma", "hostApp": "Chakra",
  "apps": [ { "name": "Rita", "script": "<full path of the app's build script>", "cwd": "<full path to run it in; default the script's folder>", "entry": "index.html" } ] }
```

- `name`: the application, and `hostApp`: its row in the sheet's App tab.
- Optional per app: `cwd` (default the script's folder), `entry` (default `index.html`), `version`.
- App `name`: as in the sheet's App tab (the id is read from the synced sheet).

**Each app owns its build.** Chakra runs `<script> --env <dev|pre|prp|pro> --out <folder>` in `cwd` (a `.py` script runs with Python, `.ps1` with PowerShell, anything else directly), so an Electron app can call its own CLI inside it. The script writes the finished renderer into `--out`. Chakra then post-processes: checks `entry`, copies the result to `<Chakra>/apps/<variant>/<app>/` and writes the manifest. `--env` is `dev` with `--dev`, else `pro`, or set it with `--env`.

    python scripts/build.py --dev       # common CLI, every variant's apps, the shell
    <Chakra>/run-dharma.cmd             # dev: run Dharma
    <Chakra>/run-karma.cmd              # dev: run Karma

A release installs one Chakra with a Start-menu shortcut per variant (`Chakra.exe --variant=<name>`).
