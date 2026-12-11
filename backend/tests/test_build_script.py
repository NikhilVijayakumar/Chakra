"""Regression coverage for repeatable Chakra build output."""
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import json
import pytest


BUILD_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build.py"
spec = importlib.util.spec_from_file_location("chakra_build_script", BUILD_SCRIPT)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


@pytest.fixture(autouse=True)
def _no_git(monkeypatch):
    monkeypatch.setenv("CHAKRA_BUILD_PULL", "0")  # a test must never switch or pull the real repositories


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


def _app(tmp_path, name):
    src = tmp_path / name
    (src / "node_modules").mkdir(parents=True)
    (src / "package.json").write_text('{"version": "3.2.1"}', encoding="utf-8")
    return src


def _variant(monkeypatch, apps):
    monkeypatch.setattr(build, "variant_config", lambda v: {"name": "Dharma", "hostApp": "Chakra", "apps": apps})


def _script(src, rel="scripts/chakra-build.py"):
    f = src / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("", encoding="utf-8")
    return f


def _fake_run(ran, entry="index.html"):
    def run(command, cwd, env=None):
        ran.append((command, cwd))
        out = Path(command[command.index("--out") + 1])  # the app's script writes its renderer where Chakra says
        (out / entry).write_text("<html/>", encoding="utf-8")
    return run


def test_an_entry_can_mark_its_app_as_answering_from_the_ai_employees(tmp_path, monkeypatch):
    _variant(monkeypatch, [{"name": "Rita", "script": str(_script(_app(tmp_path, "rita"))), "dataSource": "virtual"}])
    monkeypatch.setattr(build, "run", _fake_run([]))
    build.build_apps(tmp_path / "out", "dharma", "pro")
    assert json.loads((tmp_path / "out" / "apps" / "dharma" / "rita" / "chakra-app.json").read_text("utf-8"))["dataSource"] == "virtual"


def test_each_app_is_built_by_its_own_script_with_env_and_out_then_post_processed(tmp_path, monkeypatch):
    rita = _app(tmp_path, "rita")
    script = _script(rita)
    _variant(monkeypatch, [{"name": "Rita", "script": str(script)}, {"name": "Gone", "script": str(tmp_path / "gone" / "b.py")},
                           {"name": "Relative", "script": "scripts/chakra-build.py"}])
    ran = []
    monkeypatch.setattr(build, "run", _fake_run(ran))
    out = tmp_path / "out"
    done = build.build_apps(out, "dharma", "pro")
    (command, cwd), = ran  # missing and relative scripts are skipped
    assert list(done) == ["rita"] and cwd == rita / "scripts"  # cwd defaults to the script's folder
    assert command[:2] == [sys.executable, str(script)] and command[2:4] == ["--env", "pro"] and command[4] == "--out"
    manifest = json.loads((out / "apps" / "dharma" / "rita" / "chakra-app.json").read_text(encoding="utf-8"))
    assert manifest == {"name": "Rita", "version": "3.2.1", "entry": "index.html", "group": "dharma"}  # written by Chakra, not by the app
    assert (out / "apps" / "dharma" / "rita" / "index.html").is_file()
    assert json.loads((out / "apps" / "dharma" / "variant.json").read_text(encoding="utf-8")) == {"name": "Dharma", "hostAppName": "Chakra"}


def test_an_explicit_cwd_and_entry_are_used(tmp_path, monkeypatch):
    electron = _app(tmp_path, "electron-app")
    script = _script(tmp_path / "tools", "build.ps1")
    _variant(monkeypatch, [{"name": "Big App", "script": str(script), "cwd": str(electron), "entry": "main.html"}])
    ran = []
    monkeypatch.setattr(build, "run", _fake_run(ran, "main.html"))
    done = build.build_apps(tmp_path / "out", "dharma", "dev")
    assert list(done) == ["big-app"] and ran[0][1] == electron and ran[0][0][0] == "powershell"


def test_a_script_that_builds_nothing_fails_the_build(tmp_path, monkeypatch):
    _variant(monkeypatch, [{"name": "Lazy", "script": str(_script(_app(tmp_path, "lazy")))}])
    monkeypatch.setattr(build, "run", lambda *a, **k: None)  # builds nothing
    with pytest.raises(SystemExit):
        build.build_apps(tmp_path / "out", "dharma", "dev")


@pytest.fixture(autouse=True)
def cache_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAKRA_BUILD_CACHE", str(tmp_path / "cache"))  # never the real folders beside Chakra


def test_a_variant_without_apps_json_or_apps_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "variant_config", lambda v: None)
    assert build.build_apps(tmp_path / "out", "karma", "dev") == {}
    monkeypatch.setattr(build, "variant_config", lambda v: {"name": "K", "hostApp": "Chakra", "apps": []})
    assert build.build_apps(tmp_path / "out", "karma", "dev") == {} and not (tmp_path / "out").exists()


def test_example_apps_files_show_the_structure():
    assert build.variants() == ["dharma", "karma", "riddhi", "vyasa"]
    for v in build.variants():
        data = json.loads((build.ROOT / "variants" / v / "apps.example.json").read_text(encoding="utf-8"))
        assert data["name"] and data["hostApp"] and all({"name", "script"} <= set(a) for a in data["apps"])


def test_a_variant_may_bring_its_own_shell_ui_and_without_one_chakras_stays(tmp_path, monkeypatch):
    rita, mine = _app(tmp_path, "rita"), _app(tmp_path, "dharma-ui")
    apps = [{"name": "Rita", "script": str(_script(rita))}]
    monkeypatch.setattr(build, "variant_config", lambda v: {"name": "Dharma", "hostApp": "Chakra", "apps": apps, "shell": {"script": str(_script(mine))}})
    ran = []
    monkeypatch.setattr(build, "run", _fake_run(ran))
    out = tmp_path / "out"
    done = build.build_apps(out, "dharma", "pro")
    assert (out / "apps" / "dharma" / "shell" / "index.html").is_file() and list(done) == ["rita"]  # the shell is not an app
    assert len(ran) == 2 and ran[1][1] == mine / "scripts"
    monkeypatch.setattr(build, "variant_config", lambda v: {"name": "Dharma", "hostApp": "Chakra", "apps": apps, "shell": None})
    build.build_apps(out, "dharma", "pro")
    assert not (out / "apps" / "dharma" / "shell").exists()  # taken out of apps.json: Chakra's own UI again


def test_plan_asks_for_all_or_one_variant_or_app_or_the_cli(monkeypatch):
    monkeypatch.setattr(build, "variants", lambda: ["dharma", "karma", "riddhi"])
    monkeypatch.setattr(build, "app_names_of", lambda v: ["Vani", "Mula"])
    for picks, expected in [([0, 1], ([], None, True)), ([4], (["cli"], None, False)), ([2, 0], (["karma"], None, False)), ([2, 1], (["karma"], "Vani", False))]:
        answers, seen = iter(picks), []
        monkeypatch.setattr(build, "ask", lambda q, o, d: _next(answers, seen, q, d))
        assert build.plan(cli_exists=True) == expected


def _next(answers, seen, q, d):
    seen.append((q, d))
    return next(answers)


def test_unchanged_sources_come_from_any_variants_cache(tmp_path, monkeypatch):
    import app_cache
    source, ran = tmp_path / "source", []
    source.mkdir()
    (source / "a.txt").write_text("1", "utf-8")

    def run(cmd, cwd, env=None):
        ran.append(1)
        (Path(cmd[-1]) / "index.html").write_text((source / "a.txt").read_text("utf-8"), "utf-8")

    def make(store, others, **kw):
        return app_cache.cached_build("alpha", source / "x.py", source, "dev", "index.html", store, others, run, folders=[source], **kw)

    one, two = tmp_path / "dharma", tmp_path / "riddhi"
    make(one, [two])
    assert (make(two, [one]) / "index.html").read_text("utf-8") == "1" and len(ran) == 1 and list(two.glob("alpha-dev-*"))
    (source / "a.txt").write_text("2", "utf-8")
    assert (make(one, [two]) / "index.html").read_text("utf-8") == "2" and len(ran) == 2 and len(list(one.glob("alpha-dev-*"))) == 1
    make(one, [two], fresh=True)
    assert len(ran) == 3


def test_naming_an_app_leaves_the_rest_of_the_variant_alone(tmp_path, monkeypatch):
    rita = _app(tmp_path, "rita")
    monkeypatch.setattr(build, "variant_config", lambda v: {"name": "Karma", "hostApp": "Chakra", "apps": [{"name": "Rita", "script": str(_script(rita))}], "shell": None})
    monkeypatch.setattr(build, "run", _fake_run([]))
    out = tmp_path / "out"
    kept = out / "apps" / "karma"
    (kept / "shell").mkdir(parents=True); (kept / "shell" / "index.html").write_text("ui", encoding="utf-8")
    (kept / "vani").mkdir(); (kept / "vani" / "index.html").write_text("app", encoding="utf-8")
    build.build_apps(out, "karma", "pro", "rita")
    assert (kept / "shell" / "index.html").is_file() and (kept / "vani" / "index.html").is_file()  # neither the window UI nor other apps removed


def test_pull_fast_forwards_the_app_repository(tmp_path, monkeypatch):
    import subprocess
    import sys
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    sys.modules.pop("app_cache", None)
    import app_cache

    def git(cwd, *args):
        subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)

    origin, clone = tmp_path / "origin", tmp_path / "clone"
    origin.mkdir()
    git(origin, "init")
    git(origin, "commit", "--allow-empty", "-m", "one")
    git(tmp_path, "clone", str(origin), str(clone))
    (origin / "new.txt").write_text("x")
    git(origin, "add", "new.txt")
    git(origin, "commit", "-m", "two")
    monkeypatch.setenv("CHAKRA_BUILD_PULL", "0")
    app_cache.pull(clone)
    assert not (clone / "new.txt").exists()
    monkeypatch.delenv("CHAKRA_BUILD_PULL")
    app_cache.pull(clone)
    assert (clone / "new.txt").exists()
    git(clone, "switch", "-c", "develop")
    git(clone, "switch", "-c", "feature")
    app_cache.pull(clone)
    assert subprocess.run(["git", "-C", str(clone), "branch", "--show-current"], capture_output=True, text=True).stdout.strip() == "develop"


def test_a_build_cache_is_never_written_into_a_repository(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAKRA_BUILD_CACHE", str(tmp_path))
    (tmp_path / "vyasa" / ".git").mkdir(parents=True)
    assert build.cache_dir("vyasa") == tmp_path / "vyasa-build" and build.cache_dir("karma") == tmp_path / "karma"
