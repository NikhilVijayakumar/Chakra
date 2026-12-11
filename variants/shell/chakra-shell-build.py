"""The window UI of Dharma and Karma: python chakra-shell-build.py --env dev|pre|prp|pro --out <folder>

CHAKRA_VARIANT picks the name and colours (brand.ts). Chakra's build runs this and installs the result as the variant's window.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(*cmd: str, env: dict | None = None) -> None:
    print(">", " ".join(cmd), flush=True)
    subprocess.check_call([shutil.which(cmd[0]) or cmd[0], *cmd[1:]], cwd=ROOT, env=env)


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--env", required=True, choices=["dev", "pre", "prp", "pro"])
ap.add_argument("--out", required=True, type=Path)
a = ap.parse_args()
out = a.out.resolve()
run("npm", "--prefix", str(ROOT.parents[1] / "frontend"), "run", "build:lib")  # Chakra's UI parts, which this window is made of
if not (ROOT / "node_modules").is_dir():
    run("npm", "install", "--no-audit", "--no-fund")
run("npm", "run", "typecheck")
run("npx", "vite", "build", "--mode", a.env, "--outDir", str(out), "--emptyOutDir", env={**os.environ, "VITE_VARIANT": os.environ.get("CHAKRA_VARIANT", "dharma")})
if not (out / "index.html").is_file():
    sys.exit(f"build produced no index.html in {out}")
