"""Give every app the people planning needs: a Project Manager / Scrum Master and a Business Analyst shared by all its
divisions, and an Audit Lead where the app has no audit people. Also restore skill texts that stayed behind as files when
the studio moved to the Karma data folder. Safe to run again.

  python scripts/planning_roles_seed.py
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, vfs  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx, studio_root  # noqa: E402

# (role, department, responsibility)
MANAGER = ("Project Manager / Scrum Master", "Delivery",
           "Turn milestones into epics and epics into stories, order them by dependency, keep teams unblocked and hand work from one team to the next.")
ANALYST = ("Business Analyst", "Analysis",
           "Expand each story with behaviour, edge cases, constraints and acceptance criteria, and give it to the right team lead.")
AUDIT = ("Audit Lead", "Audit",
         "Plan, independently of those who made and checked the work, how to judge whether the deliverable and the process can be trusted.")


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
        roles = [r for r in studio._rows(ctx, "role_templates") if r["app"] == app and r["status"] == "active"]
        wanted = [MANAGER, ANALYST]
        if not any(re.search(r"\baudit", f"{r['name']} {r['department']}", re.I) and r["name"] != AUDIT[0] and r["level"] != "specialist" for r in roles):
            wanted.append(AUDIT)
        ids = []
        for name, department, responsibility in wanted:
            row = next((r for r in roles if r["name"] == name), None) or studio._simple_add("role_templates")(ctx, {
                "name": name, "app": app, "section": "App", "department": department, "level": "director", "reportsToLevel": "director",
                "responsibility": responsibility, "goalTemplate": responsibility[:-1] + ".", "source": "planning"})["role_template"]
            ids.append(row["id"])
        made = studio.app_team_create(ctx, {"app": app, "roleTemplateIds": ids})
        print(app, "hired:", [e["name"] for e in made.get("employees", [])])
    print("skill texts restored:", restored)
    print("backup:", backup)
    return 0


if __name__ == "__main__":
    sys.exit(main())
