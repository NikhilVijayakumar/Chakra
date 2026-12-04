"""Arpana's authored contents: apps (id key) and the AppEmployee / AppTeam link tabs (composite key)."""
APP = {"appId": "app1"}


def w(env, cmd, **kw):
    return env.call("content", cmd, {**APP, **kw})


def test_app_create_pushes_clone_url(synced):
    row = w(synced, "create", content="apps", record={"name": "Dhi", "clone_url": "git@x:dhi.git", "status": "active"})["data"]["row"]
    assert row["id"] == "APP003"
    synced.call("sync", "run")
    assert synced.sheets.cell("App", "APP003", "clone_url") == "git@x:dhi.git"


def test_link_create_update_delete_roundtrip(synced):
    key = {"employee_id": "e2", "app_id": "app2"}
    assert w(synced, "create", content="app_employees", record={**key, "status": "active"})["ok"]
    assert w(synced, "create", content="app_employees", record={**key, "status": "active"})["error"]["code"] == "validation_failed"
    synced.call("sync", "run")
    rows = synced.sheets.tabs["AppEmployee"]
    assert ["e2", "app2", "active"] == rows[-1][:3]
    synced.clock[0] += 10  # edits must be newer than the sheet row to be pushed
    assert w(synced, "update", content="app_employees", key=key, record={"status": "inactive"})["data"]["row"]["status"] == "inactive"
    synced.call("sync", "run")
    assert synced.sheets.tabs["AppEmployee"][-1][2] == "inactive"
    synced.clock[0] += 10
    assert w(synced, "delete", content="app_employees", key=key)["data"]["deleted"]
    synced.call("sync", "run")
    assert all(r[:2] != ["e2", "app2"] for r in synced.sheets.tabs["AppEmployee"])


def test_link_needs_existing_parents_and_full_key(synced):
    r = w(synced, "create", content="app_teams", record={"app_id": "app1", "team_id": "TEAM9", "status": "active"})
    assert r["error"]["code"] == "validation_failed" and "TEAM9" in r["error"]["message"]
    assert w(synced, "update", content="app_teams", key={"app_id": "app1"}, record={})["error"]["code"] == "not_found"
