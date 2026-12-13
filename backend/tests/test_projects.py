"""Projects: creation through a connected Google account, creator vs product owner, per-project roles,
sprints, backlog and archive, time log, reports and per-project sync."""
import pytest

APP = {"appId": "app1"}
ASHA, RAVI, DEV, ART, OUT = "e1", "e3", "e4", "e5", "e6"


def call(env, group, cmd, who, **kw):
    return env.call(group, cmd, {**APP, "actorId": who, **kw})


def ok(out):
    assert out["ok"], out
    return out["data"]


def code(out):
    assert not out["ok"], out
    return out["error"]["code"]


@pytest.fixture
def team(env):
    for emp in (["e3", "Ravi", "ravi@x.com"], ["e4", "Dev", "dev@x.com"], ["e5", "Artie", "art@x.com"], ["e6", "Outsider", "out@x.com"]):
        env.sheets.tabs["Employee"].append([emp[0], emp[1], emp[2], "x", "d1", "g1", "active", "100"])
    env.call("sync", "run")
    env.drive.signed_in = True
    return env


@pytest.fixture
def proj(team):
    """Asha creates Atlas and names Ravi product owner; Dev and Artie are members with roles."""
    pid = ok(call(team, "project", "create", ASHA, name="Atlas", productOwnerId=RAVI))["projectId"]
    dev_role = ok(call(team, "role", "add", ASHA, projectId=pid, name="Developer"))["role"]["id"]
    art_role = ok(call(team, "role", "add", RAVI, projectId=pid, name="Artist"))["role"]["id"]
    ok(call(team, "project", "set-member", ASHA, projectId=pid, employeeId=DEV, roleId=dev_role, allocation=50))
    ok(call(team, "project", "set-member", RAVI, projectId=pid, employeeId=ART, roleId=art_role, allocation=100))
    team.pid, team.dev_role, team.art_role = pid, dev_role, art_role
    return team


def test_create_needs_a_connected_google_account_or_a_link(team):
    team.drive.signed_in = False
    assert code(call(team, "project", "create", ASHA, name="Atlas")) == "signin_required"
    assert not team.drive.calls and ok(call(team, "project", "list", ASHA))["projects"] == []  # nothing was created
    out = ok(call(team, "project", "create", ASHA, name="Atlas", link="existing-sheet"))  # a hand-made sheet needs no sign-in
    assert out["spreadsheetId"] == "existing-sheet" and out["prepared"] and not team.drive.calls
    assert {"Roles", "Members", "Sprints", "Backlog", "Archive", "TimeLog"} <= set(team.sheets.tabs)


def test_create_makes_folder_and_sheet_as_the_person_and_shares_with_the_service_account(team):
    out = ok(call(team, "project", "create", ASHA, name="Atlas", productOwnerId=RAVI))
    assert out["folderId"] == "folder-Atlas" and out["spreadsheetId"] == "new-Atlas-Tracker"
    assert team.drive.calls[:2] == [("folder", "Atlas", "root-folder"), ("sheet", "Atlas Tracker", "folder-Atlas")]
    assert team.drive.calls[2] == ("share", "new-Atlas-Tracker", ["bot@svc.test", "Asha@x.com", "ravi@x.com"])
    assert code(call(team, "project", "create", ASHA, name="atlas")) == "validation_failed"  # names are unique
    assert code(call(team, "project", "create", ASHA, name="X", productOwnerId="e2")) == "validation_failed"  # inactive employee


def test_creator_is_not_forced_to_be_product_owner(proj):
    members = ok(call(proj, "project", "members", ASHA, projectId=proj.pid))["members"]
    assert {m["employeeId"]: m["isProductOwner"] for m in members} == {RAVI: True, DEV: False, ART: False}
    assert ok(call(proj, "project", "list", ASHA))["projects"][0]["isManager"]  # the creator manages without being a member
    assert ok(call(proj, "project", "list", ASHA))["projects"][0]["role"] == ""
    assert ok(call(proj, "project", "list", DEV))["projects"][0] | {} and not ok(call(proj, "project", "list", DEV))["projects"][0]["isManager"]
    assert ok(call(proj, "project", "list", OUT))["projects"] == []
    default = ok(call(proj, "project", "create", ASHA, name="Beta"))["projectId"]  # no product owner named: the creator is one
    assert [m["employeeId"] for m in ok(call(proj, "project", "members", ASHA, projectId=default))["members"] if m["isProductOwner"]] == [ASHA]


def test_only_managers_manage_and_outsiders_see_nothing(proj):
    p = proj.pid
    for group, cmd, kw in [("role", "add", {"name": "X"}), ("project", "set-member", {"employeeId": OUT, "allocation": 50}), ("sprint", "create", {"name": "S", "start": "2026-01-01", "end": "2026-01-14"}),
                           ("project", "update", {"status": "inactive", "reason": "completed"})]:
        assert code(call(proj, group, cmd, DEV, projectId=p, **kw)) == "project_forbidden"
        assert code(call(proj, group, cmd, OUT, projectId=p, **kw)) == "project_forbidden"
    assert code(call(proj, "task", "list", OUT, projectId=p)) == "project_forbidden"
    assert code(call(proj, "time", "list", OUT, projectId=p)) == "project_forbidden"
    assert ok(call(proj, "role", "list", DEV, projectId=p))["roles"]  # members read


def test_roles_belong_to_the_project_and_cannot_vanish_while_used(proj):
    p = proj.pid
    assert code(call(proj, "role", "add", ASHA, projectId=p, name="developer")) == "validation_failed"
    other = ok(call(proj, "project", "create", ASHA, name="Beta"))["projectId"]
    assert ok(call(proj, "role", "add", ASHA, projectId=other, name="Developer"))["role"]["id"] == "R001"  # same name is fine in another project
    assert code(call(proj, "project", "set-member", ASHA, projectId=other, employeeId=DEV, roleId=proj.art_role, allocation=50)) == "not_found"  # roles do not cross projects (Beta has only R001)
    assert code(call(proj, "role", "remove", ASHA, projectId=p, roleId=proj.dev_role)) == "role_in_use"
    ok(call(proj, "project", "set-member", ASHA, projectId=p, employeeId=DEV, roleId=""))
    ok(call(proj, "role", "remove", ASHA, projectId=p, roleId=proj.dev_role))
    assert ok(call(proj, "role", "rename", RAVI, projectId=p, roleId=proj.art_role, name="Designer"))["role"]["name"] == "Designer"
    assert code(call(proj, "project", "set-member", ASHA, projectId=p, employeeId="e2", allocation=50)) == "validation_failed"  # only active employees


def test_a_project_always_keeps_a_product_owner(proj):
    p = proj.pid
    assert code(call(proj, "project", "set-member", RAVI, projectId=p, employeeId=RAVI, isProductOwner=False)) == "last_product_owner"
    assert code(call(proj, "project", "remove-member", ASHA, projectId=p, employeeId=RAVI)) == "last_product_owner"
    ok(call(proj, "project", "set-member", ASHA, projectId=p, employeeId=DEV, isProductOwner=True))  # a second one (allocation stays)
    ok(call(proj, "project", "set-member", ASHA, projectId=p, employeeId=RAVI, isProductOwner=False))
    ok(call(proj, "sprint", "create", DEV, projectId=p, name="S1", start="2026-01-01", end="2026-01-14"))  # Dev manages now


def test_sprints_one_active_dates_and_close_carry(proj):
    p = proj.pid
    s1 = ok(call(proj, "sprint", "create", RAVI, projectId=p, name="S1", start="2026-01-01", end="2026-01-14", goal="Ship login"))["sprint"]
    s2 = ok(call(proj, "sprint", "create", RAVI, projectId=p, name="S2", start="2026-01-15", end="2026-01-28"))["sprint"]
    assert (s1["id"], s2["id"], s1["status"]) == ("S001", "S002", "planned")
    assert code(call(proj, "sprint", "create", RAVI, projectId=p, name="Bad", start="2026-02-02", end="2026-02-01")) == "sprint_conflict"
    assert code(call(proj, "sprint", "create", RAVI, projectId=p, name="Bad", start="nope", end="2026-02-01")) == "validation_failed"
    ok(call(proj, "sprint", "start", RAVI, projectId=p, sprintId="S001"))
    assert code(call(proj, "sprint", "start", RAVI, projectId=p, sprintId="S002")) == "sprint_conflict"  # one active at a time
    t1 = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Login"}))["task"]["id"]
    t2 = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Logout"}))["task"]["id"]
    ok(call(proj, "task", "plan", RAVI, projectId=p, taskIds=[t1, t2], sprintId="S001"))
    ok(call(proj, "task", "complete", RAVI, projectId=p, taskId=t1))
    out = ok(call(proj, "sprint", "close", RAVI, projectId=p, sprintId="S001", carryTo="S002"))
    assert out["moved"] == 1 and out["sprint"]["status"] == "closed"  # only the unfinished task is carried
    assert [t["id"] for t in ok(call(proj, "task", "list", RAVI, projectId=p, scope="sprint", sprintId="S002"))["tasks"]] == [t2]
    assert [t["sprint_id"] for t in ok(call(proj, "task", "list", RAVI, projectId=p, scope="archive"))["tasks"]] == ["S001"]  # archive keeps the sprint tag
    assert code(call(proj, "sprint", "update", RAVI, projectId=p, sprintId="S001", name="again")) == "sprint_conflict"
    assert code(call(proj, "task", "plan", RAVI, projectId=p, taskIds=[t2], sprintId="S001")) == "sprint_conflict"  # closed takes nothing


def test_task_rules_backlog_plan_unplan_complete(proj):
    p = proj.pid
    assert code(call(proj, "task", "add", DEV, projectId=p, record={"title": ""})) == "validation_failed"
    assert code(call(proj, "task", "add", DEV, projectId=p, record={"title": "A", "estimate_h": "lots"})) == "validation_failed"
    assert code(call(proj, "task", "add", DEV, projectId=p, record={"title": "A", "assignee_id": DEV})) == "project_forbidden"  # members do not assign
    task = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Login", "estimate_h": "6", "priority": "2"}))["task"]
    assert task["id"] == "T001" and task["status"] == "todo" and task["created_by"] == DEV and task["sprint_id"] == ""
    mine = ok(call(proj, "task", "add", ASHA, projectId=p, record={"title": "Logo", "assignee_id": ART, "role_id": proj.art_role}))["task"]["id"]
    assert code(call(proj, "task", "update", ART, projectId=p, taskId=task["id"], record={"title": "x"})) == "project_forbidden"  # not creator or assignee
    ok(call(proj, "task", "update", DEV, projectId=p, taskId=task["id"], record={"status": "doing", "sprint_id": "S9"}))  # sprint_id is not editable here
    assert ok(call(proj, "task", "list", DEV, projectId=p, scope="all"))["tasks"][0]["sprint_id"] == ""
    assert code(call(proj, "task", "plan", DEV, projectId=p, taskIds=[task["id"]], sprintId="S001")) == "project_forbidden"
    ok(call(proj, "sprint", "create", ASHA, projectId=p, name="S1", start="2026-01-01", end="2026-01-14"))
    ok(call(proj, "task", "plan", ASHA, projectId=p, taskIds=[task["id"], mine], sprintId="S001"))
    assert ok(call(proj, "task", "list", DEV, projectId=p, scope="backlog"))["tasks"] == []
    ok(call(proj, "task", "unplan", ASHA, projectId=p, taskIds=[mine]))
    assert [t["id"] for t in ok(call(proj, "task", "list", DEV, projectId=p, scope="backlog"))["tasks"]] == [mine]
    assert code(call(proj, "task", "complete", DEV, projectId=p, taskId=mine)) == "project_forbidden"  # neither manager nor assignee
    ok(call(proj, "task", "complete", ART, projectId=p, taskId=mine))  # the assignee may
    assert code(call(proj, "task", "complete", ART, projectId=p, taskId=mine)) == "not_found"  # it left the backlog
    arch = ok(call(proj, "task", "list", DEV, projectId=p, scope="archive"))["tasks"]
    assert [(t["id"], t["status"]) for t in arch] == [(mine, "done")] and arch[0]["completed_at"]
    assert ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Next"}))["task"]["id"] == "T003"  # ids never reuse archived ones


def test_time_log_rules_and_reports(proj):
    p = proj.pid
    ok(call(proj, "sprint", "create", RAVI, projectId=p, name="S1", start="2026-01-01", end="2026-01-14"))
    t = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Login", "estimate_h": "10"}))["task"]["id"]
    ok(call(proj, "task", "plan", RAVI, projectId=p, taskIds=[t], sprintId="S001"))
    log = lambda who, **kw: call(proj, "time", "log", who, projectId=p, taskId=t, **kw)  # noqa: E731
    assert code(log(DEV, date="2026-01-05", hours=0)) == "validation_failed"
    assert code(log(DEV, date="2026-01-05", hours=25)) == "validation_failed"
    assert code(log(DEV, date="05/01/2026", hours=1)) == "validation_failed"
    assert code(call(proj, "time", "log", DEV, projectId=p, taskId="T999", date="2026-01-05", hours=1)) == "not_found"
    assert code(log(DEV, date="2026-01-05", hours=1, employeeId=ART)) == "project_forbidden"  # own time only
    assert code(log(OUT, date="2026-01-05", hours=1)) == "project_forbidden"
    ok(log(DEV, date="2026-01-05", hours=5, note="api"))
    ok(log(DEV, date="2026-01-05", hours=2.5))
    assert code(log(DEV, date="2026-01-05", hours=17)) == "validation_failed"  # 24 hours a day at most
    ok(log(ART, date="2026-01-06", hours=3))
    mine = ok(call(proj, "time", "list", DEV, projectId=p))["entries"]
    assert sorted(e["hours"] for e in mine) == ["2.5", "5"]  # a member sees only their own
    assert len(ok(call(proj, "time", "list", RAVI, projectId=p))["entries"]) == 3
    by_person = ok(call(proj, "report", "timesheet", RAVI, projectId=p, groupBy="person"))
    assert {g["label"]: g["hours"] for g in by_person["groups"]} == {"Dev": 7.5, "Artie": 3} and by_person["total"] == 10.5
    assert ok(call(proj, "report", "timesheet", DEV, projectId=p, groupBy="person"))["total"] == 7.5
    assert ok(call(proj, "report", "timesheet", RAVI, projectId=p, groupBy="task"))["groups"] == [{"key": t, "label": "Login", "hours": 10.5}]
    assert ok(call(proj, "report", "timesheet", RAVI, projectId=p, groupBy="sprint", **{"from": "2026-01-06"}))["groups"][0]["label"] == "S1"
    rep = ok(call(proj, "report", "sprint", RAVI, projectId=p, sprintId="S001"))
    assert (rep["tasks"], rep["estimate"], rep["logged"], rep["byStatus"]) == (1, 10, 10.5, {"todo": 1})
    entry = mine[0]["id"]
    assert code(call(proj, "time", "delete", ART, projectId=p, entryId=entry)) == "project_forbidden"
    ok(call(proj, "time", "delete", DEV, projectId=p, entryId=entry))
    assert len(ok(call(proj, "time", "list", DEV, projectId=p))["entries"]) == 1


def test_projects_cannot_be_written_through_content_ops(proj):
    assert code(call(proj, "content", "update", ASHA, content="projects", id=proj.pid, record={"creator_id": OUT})) == "content_read_only"
    assert code(call(proj, "content", "create", OUT, content="projects", record={"name": "Mine", "spreadsheet_id": "s", "creator_id": OUT})) == "content_read_only"


def test_sync_pushes_the_project_row_then_the_project_tabs(proj):
    p = proj.pid
    t = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Login"}))["task"]["id"]
    ok(call(proj, "time", "log", DEV, projectId=p, taskId=t, date="2026-01-05", hours=3))
    assert ok(proj.call("sync", "run"))["pushed"] >= 1
    assert proj.sheets.cell("Project", p, "name") == "Atlas"  # the master list
    out = ok(call(proj, "project", "sync", DEV, projectId=p))
    assert out["errors"] == [] and out["pushed"] >= 4 and out["pendingLeft"] == 0
    assert [r[0] for r in proj.sheets.tabs["Backlog"][1:]] == [t] and proj.sheets.tabs["TimeLog"][1][4] == "3"
    assert sorted(r[0] for r in proj.sheets.tabs["Members"][1:]) == sorted([DEV, ART, RAVI])  # roles only
    assert sorted(r[1] for r in proj.sheets.tabs["ProjectMember"][1:]) == sorted([DEV, ART, RAVI])  # master list of people per project
    assert ok(call(proj, "project", "sync", DEV, projectId=p, maxAgeSeconds=300))["skipped"]  # fresh and nothing to push
    proj.clock[0] += 1000
    assert "skipped" not in ok(call(proj, "project", "sync", DEV, projectId=p, maxAgeSeconds=300))


def test_local_only_mode_sends_nothing_of_projects_to_google(proj):
    p = proj.pid
    t = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Login"}))["task"]["id"]
    ok(call(proj, "time", "log", DEV, projectId=p, taskId=t, date="2026-01-05", hours=3))
    proj.settings.set("projects_local_only", True)
    proj.sheets.writes.clear()
    proj.drive.calls.clear()
    out = ok(proj.call("sync", "run"))
    assert out["pushed"] == 0 and proj.sheets.writes == []  # the project's master rows wait here
    synced = ok(call(proj, "project", "sync", DEV, projectId=p))
    assert synced["skipped"] and synced["localOnly"] and synced["pendingLeft"] >= 1 and proj.sheets.writes == []
    assert ok(call(proj, "project", "index", ASHA))["localOnly"] and ok(call(proj, "project", "prepare", ASHA, projectId=p))["localOnly"]
    new = ok(call(proj, "project", "create", ASHA, name="Beta"))  # no Drive folder, no sheet: a workbook on this machine
    assert new["spreadsheetId"] == f"local:projects/{new['projectId']}/project.xlsx" and new["folderId"] == ""
    assert proj.drive.calls == []
    ok(call(proj, "task", "add", ASHA, projectId=new["projectId"], record={"title": "Local work"}))  # it works as before
    proj.settings.set("projects_local_only", False)
    assert ok(proj.call("sync", "run"))["pushed"] >= 1  # turned off: the waiting rows go


def test_a_manager_enables_one_project_for_google(proj):
    p = proj.pid
    t = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Login"}))["task"]["id"]
    proj.settings.set("projects_local_only", True)
    proj.sheets.writes.clear()
    new = ok(call(proj, "project", "create", ASHA, name="Beta"))["projectId"]
    ok(call(proj, "task", "add", ASHA, projectId=new, record={"title": "Local work"}))
    listed = {x["id"]: x["remote"] for x in ok(call(proj, "project", "list", ASHA))["projects"]}
    assert listed == {p: False, new: False}  # local by default, the old Google tracker included
    assert code(call(proj, "project", "set-remote", DEV, projectId=new, on=True)) == "project_forbidden"  # a manager decides
    ok(call(proj, "project", "set-remote", RAVI, projectId=p, on=True))  # a project that already has a Google tracker: just enabled
    out = ok(call(proj, "project", "sync", RAVI, projectId=p))
    assert "skipped" not in out and out["pushed"] >= 1 and proj.sheets.tabs["Backlog"][1][0] == t
    on = ok(call(proj, "project", "set-remote", ASHA, projectId=new, on=True))  # a local one: Drive folder and sheet made, every row queued
    assert on["remote"] and on["pending"] >= 2 and proj.drive.calls[-1][0] == "share"
    listed = {x["id"]: x["remote"] for x in ok(call(proj, "project", "list", ASHA))["projects"]}
    assert listed == {p: True, new: True}
    out = ok(call(proj, "project", "sync", ASHA, projectId=new))
    assert out["errors"] == [] and out["pushed"] >= 2 and out["pendingLeft"] == 0
    ok(proj.call("sync", "run"))
    assert proj.sheets.cell("Project", new, "name") == "Beta"  # its master row goes once enabled
    ok(call(proj, "project", "set-remote", ASHA, projectId=new, on=False))
    ok(call(proj, "task", "add", ASHA, projectId=new, record={"title": "Later"}))
    assert ok(call(proj, "project", "sync", ASHA, projectId=new))["localOnly"]  # off again: changes wait


def test_completion_pushes_archive_before_backlog_and_a_half_pushed_task_keeps_one_row(proj):
    p = proj.pid
    t = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Login"}))["task"]["id"]
    ok(call(proj, "project", "sync", RAVI, projectId=p))
    proj.sheets.writes.clear()
    ok(call(proj, "task", "complete", RAVI, projectId=p, taskId=t))
    ok(call(proj, "project", "sync", RAVI, projectId=p))
    tabs = [w[1] for w in proj.sheets.writes if w[0] in ("append", "delete")]
    assert tabs.index("Archive") < tabs.index("Backlog")
    assert [r[0] for r in proj.sheets.tabs["Archive"][1:]] == [t] and len(proj.sheets.tabs["Backlog"]) == 1
    # a push that stopped after the Archive append leaves the task in both tabs: the next pull keeps Archive
    proj.sheets.tabs["Backlog"].append([t, "Login", "", "", "", "", "", "", "todo", DEV, "1970-01-01", "100"])
    ok(call(proj, "project", "sync", RAVI, projectId=p))
    ok(call(proj, "project", "sync", RAVI, projectId=p))
    assert len(proj.sheets.tabs["Backlog"]) == 1 and [t_["id"] for t_ in ok(call(proj, "task", "list", RAVI, projectId=p, scope="archive"))["tasks"]] == [t]


def test_offline_edits_survive_and_a_sheet_error_is_reported_per_tab(proj):
    p = proj.pid
    proj.sheets.offline = True
    ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Offline"}))  # local first, no network needed
    out = ok(call(proj, "project", "sync", DEV, projectId=p))
    assert out["errors"] and out["pendingLeft"] >= 1
    proj.sheets.offline = False
    assert ok(call(proj, "project", "sync", DEV, projectId=p))["errors"] == []
    assert [r[1] for r in proj.sheets.tabs["Backlog"][1:]] == ["Offline"]


def test_inactive_project_is_read_only_and_apps_without_the_feature_are_denied(proj):
    p = proj.pid
    assert code(call(proj, "project", "update", RAVI, projectId=p, status="inactive")) == "validation_failed"  # a reason is required
    assert code(call(proj, "project", "update", RAVI, projectId=p, status="inactive", reason="because")) == "validation_failed"
    out = ok(call(proj, "project", "update", RAVI, projectId=p, status="inactive", reason="on_hold", comment="client paused"))["project"]
    assert (out["status"], out["reason"], out["comment"]) == ("inactive", "on_hold", "client paused")
    assert code(call(proj, "task", "add", DEV, projectId=p, record={"title": "x"})) == "project_inactive"
    assert ok(call(proj, "task", "list", DEV, projectId=p))["tasks"] == []  # reading still works
    listed = ok(call(proj, "project", "list", DEV))["projects"][0]
    assert (listed["status"], listed["reason"], listed["comment"]) == ("inactive", "on_hold", "client paused")
    ok(call(proj, "project", "update", RAVI, projectId=p, status="active"))
    assert ok(call(proj, "project", "list", DEV))["projects"][0]["reason"] == ""  # reopening clears the reason
    assert code(proj.call("project", "list", {"appId": "app1"})) == "invalid_request"  # the shell must supply actorId
    assert code(proj.call("project", "list", {"appId": "app2", "actorId": ASHA})) == "app_not_enabled"


def test_google_status_signin_signout(env):
    assert not ok(env.call("google", "status"))["signedIn"]
    assert ok(env.call("google", "signin"))["signedIn"] and not ok(env.call("google", "signout"))["signedIn"]


def test_allocation_is_required_25_to_100_and_the_total_across_projects_is_shown(proj):
    p = proj.pid
    assert code(call(proj, "project", "set-member", ASHA, projectId=p, employeeId=OUT)) == "validation_failed"  # a new member needs one
    for bad in (0, 24, 101, "x", 50.5):
        assert code(call(proj, "project", "set-member", ASHA, projectId=p, employeeId=OUT, allocation=bad)) == "validation_failed"
    for good in (25, 100):
        ok(call(proj, "project", "set-member", ASHA, projectId=p, employeeId=OUT, allocation=good))
    ok(call(proj, "project", "set-member", ASHA, projectId=p, employeeId=OUT, roleId=proj.dev_role))  # changing the role keeps it
    mem = {m["employeeId"]: m for m in ok(call(proj, "project", "members", ASHA, projectId=p))["members"]}
    assert mem[OUT]["allocation"] == 100 and mem[DEV]["allocation"] == 50
    other = ok(call(proj, "project", "create", ASHA, name="Beta", productOwnerId=RAVI, allocation=40))["projectId"]
    ok(call(proj, "project", "set-member", ASHA, projectId=other, employeeId=DEV, allocation=30))
    mem = {m["employeeId"]: m for m in ok(call(proj, "project", "members", ASHA, projectId=other))["members"]}
    assert mem[DEV]["totalAllocation"] == 80 and mem[RAVI]["totalAllocation"] == 140  # warns of over-allocation, does not block
    ok(call(proj, "project", "update", ASHA, projectId=other, status="inactive", reason="abandoned"))
    assert {m["employeeId"]: m for m in ok(call(proj, "project", "members", ASHA, projectId=p))["members"]}[DEV]["totalAllocation"] == 50  # inactive projects free it
    assert ok(call(proj, "project", "list", DEV))["projects"][0]["allocation"] == 50


def test_removed_member_leaves_but_history_stays_and_my_projects_come_from_master_data(proj):
    p = proj.pid
    ok(call(proj, "project", "remove-member", ASHA, projectId=p, employeeId=ART))
    assert ok(call(proj, "project", "list", ART))["projects"] == [] and code(call(proj, "task", "list", ART, projectId=p)) == "project_forbidden"
    rows = [r for r in proj._db.execute("SELECT employee_id, status FROM c_project_members WHERE project_id=?", (p,))]
    assert (ART, "removed") in [tuple(r) for r in rows]
    proj._db.execute("DELETE FROM project_rows")  # no project sheet cached at all: the list still works
    proj._db.commit()
    assert [x["id"] for x in ok(call(proj, "project", "list", DEV))["projects"]] == [p]


def test_a_member_may_claim_a_task_a_manager_may_assign_one_to_a_role(proj):
    p = proj.pid
    free = ok(call(proj, "task", "add", DEV, projectId=p, record={"title": "Free"}))["task"]["id"]
    for_art = ok(call(proj, "task", "add", ASHA, projectId=p, record={"title": "Logo", "role_id": proj.art_role}))["task"]["id"]
    assert ok(call(proj, "task", "claim", ART, projectId=p, taskId=free))["task"]["assignee_id"] == ART
    assert code(call(proj, "task", "claim", DEV, projectId=p, taskId=free)) == "task_taken"
    assert code(call(proj, "task", "claim", DEV, projectId=p, taskId=for_art)) == "project_forbidden"  # meant for the Artist role
    assert ok(call(proj, "task", "claim", ART, projectId=p, taskId=for_art))["task"]["assignee_id"] == ART
    assert code(call(proj, "task", "release", DEV, projectId=p, taskId=free)) == "project_forbidden"
    assert ok(call(proj, "task", "release", ART, projectId=p, taskId=free))["task"]["assignee_id"] == ""
    assert ok(call(proj, "task", "claim", DEV, projectId=p, taskId=free))["task"]["assignee_id"] == DEV
    assert ok(call(proj, "task", "update", RAVI, projectId=p, taskId=free, record={"assignee_id": ART}))["task"]["assignee_id"] == ART  # a manager reassigns
    assert code(call(proj, "task", "claim", OUT, projectId=p, taskId=free)) == "project_forbidden"


def test_an_older_sheet_gets_new_header_columns(team):
    team.sheets.tabs["Project"] = [["id", "name", "spreadsheet_id", "folder_id", "creator_id", "status", "sync"]]
    team.sheets.ensure_tab("m", "Project", ["id", "name", "reason", "comment", "sync"])
    assert team.sheets.tabs["Project"][0][-2:] == ["reason", "comment"]


def test_index_sheet_in_the_projects_folder_lists_each_project_with_its_member_ids(proj):
    from chakra_backend.projects import is_listed
    assert ("sheet", "Chakra Projects Index", "root-folder") in proj.drive.calls
    head, *rows = proj.sheets.tabs["Projects"]
    assert head[:2] == ["project_id", "name"] and len(rows) == 1
    row = dict(zip(head, rows[0]))
    assert (row["name"], row["status"], row["spreadsheet_id"]) == ("Atlas", "active", "new-Atlas-Tracker")
    assert sorted(row["members"].split(",")) == sorted([RAVI, DEV, ART])
    assert is_listed(row["members"], DEV) and not is_listed(row["members"], OUT)
    ok(call(proj, "project", "remove-member", ASHA, projectId=proj.pid, employeeId=DEV))
    assert DEV not in proj.sheets.tabs["Projects"][1][5].split(",")
    assert ok(call(proj, "project", "index", ASHA))["projects"] == 1


def test_index_is_skipped_quietly_when_signed_out_and_the_index_command_says_why(team):
    team.drive.signed_in = False
    pid = ok(call(team, "project", "create", ASHA, name="Solo", link="sheet-solo"))["projectId"]
    assert "Projects" not in team.sheets.tabs and pid
    assert code(call(team, "project", "index", ASHA)) == "signin_required"


def test_member_cell_matching_takes_whole_ids_only():
    from chakra_backend.projects import is_listed, member_ids
    assert is_listed("EMP002,EMP004", "EMP002") and is_listed(" EMP004 , EMP002 ", "EMP002") and is_listed("EMP002", "EMP002")
    assert not is_listed("EMP020,EMP0021", "EMP002") and not is_listed("", "EMP002") and not is_listed("XEMP002", "EMP002")
    assert member_ids(" EMP002, EMP004;EMP005 ,,") == ["EMP002", "EMP004", "EMP005"]
