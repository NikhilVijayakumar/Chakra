# Design: karma-hosted-product-apps

## What the apps are today (measured 2026-12-04)
| App | Electron main process | Backend | Embeds like a Dharma app? |
|---|---|---|---|
| Vani | 3 files, 0 IPC handlers | Python CLI (`backend`), started by `cli-process` | Yes, once it has a manifest and a static renderer build |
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
