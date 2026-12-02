"""Entry point: `chakra <group> <command>`; JSON request on stdin, one JSON envelope on stdout."""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from nikhi.adhara_sutra import PROTOCOL_VERSION, configure_logging

from . import db as dbm
from .adhara_app import ERROR_MARKER, action_name, create_application
from .commands import API_VERSION, COMMANDS
from .errors import ChakraError
from .mailer import AgentMailer, Mailer
from .registry import Registry, load
from .settings import Settings, load_env
from .sheets import GoogleSheets, SheetsClient

_LOG = logging.getLogger(__name__)


@dataclass
class Context:
    settings: Settings
    registry: Registry
    db: Any
    sheets: SheetsClient
    mailer: Mailer
    now: Any = time.time


def default_context() -> Context:
    load_env()
    s = Settings()
    reg = load()
    return Context(s, reg, dbm.connect(s.home / "chakra.sqlite", reg),
                   GoogleSheets(s.get("service_account_path") or ""),
                   AgentMailer(s.get("agentmail_api_key"), s.get("agentmail_inbox_id")))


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
            if error.get("code") == "ACTION_NOT_FOUND":
                raise ChakraError("invalid_request", "usage: chakra <group> <command>")
            raise RuntimeError(error.get("code") or "runtime_error")
        data = response["data"]
        if isinstance(data, dict) and ERROR_MARKER in data:
            err = data[ERROR_MARKER]
            raise ChakraError(err["code"], err["message"])
        return {"ok": True, "data": data, "apiVersion": API_VERSION}, 0
    except ChakraError as e:
        return {"ok": False, "error": {"code": e.code, "message": e.message}, "apiVersion": API_VERSION}, 1
    except Exception as e:  # never leak details, secrets could be in them
        print(f"internal error: {type(e).__name__}", file=sys.stderr)
        return {"ok": False, "error": {"code": "internal", "message": "internal error"}, "apiVersion": API_VERSION}, 1


def main() -> None:
    out, code = run(sys.argv[1:], "" if sys.stdin.isatty() else sys.stdin.read())
    sys.stdout.write(json.dumps(out))
    sys.exit(code)
