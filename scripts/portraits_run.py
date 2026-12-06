"""Make the ComfyUI portrait of every active virtual employee of one studio app.

Run from the repo root with the backend venv (it finds the repo .env):
  backend\\.venv\\Scripts\\python.exe scripts\\portraits_run.py kathasutra --limit 1
  backend\\.venv\\Scripts\\python.exe scripts\\portraits_run.py chitrakathasutra
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import portraits, studio  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate ComfyUI portraits for one app's active virtual employees.")
    ap.add_argument("app", help="studio app slug: kathasutra, chitrakathasutra, vani, naradasutra")
    ap.add_argument("--limit", type=int, default=0, help="only the first N employees (0 = all)")
    ap.add_argument("--force", action="store_true", help="make a new picture even if one is cached")
    ap.add_argument("--rebuild", action="store_true", help="rewrite saved prompts from the current template")
    args = ap.parse_args()

    ctx = studio_ctx(default_context())  # the studio has its own database
    try:
        st = portraits.status(ctx, {})
        if not st.get("checkpoint"):
            print(f"ComfyUI is not ready: {st}", file=sys.stderr)
            return 2
        print(f"ComfyUI {st['url']} checkpoint={st['checkpoint']}")

        emps = [e for e in studio._rows(ctx, "virtual_employees") if e["app"] == args.app and e["status"] == "active"]
        if args.limit:
            emps = emps[:args.limit]
        print(f"{args.app}: {len(emps)} active employee(s)")
        if not emps:
            return 0

        made = cached = failed = 0
        consecutive = 0
        failures: list[dict] = []
        started = time.time()
        for i, e in enumerate(emps, 1):
            picked: list[Path] = []
            choice = random.choice

            def spy(seq):  # remember the reference face generate() picked, for the log
                v = choice(seq)
                picked.append(v)
                return v

            random.choice = spy
            try:
                if args.rebuild:
                    portraits.prompts(ctx, {"employeeId": e["id"], "rebuild": True})
                res = portraits.generate(ctx, {"employeeId": e["id"], "force": args.force})
                consecutive = 0
                if res.get("cached"):
                    cached += 1
                else:
                    made += 1
                face = picked[0].name if picked else res.get("reference", "")
                print(f"[{i}/{len(emps)}] {e['id']} {e['name']}: {'cached' if res.get('cached') else 'made'}  ref={face}  -> {res.get('path')}")
            except Exception as ex:  # one bad employee must not stop the app
                failed += 1
                consecutive += 1
                failures.append({"id": e["id"], "name": e["name"], "error": str(ex)})
                print(f"[{i}/{len(emps)}] {e['id']} {e['name']}: FAILED {ex}")
                if consecutive >= 5:  # ComfyUI is gone or broken; do not churn through the rest
                    print("five consecutive failures: stopping this app", file=sys.stderr)
                    break
            finally:
                random.choice = choice

        print(f"done in {round(time.time() - started)}s: made={made} cached={cached} failed={failed}")
        for f in failures:
            print(f"  failed {f['id']} {f['name']}: {f['error']}")
        return 1 if failed else 0
    finally:
        ctx.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
