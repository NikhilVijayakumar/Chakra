"""Build a wrapper: a folder (dharma, riddhi, karma) that only lists apps; the apps stay in their own repositories.

    python scripts/wrapper_build.py <wrapper folder> --env dev|pre|prp|pro --out <folder>

`<wrapper folder>/wrapper.json`: {"name": "Dharma", "apps": [{"name", "script", "cwd"?, "entry"?, "version"?}], "includes": ["../riddhi"]}.
Each app is built with its own script (`<script> --env <env> --out <folder>`), the same contract Chakra uses, into `--out/<app folder>/`.
`includes` are other wrappers whose apps are built too. `--out/wrapper.json` lists what was built, for Chakra to install.

Faster than building every app on every release:
- an app whose sources did not change since its last build (its git commit and local changes, plus the environment) is taken from
  the build cache (CHAKRA_BUILD_CACHE, default <temp>/chakra-build-cache), so an app shared by two wrappers is built once;
- apps are built in parallel (CHAKRA_BUILD_JOBS, default 4).
An app that is not a git repository is always built.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def folder_of(name: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-")


def script_command(script: Path) -> list[str]:
    if script.suffix == ".py":
        return [sys.executable, str(script)]
    if script.suffix == ".ps1":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    return [str(script)]


def collect(wrapper: Path, seen: set[Path] | None = None) -> tuple[str, list[dict]]:
    """(the wrapper's name, its apps and the apps of the wrappers it includes), each app once by folder name."""
    seen = seen or set()
    wrapper = wrapper.resolve()
    if wrapper in seen:
        sys.exit(f"wrapper {wrapper} includes itself")
    seen.add(wrapper)
    f = wrapper / "wrapper.json"
    if not f.is_file():
        sys.exit(f"{f} not found")
    data = json.loads(f.read_text("utf-8-sig"))
    apps = [{**a, "source": str(data.get("name") or wrapper.name)} for a in data.get("apps", [])]  # which wrapper declared the app
    for inc in data.get("includes", []):
        if (wrapper / inc).is_dir():
            pull(wrapper / inc)  # before its list of apps is read
        apps += collect((wrapper / inc), seen)[1]
    out, names = [], set()
    for a in apps:
        if folder_of(str(a.get("name", ""))) not in names:
            names.add(folder_of(str(a.get("name", ""))))
            out.append(a)
    return str(data.get("name") or wrapper.name), out


def _git(cwd: Path, *args: str) -> str | None:
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return r.stdout if r.returncode == 0 else None


def pull(cwd: Path) -> None:
    """Switch the repository holding `cwd` to develop and fast-forward it, so the build has the latest intended changes.
    A refused switch (local changes in the way) stops the build. Never merges or rebases: a failed pull is reported and local develop
    is built. A repository without develop is built as checked out. CHAKRA_BUILD_PULL=0 turns all of it off."""
    top = (_git(cwd, "rev-parse", "--show-toplevel") or "").strip()
    if not top or os.environ.get("CHAKRA_BUILD_PULL") == "0":
        return
    name, branch = Path(top).name, (_git(cwd, "branch", "--show-current") or "").strip() or "detached HEAD"
    if branch != "develop":
        if _git(cwd, "rev-parse", "--verify", "-q", "refs/heads/develop") or _git(cwd, "rev-parse", "--verify", "-q", "refs/remotes/origin/develop"):
            r = subprocess.run(["git", "-C", top, "switch", "develop"], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
            if r.returncode:
                sys.exit(f"{name}: cannot switch from {branch} to develop (commit or stash first, or use --no-pull):\n{r.stderr.strip()}")
            print(f"{name}: switched from {branch} to develop", flush=True)
            branch = "develop"
        else:
            print(f"{name}: has no develop branch, building {branch}", flush=True)
    if not _git(cwd, "rev-parse", "--abbrev-ref", "@{u}"):
        print(f"{name} ({branch}): no upstream to pull, building the local sources", flush=True)
        return
    r = subprocess.run(["git", "-C", top, "pull", "--ff-only"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       check=False, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    lines = (r.stdout if r.returncode == 0 else r.stderr).strip().splitlines()
    print(f"{name} ({branch}): {'pull: ' if r.returncode == 0 else 'WARNING, pull failed, building the local sources: '}{' / '.join(lines[-3:])}", flush=True)


def source_key(cwd: Path, env: str) -> str | None:
    """A fingerprint of the app's sources: git commit, tracked changes and the content of untracked files. None when it is not a git repository."""
    top = _git(cwd, "rev-parse", "--show-toplevel")
    head = _git(cwd, "rev-parse", "HEAD")
    if not top or not head:
        return None
    root = Path(top.strip())
    h = hashlib.sha256(f"{env}\0{head}\0{_git(root, 'diff', 'HEAD') or ''}".encode())
    for rel in sorted((_git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()):
        p = root / rel
        if p.is_file():
            h.update(rel.encode() + b"\0" + p.read_bytes())
    return h.hexdigest()[:16]


def cache_root() -> Path:
    return Path(os.environ.get("CHAKRA_BUILD_CACHE") or Path(tempfile.gettempdir()) / "chakra-build-cache")


def build_one(app: dict, env: str, out: Path, fresh: bool = False) -> dict:
    name = str(app.get("name", "")).strip()
    folder = folder_of(name)
    script = Path(str(app.get("script", "")))
    cwd = Path(str(app["cwd"])) if app.get("cwd") else script.parent
    entry = str(app.get("entry") or "index.html")
    res = {"name": name, "folder": folder, "entry": entry, "cached": False, "built": False}
    if not name or not script.is_absolute() or not script.is_file() or not cwd.is_dir():
        print(f"skipping {name or '?'}: build script {script} (or its folder) not found on this machine", flush=True)
        return res
    pull(cwd)  # before the version and the cache key are read
    pkg = next((d / "package.json" for d in (cwd, cwd.parent) if (d / "package.json").is_file()), None)
    res["version"] = app.get("version") or (json.loads(pkg.read_text("utf-8")).get("version", "") if pkg else "")
    key = source_key(cwd, env)
    slot = cache_root() / f"{folder}-{env}-{key}" if key else None
    dest = out / folder
    if not fresh and slot and (slot / entry).is_file():
        shutil.copytree(slot, dest, dirs_exist_ok=True)
        res |= {"cached": True, "built": True}
        print(f"{name}: unchanged, taken from the build cache", flush=True)
        return res
    stage = Path(tempfile.mkdtemp(prefix=f"chakra-{folder}-"))
    try:
        print(f"{name}: building", flush=True)
        subprocess.check_call([*script_command(script), "--env", env, "--out", str(stage)], cwd=cwd)
        if not (stage / entry).is_file():
            sys.exit(f"{name}: its build script produced no {entry} in {stage}")
        if slot:
            for old in cache_root().glob(f"{folder}-{env}-*"):  # keep only the latest build of an app
                shutil.rmtree(old, ignore_errors=True)
            shutil.copytree(stage, slot)
        shutil.copytree(stage, dest, dirs_exist_ok=True)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    res["built"] = True
    return res


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wrapper", type=Path, help="the wrapper folder (holds wrapper.json)")
    ap.add_argument("--env", required=True, choices=["dev", "pre", "prp", "pro"])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--only", help="build only the apps declared by this wrapper (e.g. riddhi inside karma)")
    ap.add_argument("--app", help="build only these apps (comma-separated names), ignoring the build cache")
    a = ap.parse_args(argv)
    name, apps = collect(a.wrapper)
    if a.only:
        apps = [x for x in apps if str(x.get("source", "")).lower() == a.only.lower()]
    if a.app:
        picked = {folder_of(n) for n in a.app.split(",")}
        apps = [x for x in apps if folder_of(str(x.get("name", ""))) in picked]
    a.out.mkdir(parents=True, exist_ok=True)
    jobs = max(1, int(os.environ.get("CHAKRA_BUILD_JOBS") or 4))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(lambda app: build_one(app, a.env, a.out, bool(a.app) or os.environ.get("CHAKRA_BUILD_FRESH") == "1"), apps))
    (a.out / "wrapper.json").write_text(json.dumps({"name": name, "apps": [r for r in results if r["built"]]}, indent=2), "utf-8")
    print(f"wrapper {name} ({a.env}): {sum(r['built'] for r in results)} of {len(results)} apps, {sum(r['cached'] for r in results)} from the cache")


if __name__ == "__main__":
    main()
