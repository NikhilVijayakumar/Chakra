"""Smriti: periodic text backup of the data folder into a private git repo (status, sync, verify).

The engine is its own repo (Smriti). Chakra only runs it: SMRITI_HOME is the folder holding smriti.py and smriti.json.
No restore here: putting data back over live files is `python smriti.py import` by a person on the machine, never a button.
Called without an app (CLI, scheduler) it may sync; from an app the person needs access to it.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

from . import dhi
from .errors import ChakraError


def _engine():
    home = os.environ.get("SMRITI_HOME")
    path = Path(home) / "smriti.py" if home else None
    if not path or not path.is_file():
        raise ChakraError("not_found", "set SMRITI_HOME to the Smriti folder (it holds smriti.py)")
    spec = importlib.util.spec_from_file_location("smriti_engine", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, mod.load_cfg(os.environ.get("SMRITI_CONFIG") or path.with_name("smriti.json"))


def _run(ctx, req: dict, fn):
    dhi.actor_of(ctx, req)
    mod, cfg = _engine()
    try:
        return fn(mod, cfg)
    except mod.SmritiError as e:
        raise ChakraError("invalid_request", str(e))


def status(ctx, req: dict) -> dict:
    return _run(ctx, req, lambda m, c: m.status(c))


def sync(ctx, req: dict) -> dict:
    """Export, commit what changed, push when `push` is true and the repo has a remote."""
    return _run(ctx, req, lambda m, c: m.sync(c, bool(req.get("push", True))))


def verify(ctx, req: dict) -> dict:
    """Binary files (images, audio, video) kept out of Git: which are missing or changed against the manifest."""
    return _run(ctx, req, lambda m, c: m.verify(c))


COMMANDS = {("smriti", "status"): status, ("smriti", "sync"): sync, ("smriti", "verify"): verify}
