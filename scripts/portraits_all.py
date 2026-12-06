"""Run portraits_run.py for every studio app, one after another, keeping a log and a summary.

Usage (from the repo root):
  backend\\.venv\\Scripts\\python.exe scripts\\portraits_all.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
APPS = ["kathasutra", "chitrakathasutra", "naradasutra", "vani"]
STAMP = time.strftime("%Y%m%d-%H%M%S")
LOG = ROOT / "logs" / f"portraits-{STAMP}.log"
SUMMARY = ROOT / "logs" / f"portraits-summary-{STAMP}.json"


def log(line: str = "") -> None:
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(app: str) -> dict:
    log(f"\n===== {app}  {time.strftime('%H:%M:%S')} =====")
    started = time.time()
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    p = subprocess.Popen([str(PY), str(ROOT / "scripts" / "portraits_run.py"), app], cwd=str(ROOT), env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    last = ""
    for line in p.stdout or []:
        line = line.rstrip("\n")
        log(line)
        if line.strip():
            last = line.strip()
    return {"code": p.wait(), "seconds": round(time.time() - started), "last": last}


def main() -> int:
    log(f"portraits for {', '.join(APPS)} — log: {LOG}")
    results = {}
    for app in APPS:
        try:
            results[app] = run(app)
        except Exception as ex:  # an app that cannot start must not stop the others
            log(f"{app}: could not run: {ex}")
            results[app] = {"code": -1, "seconds": 0, "last": f"could not run: {ex}"}
    summary = {"finished": time.strftime("%Y-%m-%d %H:%M:%S"), "log": str(LOG), "apps": results}
    log("\n===== SUMMARY =====")
    log(json.dumps(summary, indent=2))
    SUMMARY.write_text(json.dumps(summary, indent=2), "utf-8")
    log(f"summary: {SUMMARY}")
    return 0 if all(r["code"] == 0 for r in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
