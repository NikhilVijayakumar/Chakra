"""Entry point: `chakra <group> <command>`; JSON request on stdin, one JSON envelope on stdout."""
from __future__ import annotations

import asyncio
import json
import os
import logging
import sys
import time
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from nikhi.adhara_sutra import PROTOCOL_VERSION, configure_logging

from . import db as dbm
from .adhara_app import action_name, create_application
from .commands import API_VERSION, COMMANDS
from .errors import ChakraError
from .googleuser import GoogleUser
from .mailer import AgentMailer, Mailer
from .registry import Registry, load
from .settings import Settings, load_env
from .localsheets import LocalSheets, RoutingSheets
from .sheets import GoogleSheets, SheetsClient
from .studio import studio_root

_LOG = logging.getLogger(__name__)


@dataclass
class Context:
    settings: Settings
    registry: Registry
    db: Any
    sheets: SheetsClient
    mailer: Mailer
    now: Any = time.time
    drive: Any = None  # a person's Google account, for creating files only (googleuser.GoogleUser)
    cdb: Any = None  # the company database while a studio command runs (db is then the studio database); None otherwise
    scope: str | None = None  # the studio app a call is confined to (set from the calling app); None: the CLI on this machine, unconfined
    space: Any = None  # projects.Space of the project commands being run; None is the company space


def default_context() -> Context:
    load_env()
    s = Settings()
    reg = load()
    db = dbm.connect(s.home / "chakra.sqlite", reg)
    ctx = Context(s, reg, db, None, AgentMailer(s.get("agentmail_api_key"), s.get("agentmail_inbox_id")), drive=GoogleUser(s))
    # local ids (`local:...`) go to the studio workbooks, everything else to Google
    ctx.sheets = RoutingSheets(GoogleSheets(s.get("service_account_path") or ""), LocalSheets(lambda: studio_root(ctx)))
    return ctx


async def _dispatch(group: str, command: str, req: dict[str, Any], ctx_factory) -> dict[str, Any]:
    """Start the framework application, dispatch one action, then stop it."""
    app = create_application(ctx_factory)
    await app.start()
    try:
        request = {
            "kind": "request",
            "protocol_version": PROTOCOL_VERSION,
            "request_id": uuid4().hex,
            "action": action_name(group, command),
            "payload": req,
        }
        return await app.dispatch(request)
    finally:
        try:
            await app.stop()
        except Exception:  # diagnostics must not replace an already-computed response
            _LOG.exception("Application shutdown failed")


def run(argv: list[str], stdin_text: str, ctx_factory=default_context) -> tuple[dict, int]:
    try:
        configure_logging()
        if len(argv) < 2 or (argv[0], argv[1]) not in COMMANDS:
            raise ChakraError("invalid_request", "usage: chakra <group> <command>")
        if stdin_text.strip():
            try:
                req = json.loads(stdin_text)
            except json.JSONDecodeError:
                raise ChakraError("invalid_request", "stdin is not valid JSON") from None
            if not isinstance(req, dict):
                raise ChakraError("invalid_request", "request must be a JSON object")
        else:
            req = {}
        response = asyncio.run(_dispatch(argv[0], argv[1], req, ctx_factory))
        if not response["success"]:
            error = response["error"] or {}
            code = error.get("code") or "runtime_error"
            if code == "ACTION_NOT_FOUND":
                raise ChakraError("invalid_request", "usage: chakra <group> <command>")
            if code == "ACTION_VALIDATION_FAILED":
                raise ChakraError("invalid_request", str(error.get("details") or "invalid request"))
            if code.islower():  # a Chakra domain code raised by a handler
                raise ChakraError(code, error.get("message") or code)
            raise RuntimeError(code)
        data = response["data"]
        return {"ok": True, "data": data, "apiVersion": API_VERSION}, 0
    except ChakraError as e:
        return {"ok": False, "error": {"code": e.code, "message": e.message}, "apiVersion": API_VERSION}, 1
    except Exception as e:  # never leak details, secrets could be in them
        print(f"internal error: {type(e).__name__}", file=sys.stderr)
        return {"ok": False, "error": {"code": "internal", "message": "internal error"}, "apiVersion": API_VERSION}, 1


def serve() -> int:
    """Native adhara-sutra persistent session: newline-delimited JSON protocol on stdin/stdout.

    One process serves many requests; the cache connection and Sheets client are built once at start.
    """
    configure_logging()
    return create_application(default_context, name="chakra").run(persistent=True)


def ask_main(argv: list[str]) -> int:
    """`chakra ask <what> [words] [--project P] [--task T]`: plain text for an AI employee that can run commands (see ask.py)."""
    flags, words = {}, []
    it = iter(argv)
    for a in it:
        if a in ("--project", "--task"):
            flags[a[2:]] = next(it, "")
        else:
            words.append(a)
    req = {"verb": words[0] if words else "help", "args": words[1:], "projectId": flags.get("project") or os.environ.get("CHAKRA_PROJECT", ""),
           "taskId": flags.get("task") or os.environ.get("CHAKRA_TASK", "")}
    out, code = run(["ask", "run"], json.dumps(req))
    sys.stdout.write((out["data"]["text"] if out["ok"] else "error: " + out["error"]["message"]) + "\n")
    return code


def work_main(argv: list[str]) -> int:
    """`chakra work <verb> --as <employee> ...`: what an AI employee creates and records itself (see employeework.py)."""
    req, it = {"verb": argv[0] if argv else ""}, iter(argv[1:])
    for a in it:
        if a.startswith("--"):
            value = next(it, "")
            req[a[2:]] = sys.stdin.read() if value == "-" else value
    if mine := os.environ.get("CHAKRA_EMPLOYEE", ""):  # set by Chakra for a model at work: it cannot act as someone else
        if req.get("as", mine) != mine:
            sys.stdout.write(json.dumps({"ok": False, "error": {"code": "forbidden", "message": "you may act only as yourself"}}) + "\n")
            return 1
        req["as"] = mine
    req.setdefault("task", os.environ.get("CHAKRA_TASK", ""))
    req.setdefault("project", os.environ.get("CHAKRA_PROJECT", ""))
    out, code = run(["work", "run"], json.dumps(req))
    sys.stdout.write(json.dumps(out) + "\n")
    return code


def main() -> None:
    if sys.argv[1:] == ["--persistent"]:
        sys.exit(serve())
    if sys.argv[1:] == ["order-step"]:  # started by the background service for an order a director executed
        from . import orders

        orders.step(default_context())
        sys.exit(0)
    if sys.argv[1:] == ["background"]:
        from . import services

        sys.exit(services.background(default_context))
    if sys.argv[1:2] in (["run-job-worker"], ["run-job-watch"]) and len(sys.argv) == 3:  # started by `run-job-start`: one process works, one watches it (runjob.py)
        from . import runjob

        {"run-job-worker": runjob.worker, "run-job-watch": runjob.watch}[sys.argv[1]](int(sys.argv[2]))
        sys.exit(0)
    if sys.argv[1:2] == ["work"]:
        sys.exit(work_main(sys.argv[2:]))
    if sys.argv[1:] == ["workguard"]:
        from . import workguard

        sys.exit(workguard.main())
    if sys.argv[1:2] == ["ask"]:
        sys.exit(ask_main(sys.argv[2:]))
    out, code = run(sys.argv[1:], "" if sys.stdin.isatty() else sys.stdin.read())
    sys.stdout.write(json.dumps(out))
    sys.exit(code)
