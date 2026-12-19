"""Where each app's repository is, and which bundles (Dharma, Riddhi, Karma, Vyasa) it belongs to, kept in Samanvaya's data (`app_repos`, in the studio data folder).

The locations are written once, when Samanvaya is built or the apps are registered (`registry repo-sync`), from the `CHAKRA_REPO_<APP>` lines of the environment (the .env), and the bundles from the bundle table.
After that the data is the one place that knows: an app asks Samanvaya (`registry repo-get {app}`) and is given the folder. Nothing else reads the environment, and no knowledge records a location.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import studio, writes
from .dhicompanies import SUITE_APPS
from .errors import ChakraError

PREFIX = "CHAKRA_REPO_"


def _env() -> dict[str, str]:
    """The repositories the environment names: app slug -> folder (only folders that exist)."""
    return {k[len(PREFIX):].lower(): v.strip() for k, v in os.environ.items() if k.startswith(PREFIX) and v.strip() and Path(v.strip()).is_dir()}


def repo_sync(ctx, req: dict) -> dict:
    """`{}`: write the repository and bundles of every app into Samanvaya's data. A folder the environment does not name keeps what the data already holds."""
    ctx = studio.studio_ctx(ctx)  # Samanvaya's data is the studio's
    content = ctx.registry.get("app_repos")
    have = {r["app"]: r for r in studio._rows(ctx, "app_repos")}
    seen = _env()
    apps = sorted({*seen, *have, *(a for l in SUITE_APPS.values() for a in l)})
    changed = 0
    for app in apps:
        suites = ",".join(s for s, l in SUITE_APPS.items() if app in l)
        old = have.get(app)
        repo = seen.get(app) or (old["repo"] if old else "")
        if old and old["suites"] == suites and old["repo"] == repo:
            continue
        rec = {c: "" for c in content.columns} | (old or {}) | {"id": old["id"] if old else writes.next_id(ctx.db, content), "app": app, "suites": suites, "repo": repo}
        studio._store_no_commit(ctx, content, rec)
        changed += 1
    ctx.db.commit()
    return {"apps": len(apps), "changed": changed}


def repo_list(ctx, req: dict) -> dict:
    ctx = studio.studio_ctx(ctx)
    return {"apps": [{"app": r["app"], "suites": [x for x in r["suites"].split(",") if x], "repo": r["repo"]} for r in sorted(studio._rows(ctx, "app_repos"), key=lambda r: r["app"])]}


def repo_get(ctx, req: dict) -> dict:
    """`{app}`: the folder of the app's repository and its bundles, as Samanvaya holds them."""
    ctx = studio.studio_ctx(ctx)
    app = re.sub(r"[^a-z0-9]+", "", str(req.get("app") or "").lower())
    row = next((r for r in studio._rows(ctx, "app_repos") if r["app"] == app), None)
    if not row:
        raise ChakraError("not_found", f"Samanvaya holds no repository for '{app}'")
    return {"app": app, "suites": [x for x in row["suites"].split(",") if x], "repo": row["repo"] if row["repo"] and Path(row["repo"]).is_dir() else ""}


def repo_path(ctx, app: str) -> str:
    """The folder of an app's repository for code inside Chakra ('' when there is none on this machine)."""
    try:
        return repo_get(ctx, {"app": app})["repo"]
    except ChakraError:
        return ""


COMMANDS = {("registry", "repo-sync"): repo_sync, ("registry", "repo-list"): repo_list, ("registry", "repo-get"): repo_get}
