"""Contract tests for the adhara-sutra backed CLI adapter."""
from __future__ import annotations

import importlib.metadata
import importlib.util
import io
import json
import sys
import tomllib
import uuid
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
BUILD_SCRIPT = Path(__file__).resolve().parents[1] / "build_cli.py"
SPEC_FILE = Path(__file__).resolve().parents[1] / "chakra.spec"


def load_build_cli():
    spec = importlib.util.spec_from_file_location("chakra_build_cli", BUILD_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def declared_dependency() -> Requirement:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    dependencies = data["project"]["dependencies"]
    return next(Requirement(item) for item in dependencies
                if Requirement(item).name == "nikhi-adhara-sutra")


def test_pyproject_declares_framework_dependency():
    requirement = declared_dependency()
    assert requirement.specifier == SpecifierSet(">=1.0.0,<2")


def test_installed_framework_satisfies_declared_range():
    requirement = declared_dependency()
    installed = Version(importlib.metadata.version("nikhi-adhara-sutra"))
    assert requirement.specifier.contains(installed)
    assert importlib.metadata.metadata("nikhi-adhara-sutra")["Requires-Python"] == ">=3.12"


def test_every_command_has_an_action():
    from chakra_backend.adhara_app import action_name, create_application
    from chakra_backend.commands import COMMANDS

    app = create_application(lambda: object())
    registered = {item["name"] for item in app.list_actions()}
    expected = {action_name(group, command) for group, command in COMMANDS}
    assert registered == expected


def test_missing_action_is_reported():
    from nikhi.adhara_sutra import Application

    from chakra_backend.adhara_app import RegistrationError, register_actions, verify_actions
    from chakra_backend.commands import COMMANDS

    app = Application(f"test-missing-{uuid.uuid4().hex}", "0")
    subset = {key: value for key, value in COMMANDS.items() if key != ("meta", "version")}
    register_actions(app, subset)
    with pytest.raises(RegistrationError, match="meta.version"):
        verify_actions(app, COMMANDS)


def test_duplicate_normalized_action_names_are_rejected():
    from nikhi.adhara_sutra import Application

    from chakra_backend.adhara_app import RegistrationError, verify_actions

    app = Application(f"test-duplicate-{uuid.uuid4().hex}", "0")
    commands = {("a", "b-c"): lambda ctx, req: None, ("a", "b_c"): lambda ctx, req: None}
    with pytest.raises(RegistrationError, match="a.b_c"):
        verify_actions(app, commands)


def test_action_names_normalize_hyphens():
    from chakra_backend.adhara_app import action_name

    assert action_name("auth", "validate-email") == "auth.validate_email"
    assert action_name("meta", "version") == "meta.version"


def test_framework_lifecycle_wraps_the_call():
    from chakra_backend.cli import run

    class Tracked:
        entered = False
        exited = False

        def __enter__(self):
            self.entered = True
            return self

        def __exit__(self, *exc_info):
            self.exited = True

    tracked = Tracked()
    out, code = run(["meta", "version"], "", lambda: tracked)
    assert code == 0
    assert tracked.entered and tracked.exited


def test_success_envelope_is_preserved():
    from chakra_backend import __version__
    from chakra_backend.cli import run

    out, code = run(["meta", "version"], "", lambda: object())
    assert code == 0
    assert out == {"ok": True, "data": {"version": __version__, "apiVersion": 3},
                   "apiVersion": 3}


def test_domain_error_is_preserved():
    from chakra_backend.cli import run

    out, code = run(["config", "get"], '{"key": "nope"}', lambda: object())
    assert code == 1
    assert out == {"ok": False, "error": {"code": "invalid_request", "message": "unknown config key"},
                   "apiVersion": 3}


def test_startup_failure_is_internal():
    from chakra_backend.cli import run

    def boom():
        raise RuntimeError("secret-startup-value")

    out, code = run(["meta", "version"], "", boom)
    assert code == 1
    assert out["error"]["code"] == "internal"
    assert "secret-startup-value" not in json.dumps(out)


def test_logging_failure_is_internal(monkeypatch):
    from chakra_backend import cli

    def boom():
        raise RuntimeError("logging failed")

    monkeypatch.setattr(cli, "configure_logging", boom)
    out, code = cli.run(["meta", "version"], "", lambda: object())
    assert code == 1
    assert out["error"]["code"] == "internal"


def test_action_diagnostics_are_redacted(monkeypatch, capfd):
    from chakra_backend import adhara_app, cli
    from chakra_backend.commands import COMMANDS

    def boom(payload, context):
        raise RuntimeError("password=secret123")

    commands = dict(COMMANDS)
    commands[("test", "boom")] = boom
    monkeypatch.setattr(adhara_app, "COMMANDS", commands)
    monkeypatch.setattr(cli, "COMMANDS", commands)

    out, code = cli.run(["test", "boom"], "", lambda: object())
    assert code == 1 and out["error"]["code"] == "internal"

    stderr = capfd.readouterr().err
    assert "secret123" not in stderr


def test_every_command_dispatches_to_its_handler(monkeypatch):
    from chakra_backend import adhara_app, cli
    from chakra_backend.commands import COMMANDS

    context = object()
    calls = []

    def make_spy(group, command):
        def spy(ctx, req):
            calls.append((group, command, ctx, req))
            return {"command": f"{group}.{command}"}
        return spy

    commands = {(group, command): make_spy(group, command)
                for group, command in COMMANDS}
    monkeypatch.setattr(adhara_app, "COMMANDS", commands)
    monkeypatch.setattr(cli, "COMMANDS", commands)

    for group, command in COMMANDS:
        calls.clear()
        out, code = cli.run([group, command], "{}", lambda: context)
        assert code == 0, (group, command, out)
        assert out["ok"] is True
        assert out["data"] == {"command": f"{group}.{command}"}
        assert calls == [(group, command, context, {})]


def test_build_script_verifies_framework():
    build_cli = load_build_cli()
    assert build_cli.FRAMEWORK == "nikhi-adhara-sutra"
    assert build_cli.FRAMEWORK_RANGE == ">=1.0.0,<2"
    version = build_cli.verify_framework()
    assert SpecifierSet(build_cli.FRAMEWORK_RANGE).contains(Version(version))


def test_build_script_fails_with_remediation(monkeypatch):
    build_cli = load_build_cli()

    def missing(name):
        raise ImportError(name)

    monkeypatch.setattr(build_cli.importlib, "import_module", missing)
    with pytest.raises(SystemExit, match="nikhi-adhara-sutra"):
        build_cli.verify_framework()


def test_build_script_rejects_incompatible_framework(monkeypatch):
    build_cli = load_build_cli()
    monkeypatch.setattr(build_cli.importlib.metadata, "version", lambda name: "2.0.0")
    with pytest.raises(SystemExit, match="2.0.0.*>=1.0.0,<2"):
        build_cli.verify_framework()


def test_build_script_rejects_missing_distribution_metadata(monkeypatch):
    build_cli = load_build_cli()

    def missing(name):
        raise build_cli.importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(build_cli.importlib.metadata, "version", missing)
    with pytest.raises(SystemExit, match="distribution metadata is missing"):
        build_cli.verify_framework()


def test_spec_collects_framework_submodules():
    spec_text = SPEC_FILE.read_text(encoding="utf-8")
    assert "collect_submodules('nikhi.adhara_sutra')" in spec_text


def test_build_metadata_records_framework_version(tmp_path):
    build_cli = load_build_cli()
    target = build_cli.write_build_metadata(tmp_path, "1.0.1")
    assert json.loads(target.read_text(encoding="utf-8")) == {
        "framework": "nikhi-adhara-sutra", "version": "1.0.1"}


def test_main_writes_one_success_envelope(monkeypatch, capsys):
    from chakra_backend import cli

    real_run = cli.run
    monkeypatch.setattr(cli, "run",
                        lambda argv, stdin_text: real_run(argv, stdin_text, lambda: object()))
    monkeypatch.setattr(sys, "argv", ["chakra", "meta", "version"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))

    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 0

    captured = capsys.readouterr()
    envelope = json.loads(captured.out)
    assert envelope["ok"] is True and envelope["apiVersion"] == 3
    assert captured.err == ""


from nikhi.adhara_sutra import testing as adhara_testing


class ChakraCLIProtocolTests(adhara_testing.CLIContractTests):
    """Run adhara-sutra's shipped CLI protocol contract suite against Chakra."""

    def create_application(self):
        from chakra_backend.adhara_app import create_application

        return create_application(lambda: object())
