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


def test_status_reports_unset_then_complete_then_unreachable(env):
    env.call("sync", "run")
    s = a(env, "status", year=2026)["data"]
    assert s["configured"] is False and s["reachable"] is False and len(s["missing"]) == 12
    a(env, "init-year", year=2026, spreadsheetId="year26")
    s = a(env, "status", year=2026)["data"]
    assert s["configured"] and s["reachable"] and s["missing"] == [] and s["spreadsheetId"] == "year26"
    del env.sheets.tabs["Mar"]
    assert a(env, "status", year=2026)["data"]["missing"] == ["Mar"]
    env.sheets.offline = True
    s = a(env, "status", year=2026)["data"]
    assert s["configured"] and s["reachable"] is False and s["error"]


def test_init_year_can_create_and_share_the_spreadsheet(env):
    env.call("sync", "run")
    assert a(env, "init-year", year=2027, create=True)["error"]["code"] == "signin_required"  # the service account cannot own files: a person must be connected
    assert not env.drive.calls
    env.drive.signed_in = True
    out = a(env, "init-year", year=2027, create=True, shareWith=["me@x.com", "not-an-email"])["data"]
    assert out["createdSheet"] and out["spreadsheetId"] == "new-Attendance-2027" and out["created"][0] == "Jan"
    assert ("sheet", "Attendance 2027", "root-folder") in env.drive.calls
    assert ("share", "new-Attendance-2027", ["bot@svc.test", "me@x.com"]) in env.drive.calls  # the service account always gets access
    assert a(env, "status", year=2027)["data"]["spreadsheetId"] == "new-Attendance-2027"
    again = a(env, "init-year", year=2027, create=True)["data"]  # already set: nothing new is created
    assert again["createdSheet"] is False and again["created"] == []
    assert a(env, "init-year", year=2028)["error"]["code"] == "invalid_request"  # neither an id nor create


def test_an_automatic_attendance_sync_is_skipped_while_fresh_unless_edits_wait(env):
    setup(env)
    assert not a(env, "sync", year=2026)["data"].get("skipped")
    env.clock[0] += 10
    assert a(env, "sync", year=2026, maxAgeSeconds=120)["data"]["skipped"]
    a(env, "set", employeeId="e1", date="2026-01-05", key="P")
    out = a(env, "sync", year=2026, maxAgeSeconds=120)["data"]
    assert not out.get("skipped") and out["pushed"] == 1  # an unpushed edit always syncs


def test_status_can_skip_the_sheets_call(env):
    setup(env)
    env.sheets.offline = True  # a full check would report unreachable; the cheap one never asks
    s = a(env, "status", year=2026, check=False)["data"]
    assert s["configured"] and s["reachable"] is None and s["spreadsheetId"] == "year26"
