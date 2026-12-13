"""Build the standalone `chakra` executable for the current OS: python build_cli.py [--onefile]."""
from __future__ import annotations

import importlib
import importlib.metadata
import json
import subprocess
import sys
from pathlib import Path

from packaging.requirements import Requirement
from packaging.version import Version

FRAMEWORK = "nikhi-adhara-sutra"
FRAMEWORK_RANGE = ">=1.1.0,<2"
FRAMEWORK_MODULE = "nikhi.adhara_sutra"
BACKEND = Path(__file__).resolve().parent


def _remediation(detail: str) -> SystemExit:
    return SystemExit(
        f"{detail}; install a compatible version with: "
        f"pip install '{FRAMEWORK}{FRAMEWORK_RANGE}'"
    )


def verify_framework() -> str:
    """Return the installed framework version, or exit with remediation."""
    try:
        importlib.import_module(FRAMEWORK_MODULE)
    except ImportError as error:
        raise _remediation(f"{FRAMEWORK} is required ({FRAMEWORK_RANGE})") from error
    try:
        version = importlib.metadata.version(FRAMEWORK)
    except importlib.metadata.PackageNotFoundError as error:
        raise _remediation(f"{FRAMEWORK} distribution metadata is missing") from error
    if Version(version) not in Requirement(f"{FRAMEWORK}{FRAMEWORK_RANGE}").specifier:
        raise _remediation(f"{FRAMEWORK} {version} does not satisfy {FRAMEWORK_RANGE}")
    return version


def write_build_metadata(directory: Path, version: str) -> Path:
    """Record the resolved framework version next to the built artifact."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "chakra.framework.json"
    target.write_text(json.dumps({"framework": FRAMEWORK, "version": version}), encoding="utf-8")
    return target


def build(onefile: bool = False) -> None:
    version = verify_framework()
    print(f"Bundling {FRAMEWORK} {version}")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", "chakra",
         "--onefile" if onefile else "--onedir",
         "--paths", "src",
         "--add-data", f"src/chakra_backend/contents.json{';' if sys.platform == 'win32' else ':'}chakra_backend",
         "--add-data", f"src/chakra_backend/studio_names.json{';' if sys.platform == 'win32' else ':'}chakra_backend",
         "--hidden-import", "openpyxl",
         "--collect-submodules", FRAMEWORK_MODULE, "--collect-submodules", "networkx",
         "--hidden-import", "agentmail",
         # smriti.py is loaded from its own folder, so the analysis never sees its imports
         "--hidden-import", "argparse", "--hidden-import", "fnmatch", "--hidden-import", "tempfile", "--hidden-import", "urllib.parse",
         "chakra_entry.py"],
        cwd=BACKEND,
        check=True,
    )
    lib = BACKEND / "dist" / "chakra" / "_internal" / "base_library.zip"
    if not onefile and not lib.is_file():  # Python cannot start without it; usually two builds wrote backend/dist and backend/build at once
        raise SystemExit(f"PyInstaller left no {lib}: make sure no other Chakra build is running, then build again")
    write_build_metadata(BACKEND / "dist", version)


def main() -> None:
    build(onefile="--onefile" in sys.argv)


if __name__ == "__main__":
    main()
