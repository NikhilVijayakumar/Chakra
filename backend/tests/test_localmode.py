from chakra_backend import dhi


def data(out):
    assert out["ok"], out
    return out["data"]


def test_sign_in_stays_unless_turned_off(env, monkeypatch):
    monkeypatch.delenv("CHAKRA_LOGIN", raising=False)
    monkeypatch.delenv("CHAKRA_SPLASH", raising=False)
    assert data(env.call("auth", "mode", {})) == {"login": True, "splash": True}
    assert env.call("auth", "local", {})["error"]["code"] == "forbidden"


def test_without_sign_in_one_local_person_has_the_installed_apps(env, monkeypatch):
    monkeypatch.setenv("CHAKRA_LOGIN", "off")
    monkeypatch.setenv("CHAKRA_SPLASH", "off")
    assert data(env.call("auth", "mode", {})) == {"login": False, "splash": False}
    assert [c["id"] for c in data(env.call("meta", "doctor", {}))["checks"]] == ["sqlite"]
    user = data(env.call("auth", "local", {"appName": "Chakra"}))["user"]
    db = env.ctx().db
    db.execute("INSERT INTO app_registry (slug, name, present) VALUES ('dhi', 'Dhi', 1)")
    db.commit()
    apps = data(env.call("app", "list", {"appName": "Chakra", "employeeId": user["id"]}))["apps"]
    assert [a["name"] for a in apps] == ["Dhi"]
    me = {"appId": apps[0]["id"], "actorId": user["id"]}
    assert data(env.call("dhi", "companies", me))["companies"]  # a person: may use and decide in Dhi
    assert data(env.call("sync", "run", {}))["skipped"]
    assert dhi.employees(env.ctx()) == {user["id"]: user["name"]}
    monkeypatch.delenv("CHAKRA_LOGIN")
    assert env.call("auth", "login", {"email": "local@localhost", "password": "x", "appId": apps[0]["id"]})["error"]["code"] == "invalid_credentials"


def test_a_companys_data_is_never_opened_without_a_password(synced, monkeypatch):
    monkeypatch.setenv("CHAKRA_LOGIN", "off")
    assert synced.call("auth", "local", {"appName": "Chakra"})["error"]["code"] == "forbidden"
    assert synced.call("app", "list", {"appName": "App One", "employeeId": "e1"})["error"]["code"] == "forbidden"
