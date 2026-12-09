"""Build Chakra for this machine: the CLI (with installer) and the UI library (npm tarball), or a dev setup.

    python scripts/build.py                  # release: library, CLI, apps and the Chakra shell, into ./dist
    python scripts/build.py --dev            # dev: the same, but no installers; the shell runs from run-ui.cmd
    python scripts/build.py --lib            # library only
    python scripts/build.py --apps           # build rita, mula and arpana into <Chakra>/apps/
    python scripts/build.py --ui             # the Chakra shell only (needs the CLI and apps folders built before)
    python scripts/build.py --cli --onefile # CLI only, single file
    python scripts/build.py --no-installer   # release without the Windows installer
    python scripts/build.py --out /some/dir
    python scripts/build.py                  # on a terminal it asks: step 1 what to rebuild (all, or one of Dharma, Karma, Riddhi, whole or one app), step 2 rebuild the CLI or use the existing one
    python scripts/build.py --only riddhi --reuse-cli --yes   # the same without asking (--only dharma,karma ...)

Each of Dharma, Karma and Riddhi owns its window UI and apps (its own repo, built by its own script; Dharma and Karma compose
Chakra's UI package and decide what to include). Chakra and each app's repository are switched to develop and
fast-forwarded before they are built; --no-pull builds them as checked out. Unchanged apps come from the build cache; --app
Mula,Vani rebuilds just those (add --apps to skip the library, CLI and shell). Chakra owns the CLI and the host, and ships what they built. A UI-only change
needs no CLI rebuild (step 2: existing CLI); a CLI change should rebuild every UI, and the build recommends it.

Variants. One Chakra build ships every variant in variants/ (Dharma: the internal tools, Karma: the product tools).
Each variants/<name>/ has apps.example.json (committed: shows the structure) and apps.json (gitignored, per machine, with
this machine's full paths: the application name, its host row in the sheet's App tab, and its apps with name as in the
sheet's App tab, the build script's full path, cwd and entry). A variant without an apps.json on this machine is skipped. Every app owns its
build: Chakra runs `<script> --env <dev|pre|prp|pro> --out <folder>` in the app's folder (--env defaults to dev with
--dev, else pro; override with --env), then copies the result into place and writes the manifest itself. The CLI is common and built once. Each variant runs
as its own application: dev gets <Chakra>/run-<variant>.cmd, the installer gets one Start-menu shortcut per variant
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
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # tests load this file by path
from wrapper_build import collect, pull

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
CLI_CONFIG_KEYS = ("CHAKRA_SPREADSHEET_ID", "CHAKRA_SERVICE_ACCOUNT_PATH", "CHAKRA_AGENTMAIL_API_KEY", "CHAKRA_AGENTMAIL_INBOX_ID", "CHAKRA_OAUTH_CLIENT_PATH")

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
        ok = subprocess.run([str(dest / exe), "meta", "version"], capture_output=True, text=True,
                            env={**os.environ, "CHAKRA_ENV_FILE": str(dest / "config" / ".env"), "CHAKRA_HOME": home})
        print(ok.stdout.strip() or ok.stderr.strip())
    if ok is None or ok.returncode:
        sys.exit(f"the built CLI failed its smoke check: {dest / exe}")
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
    return {"name": str(data.get("name") or variant.capitalize()), "hostApp": str(data.get("hostApp") or "Chakra"), "apps": data["apps"], "shell": data.get("shell")}


def script_command(script: Path) -> list[str]:
    """How to run an app's build script: Python, PowerShell or the file itself."""
    if script.suffix == ".py":
        return [sys.executable, str(script)]
    if script.suffix == ".ps1":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    return [str(script)]


PLACEHOLDER_APPS = {"naradasutra"}  # no code yet, so nothing to build


def expand_wrappers(apps: list, env: str, only: str | None = None, app: str | None = None) -> list:
    """An entry `{"wrapper": <wrapper's build script>}` stands for the apps that wrapper builds (dharma, riddhi, karma: folders that only list apps).
    The wrapper builds them, with a build cache and in parallel; each comes back as an app already built in a staging folder."""
    out = []
    for a in apps:
        if not isinstance(a, dict) or not a.get("wrapper"):
            out.append(a)
            continue
        script = Path(str(a["wrapper"]))
        if not script.is_file():
            print(f"skipping wrapper {script}: not found on this machine")
            continue
        pull(script.parent)  # the wrapper's own list of apps
        staging = Path(tempfile.mkdtemp(prefix="chakra-wrapper-"))
        run([*script_command(script), "--env", env, "--out", str(staging), *(["--only", only] if only else []), *(["--app", app] if app else [])], script.parent)
        done = json.loads((staging / "wrapper.json").read_text("utf-8"))["apps"]
        out += [{"name": d["name"], "staged": str(staging / d["folder"]), "entry": d["entry"], "version": d.get("version", "")} for d in done]
    return out


def build_apps(out: Path, variant: str, env: str, only: str | None = None, app_names: str | None = None) -> dict[str, Path]:
    """Build each app of the variant with its own script, `<script> --env <env> --out <folder>` run in the app's cwd
    (so an Electron app can use its own CLI inside it), then post-process here: check the entry, copy the result into
    <out>/apps/<variant>/<folder>/ and write its manifest and the variant's variant.json. A variant with no apps is
    skipped. Returns folder -> installed folder."""
    cfg = variant_config(variant)
    if not cfg or not cfg["apps"]:
        print(f"skipping variant {variant}: no apps to build")
        return {}
    apps_dir = out / "apps" / variant
    done: dict[str, Path] = {}
    cfg["apps"] = expand_wrappers(cfg["apps"], env, only, app_names)
    if app_names:  # apps listed directly in apps.json are filtered here; a wrapper filters its own
        picked = {n.strip().lower() for n in app_names.split(",")}
        cfg["apps"] = [x for x in cfg["apps"] if str(x.get("name", "")).strip().lower() in picked]
    for app in cfg["apps"]:
        name = str(app.get("name", "")).strip()
        script = Path(str(app.get("script", "")))
        cwd = Path(str(app["cwd"])) if app.get("cwd") else script.parent
        folder = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-")
        if not name or not folder:
            print("skipping an app with no name in apps.json")
            continue
        staged = Path(app["staged"]) if app.get("staged") else None  # built by a wrapper already
        if not staged and (not script.is_absolute() or not cwd.is_absolute()):
            print(f"skipping {name}: script and cwd must be full paths in apps.json")
            continue
        if not staged and (not script.is_file() or not cwd.is_dir()):
            print(f"skipping {name}: build script {script} (or its folder {cwd}) not found on this machine")
            continue
        entry = str(app.get("entry") or "index.html")
        staging = staged or Path(tempfile.mkdtemp(prefix=f"chakra-{folder}-"))
        try:
            if not staged:
                pull(cwd)
                run([*script_command(script), "--env", env, "--out", str(staging)], cwd)
            if not (staging / entry).is_file():
                sys.exit(f"{name}: its build script produced no {entry} in {staging}")
            dest = apps_dir / folder
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(staging, dest)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        pkg = next((d / "package.json" for d in (cwd, cwd.parent) if (d / "package.json").is_file()), cwd / "package.json") if not staged else Path("/nonexistent/package.json")  # the app root; a wrapper gives its apps' versions
        version = app.get("version") or (json.loads(pkg.read_text("utf-8")).get("version", "") if pkg.is_file() else "")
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
        (dest / "chakra-app.json").write_text(json.dumps({"name": name, "version": version, "entry": entry, **own}, indent=2), encoding="utf-8")
        done[folder] = dest
        print(f"installed {name} ({env}) into {dest}")
    shell_dir = apps_dir / SHELL_DIR
    shell = cfg.get("shell")
    if only or app_names:  # one wrapper's apps, or named apps, only (e.g. Riddhi): the rest of the variant, its window UI included, stays as built
        pass
    elif isinstance(shell, dict) and shell.get("script"):  # the variant's own window UI, replacing Chakra's; it talks to Chakra through the same window.chakra
        sscript = Path(str(shell["script"]))
        scwd = Path(str(shell["cwd"])) if shell.get("cwd") else sscript.parent
        if not sscript.is_file() or not scwd.is_dir():
            print(f"{variant}: shell script {sscript} not found on this machine; Chakra's own UI is used")
            shutil.rmtree(shell_dir, ignore_errors=True)
        else:
            stage = Path(tempfile.mkdtemp(prefix=f"chakra-{variant}-shell-"))
            try:
                pull(scwd)
                run([*script_command(sscript), "--env", env, "--out", str(stage)], scwd)
                if not (stage / "index.html").is_file():
                    sys.exit(f"{variant}: its shell build produced no index.html in {stage}")
                shutil.rmtree(shell_dir, ignore_errors=True)
                shutil.copytree(stage, shell_dir)
            finally:
                shutil.rmtree(stage, ignore_errors=True)
            print(f"installed the {variant} shell UI into {shell_dir}")
    else:
        shutil.rmtree(shell_dir, ignore_errors=True)
    wanted = {re.sub(r"[^a-z0-9_-]+", "-", str(app.get("name", "")).lower()).strip("-") for app in cfg["apps"]} | {SHELL_DIR}
    for old in (apps_dir.iterdir() if apps_dir.is_dir() and not (only or app_names) else []):  # an app taken out of apps.json must not stay installed
        if old.is_dir() and old.name not in wanted:
            shutil.rmtree(old)
            print(f"removed {old.name} from {variant}: it is not in apps.json")
    apps_dir.mkdir(parents=True, exist_ok=True)
    (apps_dir / "variant.json").write_text(json.dumps(
        {"name": cfg["name"], "hostAppName": cfg["hostApp"]}, indent=2), encoding="utf-8")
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


# What can be rebuilt on its own: each owns its window UI and apps. Riddhi is Karma's selector app and the internal tools inside it.
UNITS = {"dharma": ("dharma", None), "karma": ("karma", None), "riddhi": ("karma", "riddhi")}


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


def unit_apps(unit: str) -> list[str]:
    """The names of the apps a unit ships on this machine, from its variant's apps.json and wrappers."""
    variant, source = UNITS[unit]
    names = []
    for entry in (variant_config(variant) or {}).get("apps", []):
        wrapper = Path(str(entry.get("wrapper") or ""))
        if not entry.get("wrapper"):
            names.append(str(entry.get("name", "")))
        elif wrapper.is_file():
            names += [str(x.get("name", "")) for x in collect(wrapper.parent.parent)[1] if not source or str(x.get("source", "")).lower() == source]
    return names


def plan(cli_exists: bool) -> tuple[list[str], str | None, bool]:
    """Step 1: all, or one of Dharma, Karma, Riddhi, and then all of it or one of its apps. Step 2: rebuild the CLI or use the
    existing build. -> (units, the one app or None, rebuild CLI)."""
    names = [u for u in UNITS if UNITS[u][0] in variants()]
    pick = ask("Step 1 - what to rebuild?", ["all", *names], 0)
    units, app = names if pick == 0 else [names[pick - 1]], None
    if pick:
        apps = unit_apps(units[0])
        which = ask(f"Which part of {units[0]}?", [f"all of {units[0]}", *apps], 0)
        app = apps[which - 1] if which else None
    cli = ask("Step 2 - the CLI?", ["rebuild the CLI", "use the existing CLI build"], 1 if cli_exists else 0) == 0
    return units, app, cli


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
    ap.add_argument("--only", help="rebuild only these (comma-separated: dharma, karma, riddhi); the rest stays as built")
    ap.add_argument("--no-pull", action="store_true", help="build the apps as checked out, without `git pull --ff-only` first")
    ap.add_argument("--app", help="rebuild only these apps (comma-separated names, e.g. Mula,Vani), ignoring the build cache; the rest stays as built")
    ap.add_argument("--reuse-cli", action="store_true", help="use the CLI already built instead of building it again")
    ap.add_argument("--yes", action="store_true", help="do not ask: with no --only, rebuild everything")
    ap.add_argument("--no-installer", action="store_true", help="release only: skip the CLI installer")
    a = ap.parse_args()
    load_env()
    if a.no_pull:
        os.environ["CHAKRA_BUILD_PULL"] = "0"  # the wrappers' builds inherit it
    state = lambda: subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD", "HEAD^{commit}"], capture_output=True, text=True, check=False).stdout
    before = state()
    pull(ROOT)  # Chakra itself: the CLI, library and shell are built from its develop
    if state() != before:  # this script may have changed with it: start again
        return subprocess.call([sys.executable, __file__, *sys.argv[1:]])
    both = not (a.lib or a.cli or a.apps or a.ui)
    dev = a.dev
    cli_base = dev_dir(a.out) if dev else out_dir("CLI", a.out)
    cli_exe = cli_base / CLI_BUILD / ("chakra.exe" if WIN else "chakra")
    if both and a.only is None and a.app is None and not a.yes and sys.stdin.isatty():
        chosen, a.app, rebuild_cli = plan(cli_exe.is_file())
        a.only, a.reuse_cli = ",".join(chosen), not rebuild_cli
        os.environ["CHAKRA_BUILD_FRESH"] = "1"  # what was picked is really rebuilt, not taken from the build cache
        if a.app:  # one app: only it (and the CLI if asked); the library, window UIs and shell stay as built
            both, a.apps, a.cli = False, True, rebuild_cli
    units = [u.strip().lower() for u in a.only.split(",")] if a.only else list(UNITS)
    for u in units:
        if u not in UNITS:
            sys.exit(f"--only: unknown {u!r}; choose from {', '.join(UNITS)}")
    if a.reuse_cli and not cli_exe.is_file():
        sys.exit(f"--reuse-cli: no built CLI at {cli_exe}; build it first")
    if both and not a.reuse_cli and a.only and len(units) < len(UNITS):
        print("note: the CLI is rebuilt, so rebuilding every window UI as well is recommended (drop --only)")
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
        wanted_units = {(UNITS[u][0], UNITS[u][1]) for u in units}
        whole = {v for v, o in wanted_units if o is None}  # karma and riddhi together is just karma
        steps = [(v, None) for v in variants() if v in whole] + [(v, o) for v, o in sorted(x for x in wanted_units if x[1]) if v not in whole]
        installed = {f"{v}/{n}": p for v, o in steps for n, p in build_apps(apps_out, v, a.env or ("dev" if dev else "pro"), o, a.app).items()}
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
