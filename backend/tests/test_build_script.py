"""Regression coverage for repeatable Chakra build output."""
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


BUILD_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build.py"
spec = importlib.util.spec_from_file_location("chakra_build_script", BUILD_SCRIPT)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def test_cli_rebuild_preserves_configuration_and_replaces_runtime(tmp_path, monkeypatch):
    root = tmp_path / "source"
    python = root / "backend" / ".venv" / ("Scripts/python.exe" if build.WIN else "bin/python")
    python.parent.mkdir(parents=True)
    python.touch()
    output = tmp_path / "output"
    existing = output / "Chakra-CLI"
    config = existing / "config" / ".env"
    config.parent.mkdir(parents=True)
    config.write_text("PRESERVE_USER_CONFIG=1\n", encoding="utf-8")
    (existing / "notes.txt").write_text("keep", encoding="utf-8")
    previous_check_home = output / ".chakra-check-home"
    previous_check_home.mkdir()
    (previous_check_home / "keep.txt").write_text("keep", encoding="utf-8")
    (existing / "_internal").mkdir()
    (existing / "_internal" / "old-runtime-file").write_text("old", encoding="utf-8")

    monkeypatch.setattr(build, "ROOT", root)
    monkeypatch.setattr(build, "versions", lambda: ("0.4.0", "0.4.0"))
    monkeypatch.setattr(build, "build_info", lambda version: {"version": version})

    def fake_build(command, cwd):
        if "build_cli.py" in command:
            built = root / "backend" / "dist" / "chakra"
            built.mkdir(parents=True)
            (built / ("chakra.exe" if build.WIN else "chakra")).write_text("new", encoding="utf-8")

    monkeypatch.setattr(build, "run", fake_build)
    monkeypatch.setattr(build.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="ok", stderr=""))

    result = build.build_cli(output, onefile=False)

    assert result == existing
    assert config.read_text(encoding="utf-8") == "PRESERVE_USER_CONFIG=1\n"
    assert (existing / "notes.txt").read_text(encoding="utf-8") == "keep"
    assert (previous_check_home / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert not (existing / "_internal" / "old-runtime-file").exists()
    assert (existing / ("chakra.exe" if build.WIN else "chakra")).read_text(encoding="utf-8") == "new"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell wrapper")
def test_windows_wrapper_exposes_dev_and_release_modes(tmp_path):
    wrapper = BUILD_SCRIPT.parent / "build_windows.ps1"
    common = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(wrapper), "-DryRun"]
    dev = subprocess.run(
        [*common, "-Dev", "-Part", "cli", "-BuildPath", str(tmp_path)],
        capture_output=True, text=True, check=True,
    )
    assert "--dev" in dev.stdout and "--cli" in dev.stdout and "--out" in dev.stdout
    assert str(tmp_path) in dev.stdout
    release = subprocess.run(
        [*common, "-Part", "ui", "-NoInstaller"],
        capture_output=True, text=True, check=True,
    )
    assert "--lib" in release.stdout and "--no-installer" in release.stdout
    assert "--dev" not in release.stdout

def test_dev_and_release_output_paths_are_loaded_from_env_file(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "ROOT", tmp_path)
    for key in ("CHAKRA_DEV_DIR", "CHAKRA_BUILD_DIR", "CHAKRA_BUILD_CLI_DIR", "CHAKRA_BUILD_LIB_DIR"):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / ".env").write_text(
        "CHAKRA_DEV_DIR=development\nCHAKRA_BUILD_DIR=release\n",
        encoding="utf-8",
    )

    build.load_env()

    assert build.dev_dir(None) == (tmp_path / "development" / "Chakra").resolve()
    assert build.out_dir("CLI", None) == (tmp_path / "release" / "Chakra").resolve()
    assert build.dev_dir(tmp_path / "override") == (tmp_path / "override" / "Chakra").resolve()


def test_dev_default_does_not_reuse_release_output(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.delenv("CHAKRA_DEV_DIR", raising=False)
    monkeypatch.setenv("CHAKRA_BUILD_DIR", str(tmp_path / "production"))

    assert build.dev_dir(None) == (tmp_path / "dev-build" / "Chakra").resolve()


def test_configured_chakra_folder_is_not_duplicated(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setenv("CHAKRA_DEV_DIR", str(tmp_path / "Chakra"))
    monkeypatch.setenv("CHAKRA_BUILD_DIR", str(tmp_path / "Chakra"))
    monkeypatch.delenv("CHAKRA_BUILD_CLI_DIR", raising=False)

    assert build.dev_dir(None) == (tmp_path / "Chakra").resolve()
    assert build.out_dir("CLI", None) == (tmp_path / "Chakra").resolve()


def _app(tmp_path, name, manifest):
    src = tmp_path / name
    (src / "node_modules").mkdir(parents=True)
    (src / "package.json").write_text('{"version": "3.2.1"}', encoding="utf-8")
    if manifest is not None:
        (src / "chakra-app.json").write_text(manifest if isinstance(manifest, str) else __import__("json").dumps(manifest), encoding="utf-8")
    return src


def test_apps_are_built_into_the_apps_folder_and_unadapted_apps_are_skipped(tmp_path, monkeypatch):
    good = _app(tmp_path, "rita", {"id": "APP003", "name": "Rita"})
    _app(tmp_path, "plain", None)
    _app(tmp_path, "badid", {"id": "../x", "name": "X"})
    monkeypatch.setenv("CHAKRA_APPS_SRC_DIR", str(tmp_path))
    monkeypatch.setenv("CHAKRA_APPS", "rita,plain,badid,missing")
    monkeypatch.setattr(build.shutil, "which", lambda name: "npm")
    ran = []

    def fake_run(command, cwd, env=None):
        ran.append((command, cwd))
        (good / "out" / "renderer").mkdir(parents=True, exist_ok=True)
        (good / "out" / "renderer" / "index.html").write_text("<html/>", encoding="utf-8")

    monkeypatch.setattr(build, "run", fake_run)
    out = tmp_path / "out"
    done = build.build_apps(out)
    assert list(done) == ["APP003"] and [c for c, _ in ran] == [["npm", "run", "build"]]
    manifest = __import__("json").loads((out / "apps" / "APP003" / "chakra-app.json").read_text(encoding="utf-8"))
    assert manifest == {"id": "APP003", "name": "Rita", "version": "3.2.1", "entry": "index.html"}
    assert (out / "apps" / "APP003" / "index.html").is_file()


def test_app_renderer_must_stay_inside_the_app(tmp_path, monkeypatch):
    _app(tmp_path, "evil", {"id": "APP9", "name": "E", "renderer": "../../outside"})
    monkeypatch.setenv("CHAKRA_APPS_SRC_DIR", str(tmp_path))
    monkeypatch.setenv("CHAKRA_APPS", "evil")
    monkeypatch.setattr(build.shutil, "which", lambda name: "npm")
    monkeypatch.setattr(build, "run", lambda *a, **k: None)
    with pytest.raises(SystemExit):
        build.build_apps(tmp_path / "out")
