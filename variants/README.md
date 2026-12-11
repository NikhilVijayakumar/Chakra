# Variants

One Chakra build ships every variant here; you run each one separately as its own application.

| Variant | Application | Status |
|---|---|---|
| `dharma` | Dharma (internal tools) | current |
| `karma` | Karma (product development tools) | current |
| `riddhi` | Riddhi (AI employee suite, with Dhi) | current |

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
    <Chakra>/run-riddhi.cmd             # dev: run Riddhi

A release installs one Chakra with a Start-menu shortcut per variant (`Chakra.exe --variant=<name>`).

## Wrappers

`dharma`, `riddhi` and `karma` are also folders beside Chakra in `E:\Workspace\InternalTools` (own repositories, not apps): each only lists, in `wrapper.json`, the apps it ships. A variant's `apps.json` can name a wrapper instead of every app:

```json
{ "name": "Dharma", "hostApp": "Chakra", "apps": [ { "wrapper": "<full path of the wrapper's scripts/chakra-build.py>" } ] }
```

Chakra runs the wrapper's script (`scripts/wrapper_build.py` does the work) and installs the apps it built. The wrapper builds its apps in parallel and keeps a build cache (`CHAKRA_BUILD_CACHE`, default `<temp>/chakra-build-cache`) keyed on each app's git commit and local changes, so an unchanged app is not rebuilt, and an app in two wrappers (Dharma and Riddhi share Arpana, Kaala, Mula, Rita, Yojana, Samanvaya) is built once. `CHAKRA_BUILD_JOBS` sets the parallelism (default 4). A wrapper's `includes` pulls in other wrappers.

## Own window UI (`shell`)

Chakra keeps its CLI and its own window UI (launcher, tab strip, sign-in). A variant may bring a full UI of its own instead: add `"shell": {"script": "<full path to its build script>", "cwd": "<optional>"}` to `apps.json`. The script follows the app contract (`--env`, `--out`) and must write an `index.html`; it is installed to `apps/<variant>/shell/` and loaded in place of Chakra's window UI. It talks to Chakra through the same `window.chakra` bridge (apps, tabs, suite, prefs, cli), so Chakra's CLI and host stay the single backend. Remove `shell` and Chakra's UI is used again. Chakra's UI components are also published from the library, so a variant can reuse as much as it wants.
