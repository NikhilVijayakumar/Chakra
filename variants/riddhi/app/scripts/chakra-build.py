"""Build Riddhi's own page (the app selector): python scripts/chakra-build.py --env dev|pre|prp|pro --out <folder>

A React + MUI app (Vite). Its chakra-app.json (src/renderer/public) says which apps it shows inside its own tab.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(*cmd: str) -> None:
    print(">", " ".join(cmd), flush=True)
    subprocess.check_call([shutil.which(cmd[0]) or cmd[0], *cmd[1:]], cwd=ROOT)


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--env", required=True, choices=["dev", "pre", "prp", "pro"])
ap.add_argument("--out", required=True, type=Path)
a = ap.parse_args()
out = a.out.resolve()
if not (ROOT / "node_modules").is_dir():
    run("npm", "install", "--no-audit", "--no-fund")
run("npm", "run", "typecheck")
run("npx", "vite", "build", "--mode", a.env, "--outDir", str(out), "--emptyOutDir")
if (ROOT / "about").is_dir():
    shutil.copytree(ROOT / "about", out / "about", dirs_exist_ok=True)
if not (out / "index.html").is_file():
    sys.exit(f"build produced no index.html in {out}")
print(f"built riddhi ({a.env}) into {out}")
