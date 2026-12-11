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

## Builds

Chakra owns every build. A variant's apps are listed in its `apps.json`; `shell` names its window UI.

- `variants/shell/`: the window UI of Dharma and Karma (`src/renderer/src/brand.ts` holds what differs).
- Riddhi lists its apps directly. `"dataSource": "virtual"` on an entry of `apps.json` makes that app answer from the AI employees (Dhi too: it names no person but the one signed in, and no other virtual tool may call it).
- `variants/riddhi/app/`: Riddhi's selector app, for a host that carries Riddhi as one entry (Vyasa); its `chakra-app.json` names the apps shown inside it.
- `../dharma`, `../karma`, `../riddhi` (beside Chakra): the build cache, one folder per variant. Not repositories; delete them to build afresh.

    python scripts/build.py --only karma       # only Karma
    python scripts/build.py --only cli         # only the CLI
    python scripts/build.py --app Dhi          # only one app

## Own window UI (`shell`)

Chakra keeps its CLI and its own window UI (launcher, tab strip, sign-in). A variant may bring a full UI of its own instead: add `"shell": {"script": "<full path to its build script>", "cwd": "<optional>"}` to `apps.json`. The script follows the app contract (`--env`, `--out`) and must write an `index.html`; it is installed to `apps/<variant>/shell/` and loaded in place of Chakra's window UI. It talks to Chakra through the same `window.chakra` bridge (apps, tabs, suite, prefs, cli), so Chakra's CLI and host stay the single backend. Remove `shell` and Chakra's UI is used again. Chakra's UI components are also published from the library, so a variant can reuse as much as it wants.

## Data folder

    dharma/    people, sign-in, access, projects (chakra.sqlite; CHAKRA_HOME points here) and Dharma's apps
    riddhi/    AI employees and workflows (riddhi.sqlite) and Riddhi's apps (dhi/ has its own database)
    karma/     one folder per product app
    vyasa/     Vyasa's index and settings

An app's own folder is `<data>/<suite>/<app>/`. The suite is the variant it is built in; `"group"` in apps.json names
another, for an app one variant borrows from another.

## Vyasa

The development engine: the Vyasa app (its repository, `scripts/chakra-build.py`) with Riddhi's apps, so it uses the same AI
employees. Its index and settings are in `<data folder>/vyasa/`. The App tab needs a `Vyasa` row granted to its users.

## Using it outside the company

Both are settings in the CLI's `.env` (the built `Chakra-CLI/config/.env`, or Chakra's `.env` before a build):

    CHAKRA_SPLASH=off              # no splash screen
    CHAKRA_LOGIN=off               # no password and no Google Sheet: one local user with every installed app
    CHAKRA_HOME=C:/ChakraWork      # required with sign-in off: a data folder of its own (employees, workflows, projects, Dhi)
    CHAKRA_COMPANY_NAME=Acme       # the company name Dhi shows

Sign-in cannot be turned off on a data folder that holds a company's people. A `CHAKRA_HOME` set in the system
environment wins over the `.env` file.
