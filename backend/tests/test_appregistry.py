from chakra_backend import db as dbm


def reg(env, cmd, req=None):
    return env.call("registry", cmd, req or {})


def test_apps_register_and_a_chosen_cli_survives_the_next_registration(env, tmp_path):
    apps = [{"slug": "vani", "name": "Vani", "version": "1.0", "bundledCli": "C:/a/vani.cmd"}, {"slug": "kathasutra", "name": "KathaSutra", "bundledCli": "C:/a/k.cmd"}]
    assert [a["slug"] for a in reg(env, "app-register", {"apps": apps})["data"]] == ["kathasutra", "vani"]
    mine = str(tmp_path / "mine.cmd")
    got = reg(env, "app-set-cli", {"slug": "vani", "cliPath": mine})["data"]
    assert {a["slug"]: a["cli"] for a in got} == {"vani": mine, "kathasutra": "C:/a/k.cmd"}
    apps[0]["version"] = "1.1"
    got = {a["slug"]: a for a in reg(env, "app-register", {"apps": apps})["data"]}
    assert got["vani"]["cliPath"] == mine and got["vani"]["version"] == "1.1"
    assert reg(env, "app-set-cli", {"slug": "vani", "cliPath": ""})["data"][1]["cli"] == "C:/a/vani.cmd"
    assert reg(env, "app-set-cli", {"slug": "vani", "cliPath": "rel.cmd"})["error"]["code"] == "validation_failed"
    assert reg(env, "app-set-cli", {"slug": "nope"})["error"]["code"] == "not_found"


def test_an_app_that_is_gone_stays_marked_absent(env):
    reg(env, "app-register", {"apps": [{"slug": "a", "name": "A"}, {"slug": "b", "name": "B"}]})
    got = {a["slug"]: a["present"] for a in reg(env, "app-register", {"apps": [{"slug": "a", "name": "A"}]})["data"]}
    assert got == {"a": True, "b": False}


def test_the_data_folder_defaults_to_chakra_home(env, tmp_path, monkeypatch):
    monkeypatch.setenv("CHAKRA_HOME", str(tmp_path))
    assert reg(env, "data-get")["data"]["path"] == str(tmp_path)
    assert reg(env, "data-set", {"path": str(tmp_path / "other")})["data"]["path"] == str(tmp_path / "other")  # a default is not a choice


def test_the_data_folder_is_free_first_then_only_while_empty(env, tmp_path, monkeypatch):
    monkeypatch.delenv("CHAKRA_HOME", raising=False)
    a, b = tmp_path / "one", tmp_path / "two"
    assert reg(env, "data-get")["data"] == {"path": "", "empty": True}
    assert reg(env, "data-set", {"path": str(a)})["data"] == {"path": str(a), "empty": True}
    (a / "kathasutra").mkdir()
    err = reg(env, "data-set", {"path": str(b)})["error"]
    assert err["code"] == "data_not_empty" and "kathasutra" in err["message"] and reg(env, "data-get")["data"]["path"] == str(a)
    (a / "kathasutra").rmdir()
    (a / ".hidden").write_text("x")   # hidden files do not count
    assert reg(env, "data-set", {"path": str(b)})["data"]["path"] == str(b)
    assert reg(env, "data-set", {"path": "rel"})["error"]["code"] == "validation_failed"


def test_external_apps_add_edit_remove(env, tmp_path):
    exe = str(tmp_path / "run.bat")
    got = reg(env, "external-save", {"name": "Comfy UI", "command": exe, "args": ["--x"], "url": "http://127.0.0.1:8188/"})["data"]
    assert [(r["id"], r["args"]) for r in got] == [("comfy-ui", ["--x"])]
    assert [r["id"] for r in reg(env, "external-save", {"name": "Comfy UI", "command": exe})["data"]] == ["comfy-ui", "comfy-ui-2"]
    assert reg(env, "external-save", {"id": "comfy-ui", "name": "Comfy", "command": exe})["data"][0]["name"] == "Comfy"
    assert reg(env, "external-save", {"name": " ", "command": exe})["error"]["code"] == "validation_failed"
    assert reg(env, "external-save", {"name": "x", "command": exe, "url": "ftp://x"})["error"]["code"] == "validation_failed"
    assert reg(env, "external-save", {"id": "zzz", "name": "x", "command": exe})["error"]["code"] == "not_found"
    assert [r["id"] for r in reg(env, "external-remove", {"id": "comfy-ui"})["data"]] == ["comfy-ui-2"]


def test_the_registry_survives_clear_cache_and_a_schema_rebuild(env, tmp_path):
    reg(env, "app-register", {"apps": [{"slug": "vani", "name": "Vani"}]})
    reg(env, "data-set", {"path": str(tmp_path / "d")})
    reg(env, "external-save", {"name": "Comfy", "command": str(tmp_path / "c.bat")})
    assert env.call("sync", "clear")["ok"]
    file = tmp_path / "c.sqlite"
    env._db.execute("PRAGMA user_version = 1")   # an old cache: rebuilt on the next connect
    env._db.commit()
    env._db.close()
    env._db = dbm.connect(file, env.registry)
    assert env._db.execute("SELECT COUNT(*) FROM sync_meta").fetchone()[0] == 0
    assert [a["slug"] for a in reg(env, "app-list")["data"]] == ["vani"]
    assert reg(env, "data-get")["data"]["path"] == str(tmp_path / "d")
    assert [r["id"] for r in reg(env, "external-list")["data"]] == ["comfy"]
