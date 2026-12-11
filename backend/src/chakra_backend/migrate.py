"""One-time import of the studio's earlier files into the studio database, when `riddhi.sqlite` is first created.

Before the studio had its own database it kept text records as files under the studio folder (skills, genre rules, run, QA, audit and
execution records, the HR register, the name list) and artifacts in a Git repository per project. The files are read, never changed
or removed. Portraits are copied into the images folder.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

DOC_DIRS = ("skills", "genres", "hr", "porting", "workflows")  # folders whose text files become documents
PROJECT_DIRS = ("runs", "qa", "executions")


def _git(root: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", check=False)
    return r.stdout if r.returncode == 0 else ""


def _doc(db, root: Path, f: Path) -> None:
    rel = f.relative_to(root).as_posix()
    parts = rel.split("/")
    pid, kind = (parts[1], parts[2] if len(parts) > 3 else "") if parts[0] == "projects" and len(parts) > 2 else ("", parts[0])
    db.execute("INSERT OR IGNORE INTO docs (path, project_id, kind, body, updated_at, is_dirty, is_deleted) VALUES (?,?,?,?,?,1,0)",
               (rel, pid, kind, f.read_text("utf-8", errors="replace"), f.stat().st_mtime))


def _artifacts(db, pid: str, repo: Path) -> None:
    if not (repo / ".git").exists():
        return
    for rel in _git(repo, "ls-files").splitlines():
        log = [x.split("\x1f") for x in _git(repo, "log", "--follow", "--format=%H%x1f%s%x1f%aI", "--", rel).splitlines() if x]
        for n, (commit, subject, at) in enumerate(reversed(log), 1):
            db.execute("INSERT OR IGNORE INTO artifact_versions (project_id, path, version, body, reason, at, sync, is_dirty) VALUES (?,?,?,?,?,?,NULL,1)",
                       (pid, rel, n, _git(repo, "show", f"{commit}:{rel}"), subject.split(": ", 1)[-1], at))


def files(db, root: Path) -> dict:
    """Import what is under `root`; returns counts. Safe to run on an empty or missing folder."""
    n = {"docs": 0, "artifacts": 0, "portraits": 0}
    if not root.is_dir():
        return n
    sources = [f for d in DOC_DIRS for f in (root / d).rglob("*") if f.is_file()] + ([root / "names.json"] if (root / "names.json").is_file() else [])
    for proj in (root / "projects").glob("*") if (root / "projects").is_dir() else []:
        sources += [f for d in PROJECT_DIRS for f in (proj / d).rglob("*.json")]
        _artifacts(db, proj.name, proj / "artifacts")
    for f in sources:
        _doc(db, root, f)
    n["docs"] = db.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    n["artifacts"] = db.execute("SELECT COUNT(*) FROM artifact_versions").fetchone()[0]
    old = root / "portraits"
    if old.is_dir() and not (root / "images" / "portraits").exists():
        shutil.copytree(old, root / "images" / "portraits")
        n["portraits"] = sum(1 for _ in (root / "images" / "portraits").iterdir())
    db.commit()
    return n
