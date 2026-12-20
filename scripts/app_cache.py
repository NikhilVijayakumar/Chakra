"""Chakra builds every app and window UI through here, and keeps what it built.

The cache is `<folder beside Chakra>/<variant>/<name>-<env>-<key>/` (CHAKRA_BUILD_CACHE replaces the folder beside Chakra), so
`../dharma`, `../karma` and `../riddhi` hold only built output and may be deleted at any time. The key is a fingerprint of the
sources: unchanged ones are not built again, and an app shipped by two variants is built once. Sources that are not under git
are always built.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKIP = {"node_modules", "out", "__pycache__", ".eslintcache"}


def script_command(script: Path) -> list[str]:
    """How to run a build script: Python, PowerShell or the file itself."""
    if script.suffix == ".py":
        return [sys.executable, str(script)]
    if script.suffix == ".ps1":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    return [str(script)]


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


def source_key(cwd: Path, env: str, folders: list[Path] | None = None, inputs: tuple[Path, ...] = ()) -> str | None:
    """A fingerprint of the sources. `folders` (sources inside Chakra, which changes for many other reasons): their files.
    Otherwise the app's repository: its commit, tracked changes and untracked files. None when it is not a git repository."""
    h = hashlib.sha256(env.encode())
    if folders:
        files = [(folder, p) for folder in folders for p in sorted(folder.rglob("*")) if p.is_file() and not SKIP & set(p.relative_to(folder).parts)]
    else:
        top, head = _git(cwd, "rev-parse", "--show-toplevel"), _git(cwd, "rev-parse", "HEAD")
        if not top or not head:
            return None
        root = Path(top.strip())
        h.update(f"\0{head}\0{_git(root, 'diff', 'HEAD') or ''}".encode())
        files = [(root, root / rel) for rel in sorted((_git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines())]
    for base, p in files:
        if p.is_file():
            h.update(p.relative_to(base).as_posix().encode() + b"\0" + p.read_bytes())
    for p in inputs:
        h.update(p.name.encode() + b"\0" + p.read_bytes())
    return h.hexdigest()[:16]


def cached_build(name: str, script: Path, cwd: Path, env: str, entry: str, store: Path, others: list[Path], run, *,
                 fresh: bool = False, folders: list[Path] | None = None, extra_env: dict | None = None, label: str = "", inputs: tuple[Path, ...] = ()) -> Path:
    """Run `<script> --env <env> --out <folder>` unless `store` (or another variant's cache) already holds these sources.
    Returns a throwaway folder with the result; the caller removes it."""
    stage = Path(tempfile.mkdtemp(prefix=f"chakra-{name}-"))
    key = source_key(cwd, env, folders, inputs)
    slot = f"{name}-{env}-{key}" if key else None
    hit = None if fresh or not slot else next((d / slot for d in [store, *others] if (d / slot / entry).is_file()), None)
    if hit:
        shutil.copytree(hit, stage, dirs_exist_ok=True)
        print(f"{label or name}: unchanged, taken from the build cache", flush=True)
    else:
        run([*script_command(script), "--env", env, "--out", str(stage)], cwd, {**os.environ, **extra_env} if extra_env else None)
        if not (stage / entry).is_file():
            sys.exit(f"{label or name}: its build script produced no {entry} in {stage}")
    if slot and not (store / slot / entry).is_file() or slot and not hit:
        for old in store.glob(f"{name}-{env}-*"):  # keep only the latest build
            shutil.rmtree(old, ignore_errors=True)
        shutil.copytree(stage, store / slot)
    return stage
