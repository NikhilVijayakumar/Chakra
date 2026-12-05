# Design: karma-hosted-product-apps

## What the apps are today (measured 2026-12-04)
| App | Electron main process | Backend | Embeds like a Dharma app? |
|---|---|---|---|
| Vani | 3 files, but `cli-process.cjs` (444 lines) registers 66 channels in a loop (an earlier count of 0 missed them) and starts `python -m vani` once per call, with request files, audio file reads and queue process control | Python argparse CLI `vani` (~40 modules), not adhara-sutra | Not as is: renderer is a plain `renderer.js` + `connection.tsx` IIFE on `window.vani` and an old astra from GitHub, no `index.html` build |
| KathaSutra | 13 files, 24 IPC handlers (agent session, bundled CLI) | Python CLI (`cli/kathasutra`) | After its handlers are placed (below) |
| ChitraKathaSutra | 39 files, 239 IPC handlers, `node-pty` terminal | Python (`src/chitrakatha`) | Only with the plugin route; a change of its own |
| Naradasutra | none (README template) | none | Placeholder only |

A hosted app today is a static page in a sandboxed `WebContentsView` (`sandbox:true`, no Node) that reaches Chakra's CLI only through the preload bridge. A page cannot run an app's Electron main code, so "inside Karma" needs the host to provide what the main process gave.

## Host additions (Chakra)
1. **Manifest v2.** `chakra-app.json` may add `cli: { "path": "<relative to the app folder>", "args": [] }`. The host starts one persistent session for it when the app's tab opens (same `--persistent` JSON protocol as Chakra's CLI, `connectionFor`) and closes it when the tab closes. The page gets `window.chakra.app.call(group, command, payload)`, which reaches only its own app's CLI. The host sets `CHAKRA_ACTOR` (signed-in employee id), `CHAKRA_APP` and the app's data folder in that CLI's environment; the page cannot choose them.
2. **Shared preferences.** Theme and language reach hosted apps through the existing prefs bridge; Karma needs no new mechanism.
3. **Karma host row.** `variants/karma/apps.json` names `hostApp: "Karma"` so access to Karma itself is a separate row in the App sheet (decision to confirm with the owner; the default `Chakra` row also works).
4. **Placeholder apps.** A tile for an app with no code is a tiny static app (manifest, About text, a "coming soon" page) built by a script in `variants/karma/placeholders/<name>/`.

## Main-process logic (per app)
Options, chosen when each app is taken up:
- **Move into the app's CLI** (preferred): the handler becomes a CLI command; the page calls it through `window.chakra.app.call`. Best for file, process and data handlers. KathaSutra's agent session fits here or in the later shell terminal.
- **Plugin main module** (for ChitraKathaSutra): the app ships a `main.cjs` exporting `register(api)`; the host runs it in an Electron `UtilityProcess` with a message channel (isolation from Chakra's main, namespaced channels, its own data folder), and the page uses a generated bridge. The 239 handlers are not rewritten, only re-homed. Its terminal needs `node-pty` rebuilt for Electron and is designed with the shell terminal change.

## Risks
- Apps assume they own `app`, menus, windows and `userData`; the plugin route must provide namespaced equivalents and refuse the rest.
- A hosted app's CLI is trusted code the owner installs; `CHAKRA_ACTOR` is set by the host, but a standalone run of that CLI has no such boundary (same as Chakra's CLI today).
- Each app's repo must produce a static renderer build; Vani and the Chitra apps currently build as Electron apps.

## Correction after reading Vani (2026-12-05)
Vani is not the small first step the table above first suggested. Two ways to host it, to be chosen by the owner:
- **A. Host as is (bridge):** a manifest `main` module (`cli-process.cjs`) run by the host in a separate Node process, `window.chakra.app.invoke(channel, ...args)`, and a small `window.vani` shim built into a static page. Vani keeps its argparse CLI and renderer. Fast, but the app stays outside adhara-sutra, prati and astra.
- **B. Port (the stated goal):** Vani's backend moves to a nikhi-adhara-sutra app (about 66 commands), its UI to React with prati and astra, then it uses `cli` from section 1. Largest, and the right end state.
A then B is possible: A makes Vani usable in Karma now, B replaces its insides later without changing how Karma hosts it.

## Decision (2026-12-06): every hosted app ships its backend inside its folder
An app's `chakra-build.py` builds the app's own CLI (its backend) into `<app folder>/<Product>-CLI`, declares it in `chakra-app.json` as `backend: { "path": "<folder>" }`, and finds it from where it is installed (KathaSutra and ChitraKathaSutra: `KATHA_BUNDLED_CLI` set by their `chakra/entry.ts`; Vani: `Vani-CLI/vani.exe` found by `chakra-main.cjs`). Settings only overrides it. The CLI is built into a kept build folder (`KATHA_DEV_PATH`, else `.chakra-cli` in the app repo) so its Python environment is reused, and the copy leaves out `data/` and `config/.env`. `scripts/build.py --apps` keeps `backend` in the installed manifest and stops when the declared folder is missing; an app with no `backend` or `cli` (Naradasutra, until it has code) is reported. ChitraKathaSutra also uses the KathaSutra backend Chakra installed beside it (`apps/<variant>/kathasutra/KathaSutra-CLI`) unless one is chosen. Plots and projects stay in each app's own data folder under Karma, never in the app folder a rebuild replaces.
