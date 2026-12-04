# Chakra

Reusable base for desktop apps: **Chakra UI** (Electron library: splash, authentication, CLI configuration) and the **Chakra CLI** (Python: SQLite cache, Google Sheets sync, authentication, email).

- `frontend/` Chakra UI package and a reference consumer app. See [docs/library.md](docs/library.md).
- `backend/` Chakra CLI (`pytest`, PyInstaller build).
- `planning/` shared OpenSpec store; `knowledge/`, `backend/knowledge/`, `frontend/knowledge/` OKF bundles. See `AGENTS.md`.

Build both parts for this machine (Windows, Linux, macOS) with one script. Outputs go under the selected `Chakra` product folder and are never committed:
```bash
python scripts/build.py                  # release: CLI, library tarball, apps and the Chakra shell (+ installers on Windows)
python scripts/build.py --dev            # dev: the same without installers; start the shell with <dev>/Chakra/run-ui.cmd
python scripts/build.py --lib | --cli [--onefile] | --apps | --ui [--out DIR] [--no-installer]
```
A release writes `Chakra-CLI/` (with `chakra.cmd`), `Chakra-CLI-Setup-<version>.exe` on Windows, and `nikhilvijayakumar-chakra-ui-<version>.tgz`. `--dev` writes the CLI and npm tarball together without an installer or reference-app launcher. An app installs the tarball (`npm install dist/Chakra/nikhilvijayakumar-chakra-ui-<version>.tgz`) and sets the CLI path in the library's configuration screen.

On Windows, use the PowerShell entry point:
```powershell
.\scripts\build_windows.ps1                 # release
.\scripts\build_windows.ps1 -Dev            # development
.\scripts\build_windows.ps1 -Dev -Part cli  # CLI only
.\scripts\build_windows.ps1 -Part ui        # UI library only
.\scripts\build_windows.ps1 -DryRun -Dev    # inspect arguments
```

Set `CHAKRA_BUILD_DIR` and `CHAKRA_DEV_DIR` independently in the environment or Chakra's `.env`. `-BuildPath` overrides either base for one run. A `Chakra` product folder is added unless the selected base already ends in `Chakra`. Rebuilding preserves the CLI's `config/.env` and other user files.

Output folders come from `.env` (`CHAKRA_BUILD_DIR`, or `CHAKRA_BUILD_LIB_DIR` / `CHAKRA_BUILD_CLI_DIR`; `CHAKRA_DEV_DIR` for `--dev`; see `.env.example`); a machine without those uses `./dist/Chakra` for release and `./dev-build/Chakra` for development.

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -e .[dev] && .venv/bin/pytest
cd frontend && npm install && npm test && npm run dev
```

The backend CLI uses the published `nikhi-adhara-sutra` framework (`>=1.1.0,<2`). `backend/build_cli.py` verifies the installed framework before building, bundles it into the standalone executable, and records the resolved version in `backend/dist/chakra.framework.json`; release builds also include it in `build.json`.

End-to-end check of the reference consumer against the built CLI (Linux, needs `xvfb-run`):
```bash
cd backend && .venv/bin/python build_cli.py --onefile && .venv/bin/python tests/seed_demo.py /tmp/chakra-e2e
cd ../frontend && npx electron-vite build && xvfb-run -a node e2e/consumer.mjs ../backend/dist/chakra /tmp/chakra-e2e
```

Configuration: copy `.env.example` to `.env`. Each machine keeps its own `.env`; `CHAKRA_HOME` is an absolute path in that machine's own format and is ignored if it is for another OS.

## Chakra as the host for apps

Chakra is the shell. After sign-in it lists the installed apps the user may open (grants come from the sheet's App, AppEmployee and AppTeam tabs, checked by the CLI) and runs each in a browser-style tab of the Chakra window: the launcher is a permanent first tab, each opened app adds a closable tab (an app already open is just shown, at most 8 at once), and closing a tab destroys the app's view and frees its memory. Only the Chakra window can open, switch or close tabs. The three apps (Arpana `APP009`, Mula `APP008`, Rita `APP004`) are UI-only: Prati (ThemeProvider, LanguageProvider, AppShell, EntityCrudScreen) over astra view-models, reaching the CLI through `window.electronAPI` (Chakra's allowlisted ops). Theme and language are Chakra's: the Chakra window's tab strip has the only switches, the choice is stored by the CLI (`prefs get` / `prefs set`, in the user's config file), the apps read it through `window.chakra.prefs` and follow changes live (Chakra broadcasts to every open window; an app's own `prefs.set` is refused). **Languages** (English, Hindi, Malayalam): no UI text is hard-coded. To add a language: add it to `LANGUAGES` in `frontend/src/library/shared/contract.ts`, add `strings.<code>.ts` beside the window's `strings.ts`, and add `common/strings/<code>.ts` to each app (the compiler rejects a language file with missing or extra keys, `npm run check:i18n` in each app and `strings.test.ts` here check the rest; lint forbids literal text in JSX). An app without a language falls back to English. Messages that come from the CLI itself (for example a validation detail) are not translated yet. `frontend/e2e/apps-smoke.mjs <cli> <seeded home> <installed app dir> [#/route]` opens one built app in the shell and prints what it rendered. An app has no Electron main process of its own: it ships a static renderer plus `chakra-app.json` (`id` = its App id in the sheet, `name`, `entry`, `renderer`), and reaches the backend only through `window.chakra` (the Chakra CLI session). Chakra sets the app's id per window, so an app cannot choose its identity, and the window has no Node access.

`scripts/build.py --apps` builds the apps named in `CHAKRA_APPS` (default `rita,mula,arpana`, from `CHAKRA_APPS_SRC_DIR`) into `<Chakra>/apps/<id>/`; an app without `chakra-app.json` is skipped. A release packs the shell with the CLI and `apps/` inside (`Chakra-App/`).
