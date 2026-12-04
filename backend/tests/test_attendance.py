"""Rita: yearly attendance spreadsheets, monthly tabs, offline-first cells."""
APP = {"appId": "app1"}


def a(env, cmd, **kw):
    return env.call("attendance", cmd, {**APP, **kw})


def setup(env):
    env.call("sync", "run")
    assert a(env, "init-year", year=2026, spreadsheetId="year26")["data"]["created"][0] == "Jan"


def test_init_year_creates_tabs_with_active_employees_and_is_idempotent(env):
    setup(env)
    jan = env.sheets.tabs["Jan"]
    assert jan[0][:3] == ["Employee", "Thu 1", "Fri 2"] and len(jan[0]) == 32 and jan[1:] == [["e1"]]  # e2 is inactive
    assert len(env.sheets.tabs["Feb"][0]) == 29
    assert a(env, "init-year", year=2026)["data"]["created"] == []  # id remembered, nothing to create


def test_set_pushes_to_sheet_and_clears_dirty(env):
    setup(env)
    assert a(env, "set", employeeId="e1", date="2026-01-05", key="P")["ok"]
    assert a(env, "get", year=2026)["data"]["dirty"] == 1
    out = a(env, "sync", year=2026)["data"]
    assert out["pushed"] == 1 and out["pendingLeft"] == 0 and not out["errors"]
    assert env.sheets.tabs["Jan"][1][5] == "P"
    assert a(env, "get", year=2026, month=1)["data"]["cells"] == [{"employeeId": "e1", "year": 2026, "month": 1, "day": 5, "key": "P"}]


def test_push_appends_unknown_employee_row(env):
    setup(env)
    a(env, "set", employeeId="e2", date="2026-02-02", key="CL")
    a(env, "sync", year=2026)
    assert env.sheets.tabs["Feb"][-1][0] == "e2" and env.sheets.tabs["Feb"][-1][2] == "CL"


def put(env, tab, day, key, row=1):
    r = env.sheets.tabs[tab][row]
    r += [""] * (day + 1 - len(r))  # Sheets trims empty trailing cells
    r[day] = key


def test_pull_reads_sheet_and_push_wins_for_local_edit(env):
    setup(env)
    put(env, "Jan", 1, "P")
    put(env, "Jan", 2, "CL")
    a(env, "set", employeeId="e1", date="2026-01-02", key="P")  # local edit on a cell the sheet also changed
    out = a(env, "sync", year=2026)["data"]
    assert out["pushed"] == 1 and env.sheets.tabs["Jan"][1][2] == "P"
    cells = {c["day"]: c["key"] for c in a(env, "get", year=2026, month=1)["data"]["cells"]}
    assert cells == {1: "P", 2: "P"}


def test_cleared_sheet_cell_leaves_the_cache(env):
    setup(env)
    put(env, "Jan", 3, "P")
    a(env, "sync", year=2026)
    assert len(a(env, "get", year=2026)["data"]["cells"]) == 1
    put(env, "Jan", 3, "")
    a(env, "sync", year=2026)
    assert a(env, "get", year=2026)["data"]["cells"] == []


def test_validation_and_config(env):
    env.call("sync", "run")
    assert a(env, "set", employeeId="e1", date="2026-13-01", key="P")["error"]["code"] == "validation_failed"
    assert a(env, "set", employeeId="zz", date="2026-01-01", key="P")["error"]["code"] == "validation_failed"
    assert a(env, "set", employeeId="e1", date="2026-01-01", key="NOPE")["error"]["code"] == "validation_failed"
    assert a(env, "sync", year=2030)["error"]["code"] == "config_missing"
    assert a(env, "get", year="x")["error"]["code"] == "invalid_request"
    assert env.call("attendance", "get", {"appId": "app2", "year": 2026})["error"]["code"] == "app_not_enabled"


def test_failed_month_is_reported_and_dirty_survives_offline(env):
    setup(env)
    a(env, "set", employeeId="e1", date="2026-03-03", key="P")
    env.sheets.offline = True
    out = a(env, "sync", year=2026)
    assert out["ok"] is False and out["error"]["code"] == "sheets_unavailable"
    env.sheets.offline = False
    assert a(env, "get", year=2026)["data"]["dirty"] == 1
