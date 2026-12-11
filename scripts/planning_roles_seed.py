"""Give every app the people planning needs: a Project Manager / Scrum Master and a Business Analyst shared by all its
divisions, and an Audit Lead where the app has no audit people. Also restore skill texts that stayed behind as files when
the studio moved to the Karma data folder. Safe to run again.

  python scripts/planning_roles_seed.py
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, vfs  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

def main() -> int:
    ctx = studio_ctx(default_context())  # the studio has its own database
    ctx.db.commit()
    root = studio_root(ctx)
    backup = root / "riddhi.sqlite.before-planning-roles.bak"
    if not backup.exists():
        with sqlite3.connect(backup) as dst:
            ctx.db.backup(dst)

    restored = []
    old = ctx.settings.home / "studio" / "skills"
    for s in studio._rows(ctx, "skills"):
        file = old / f"{s['id']}.md"
        if vfs.read(ctx, f"skills/{s['id']}.md") is None and file.is_file():
            vfs.write(ctx, f"skills/{s['id']}.md", file.read_text("utf-8"))
            restored.append(s["id"])

    divisions = studio._rows(ctx, "divisions")
    for app in sorted({d["app"] for d in divisions if d["status"] == "active"}):
        made = studio.planning_team(ctx, {"app": app})
        print(app, "hired:", [e["name"] for e in made["employees"]])
    print("skill texts restored:", restored)
    print("backup:", backup)
    return 0


if __name__ == "__main__":
    sys.exit(main())
