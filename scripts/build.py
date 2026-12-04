"""Build Chakra for this machine: the CLI (with installer) and the UI library (npm tarball), or a dev setup.

    python scripts/build.py                  # release: library, CLI, apps and the Chakra shell, into ./dist
    python scripts/build.py --dev            # dev: the same, but no installers; the shell runs from run-ui.cmd
    python scripts/build.py --lib            # library only
    python scripts/build.py --apps           # build rita, mula and arpana into <Chakra>/apps/
    python scripts/build.py --ui             # the Chakra shell only (needs the CLI and apps folders built before)
    python scripts/build.py --cli --onefile # CLI only, single file
    python scripts/build.py --no-installer   # release without the Windows installer
    python scripts/build.py --out /some/dir

Where outputs go (first match wins): --out, then CHAKRA_BUILD_CLI_DIR / CHAKRA_BUILD_LIB_DIR (each part
separately), then CHAKRA_BUILD_DIR, then ./dist. --dev uses CHAKRA_DEV_DIR first. They can be set in the
repo's .env (see .env.example). A Chakra product folder is added unless the base is already named Chakra.
Dev defaults to ./dev-build independently of release output; a relative value resolves against the .env folder, and a path written for
another OS is ignored.

A release writes, into the Chakra folder within the selected output base:

    Chakra-CLI/                                the CLI (chakra.exe + _internal/)
      chakra.cmd                               launcher; also the path an app saves
      config/.env                              optional CLI settings, created once
      build.json                               version, commit, build time
    Chakra-CLI-Setup-<version>.exe             the Windows installer (per user, no admin)
    nikhilvijayakumar-chakra-ui-<version>.tgz  the npm package
    apps/<APPID>/                              each app's built renderer and chakra-app.json (see below)
    Chakra-App/                                the Chakra shell (an unpacked Electron app with the CLI and apps inside)
    Chakra-Setup-<version>.exe                 its Windows installer (skipped by --no-installer)

Apps. Chakra lists the installed apps a user may open (the sheet's grants, checked by the CLI) and runs each in its own
tab with the Chakra bridge, so an app only ever reaches the CLI through Chakra. An app joins by adding
chakra-app.json to its repo root: {"id": "<its App id in the sheet>", "name": "...", "entry": "index.html",
"renderer": "out/renderer"}. Sources come from CHAKRA_APPS_SRC_DIR (default: the folder beside this repo) and the
folders named in CHAKRA_APPS (default rita,mula,arpana). An app without chakra-app.json is skipped with a notice.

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
CLI_CONFIG_KEYS = ("CHAKRA_SPREADSHEET_ID", "CHAKRA_SERVICE_ACCOUNT_PATH", "CHAKRA_AGENTMAIL_API_KEY", "CHAKRA_AGENTMAIL_INBOX_ID")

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
    """CHAKRA_* build settings from .env at the repo root, when not already in the environment."""
    f = ROOT / ".env"
    if not f.is_file():
        return
    for line in f.read_text("utf-8-sig").splitlines():
        k, sep, v = line.partition("=")
        k, v = k.strip(), v.strip().strip("\"'")
        if sep and k.startswith(("CHAKRA_BUILD_", "CHAKRA_DEV_", "CHAKRA_APPS")) and v and k not in os.environ:
            os.environ[k] = v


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
    """Put outputs in one Chakra folder; do not follow a linked product folder."""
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
    account_path = configured.get("CHAKRA_SERVICE_ACCOUNT_PATH")
    if account_path and not Path(account_path).is_absolute():
        configured["CHAKRA_SERVICE_ACCOUNT_PATH"] = str((ROOT / account_path).resolve())
    lines = config_path.read_text("utf-8-sig").splitlines()
    for index, line in enumerate(lines):
        key, sep, value = line.partition("=")
        key = key.strip()
        if sep and key in configured:
            if value.strip():
                configured.pop(key)
            else:
                lines[index] = f"{key}={configured.pop(key)}"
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


APP_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def apps_sources() -> list[Path]:
    """App repos to build: the folders in CHAKRA_APPS under CHAKRA_APPS_SRC_DIR (default: beside this repo)."""
    base = resolve_dir(os.environ.get("CHAKRA_APPS_SRC_DIR")) or ROOT.parent
    names = [n.strip() for n in os.environ.get("CHAKRA_APPS", "rita,mula,arpana").split(",") if n.strip()]
    return [base / n for n in names]


def read_app_manifest(src: Path) -> dict | None:
    """chakra-app.json of an app repo; None (with a notice) when absent or invalid."""
    f = src / "chakra-app.json"
    if not f.is_file():
        print(f"skipping {src.name}: no chakra-app.json in {src} (not adapted for Chakra yet)")
        return None
    try:
        m = json.loads(f.read_text("utf-8-sig"))
    except ValueError:
        print(f"skipping {src.name}: chakra-app.json is not valid JSON")
        return None
    if not isinstance(m, dict) or not APP_ID.match(str(m.get("id", ""))) or not str(m.get("name", "")).strip():
        print(f"skipping {src.name}: chakra-app.json needs an id (letters, digits, - and _) and a name")
        return None
    return m


def build_apps(out: Path) -> dict[str, Path]:
    """Build each adapted app and install its renderer into <out>/apps/<id>/ with a manifest. Returns id -> folder."""
    npm = shutil.which("npm")
    if not npm:
        sys.exit("npm not found: install Node.js 20+ first")
    apps_dir = out / "apps"
    done: dict[str, Path] = {}
    for src in apps_sources():
        if not src.is_dir():
            print(f"skipping {src.name}: {src} does not exist")
            continue
        manifest = read_app_manifest(src)
        if manifest is None:
            continue
        if not (src / "node_modules").is_dir():
            run([npm, "install", "--no-audit", "--no-fund"], src)
        run([npm, "run", "build"], src)
        renderer = (src / str(manifest.get("renderer", "out/renderer"))).resolve()
        entry = str(manifest.get("entry", "index.html"))
        if not renderer.is_relative_to(src.resolve()) or not (renderer / entry).is_file():
            sys.exit(f"{src.name}: built renderer entry not found: {renderer / entry}")
        dest = apps_dir / manifest["id"]
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(renderer, dest)
        pkg = src / "package.json"
        version = manifest.get("version") or (json.loads(pkg.read_text("utf-8")).get("version", "") if pkg.is_file() else "")
        (dest / "chakra-app.json").write_text(
            json.dumps({"id": manifest["id"], "name": manifest["name"], "version": version, "entry": entry}, indent=2), encoding="utf-8")
        done[manifest["id"]] = dest
        print(f"installed {manifest['name']} ({manifest['id']}) into {dest}")
    apps_dir.mkdir(parents=True, exist_ok=True)
    return done


def build_ui(out: Path, dev: bool, no_installer: bool) -> Path:
    """The Chakra shell. Dev: built in place, plus run-ui. Release: electron-builder with the CLI and apps inside."""
    npm = npm_install()
    fe = ROOT / "frontend"
    run([npm, "run", "build"], fe)
    cli_dir, apps_dir = out / CLI_BUILD, out / "apps"
    apps_dir.mkdir(parents=True, exist_ok=True)
    if dev:
        electron = fe / "node_modules" / ".bin" / ("electron.cmd" if WIN else "electron")
        if WIN:
            script = out / "run-ui.cmd"
            script.write_text(
                "@echo off\r\nrem Starts the Chakra shell from the dev build.\r\n"
                f'set "CHAKRA_CLI={cli_dir / "chakra.exe"}"\r\nset "CHAKRA_APPS_DIR={apps_dir}"\r\n'
                f'"{electron}" "{fe}" %*\r\n', encoding="utf-8")
        else:
            script = out / "run-ui.sh"
            script.write_text(
                f'#!/bin/sh\nCHAKRA_CLI="{cli_dir / "chakra"}" CHAKRA_APPS_DIR="{apps_dir}" exec "{electron}" "{fe}" "$@"\n', encoding="utf-8")
            script.chmod(0o755)
        return script
    ui_out = out / "Chakra-App"
    env = {**os.environ, "CHAKRA_UI_OUT": str(ui_out), "CHAKRA_CLI_DIR": str(cli_dir), "CHAKRA_APPS_DIR": str(apps_dir),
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lib", action="store_true", help="build only the UI library")
    ap.add_argument("--cli", action="store_true", help="build only the CLI")
    ap.add_argument("--apps", action="store_true", help="build only the apps (rita, mula, arpana) into <Chakra>/apps/")
    ap.add_argument("--ui", action="store_true", help="build only the Chakra shell")
    ap.add_argument("--onefile", action="store_true", help="CLI as a single file (slower start) instead of a folder")
    ap.add_argument("--out", type=Path, help="output folder for both parts (overrides the CHAKRA_BUILD_* settings)")
    ap.add_argument("--dev", action="store_true", help="dev build: CLI folder and npm tarball, no installer")
    ap.add_argument("--no-installer", action="store_true", help="release only: skip the CLI installer")
    a = ap.parse_args()
    load_env()
    both = not (a.lib or a.cli or a.apps or a.ui)
    dev = a.dev
    made: dict[str, Path] = {}

    if a.lib or both:
        lib_out = dev_dir(a.out) if dev else out_dir("LIB", a.out)
        lib_out.mkdir(parents=True, exist_ok=True)
        made["library tarball"] = build_lib(lib_out)

    if a.cli or both:
        cli_out = dev_dir(a.out) if dev else out_dir("CLI", a.out)
        cli_out.mkdir(parents=True, exist_ok=True)
        made["CLI executable"] = build_cli(cli_out, a.onefile) / ("chakra.exe" if WIN else "chakra")
        if not dev and not a.no_installer:
            if build_installer(cli_out, made["CLI executable"].parent, a.onefile) not in (0, None):
                return 1

    if a.apps or both:
        apps_out = dev_dir(a.out) if dev else out_dir("CLI", a.out)
        apps_out.mkdir(parents=True, exist_ok=True)
        installed = build_apps(apps_out)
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
