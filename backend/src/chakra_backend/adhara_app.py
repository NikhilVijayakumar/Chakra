"""Build an adhara-sutra application around Chakra's command table.

Chakra keeps its caller-facing CLI contract. This module is the only place that
knows how a ``(group, command)`` pair becomes an adhara-sutra action.
"""
from __future__ import annotations

from contextlib import nullcontext
import uuid
from typing import Any, Callable, Mapping

from nikhi.adhara_sutra import Application, ApplicationContext

from . import __version__
from .commands import COMMANDS
from .errors import ChakraError

#: Private marker returned by an action when a Chakra domain error is raised.
#: The adapter translates it back to the caller's error envelope.
ERROR_MARKER = "__chakra_adapter_error__"


class RegistrationError(RuntimeError):
    """Raised when a command in the table has no matching framework action."""


def action_name(group: str, command: str) -> str:
    """Return a framework-safe action name for a Chakra command pair.

    adhara-sutra action names accept letters, digits and underscores only, so
    hyphens in command names are normalized to underscores.
    """
    return f"{group}.{command.replace('-', '_')}"


def _failure(error: ChakraError) -> dict[str, Any]:
    return {ERROR_MARKER: {"code": error.code, "message": error.message}}


def _invoke(handler: Callable[[Any, dict[str, Any]], Any],
            payload: dict[str, Any], context: ApplicationContext) -> Any:
    try:
        return handler(context.get_service("chakra_context"), payload)
    except ChakraError as error:
        return _failure(error)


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
    target_app.action(name)(action)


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


def create_application(ctx_factory: Callable[[], Any]) -> Application:
    """Create a fresh application; services are built by the framework lifecycle."""
    instance = Application(name=f"chakra-{uuid.uuid4().hex}", version=__version__)
    instance.service("chakra_context", lambda _context: _service_resource(ctx_factory))
    register_actions(instance, COMMANDS)
    verify_actions(instance, COMMANDS)
    return instance
