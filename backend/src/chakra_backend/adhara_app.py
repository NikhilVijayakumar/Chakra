"""Build an adhara-sutra application around Chakra's command table.

Chakra keeps its caller-facing CLI contract. This module is the only place that
knows how a ``(group, command)`` pair becomes an adhara-sutra action.
"""
from __future__ import annotations

from contextlib import nullcontext
import uuid
from typing import Any, Callable, Mapping

from nikhi.adhara_sutra import Application, ApplicationContext, ProtocolError

from . import calllog
from . import __version__, appfeatures
from .commands import COMMANDS
from .errors import ChakraError

#: Payload fields that must be strings when present; checked by the framework before the handler runs,
#: so a malformed request fails with ACTION_VALIDATION_FAILED and never reaches business code.
STRING_FIELDS = ("appId", "appName", "actorId", "projectId", "email", "password", "otp", "newPassword", "token")


def validate_payload(payload: dict[str, Any]) -> dict[str, Any]:
    bad = [k for k in STRING_FIELDS if k in payload and not isinstance(payload[k], str)]
    if bad:
        raise ValueError(f"{', '.join(bad)} must be a string")
    return payload


class RegistrationError(RuntimeError):
    """Raised when a command in the table has no matching framework action."""


def action_name(group: str, command: str) -> str:
    """Return a framework-safe action name for a Chakra command pair.

    adhara-sutra action names accept letters, digits and underscores only, so
    hyphens in command names are normalized to underscores.
    """
    return f"{group}.{command.replace('-', '_')}"


def _invoke(handler: Callable[[Any, dict[str, Any]], Any],
            payload: dict[str, Any], context: ApplicationContext) -> Any:
    try:
        ctx = context.get_service("chakra_context")
        req = appfeatures.resolve_app(ctx, payload)
        calllog.note(ctx=ctx, project=str(req.get("projectId") or ""), purpose=handler.__name__)  # a task run narrows this
        return handler(ctx, req)
    except ChakraError as error:  # domain failure: stable lowercase code, safe message
        raise ProtocolError(error.code, error.message) from error


def _service_resource(factory: Callable[[], Any]) -> Any:
    """Make any context object acceptable to the framework's service stack."""
    resource = factory()
    if hasattr(resource, "__enter__") or hasattr(resource, "__aenter__"):
        return resource
    return nullcontext(resource)


def _register_action(target_app: Application, group: str, command: str,
                     handler: Callable[[Any, dict[str, Any]], Any]) -> None:
    name = action_name(group, command)

    def action(payload: dict[str, Any], context: ApplicationContext) -> Any:
        return _invoke(handler, payload, context)

    action.__name__ = f"{group}_{command}".replace("-", "_")
    action.__doc__ = handler.__doc__ or f"Chakra {group} {command} command."
    target_app.action(name, validate=validate_payload)(action)


def register_actions(target_app: Application,
                     commands: Mapping[tuple[str, str], Callable] | None = None) -> None:
    """Register every command pair as an action, preserving table order."""
    commands = COMMANDS if commands is None else commands
    registered = {item["name"] for item in target_app.list_actions()}
    for (group, command), handler in commands.items():
        if action_name(group, command) not in registered:
            _register_action(target_app, group, command, handler)


def verify_actions(target_app: Application,
                   commands: Mapping[tuple[str, str], Callable] | None = None) -> None:
    """Raise when any command pair has no matching registered action."""
    commands = COMMANDS if commands is None else commands
    names = [action_name(group, command) for group, command in commands]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise RegistrationError("Duplicate normalized action names: " + ", ".join(duplicates))
    registered = {item["name"] for item in target_app.list_actions()}
    missing = sorted(name for name in names if name not in registered)
    if missing:
        raise RegistrationError("Missing adhara-sutra actions for commands: " + ", ".join(missing))


class _Health:
    """Probe service so `system.health` reports whether the cache database answers."""

    def __init__(self, context: Any) -> None:
        self._context = context

    def health(self) -> bool:
        try:
            self._context.db.execute("SELECT 1")
            return True
        except Exception:
            return False


def create_application(ctx_factory: Callable[[], Any], *, name: str | None = None) -> Application:
    """Create an application; the Chakra context is a framework service built at start."""
    instance = Application(name=name or f"chakra-{uuid.uuid4().hex}", version=__version__)
    instance.service("chakra_context", lambda _context: _service_resource(ctx_factory))
    instance.service("chakra_health", lambda context: _service_resource(lambda: _Health(context.get_service("chakra_context"))), depends_on=("chakra_context",))
    register_actions(instance, COMMANDS)
    verify_actions(instance, COMMANDS)
    return instance
