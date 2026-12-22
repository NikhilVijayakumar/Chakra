"""Build Chakra for this machine: the CLI (with installer) and the UI library (npm tarball), or a dev setup.

    python scripts/build.py                  # release: library, CLI, apps and the Chakra shell, into ./dist
    python scripts/build.py --dev            # dev: the same, but no installers; the shell runs from run-ui.cmd
    python scripts/build.py --lib            # library only
    python scripts/build.py --apps           # build rita, mula and arpana into <Chakra>/apps/
    python scripts/build.py --ui             # the Chakra shell only (needs the CLI and apps folders built before)
    python scripts/build.py --cli --onefile # CLI only, single file
    python scripts/build.py --no-installer   # release without the Windows installer
    python scripts/build.py --out /some/dir
    python scripts/build.py                  # on a terminal it asks: all, one of Dharma, Karma, Riddhi (whole or one app), or the CLI
    python scripts/build.py --only karma     # only Karma: its apps and window UI (--only dharma,cli for two things)
    python scripts/build.py --app Dhi        # only that app

Chakra owns every build. Each variant's apps are listed in its apps.json and built by their own scripts; Dharma's and Karma's
window UI (variants/shell) and Riddhi's selector app (variants/riddhi/app) live in this repository. What was built is kept in
the folder of the variant's name beside Chakra (../dharma, ../karma, ../riddhi; ../vyasa-build, as ../vyasa is a repository): a cache, safe to delete, not a repository.
Chakra and each app's repository are switched to develop and fast-forwarded before they are built; --no-pull builds them as
checked out. Picking something builds only that: the CLI is built when asked for (`cli`), the shared host only when it is not
there yet. A change to the host (new operations) needs --ui; a CLI change should rebuild every UI.

Variants. One Chakra build ships every variant in variants/ (Dharma: the internal tools, Karma: the product tools).
Each variants/<name>/ has apps.example.json (committed: shows the structure) and apps.json (gitignored, per machine, with
this machine's full paths: the application name, its host row in the sheet's App tab, and its apps with name as in the
sheet's App tab, the build script's full path, cwd and entry). A variant without an apps.json on this machine is skipped. Every app owns its
build: Chakra runs `<script> --env <dev|pre|prp|pro> --out <folder>` in the app's folder (--env defaults to dev with
--dev, else pro; override with --env), then copies the result into place and writes the manifest itself. The CLI is common and built once. Each variant runs
as its own application: dev gets <Chakra>/run-<variant>.cmd (.sh), a Linux release <Chakra>/run-<variant>.sh, the Windows installer one Start-menu shortcut per variant
(Chakra.exe --variant=<name>). Apps sit in <Chakra>/apps/<variant>/.

Where outputs go (first match wins): --out, then CHAKRA_BUILD_CLI_DIR / CHAKRA_BUILD_LIB_DIR (each part
separately), then CHAKRA_BUILD_DIR, then ./dist. --dev uses CHAKRA_DEV_DIR first. They can be set in the
repo's .env (see .env.example). A Chakra product folder is added unless the base is already named Chakra.
Dev defaults to ./dev-build independently of release output; a relative value resolves against the .env folder, and a path written for
another OS is ignored.

One Chakra, many variants. The CLI (master data, Sheets and Drive sync) is common and built once; a variant only
adds its own apps and its shell, under <Chakra>/<variant>/ (apps/, run-ui.cmd, Chakra-App/, Chakra-Setup-*.exe).
Chakra login, roles and the sheet's grants work the same in every variant.

A release writes, into the Chakra folder within the selected output base (apps, run-ui and the shell
below sit under <variant>/ instead):

    Chakra-CLI/                                the CLI (chakra.exe + _internal/)
      chakra.cmd                               launcher; also the path an app saves
      config/.env                              optional CLI settings, created once
      build.json                               version, commit, build time
    Chakra-CLI-Setup-<version>.exe             the Windows installer (per user, no admin)
    nikhilvijayakumar-chakra-ui-<version>.tgz  the npm package
    apps/<variant>/<app>/                      each app's built renderer and chakra-app.json (see below)
    Chakra-App/                                the Chakra shell (an unpacked Electron app with the CLI and apps inside)
    Chakra-Setup-<version>.exe                 its Windows installer (skipped by --no-installer)

Apps. Chakra lists the installed apps a user may open (the sheet's grants, checked by the CLI) and runs each in its own
tab with the Chakra bridge, so an app only ever reaches the CLI through Chakra. An app joins by adding
chakra-app.json to its repo root: {"name": "<its name in the sheet's App tab>", "entry": "index.html",
"renderer": "out/renderer"}. Sources come from CHAKRA_APPS_SRC_DIR (default: the folder beside this repo) and the
the apps listed in the variant's apps.json.

--dev builds the same parts in the development product folder, without installers. The shell is built in place
(frontend/out) and run-ui.cmd (run-ui.sh) starts it against the dev CLI and apps folders.

Nothing built is committed: dist/, dev-build/, frontend/dist-lib/, backend/dist/ and backend/build/ are gitignored.
Runs on Windows, Linux and macOS; the installer is Windows-only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # tests load this file by path
from app_cache import cached_build, pull, script_command

ROOT = Path(__file__).resolve().parent.parent
WIN = sys.platform == "win32"
CLI_BUILD = "Chakra-CLI"

LAUNCHER = """@echo off
rem Chakra CLI. Settings and cache live in %APPDATA%\\chakra (CHAKRA_HOME overrides it).
if exist "%~dp0config\\.env" set "CHAKRA_ENV_FILE=%~dp0config\\.env"
"%~dp0chakra.exe" %*
"""

LAUNCHER_SH = """#!/bin/sh
# Chakra CLI. Settings and cache live in $XDG_DATA_HOME/chakra (CHAKRA_HOME overrides it).
here=$(dirname "$0")
if [ -f "$here/config/.env" ]; then export CHAKRA_ENV_FILE="$here/config/.env"; fi
exec "$here/chakra" "$@"
"""

CLI_ENV = """# Chakra CLI settings (loaded at start). Copy the values you need from .env.example.
# CHAKRA_SPREADSHEET_ID=
# CHAKRA_SERVICE_ACCOUNT_PATH=
# CHAKRA_AGENTMAIL_API_KEY=
# CHAKRA_AGENTMAIL_INBOX_ID=
"""
CLI_CONFIG_KEYS = ("CHAKRA_SPREADSHEET_ID", "CHAKRA_SERVICE_ACCOUNT_PATH", "CHAKRA_AGENTMAIL_API_KEY", "CHAKRA_AGENTMAIL_INBOX_ID", "CHAKRA_OAUTH_CLIENT_PATH", "CHAKRA_COMPANY_NAME", "CHAKRA_SPLASH", "CHAKRA_LOGIN", "CHAKRA_DATA_ROOT")

NSIS = """Unicode true
SetCompressor /SOLID lzma
Name "Chakra CLI"
OutFile "@@OUTFILE@@"
InstallDir "$LOCALAPPDATA\\Programs\\Chakra\\Chakra-CLI"
InstallDirRegKey HKCU "Software\\Chakra\\CLI" "InstallDir"
RequestExecutionLevel user

!include "MUI2.nsh"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_TITLE "Chakra CLI is installed"
!define MUI_FINISHPAGE_TEXT "Point the Chakra settings of your app at:$\\r$\\n$INSTDIR\\chakra.exe$\\r$\\n$\\r$\\nSettings and cache stay in %APPDATA%\\chakra."
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_LANGUAGE "English"

Section "Chakra CLI" SecCli
  SetOutPath "$INSTDIR"
  File "@@SOURCE@@\\chakra.exe"
  File "@@SOURCE@@\\chakra.cmd"
  File "@@SOURCE@@\\build.json"
@@INTERNAL@@
  WriteUninstaller "$INSTDIR\\uninstall.exe"
  WriteRegStr HKCU "Software\\Chakra\\CLI" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChakraCLI" "DisplayName" "Chakra CLI"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChakraCLI" "DisplayVersion" "@@VERSION@@"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChakraCLI" "Publisher" "Chakra"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChakraCLI" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChakraCLI" "UninstallString" '"$INSTDIR\\uninstall.exe"'
  WriteRegDWORD HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChakraCLI" "NoModify" 1
  WriteRegDWORD HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChakraCLI" "NoRepair" 1
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\\uninstall.exe"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChakraCLI"
  DeleteRegKey HKCU "Software\\Chakra\\CLI"
SectionEnd
"""


def load_env() -> None:
    """CHAKRA_* build settings from the repo-root .env, when not already in the environment."""
    f = ROOT / ".env"
    if not f.is_file():
        return
    for line in f.read_text("utf-8-sig").splitlines():
        k, sep, v = line.partition("=")
        k, v = k.strip(), v.strip().strip("\"'")
        if sep and k.startswith(("CHAKRA_BUILD_", "CHAKRA_DEV_", "CHAKRA_APPS")) and v and k not in os.environ:
            os.environ[k] = v


def variants() -> list[str]:
    """The variants shipped in this build: each folder under variants/ with an apps.example.json (Dharma, Karma, ...)."""
    return sorted(d.name for d in (ROOT / "variants").iterdir() if (d / "apps.example.json").is_file())


def resolve_dir(value: str | None) -> Path | None:
    """A configured folder, ignoring one written for another OS."""
    if not str(value or "").strip():
        return None
    v = str(value).strip()
    if not WIN and len(v) > 2 and v[0].isalpha() and v[1] == ":" and v[2] in "/\\":
        print(f"ignoring {v!r}: a Windows path on this OS", file=sys.stderr)
        return None
    return (Path(v) if Path(v).is_absolute() else ROOT / v).resolve()


def product_dir(base: Path) -> Path:
    """Put outputs in one Chakra folder (shared by every variant); do not follow a linked product folder."""
    base = base.resolve()
    if base.name.casefold() == "chakra":
        return base
    product = base / "Chakra"
    if product.is_symlink() or (hasattr(product, "is_junction") and product.is_junction()):
        raise RuntimeError(f"refusing linked product folder: {product}")
    if product.resolve().parent != base:
        raise RuntimeError(f"product folder escapes output directory: {product}")
    return product


def out_dir(var: str, cli: Path | None) -> Path:
    """Release output: explicit base, CHAKRA_BUILD_* or ./dist, then Chakra."""
    base = cli if cli else resolve_dir(os.environ.get(f"CHAKRA_BUILD_{var}_DIR") or os.environ.get("CHAKRA_BUILD_DIR")) or ROOT / "dist"
    return product_dir(base)


def dev_dir(cli: Path | None) -> Path:
    """Development output: explicit base, CHAKRA_DEV_DIR or ./dev-build, then Chakra."""
    base = cli if cli else resolve_dir(os.environ.get("CHAKRA_DEV_DIR")) or ROOT / "dev-build"
    return product_dir(base)


def run(cmd: list[str], cwd: Path, env: dict | None = None) -> None:
    where = cwd.relative_to(ROOT) if cwd.is_relative_to(ROOT) and cwd != ROOT else ("." if cwd == ROOT else cwd)
    print(f"\n$ {' '.join(cmd)}   (in {where})", flush=True)
    subprocess.run(cmd, cwd=cwd, check=True, env=env)


def versions() -> tuple[str, str]:
    """(backend, frontend) versions, the two places a release bumps."""
    meta = (ROOT / "backend" / "src" / "chakra_backend" / "__init__.py").read_text(encoding="utf-8")
    backend = next(line for line in meta.splitlines() if line.startswith("__version__")).partition("=")[2].strip().strip('"')
    frontend = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["version"]
    return backend, frontend


def framework_info() -> dict | None:
    """The framework version recorded by the CLI build, when that build wrote one."""
    path = ROOT / "backend" / "dist" / "chakra.framework.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build_info(version: str) -> dict:
    try:
        commit = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        commit = None
    info = {"version": version, "built_at": datetime.now().isoformat(timespec="seconds"),
            "commit": commit, "python": sys.version.split()[0]}
    framework = framework_info()
    if framework:
        info["framework"] = framework
    return info


def npm_install() -> str:
    npm = shutil.which("npm")
    if not npm:
        sys.exit("npm not found: install Node.js 20+ first")
    fe = ROOT / "frontend"
    if not (fe / "node_modules" / "typescript" / "bin" / "tsc").is_file():
        run([npm, "install", "--ignore-scripts", "--no-audit", "--no-fund"], fe)
    return npm


def build_lib(out: Path) -> Path:
    npm = npm_install()
    fe = ROOT / "frontend"
    run([npm, "run", "build:lib"], fe)
    before = set(out.glob("*.tgz"))
    run([npm, "pack", "--ignore-scripts", "--pack-destination", str(out)], fe)
    return max(set(out.glob("*.tgz")) - before or out.glob("*.tgz"), key=lambda p: p.stat().st_mtime)


def build_cli(out: Path, onefile: bool) -> Path:
    """Build the CLI into <out>/Chakra-CLI, with its launcher and optional settings."""
    be = ROOT / "backend"
    venv = be / ".venv"
    py = venv / ("Scripts/python.exe" if WIN else "bin/python")
    if not py.exists():
        run([sys.executable, "-m", "venv", str(venv)], be)
    run([str(py), "-m", "pip", "install", "-q", "-e", ".[dev,email]"], be)
    run([str(py), "build_cli.py", *(["--onefile"] if onefile else [])], be)

    exe = "chakra.exe" if WIN else "chakra"
    built = be / "dist" / (exe if onefile else "chakra")
    return install_cli(out, built)


def install_cli(out: Path, built: Path) -> Path:
    """Install an already compiled CLI, including after an interrupted installation."""
    exe = "chakra.exe" if WIN else "chakra"
    binary = built / exe if built.is_dir() else built
    if not binary.is_file():
        raise RuntimeError(f"compiled CLI is missing: {binary}")
    dest = out / CLI_BUILD
    if dest.is_symlink() or (hasattr(dest, "is_junction") and dest.is_junction()):
        raise RuntimeError(f"refusing to replace linked build folder: {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    if dest.resolve().parent != out.resolve():
        raise RuntimeError(f"build folder escapes output directory: {dest}")
    runtime = dest / "_internal"
    if runtime.is_symlink() or (hasattr(runtime, "is_junction") and runtime.is_junction()):
        raise RuntimeError(f"refusing to replace linked runtime folder: {runtime}")
    if runtime.resolve().parent != dest.resolve():
        raise RuntimeError(f"runtime folder escapes build directory: {runtime}")
    if runtime.is_dir():
        shutil.rmtree(runtime)
    elif runtime.exists():
        raise RuntimeError(f"runtime path is not a directory: {runtime}")
    shutil.copytree(built, dest, dirs_exist_ok=True) if built.is_dir() else shutil.copy2(built, dest / exe)

    version, _ = versions()
    (dest / "config").mkdir(exist_ok=True)
    config_path = dest / "config" / ".env"
    if not config_path.exists():
        config_path.write_text(CLI_ENV, encoding="utf-8")
    source_config = ROOT / ".env"
    configured = {}
    if source_config.is_file():
        for line in source_config.read_text("utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            key, value = key.strip(), value.strip().strip("\"'")
            if sep and key in CLI_CONFIG_KEYS and value:
                configured[key] = value
    for key in CLI_CONFIG_KEYS:
        value = os.environ.get(key)
        if value:
            configured[key] = value
    for path_key in ("CHAKRA_SERVICE_ACCOUNT_PATH", "CHAKRA_OAUTH_CLIENT_PATH"):
        file_path = configured.get(path_key)
        if file_path and not Path(file_path).is_absolute():
            configured[path_key] = str((ROOT / file_path).resolve())
    lines = config_path.read_text("utf-8-sig").splitlines()
    for index, line in enumerate(lines):
        key, sep, value = line.partition("=")
        key = key.strip()
        if sep and key in configured:
            lines[index] = f"{key}={configured.pop(key)}"  # repo .env is the source of truth: refresh stale values
    lines.extend(f"{key}={value}" for key, value in configured.items())
    config_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    (dest / ("chakra.cmd" if WIN else "chakra.sh")).write_text(LAUNCHER if WIN else LAUNCHER_SH, encoding="utf-8")
    (dest / "build.json").write_text(json.dumps(build_info(version), indent=2), encoding="utf-8")

    # Check the build against a throwaway data folder (never touch %APPDATA%\chakra).
    ok = None
    with tempfile.TemporaryDirectory(prefix=".chakra-check-", dir=out) as home:
        ok = subprocess.run([str(dest / exe), "meta", "version"], capture_output=True, text=True, stdin=subprocess.DEVNULL,  # else it waits for a request
                            env={**os.environ, "CHAKRA_ENV_FILE": str(dest / "config" / ".env"), "CHAKRA_HOME": home})
        print(ok.stdout.strip() or ok.stderr.strip())
    if ok is None or ok.returncode:
        sys.exit(f"the built CLI failed its smoke check: {dest / exe}")
    # Samanvaya keeps where each app's repository is: the .env names them (CHAKRA_REPO_<APP>), this writes them into its data once, and from then on apps ask Samanvaya.
    repos = {k.strip(): v.strip().strip("\"'") for k, _, v in (l.partition("=") for l in source_config.read_text("utf-8-sig").splitlines()) if k.strip().startswith("CHAKRA_REPO_")} if source_config.is_file() else {}
    if repos:
        done = subprocess.run([str(dest / exe), "registry", "repo-sync"], input="{}", capture_output=True, text=True, env={**os.environ, **repos, "CHAKRA_ENV_FILE": str(dest / "config" / ".env")})
        print("app repositories:", done.stdout.strip()[:200] or done.stderr.strip()[:200])
    return dest


SHELL_DIR = "shell"  # apps/<variant>/shell/: a variant's own window UI

def variant_config(variant: str) -> dict | None:
    """A variant on this machine, from variants/<variant>/apps.json. That file is per machine and gitignored (paths and scripts
    differ by OS and machine): copy apps.example.json and fill in full paths. {"name": the application, "hostApp": its row in
    the sheet's App tab, "apps": [{"name": as in the sheet's App tab, "script": full path of the app's build script,
    "cwd": full path to run it in (default: the script's folder), "entry": index.html}], "shell": {"script", "cwd"?}?}. "shell" is the variant's own
    window UI, built like an app and shown instead of Chakra's (which stays the default). None when the file is absent."""
    f = ROOT / "variants" / variant / "apps.json"
    if not f.is_file():
        print(f"variant {variant}: no {f.name} on this machine (copy variants/{variant}/apps.example.json to {f.name} and edit it)")
        return None
    data = json.loads(f.read_text("utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("apps"), list):
        sys.exit(f'{f}: must be an object with an "apps" list')
    return {"name": str(data.get("name") or variant.capitalize()), "hostApp": str(data.get("hostApp") or "Chakra"), "apps": data["apps"], "shell": data.get("shell"), "standalone": bool(data.get("standalone"))}


PLACEHOLDER_APPS = {"naradasutra"}  # no code yet, so nothing to build


def cache_dir(variant: str) -> Path:
    """Where a variant's builds are kept: the folder of its name beside Chakra, or `<name>-build` when a repository has that
    name (Vyasa): a cache is never written into sources."""
    folder = Path(os.environ.get("CHAKRA_BUILD_CACHE") or ROOT.parent) / variant
    return folder.with_name(f"{variant}-build") if (folder / ".git").exists() else folder


def folder_of(name: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-")


def build_one(app: dict, variant: str, env: str, fresh: bool, library: Path | None = None) -> dict | None:
    """One app of a variant, built or taken from the cache: the app's entry with its `staged` folder. None when it cannot be built here."""
    name = str(app.get("name", "")).strip()
    script = Path(str(app.get("script", "")))
    cwd = Path(str(app["cwd"])) if app.get("cwd") else script.parent
    if not name or not folder_of(name):
        print("skipping an app with no name in apps.json")
        return None
    if not script.is_absolute() or not cwd.is_absolute():
        print(f"skipping {name}: script and cwd must be full paths in apps.json")
        return None
    if not script.is_file() or not cwd.is_dir():
        print(f"skipping {name}: build script {script} (or its folder {cwd}) not found on this machine")
        return None
    pull(cwd)  # before the version and the cache key are read
    entry = str(app.get("entry") or "index.html")
    own = [script.parent.parent] if script.resolve().is_relative_to(ROOT) else None  # an app that lives in Chakra
    others = [cache_dir(v) for v in variants() if v != variant]
    pkg = next((d / "package.json" for d in (cwd, cwd.parent) if (d / "package.json").is_file()), None)
    package = json.loads(pkg.read_text("utf-8")) if pkg else {}
    dependencies = package.get("dependencies") or {}
    local_ui = library if str(dependencies.get("@nikhilvijayakumar/chakra-ui", "")).startswith("file:") else None
    stage = cached_build(folder_of(name), script, cwd, env, entry, cache_dir(variant), others, run, fresh=fresh, folders=own, label=name,
                         extra_env={"CHAKRA_UI_TARBALL": str(local_ui.resolve())} if local_ui else None, inputs=(local_ui,) if local_ui else ())
    version = app.get("version") or package.get("version", "")
    return {**app, "name": name, "entry": entry, "version": version, "staged": stage}


def build_apps(out: Path, variant: str, env: str, app_names: str | None = None, library: Path | None = None) -> dict[str, Path]:
    """Build each app of the variant with its own script, `<script> --env <env> --out <folder>` run in the app's cwd
    (so an Electron app can use its own CLI inside it), several at a time, then post-process here: check the entry, copy the
    result into <out>/apps/<variant>/<folder>/ and write its manifest and the variant's variant.json. `app_names` builds only
    those, afresh. A variant with no apps is skipped. Returns folder -> installed folder."""
    cfg = variant_config(variant)
    if not cfg or not cfg["apps"]:
        print(f"skipping variant {variant}: no apps to build")
        return {}
    picked = {n.strip().lower() for n in app_names.split(",")} if app_names else None
    wanted_apps = [x for x in cfg["apps"] if picked is None or str(x.get("name", "")).strip().lower() in picked]
    if picked and not wanted_apps:
        return {}  # none of the named apps are in this variant: leave it alone
    apps_dir = out / "apps" / variant
    done: dict[str, Path] = {}
    fresh = bool(picked) or os.environ.get("CHAKRA_BUILD_FRESH") == "1"
    with ThreadPoolExecutor(max_workers=max(1, int(os.environ.get("CHAKRA_BUILD_JOBS") or 4))) as pool:
        built = list(pool.map(lambda x: build_one(x, variant, env, fresh, library), wanted_apps))
    for app in filter(None, built):
        name, entry, staging, version = app["name"], app["entry"], app["staged"], app["version"]
        folder = folder_of(name)
        try:
            dest = apps_dir / folder
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(staging, dest)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        own = {}  # `cli` / `main` the app's build script declared in its own chakra-app.json; name and entry stay with apps.json
        if (dest / "chakra-app.json").is_file():
            declared = json.loads((dest / "chakra-app.json").read_text("utf-8"))
            own = {k: declared[k] for k in ("cli", "main", "backend", "suite", "dataSource") if k in declared}
            version = version or declared.get("version", "")  # an app whose package.json is not beside its build script says its own version
            backend = declared.get("backend")  # the app's own CLI (its backend), built into its folder: it must be there, or the app opens without one
            if backend is not None:
                bpath = backend.get("path") if isinstance(backend, dict) else None
                if not isinstance(bpath, str) or not bpath or not (dest / bpath).is_dir():
                    sys.exit(f"{name}: chakra-app.json declares a backend ({backend}) that its build did not put in {dest}")
                print(f"{name}: backend {bpath} ({sum(f.stat().st_size for f in (dest / bpath).rglob('*') if f.is_file()) // 1_000_000} MB)")
        if not own.get("backend") and not own.get("cli") and name.lower() not in PLACEHOLDER_APPS:
            print(f"warning: {name} ships no backend (no `backend` or `cli` in its chakra-app.json); it will need one chosen in its Settings")
        (dest / "chakra-app.json").write_text(json.dumps({"name": name, "version": version, "entry": entry, "group": str(app.get("group") or variant), **own, **({"dataSource": app["dataSource"]} if app.get("dataSource") else {})}, indent=2), encoding="utf-8")
        done[folder] = dest
        print(f"installed {name} ({env}) into {dest}")
    shell_dir = apps_dir / SHELL_DIR
    shell = cfg.get("shell")
    if app_names:  # named apps only: the rest of the variant, its window UI included, stays as built
        pass
    elif isinstance(shell, dict) and shell.get("script"):  # the variant's own window UI, replacing Chakra's; it talks to Chakra through the same window.chakra
        sscript = Path(str(shell["script"]))
        scwd = Path(str(shell["cwd"])) if shell.get("cwd") else sscript.parent
        if not sscript.is_file() or not scwd.is_dir():
            print(f"{variant}: shell script {sscript} not found on this machine; Chakra's own UI is used")
            shutil.rmtree(shell_dir, ignore_errors=True)
        else:
            pull(scwd)
            own = [scwd, ROOT / "frontend" / "src" / "library"] if sscript.resolve().is_relative_to(ROOT) else None  # the window is made of the library
            stage = cached_build("shell", sscript, scwd, env, "index.html", cache_dir(variant), [], run,
                                 fresh=os.environ.get("CHAKRA_BUILD_FRESH") == "1", folders=own, extra_env={"CHAKRA_VARIANT": variant}, label=f"{variant} window")
            try:
                shutil.rmtree(shell_dir, ignore_errors=True)
                shutil.copytree(stage, shell_dir)
            finally:
                shutil.rmtree(stage, ignore_errors=True)
            print(f"installed the {variant} shell UI into {shell_dir}")
    else:
        shutil.rmtree(shell_dir, ignore_errors=True)
    wanted = {folder_of(str(app.get("name", ""))) for app in cfg["apps"]} | {SHELL_DIR}
    for old in (apps_dir.iterdir() if apps_dir.is_dir() and not app_names else []):  # an app taken out of apps.json must not stay installed
        if old.is_dir() and old.name not in wanted:
            shutil.rmtree(old)
            print(f"removed {old.name} from {variant}: it is not in apps.json")
    apps_dir.mkdir(parents=True, exist_ok=True)
    (apps_dir / "variant.json").write_text(json.dumps(
        {"name": cfg["name"], "hostAppName": cfg["hostApp"], **({"standalone": True} if cfg.get("standalone") else {})}, indent=2), encoding="utf-8")
    # Helper programs (ComfyUI, audio.cpp ...) are per machine like apps.json: copied beside variant.json, or removed when the machine has none
    helpers_src, helpers_dst = ROOT / "variants" / variant / "helpers.json", apps_dir / "helpers.json"
    if helpers_src.is_file():
        shutil.copyfile(helpers_src, helpers_dst)
        print(f"helpers for {variant}: {helpers_src.name}")
    else:
        helpers_dst.unlink(missing_ok=True)
    return done


def build_ui(out: Path, dev: bool, no_installer: bool) -> Path:
    """The Chakra shell. Dev: built in place, plus run-ui. Release: electron-builder with the CLI and apps inside."""
    npm = npm_install()
    fe = ROOT / "frontend"
    run([npm, "run", "build"], fe)
    cli_dir, apps_dir = out / CLI_BUILD, out / "apps"
    apps_dir.mkdir(parents=True, exist_ok=True)
    built = sorted(d.name for d in apps_dir.iterdir() if (d / "variant.json").is_file())  # Dharma, Karma, ... as built
    if dev:
        electron = fe / "node_modules" / ".bin" / ("electron.cmd" if WIN else "electron")
        for v in built:  # one launcher per variant: each runs as its own application
            if WIN:
                script = out / f"run-{v}.cmd"
                script.write_text(
                    f"@echo off\r\nrem Starts {v} from the dev build.\r\n"
                    f'set "CHAKRA_CLI={cli_dir / "chakra.exe"}"\r\nset "CHAKRA_ENV_FILE={cli_dir / "config" / ".env"}"\r\nset "CHAKRA_APPS_DIR={apps_dir}"\r\nset "CHAKRA_VARIANT={v}"\r\n'
                    f'"{electron}" "{fe}" %*\r\n', encoding="utf-8")
            else:
                script = out / f"run-{v}.sh"
                script.write_text(
                    f'#!/bin/sh\nCHAKRA_VARIANT="{v}" CHAKRA_CLI="{cli_dir / "chakra"}" CHAKRA_ENV_FILE="{cli_dir / "config" / ".env"}" CHAKRA_APPS_DIR="{apps_dir}" exec "{electron}" "{fe}" "$@"\n', encoding="utf-8")
                script.chmod(0o755)
        return out / "run-<variant>.cmd" if WIN else out / "run-<variant>.sh"
    ui_out = out / "Chakra-App"
    nsh = out / "variants.nsh"  # one Start-menu shortcut per variant, each launching the same Chakra.exe as its own app
    names = {v: json.loads((apps_dir / v / "variant.json").read_text("utf-8"))["name"] for v in built}
    nsh.write_text("!macro customInstall\n" + "".join(
        f'  CreateShortCut "$SMPROGRAMS\\{names[v]}.lnk" "$INSTDIR\\${{APP_EXECUTABLE_FILENAME}}" "--variant={v}"\n' for v in built)
        + "!macroend\n!macro customUnInstall\n" + "".join(
        f'  Delete "$SMPROGRAMS\\{names[v]}.lnk"\n' for v in built) + "!macroend\n", encoding="utf-8")
    env = {**os.environ, "CHAKRA_UI_OUT": str(ui_out), "CHAKRA_NSIS_INCLUDE": str(nsh), "CHAKRA_CLI_DIR": str(cli_dir), "CHAKRA_APPS_DIR": str(apps_dir),
           "CHAKRA_UI_TARGET": "dir" if no_installer or not WIN else "nsis", "CSC_IDENTITY_AUTO_DISCOVERY": "false"}
    run([npm, "exec", "--", "electron-builder", "--config", "electron-builder.config.cjs", "--publish", "never",
         *(["--win"] if WIN else ["--linux"])], fe, env)
    if not WIN:  # Windows has a Start-menu shortcut per variant; here each gets its own run file
        exe = json.loads((fe / "package.json").read_text("utf-8"))["name"].replace("/", "")
        for v in built:
            script = out / f"run-{v}.sh"
            # the packaged CLI ships without config/.env: point at the one beside this build (data folder, login setting)
            script.write_text(
                f'#!/bin/sh\nhere="$(cd "$(dirname "$0")" && pwd)"\nexport CHAKRA_ENV_FILE="${{CHAKRA_ENV_FILE:-$here/{CLI_BUILD}/config/.env}}"\n'
                f'exec "$here/Chakra-App/linux-unpacked/{exe}" --variant={v} "$@"\n', encoding="utf-8")
            script.chmod(0o755)
    return ui_out


def find_makensis() -> Path | None:
    """NSIS makensis: on PATH, installed, or in electron-builder's cache."""
    found = shutil.which("makensis")
    if found:
        return Path(found)
    candidates = [Path(os.environ.get("ProgramFiles", "")) / "NSIS" / "makensis.exe",
                  Path(os.environ.get("ProgramFiles(x86)", "")) / "NSIS" / "makensis.exe"]
    cache = Path(os.environ.get("LOCALAPPDATA", "")) / "electron-builder" / "Cache" / "nsis"
    candidates += sorted(cache.glob("nsis-*/Bin/makensis.exe"), reverse=True)
    return next((p for p in candidates if p.is_file()), None)


def build_installer(out: Path, cli_dir: Path, onefile: bool) -> int | None:
    """Windows-only: package <cli_dir> as a per-user installer next to it."""
    if not WIN:
        return None
    makensis = find_makensis()
    if not makensis:
        print("no NSIS makensis found: install NSIS, or build with --no-installer to get the folder only")
        return 1
    version, _ = versions()
    target = out / f"{CLI_BUILD}-Setup-{version}.exe"
    for old in out.glob(f"{CLI_BUILD}-Setup-*.exe"):
        old.unlink()
    internal = "" if onefile else f'  File /r "{cli_dir / "_internal"}"'
    nsi = out / ".chakra-build" / "chakra.nsi"
    nsi.parent.mkdir(parents=True, exist_ok=True)
    nsi.write_text(NSIS.replace("@@OUTFILE@@", str(target))
                       .replace("@@SOURCE@@", str(cli_dir))
                       .replace("@@INTERNAL@@", internal)
                       .replace("@@VERSION@@", version), encoding="utf-8")
    if subprocess.call([str(makensis), "/V2", str(nsi)]):
        return 1
    print(f"\nbuilt installer {target}")
    return 0


def ask(question: str, options: list[str], default: int) -> int:
    """A numbered question on the terminal; Enter takes the default. Returns the chosen index."""
    print(f"\n{question}")
    for i, o in enumerate(options, 1):
        print(f"  {i}) {o}{'   (default)' if i - 1 == default else ''}")
    while True:
        raw = input("> ").strip()
        if not raw:
            return default
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw) - 1


def app_names_of(variant: str) -> list[str]:
    return [str(x.get("name", "")) for x in (variant_config(variant) or {}).get("apps", [])]


def plan(cli_exists: bool) -> tuple[list[str], str | None, bool]:
    """What to rebuild: all, one variant (all of it or one app), or the CLI. Only what is picked is built.
    -> (parts, the one app or None, reuse the CLI when building all)."""
    names = [*variants(), "cli"]
    pick = ask("What to rebuild?", ["all", *names], 0)
    if not pick:
        return [], None, ask("The CLI?", ["rebuild the CLI", "use the existing CLI build"], 1 if cli_exists else 0) == 1
    part, app = names[pick - 1], None
    if part != "cli":
        apps = app_names_of(part)
        which = ask(f"Which part of {part}?", [f"all of {part}", *apps], 0)
        app = apps[which - 1] if which else None
    return [part], app, False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lib", action="store_true", help="build only the UI library")
    ap.add_argument("--cli", action="store_true", help="build only the CLI")
    ap.add_argument("--apps", action="store_true", help="build only the apps (rita, mula, arpana) into <Chakra>/apps/")
    ap.add_argument("--ui", action="store_true", help="build only the Chakra shell")
    ap.add_argument("--onefile", action="store_true", help="CLI as a single file (slower start) instead of a folder")
    ap.add_argument("--out", type=Path, help="output folder for both parts (overrides the CHAKRA_BUILD_* settings)")
    ap.add_argument("--env", choices=["dev", "pre", "prp", "pro"], help="environment the apps are built for (default: dev with --dev, else pro)")
    ap.add_argument("--dev", action="store_true", help="dev build: CLI folder and npm tarball, no installer")
    ap.add_argument("--only", help="build only these (comma-separated: dharma, karma, riddhi, vyasa, cli); nothing else")
    ap.add_argument("--no-pull", action="store_true", help="build the apps as checked out, without `git pull --ff-only` first")
    ap.add_argument("--app", help="build only these apps (comma-separated names, e.g. Mula,Vani), ignoring the build cache; nothing else")
    ap.add_argument("--reuse-cli", action="store_true", help="use the CLI already built instead of building it again")
    ap.add_argument("--yes", action="store_true", help="do not ask: with nothing picked, rebuild everything")
    ap.add_argument("--login", action="store_true", help="build with the splash and sign-in (default: both off, one local user)")
    ap.add_argument("--no-installer", action="store_true", help="release only: skip the CLI installer")
    a = ap.parse_args()
    load_env()
    for key in ("CHAKRA_LOGIN", "CHAKRA_SPLASH"):  # written into the CLI's config/.env
        os.environ[key] = "on" if a.login else "off"
    if a.no_pull:
        os.environ["CHAKRA_BUILD_PULL"] = "0"
    state = lambda: subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD", "HEAD^{commit}"], capture_output=True, text=True, check=False).stdout
    before = state()
    pull(ROOT)  # Chakra itself: the CLI, library and shell are built from its develop
    if state() != before:  # this script may have changed with it: start again
        return subprocess.call([sys.executable, __file__, *sys.argv[1:]])
    dev = a.dev
    cli_base = dev_dir(a.out) if dev else out_dir("CLI", a.out)
    cli_exe = cli_base / CLI_BUILD / ("chakra.exe" if WIN else "chakra")
    if not (a.lib or a.cli or a.apps or a.ui or a.only or a.app or a.yes) and sys.stdin.isatty():
        chosen, a.app, a.reuse_cli = plan(cli_exe.is_file())
        a.only = ",".join(chosen) or None
        os.environ["CHAKRA_BUILD_FRESH"] = "1"  # what was picked is really rebuilt, not taken from the build cache
    parts = [p.strip().lower() for p in a.only.split(",")] if a.only else []
    for p in parts:
        if p != "cli" and p not in variants():
            sys.exit(f"--only: unknown {p!r}; choose from {', '.join([*variants(), 'cli'])}")
    units = [p for p in parts if p != "cli"] or variants()
    if parts or a.app:  # only what was asked for
        a.cli = a.cli or "cli" in parts
        if a.app or units == [p for p in parts if p != "cli"]:
            a.apps = True
            # the host is shared: built only when it is not there yet (a release is packaged again with what was rebuilt)
            launchers = [cli_base / f"run-{v}.{'cmd' if WIN else 'sh'}" for v in units]
            if not a.app and (not dev or not (ROOT / "frontend" / "out" / "main" / "index.js").is_file() or not all(f.is_file() for f in launchers)):
                a.ui = True
    both = not (a.lib or a.cli or a.apps or a.ui)
    if a.reuse_cli and not cli_exe.is_file():
        sys.exit(f"--reuse-cli: no built CLI at {cli_exe}; build it first")
    made: dict[str, Path] = {}

    if a.lib or both:
        lib_out = dev_dir(a.out) if dev else out_dir("LIB", a.out)
        lib_out.mkdir(parents=True, exist_ok=True)
        made["library tarball"] = build_lib(lib_out)

    if both and a.reuse_cli:
        made["CLI executable"] = cli_exe
        print(f"using the existing CLI: {cli_exe}")
    elif a.cli or both:
        cli_out = dev_dir(a.out) if dev else out_dir("CLI", a.out)
        cli_out.mkdir(parents=True, exist_ok=True)
        made["CLI executable"] = build_cli(cli_out, a.onefile) / ("chakra.exe" if WIN else "chakra")
        if not dev and not a.no_installer:
            if build_installer(cli_out, made["CLI executable"].parent, a.onefile) not in (0, None):
                return 1

    if a.apps or both:
        apps_out = dev_dir(a.out) if dev else out_dir("CLI", a.out)
        apps_out.mkdir(parents=True, exist_ok=True)
        library = made.get("library tarball")
        if not library:
            lib_dir = dev_dir(a.out) if dev else out_dir("LIB", a.out)
            library = max(lib_dir.glob("nikhilvijayakumar-chakra-ui-*.tgz"), key=lambda p: p.stat().st_mtime, default=None)
        installed = {f"{v}/{n}": p for v in units for n, p in build_apps(apps_out, v, a.env or ("dev" if dev else "pro"), a.app, library).items()}
        if a.app:
            missing = {n.strip().lower() for n in a.app.split(",")} - {k.split("/")[1] for k in installed}
            if missing:
                sys.exit(f"--app: not built (unknown name or no build script): {', '.join(sorted(missing))}")
        made["apps"] = apps_out / "apps"
        made["apps installed"] = Path(", ".join(installed) or "none")

    if a.ui or both:
        ui_out = dev_dir(a.out) if dev else out_dir("CLI", a.out)
        ui_out.mkdir(parents=True, exist_ok=True)
        made["Chakra shell" if not dev else "run the shell with"] = build_ui(ui_out, dev, a.no_installer)

    print("\nBuilt:")
    for k, v in made.items():
        print(f"  {k}: {v}")
    if "library tarball" in made:
        print(f"\nInstall in an app:  npm install {made['library tarball']}")
    if "CLI executable" in made:
        print(f"Point an app at:    {made['CLI executable']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
