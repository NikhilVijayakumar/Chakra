from pathlib import Path
import dataclasses
import hashlib
import json
import os
from chakra_backend import studio

import pytest

from chakra_backend.localsheets import LocalSheets, RoutingSheets
from chakra_backend import portraits
from chakra_backend import studioprojects, vfs
from chakra_backend.errors import ChakraError
from chakra_backend.studio import studio_root

OWNER = {"appId": "app1", "actorId": "e1"}


@pytest.fixture
def st(env, tmp_path):
    env.call("sync", "run")  # the owner signed in earlier: app and employee rows are cached
    env.settings.path.unlink()  # from here on: no Google configuration at all
    env.sheets.offline = True  # and Google is unreachable
    env._db.execute("UPDATE c_apps SET name = 'KathaSutra' WHERE id = 'app1'")  # the calling app is KathaSutra
    env._db.execute("UPDATE c_apps SET name = 'NaradaSutra', status = 'active' WHERE id = 'app2'")  # and a second studio app
    env._db.commit()
    env.sheets = RoutingSheets(env.sheets, LocalSheets(lambda: studio_root(env.ctx())))  # as in production: the folder follows the data root
    env.studio = tmp_path / "riddhi"
    return env


def call(st, cmd, req=None, who=OWNER):
    return st.call("studio", cmd, {**who, **(req or {})})


def role(st, name, level, dept="Character", app="kathasutra", **kw):
    return call(st, "template-add", {"name": name, "app": app, "section": "Plot", "department": dept, "level": level,
                                     "goalTemplate": "Own {role} for {genre}.", **kw})["data"]["role_template"]["id"]


def pack(st, name="Psychological thriller"):
    return call(st, "genre-add", {"name": name})["data"]["genre_pack"]["id"]


def team(st):
    ids = [role(st, "Plot Product Owner", "owner", "Plot"), role(st, "Character Lead", "lead"), role(st, "Plot Lead", "lead", "Plot"),
           role(st, "Motivation Specialist", "specialist"), role(st, "Arc Specialist", "specialist"), role(st, "Beats Specialist", "specialist", "Plot")]
    return ids


def make(st, name="Thriller", ids=None, genre=None, app="kathasutra"):
    return call(st, "division-create", {"name": name, "app": app, "genrePackId": genre or pack(st), "roleTemplateIds": ids or team(st)})


def test_template_validation(st):
    bad = call(st, "template-add", {"name": "X", "app": "kathasutra", "section": "s", "department": "d", "level": "manager"})
    assert not bad["ok"] and bad["error"]["code"] == "validation_failed" and "owner" in bad["error"]["message"]
    bad = call(st, "template-add", {"name": "X", "app": "foo", "section": "s", "department": "d", "level": "lead"})
    assert not bad["ok"] and "kathasutra" in bad["error"]["message"]
    rid = role(st, "Lead", "lead")
    assert rid.startswith("RT") and [t["id"] for t in call(st, "template-list")["data"]["items"]] == [rid]


def test_task_template_reviewer_and_runtimes(st):
    rid = role(st, "Specialist", "specialist")
    base = {"roleTemplateId": rid, "title": "Define motivation"}
    assert not call(st, "tasktemplate-add", base | {"reviewerRoleId": "RT999"})["ok"]
    bad = call(st, "tasktemplate-add", base | {"runtimes": "lmstudio;gpt"})
    assert not bad["ok"] and "lmstudio" in bad["error"]["message"]
    ok = call(st, "tasktemplate-add", base | {"reviewerRoleId": rid, "runtimes": ["lmstudio", "claude"], "retryMax": "2"})
    assert ok["ok"] and ok["data"]["task_template"]["runtimes"] == "lmstudio;claude"


def test_division_hierarchy_names_goals_and_folders(st):
    out = make(st)["data"]
    emps = {e["role_template_id"]: e for e in out["employees"]}
    assert len(out["employees"]) == 6
    owner = next(e for e in out["employees"] if e["level"] == "owner")
    assert owner["reports_to"] == ""
    for e in out["employees"]:
        if e["level"] == "lead":
            assert e["reports_to"] == owner["id"]
        if e["level"] == "specialist":
            lead = next(x for x in out["employees"] if x["level"] == "lead" and x["department"] == e["department"])
            assert e["reports_to"] == lead["id"]
        assert e["knowledge_path"] == f"employees/{e['id']}/knowledge"
        assert e["goal"].startswith("Own ") and "Psychological thriller" in e["goal"]
    names = [e["name"] for e in out["employees"]]
    assert len(set(names)) == 6 and len({n.split()[0] for n in names}) == 6 and all(len(n.split()) == 2 for n in names)
    shown = call(st, "division-show", {"divisionId": out["divisionId"]})["data"]["employees"]
    assert shown[0]["level"] == "owner" and {e["id"] for e in shown} == {e["id"] for e in out["employees"]}
    assert next(e for e in shown if e["level"] == "owner")["directReports"] == 2
    assert emps  # keyed by template for readability


def test_specialist_without_lead_creates_nothing(st):
    ids = [role(st, "PO", "owner", "Plot"), role(st, "Spec", "specialist", "Orphans")]
    bad = make(st, ids=ids)
    assert not bad["ok"] and "Orphans" in bad["error"]["message"]
    assert call(st, "division-list")["data"]["items"] == [] and call(st, "employee-list")["data"]["items"] == []


def test_names_exhausted_creates_nothing(st):
    ids = team(st)
    vfs.write(dataclasses.replace(st.ctx(), db=sdb(st)), "names.json", json.dumps({"first": ["Asha", "Bina"], "last": ["Rao"]}))
    bad = make(st, ids=ids)
    assert not bad["ok"] and "4 more" in bad["error"]["message"]
    assert call(st, "employee-list")["data"]["items"] == [] and not (st.studio / "employees").exists()


def test_app_mismatch_and_two_owners(st):
    ids = team(st)
    other = call(st, "template-add", {"name": "Voice Lead", "app": "vani", "section": "Audio", "department": "Voice", "level": "lead"}, who={})["data"]["role_template"]["id"]
    bad = make(st, ids=[*ids, other])
    assert not bad["ok"] and other in bad["error"]["message"]
    bad = make(st, name="Two", ids=[*ids, role(st, "PO2", "owner", "Plot")])
    assert not bad["ok"] and "exactly one owner" in bad["error"]["message"]


def test_one_employee_per_division(st):
    ids, g = team(st), pack(st)
    a, b = make(st, "Thriller", ids, g)["data"], make(st, "Romance", ids, g)["data"]
    assert not {e["id"] for e in a["employees"]} & {e["id"] for e in b["employees"]}
    assert not {e["name"] for e in a["employees"]} & {e["name"] for e in b["employees"]}
    first = a["employees"][1]["id"]
    call(st, "employee-update", {"employeeId": first, "goal": "Changed"})
    assert all(e["goal"] != "Changed" for e in call(st, "employee-list", {"divisionId": b["divisionId"]})["data"]["items"])


def test_filter_by_app_and_section(st):
    make(st)
    assert len(call(st, "employee-list", {"app": "kathasutra", "department": "Character"})["data"]["items"]) == 3
    assert call(st, "employee-list", {"app": "vani"}, who={})["data"]["items"] == []


def test_update_cycle_retire_and_actor_limits(st):
    emps = make(st)["data"]["employees"]
    lead = next(e for e in emps if e["level"] == "lead" and e["department"] == "Character")
    spec = next(e for e in emps if e["level"] == "specialist" and e["department"] == "Character")
    bad = call(st, "employee-update", {"employeeId": lead["id"], "reportsTo": spec["id"]})
    assert not bad["ok"] and "cycle" in bad["error"]["message"]
    assert not call(st, "employee-update", {"employeeId": spec["id"], "reportsTo": spec["id"]})["ok"]
    assert call(st, "employee-retire", {"employeeId": spec["id"]})["ok"]
    assert spec["id"] not in [e["id"] for e in call(st, "employee-list")["data"]["items"]]
    assert spec["id"] in [e["id"] for e in call(st, "employee-list", {"includeRetired": True})["data"]["items"]]
    # a virtual employee is a valid actor for reading
    me = {"appId": "app1", "actorId": lead["id"]}
    assert call(st, "employee-list", who=me)["ok"]
    assert call(st, "employee-get", {"employeeId": "VE999"})["error"]["code"] == "not_found"
    assert call(st, "employee-get", {"employeeId": "VE001"}, who={"appId": "app1", "actorId": "nobody"})["error"]["code"] == "forbidden"


def sdb(st):
    from chakra_backend import studio as studio_mod
    return studio_mod.studio_db(st.ctx())


def test_studio_lives_in_its_own_database_and_needs_no_sync_or_workbook(st):
    make(st)
    out = call(st, "sync")["data"]
    assert out["synced"] is False and out["pushed"] == 0 and out["pendingLeft"] > 0  # rows wait, flagged, for a remote that does not exist yet
    assert sdb(st).execute("SELECT COUNT(*) FROM c_virtual_employees").fetchone()[0] == 6
    assert (st.studio / "riddhi.sqlite").is_file() and not list(st.studio.rglob("*.xlsx"))
    cols = {r[1] for r in sdb(st).execute("PRAGMA table_info(c_virtual_employees)")}
    assert {"sync", "is_dirty", "is_deleted"} <= cols  # what a later sync works from
    assert "c_virtual_employees_division_id" in {r[1] for r in sdb(st).execute("PRAGMA index_list(c_virtual_employees)")}
    assert st._db.execute("SELECT COUNT(*) FROM c_virtual_employees").fetchone()[0] == 0  # the company database holds none of it


@pytest.mark.skipif(__import__("shutil").which("git") is None, reason="git not installed")
def test_first_open_takes_over_earlier_files_and_company_rows(st):
    import subprocess
    root = st.studio
    (root / "skills").mkdir(parents=True)
    (root / "skills" / "SK009.md").write_text("Old skill text.", "utf-8")
    (root / "projects" / "SPRJ001" / "runs").mkdir(parents=True)
    (root / "projects" / "SPRJ001" / "runs" / "T001-1.json").write_text('{"id": "T001-1"}', "utf-8")
    (root / "portraits").mkdir()
    (root / "portraits" / "VE001.png").write_bytes(b"png")
    art = root / "projects" / "SPRJ001" / "artifacts"
    art.mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(art), *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    for text, why in (("one", "first"), ("two", "second")):
        (art / "a.md").write_text(text, "utf-8")
        git("add", "a.md")
        git("commit", "-q", "-m", f"a.md: {why}")
    # an earlier company-database copy of a studio row
    ctx, content = st.ctx(), st.registry.get("skills")
    from chakra_backend import writes
    writes.store(ctx, content, {c: "" for c in content.columns} | {"id": "SK001", "name": "old row", "status": "active"})
    assert call(st, "status")["ok"]  # the first studio call creates the database and imports
    db = sdb(st)
    assert db.execute("SELECT name FROM c_skills WHERE id='SK001'").fetchone()[0] == "old row"
    assert vfs.read(dataclasses.replace(st.ctx(), db=db), "skills/SK009.md") == "Old skill text."
    assert db.execute("SELECT project_id, kind FROM docs WHERE path='projects/SPRJ001/runs/T001-1.json'").fetchone()[:] == ("SPRJ001", "runs")
    assert [tuple(r) for r in db.execute("SELECT version, reason, body FROM artifact_versions WHERE path='a.md' ORDER BY version")] == [(1, "first", "one"), (2, "second", "two")]
    assert (root / "images" / "portraits" / "VE001.png").read_bytes() == b"png" and (root / "skills" / "SK009.md").exists()  # copied, the originals stay


def test_company_sync_ignores_studio_contents(st):
    make(st)
    st.settings.set("spreadsheet_id", "sheet")
    st.sheets.google.offline = False
    out = st.call("sync", "run")["data"]
    assert all(r["target"] not in ("virtual_employees", "divisions") for r in out["results"])
    assert st.call("sync", "status")["data"]["pending"] == 0
    assert call(st, "status")["data"]["dirty"] > 0  # still waiting for the studio's own sync


# ---- studio projects
def project(st, name="Thriller One"):
    d = make(st)["data"]
    pid = call(st, "project-create", {"name": name, "divisionId": d["divisionId"]})["data"]
    return d, pid["projectId"]


def tpl(st, role_id, **kw):
    return call(st, "tasktemplate-add", {"roleTemplateId": role_id, "title": "Define motivation", "objective": "One outcome", "outputSchema": "{}",
                                         "acceptance": "complete", "runtimes": "lmstudio;claude", "retryMax": "2", **kw})["data"]["task_template"]["id"]


def specialist(d, dept="Character"):
    return next(e for e in d["employees"] if e["level"] == "specialist" and e["department"] == dept)


def test_project_from_division_without_google(st):
    d, pid = project(st)
    shown = call(st, "project-show", {"projectId": pid})["data"]
    assert len(shown["members"]) == 6 and sum(m["isProductOwner"] for m in shown["members"]) == 1
    assert {r["name"] for r in shown["roles"]} == {"Plot Product Owner", "Character Lead", "Plot Lead", "Motivation Specialist", "Arc Specialist", "Beats Specialist"}
    tabs = {r[0] for r in sdb(st).execute("SELECT DISTINCT tab FROM project_rows WHERE project_id=?", (pid,))}
    assert {"Roles", "Members"} <= tabs and not (st.studio / "projects" / pid / "project.xlsx").exists()
    dup = call(st, "project-create", {"name": "thriller one", "divisionId": d["divisionId"]})
    assert not dup["ok"] and dup["error"]["code"] == "validation_failed"


def test_retired_employee_is_not_a_member(st):
    d = make(st)["data"]
    gone = specialist(d)
    call(st, "employee-retire", {"employeeId": gone["id"]})
    pid = call(st, "project-create", {"name": "P", "divisionId": d["divisionId"]})["data"]["projectId"]
    ids = [m["employeeId"] for m in call(st, "project-show", {"projectId": pid})["data"]["members"]]
    assert len(ids) == 5 and gone["id"] not in ids


def test_task_from_template_copies_execution_fields(st):
    d, pid = project(st)
    spec = specialist(d)
    lead = next(e for e in d["employees"] if e["level"] == "lead" and e["department"] == "Character")
    tid = tpl(st, spec["role_template_id"], reviewerRoleId=lead["role_template_id"])
    t = call(st, "task-add", {"projectId": pid, "fromTemplateId": tid, "record": {"assignee_id": spec["id"]}})["data"]["task"]
    assert t["objective"] == "One outcome" and t["runtimes"] == "lmstudio;claude" and t["retry_max"] == "2" and t["review_status"] == "none"
    assert t["reviewer_id"] == lead["id"] and t["assignee_id"] == spec["id"] and t["task_template_id"] == tid
    retired = call(st, "employee-retire", {"employeeId": spec["id"]})["ok"]
    bad = call(st, "task-add", {"projectId": pid, "record": {"title": "x", "assignee_id": spec["id"]}})
    assert retired and not bad["ok"] and "retired" in bad["error"]["message"]


def test_dependencies_missing_and_cycle(st):
    d, pid = project(st)
    a = call(st, "task-add", {"projectId": pid, "record": {"title": "A"}})["data"]["task"]["id"]
    bad = call(st, "task-add", {"projectId": pid, "record": {"title": "B", "depends_on": "T099"}})
    assert not bad["ok"] and "T099" in bad["error"]["message"]
    b = call(st, "task-add", {"projectId": pid, "record": {"title": "B", "depends_on": [a]}})["data"]["task"]["id"]
    cyc = call(st, "task-update", {"projectId": pid, "taskId": a, "record": {"depends_on": b}})
    assert not cyc["ok"] and "cycle" in cyc["error"]["message"]


def test_done_is_not_approved_and_review_rules(st):
    d, pid = project(st)
    spec, lead = specialist(d), next(e for e in d["employees"] if e["level"] == "lead" and e["department"] == "Character")
    other = specialist(d, "Plot")
    t = call(st, "task-add", {"projectId": pid, "record": {"title": "Motivation", "assignee_id": spec["id"]}})["data"]["task"]["id"]
    me = {"appId": "app1", "actorId": spec["id"]}
    done = call(st, "task-update", {"projectId": pid, "taskId": t, "record": {"status": "done", "output_ref": "motivation.md"}}, who=me)
    assert done["ok"] and done["data"]["task"]["review_status"] == "pending"
    assert call(st, "artifact-list", {"projectId": pid, "approvedOnly": True})["data"]["artifacts"] == []
    own = call(st, "review-add", {"projectId": pid, "taskId": t, "verdict": "approved"}, who=me)
    assert own["error"]["code"] == "forbidden"
    wrong = call(st, "review-add", {"projectId": pid, "taskId": t, "verdict": "approved"}, who={"appId": "app1", "actorId": other["id"]})
    assert wrong["error"]["code"] == "forbidden"
    rej = call(st, "review-add", {"projectId": pid, "taskId": t, "verdict": "rejected", "notes": "fear contradicts pitch"}, who={"appId": "app1", "actorId": lead["id"]})
    assert rej["data"]["reviewStatus"] == "rejected"
    ok = call(st, "review-add", {"projectId": pid, "taskId": t, "verdict": "approved"})
    assert ok["data"]["reviewStatus"] == "approved"
    assert [a["taskId"] for a in call(st, "artifact-list", {"projectId": pid, "approvedOnly": True})["data"]["artifacts"]] == [t]


def test_virtual_actor_limits_on_tasks(st):
    d, pid = project(st)
    spec, other = specialist(d), specialist(d, "Plot")
    mine = call(st, "task-add", {"projectId": pid, "record": {"title": "Mine", "assignee_id": spec["id"]}})["data"]["task"]["id"]
    theirs = call(st, "task-add", {"projectId": pid, "record": {"title": "Theirs", "assignee_id": other["id"]}})["data"]["task"]["id"]
    me = {"appId": "app1", "actorId": spec["id"]}
    assert call(st, "task-update", {"projectId": pid, "taskId": mine, "record": {"status": "doing", "attempts": "1"}}, who=me)["ok"]
    assert call(st, "task-update", {"projectId": pid, "taskId": theirs, "record": {"status": "doing"}}, who=me)["error"]["code"] == "forbidden"
    assert call(st, "task-update", {"projectId": pid, "taskId": mine, "record": {"title": "Renamed"}}, who=me)["error"]["code"] == "forbidden"
    assert call(st, "task-add", {"projectId": pid, "record": {"title": "x"}}, who=me)["error"]["code"] == "project_forbidden"
    assert call(st, "sprint-create", {"projectId": pid, "name": "S", "start": "2026-01-01", "end": "2026-01-14", "goal": "g"}, who=me)["error"]["code"] == "project_forbidden"


def test_work_log_is_append_only(st):
    d, pid = project(st)
    spec = specialist(d)
    t = call(st, "task-add", {"projectId": pid, "record": {"title": "T", "assignee_id": spec["id"]}})["data"]["task"]["id"]
    me = {"appId": "app1", "actorId": spec["id"]}
    a = call(st, "worklog-add", {"projectId": pid, "taskId": t, "runtime": "lmstudio", "model": "qwen", "outcome": "needs_fix", "summary": "drafted frame", "outputRef": "a.md", "durationS": "30", "tokens": "900"}, who=me)["data"]["entry"]
    b = call(st, "worklog-add", {"projectId": pid, "taskId": t, "runtime": "claude", "model": "opus", "outcome": "success", "summary": "fixed it", "harnessRef": "session-7", "retries": "1"}, who=me)["data"]["entry"]
    assert a["employee_id"] == spec["id"] and a["id"] != b["id"]
    assert [e["id"] for e in call(st, "worklog-list", {"projectId": pid, "taskId": t})["data"]["entries"]] == [a["id"], b["id"]]
    for cmd in ("worklog-update", "worklog-delete"):
        assert call(st, cmd, {"projectId": pid, "id": a["id"]})["error"]["code"] == "validation_failed"
    assert not call(st, "worklog-add", {"projectId": pid, "taskId": t, "runtime": "gpt", "outcome": "success"}, who=me)["ok"]
    assert not call(st, "worklog-add", {"projectId": pid, "taskId": t, "runtime": "claude"}, who=me)["ok"]  # an entry says how it ended
    assert (a["attempt"], b["attempt"]) == ("1", "2")
    row = next(x for x in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if x["id"] == t)
    assert (row["runtime"], row["model"], row["attempts"]) == ("claude", "opus", "2")  # the backlog shows who worked last
    rep = {(g["runtime"], g["model"]): g for g in call(st, "worklog-report", {"projectId": pid})["data"]["groups"]}
    assert rep[("lmstudio", "qwen")]["tokens"] == 900 and rep[("claude", "opus")]["outcomes"] == {"success": 1} and rep[("claude", "opus")]["retries"] == 1


def test_company_project_rules_apply_in_studio(st):
    d, pid = project(st)
    base = {"projectId": pid, "start": "2026-01-01", "end": "2026-01-14", "goal": "g"}
    s1 = call(st, "sprint-create", {**base, "name": "S1"})["data"]["sprint"]["id"]
    s2 = call(st, "sprint-create", {**base, "name": "S2"})["data"]["sprint"]["id"]
    assert call(st, "sprint-start", {"projectId": pid, "sprintId": s1})["ok"]
    assert call(st, "sprint-start", {"projectId": pid, "sprintId": s2})["error"]["code"] == "sprint_conflict"
    assert call(st, "project-update", {"projectId": pid, "status": "inactive", "reason": "on_hold"})["ok"]
    assert call(st, "task-add", {"projectId": pid, "record": {"title": "x"}})["error"]["code"] == "project_inactive"


def test_project_rows_stay_in_the_studio_database_and_survive_a_reopen(st):
    d, pid = project(st)
    call(st, "task-add", {"projectId": pid, "record": {"title": "Pitch check"}})
    out = call(st, "project-sync", {"projectId": pid})["data"]
    assert out["skipped"] and not out["errors"]
    import sqlite3
    again = sqlite3.connect(st.studio / "riddhi.sqlite")
    assert again.execute("SELECT COUNT(*) FROM project_rows WHERE project_id=? AND tab='Backlog'", (pid,)).fetchone()[0] == 1


def test_cache_clear_keeps_studio_rows(st):
    d, pid = project(st)
    call(st, "task-add", {"projectId": pid, "record": {"title": "Unpushed"}})
    st.settings.set("spreadsheet_id", "sheet")
    st.sheets.google.offline = False
    st.call("sync", "clear")
    st.call("sync", "run")  # the company data is rebuilt from the sheet; the studio's rows were never dropped
    st._db.execute("UPDATE c_apps SET name = 'KathaSutra' WHERE id = 'app1'")
    st._db.commit()
    assert [t["title"] for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"]] == ["Unpushed"]


def test_artifact_versions_with_reasons(st):
    d, pid = project(st)
    spec = specialist(d)
    t = call(st, "task-add", {"projectId": pid, "record": {"title": "T", "assignee_id": spec["id"]}})["data"]["task"]["id"]
    save = lambda c, why, **kw: call(st, "artifact-save", {"projectId": pid, "path": "character/motivation.md", "content": c, "reason": why, **kw})  # noqa: E731
    assert save("v1", "first draft")["data"]["version"] == 1
    assert save("v2", "protagonist fear aligned to pitch")["data"]["version"] == 2
    assert save("v2", "no change")["data"]["version"] == 2  # identical content makes no commit
    hist = call(st, "artifact-history", {"projectId": pid, "path": "character/motivation.md"})["data"]["versions"]
    assert [v["reason"] for v in hist] == ["protagonist fear aligned to pitch", "first draft"]
    assert call(st, "artifact-read", {"projectId": pid, "path": "character/motivation.md", "version": 1})["data"]["content"] == "v1"
    assert call(st, "artifact-read", {"projectId": pid, "path": "character/motivation.md"})["data"]["content"] == "v2"
    assert save("v3", "")["error"]["code"] == "validation_failed"
    esc = call(st, "artifact-save", {"projectId": pid, "path": "../../escape.md", "content": "x", "reason": "r"})
    assert esc["error"]["code"] == "validation_failed"
    me = {"appId": "app1", "actorId": spec["id"]}
    assert call(st, "artifact-save", {"projectId": pid, "path": "mine.md", "content": "m", "reason": "r", "taskId": t}, who=me)["ok"]
    assert call(st, "artifact-save", {"projectId": pid, "path": "x.md", "content": "m", "reason": "r"}, who=me)["error"]["code"] in ("invalid_request", "not_found", "forbidden")


def test_artifacts_are_rows_of_the_studio_database_not_files(st):
    d, pid = project(st)
    call(st, "artifact-save", {"projectId": pid, "path": "a.md", "content": "x", "reason": "r"})
    assert sdb(st).execute("SELECT COUNT(*) FROM artifact_versions WHERE project_id=?", (pid,)).fetchone()[0] == 1
    assert not (st.studio / "projects" / pid / "artifacts").exists()


def fixture_repo(root: Path) -> Path:
    def w(rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, "utf-8")
    w("data/kit/agent/skills/story/plot-manager.md", "---\nname: story-plot-manager\ndescription: Run the plot step.\narea: story\nstep: plot-manager\ntools: [stepContext, draftAdd]\n---\n\n## Persona\n\n- **Role.** Step manager.\n- **Goal.** A plot the owner can approve.\n- **Backstory.** Ran a story room.\n")
    w("data/crews/short_film/story/plot/feedback/agents/01_crime_agent.yaml", 'agent:\n  role: "Crime Plausibility Editor"\n  goal: "Fix the crime section minimally."\n  backstory: "Edits crime plots."\n  skills: ["json-only-output", "minimal-fix"]\n')
    w("data/crews/short_film/story/plot/feedback/tasks/01_crime_task.yaml", 'task:\n  name: "Improve Crime"\n  description: "Improve the crime section."\n  expected_output: "One JSON object."\n')
    w("data/crews/short_film/story/plot/feedback/skills/json-only-output/json-only-output/SKILL.md", "---\nname: json-only-output\ndescription: Output JSON only.\n---\nbody\n")
    w("data/crews/short_film/story/idea/feedback/skills/json-only-output/json-only-output/SKILL.md", "---\nname: json-only-output\ndescription: Output JSON only.\n---\nbody\n")
    w("data/crews/short_film/story/plot/feedback/skills/minimal-fix/minimal-fix/SKILL.md", "---\nname: minimal-fix\ndescription: Smallest change.\n---\nbody\n")
    w("skills/openspec-propose/SKILL.md", "---\nname: openspec-propose\ndescription: Propose a change.\n---\nbody\n")
    w("data/kit/genres/psychological-thriller/pack.yaml", "id: psychological-thriller\nlabel: Psychological thriller\n")
    w("data/crews/short_film/judges/idea/novelty.json", json.dumps({"name": "novelty_hook", "description": "Is the hook new?"}))
    w(".agents/skills/openspec-propose/SKILL.md", "---\nname: openspec-propose\n---\nmirror\n")  # a mirrored copy: ignored
    w("skills/openspec-propose/agents/openai.yaml", "interface:\n  display_name: Propose\n")  # a skill's interface file: not a crew agent
    w("node_modules/x/SKILL.md", "---\nname: ignored\n---\n")
    return root


def tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        h.update(p.relative_to(root).as_posix().encode())
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


def inventory(st, repo, app="kathasutra"):
    return call(st, "port-inventory", {"app": app, "repoPath": str(repo)})


def dispose(st, name_part, **cols):
    """Set a disposition on the port_map row whose source contains name_part (the owner does this in the workbook)."""
    from chakra_backend import writes
    content = st.registry.get("port_map")
    for r in dbm_rows(st):
        if name_part in r["source"]:
            writes.store(dataclasses.replace(st.ctx(), db=sdb(st)), content, {**r, **cols})


def dbm_rows(st):
    from chakra_backend import db as dbm
    return dbm.effective_rows(sdb(st), st.registry.get("port_map"))


def full_mapping(st):
    dispose(st, "plot-manager.md", disposition="role", target="section=Plot;department=Plot;level=lead")
    dispose(st, "01_crime_agent", disposition="role", target="section=Plot;department=Plot;level=specialist")
    role_id = next(r["id"] for r in dbm_rows(st) if "01_crime_agent" in r["source"])
    dispose(st, "01_crime_task", disposition="task-of", target=role_id)
    dispose(st, "plot/feedback/skills/json-only-output", disposition="shared-skill")
    dispose(st, "idea/feedback/skills/json-only-output", disposition="shared-skill")
    dispose(st, "minimal-fix", disposition="shared-skill")
    dispose(st, "openspec-propose", disposition="dev-tooling")
    dispose(st, "pack.yaml", disposition="genre-pack")
    dispose(st, "novelty.json", disposition="discard", reason="replaced by a rubric on the lead")


def test_inventory_is_read_only_and_ignores_mirrors(st, tmp_path):
    repo = fixture_repo(tmp_path / "repo")
    before = tree_hash(repo)
    out = inventory(st, repo)["data"]
    assert tree_hash(repo) == before
    kinds = sorted(a["kind"] for a in out["assets"])
    assert kinds == ["agent-skill", "crew-agent", "crew-skill", "crew-skill", "crew-skill", "crew-task", "genre-pack", "judge-rubric", "skill"]
    assert out["total"] == 9 and out["added"] == 9
    assert next(a for a in out["assets"] if a["kind"] == "crew-agent")["name"] == "Crime Plausibility Editor"
    assert inventory(st, repo)["data"]["added"] == 0  # a second run adds nothing
    bad = inventory(st, tmp_path / "missing")
    assert bad["error"]["code"] == "not_found"


def test_incomplete_mapping_is_refused(st, tmp_path):
    repo = fixture_repo(tmp_path / "repo")
    inventory(st, repo)
    out = call(st, "port-validate", {"app": "kathasutra"})["data"]
    assert not out["complete"] and len(out["missing"]) == 9
    bad = call(st, "port-apply", {"app": "kathasutra"})
    assert not bad["ok"] and "no disposition" in bad["error"]["message"]
    dispose(st, "novelty.json", disposition="discard")
    assert any(m["problem"] == "discard needs a reason" for m in call(st, "port-validate", {"app": "kathasutra"})["data"]["missing"])
    assert call(st, "template-list")["data"]["items"] == []  # nothing was created


def test_apply_ports_roles_tasks_skills_and_is_idempotent(st, tmp_path):
    repo = fixture_repo(tmp_path / "repo")
    before = tree_hash(repo)
    inventory(st, repo)
    full_mapping(st)
    assert call(st, "port-validate", {"app": "kathasutra"})["data"]["complete"]
    out = call(st, "port-apply", {"app": "kathasutra", "repoPath": str(repo)})["data"]
    assert (out["roles"], out["tasktemplates"], out["skills"], out["genres"], out["discarded"], out["leftInPlace"]) == (2, 1, 2, 1, 1, 1)
    roles = {r["name"]: r for r in call(st, "template-list")["data"]["items"]}
    editor = roles["Crime Plausibility Editor"]
    assert editor["goal_template"] == "Fix the crime section minimally." and editor["level"] == "specialist" and editor["source"].endswith("01_crime_agent.yaml")
    skills = {s["name"]: s["id"] for s in call(st, "skill-list")["data"]["items"]}
    assert set(skills) == {"json-only-output", "minimal-fix"}  # one registration per skill, shared
    assert editor["skill_ids"].split(";") == [skills["json-only-output"], skills["minimal-fix"]]
    task = call(st, "tasktemplate-list")["data"]["items"][0]
    assert task["role_template_id"] == editor["id"] and task["needs_decomposition"] == "TRUE" and task["output_schema"] == "One JSON object."
    assert roles["story-plot-manager"]["goal_template"] == "A plot the owner can approve."
    assert call(st, "port-apply", {"app": "kathasutra", "repoPath": str(repo)})["data"]["changed"] == 0
    assert tree_hash(repo) == before  # the source repository is untouched


def test_report_lists_every_asset_once(st, tmp_path):
    repo = fixture_repo(tmp_path / "repo")
    inventory(st, repo)
    full_mapping(st)
    call(st, "port-apply", {"app": "kathasutra", "repoPath": str(repo)})
    rep = call(st, "port-report", {"app": "kathasutra"})["data"]
    assert rep["assets"] == 9 and vfs.exists(dataclasses.replace(st.ctx(), db=sdb(st)), rep["path"])
    for r in dbm_rows(st):
        assert rep["text"].count(f"`{r['source']}`") == 1
    assert "left in place" in rep["text"] and "replaced by a rubric" in rep["text"]
    assert call(st, "port-report", {"app": "vani"}, who={})["error"]["code"] == "not_found"


def test_apply_failure_midway_creates_nothing(st, tmp_path, monkeypatch):
    repo = fixture_repo(tmp_path / "repo")
    inventory(st, repo)
    full_mapping(st)
    from chakra_backend import porting
    real = porting.studio._store_no_commit
    n = {"c": 0}

    def flaky(ctx, content, rec):
        n["c"] += 1
        if n["c"] == 4:
            raise RuntimeError("boom")
        return real(ctx, content, rec)

    monkeypatch.setattr(porting.studio, "_store_no_commit", flaky)
    out = st.call("studio", "port-apply", {**OWNER, "app": "kathasutra"})
    assert not out["ok"] and out["error"]["code"] == "internal"
    monkeypatch.setattr(porting.studio, "_store_no_commit", real)
    assert call(st, "template-list")["data"]["items"] == [] and call(st, "skill-list")["data"]["items"] == []


# ---- location and network
def test_studio_follows_the_app_registry_data_folder(st, tmp_path):
    moved = tmp_path / "karma-data"
    st._db.execute("INSERT INTO data_root (id, path) VALUES (1, ?)", (str(moved),))
    st._db.commit()
    make(st)
    assert (moved / "riddhi" / "riddhi.sqlite").is_file() and not (tmp_path / "riddhi" / "riddhi.sqlite").exists()
    assert call(st, "status")["data"]["folder"] == str(moved / "riddhi")


def test_studio_commands_make_no_network_call(st, monkeypatch):
    import socket

    def no_network(*_a, **_k):
        raise AssertionError("network used")

    monkeypatch.setattr(socket, "getaddrinfo", no_network)  # any outbound connection resolves a host first
    monkeypatch.setattr(socket, "create_connection", no_network)
    d, pid = project(st)
    call(st, "task-add", {"projectId": pid, "record": {"title": "x"}})
    assert call(st, "sync")["ok"] and call(st, "project-sync", {"projectId": pid})["ok"] and call(st, "status")["ok"]


def test_genre_onboard_builds_a_division_with_its_own_people(st):
    make(st)  # one division already, for the first genre
    roles = call(st, "template-list")["data"]["items"]
    out = call(st, "genre-onboard", {"app": "kathasutra", "name": "Romance", "section": roles[0]["section"]})["data"]
    again = call(st, "genre-onboard", {"app": "kathasutra", "name": "romance", "divisionName": "Romance 2", "section": roles[0]["section"]})["data"]
    packs = call(st, "genre-list")["data"]["items"]
    assert len([p for p in packs if p["name"].lower() == "romance"]) == 1 and again["genrePackId"] == out["genrePackId"]
    names = [e["name"] for d in (out, again) for e in d["employees"]]
    first = [e["name"] for e in call(st, "employee-list")["data"]["items"]]
    assert len(set(first)) == len(first) and len(names) == len(set(names))  # nobody shared between divisions


# ---- workflows
def test_workflow_editor_preserves_questionnaire_and_output_template(st):
    role_id = role(st, "Writer", "lead")
    task = tpl(st, role_id)
    steps = [{"key": "write", "taskTemplateId": task, "sheet": "Review checklist", "template": "Report format"}]
    wf = call(st, "workflow-add", {"name": "Template round trip", "app": "kathasutra", "steps": steps})["data"]["workflow"]["id"]
    shown = call(st, "workflow-get", {"workflowId": wf})["data"]["steps"][0]
    assert (shown["sheet"], shown["template"]) == ("Review checklist", "Report format")
    edited = {"key": shown["key"], "taskTemplateId": shown["taskTemplateId"], "dependsOn": shown["dependsOn"],
              "sheet": shown["sheet"], "template": shown["template"]}
    assert call(st, "workflow-update", {"workflowId": wf, "steps": [edited]})["ok"]
    again = call(st, "workflow-get", {"workflowId": wf})["data"]["steps"][0]
    assert (again["sheet"], again["template"]) == ("Review checklist", "Report format")


def test_project_start_builds_ordered_assigned_tasks_and_a_running_sprint(st):
    d = make(st)["data"]
    div = d["divisionId"]
    emps = {e["role_template_id"]: e for e in d["employees"]}
    tts = []
    for role in list(emps)[:3]:
        tts.append(call(st, "tasktemplate-add", {"roleTemplateId": role, "title": f"Step for {role}", "objective": "o", "runtimes": "claude;lmstudio"})["data"]["task_template"]["id"])
    steps = [{"key": "a", "taskTemplateId": tts[0]}, {"key": "b", "taskTemplateId": tts[1], "dependsOn": ["a"]}, {"key": "c", "taskTemplateId": tts[2], "dependsOn": ["a", "b"]}]
    assert not call(st, "workflow-add", {"name": "bad", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tts[0], "dependsOn": ["z"]}]})["ok"]
    wf = call(st, "workflow-add", {"name": "Write it", "app": "kathasutra", "steps": steps})["data"]["workflow"]["id"]
    listed = next(w for w in call(st, "workflow-list", {"app": "kathasutra"})["data"]["items"] if w["id"] == wf)["steps"]
    assert [(s["key"], s["title"], s["roleTemplateId"]) for s in listed] == [("a", f"Step for {list(emps)[0]}", list(emps)[0]), ("b", f"Step for {list(emps)[1]}", list(emps)[1]), ("c", f"Step for {list(emps)[2]}", list(emps)[2])] and all(s["role"] for s in listed)
    out = call(st, "project-start", {"divisionId": div, "workflowId": wf, "name": "Story one", "inputs": {"story": "A short story."}})["data"]
    tasks = {t["id"]: t for t in call(st, "task-list", {"projectId": out["projectId"], "scope": "all"})["data"]["tasks"]}
    a, b, c = (tasks[out["tasks"][k]] for k in "abc")
    assert [a["assignee_id"], b["assignee_id"], c["assignee_id"]] == [emps[r]["id"] for r in list(emps)[:3]]
    assert all(any(tasks[d]["kind"] == "plan_approval" for d in t["depends_on"].split(";")) for t in (a, b, c))  # no work before its team agreed
    assert _work_deps(tasks, a) == [] and _work_deps(tasks, b) == [a["id"]] and _work_deps(tasks, c) == [a["id"], b["id"]] and "A short story." in a["inputs"] and "A short story." not in b["inputs"]  # only the first step carries the project input; later steps get the earlier steps' work
    assert all(t["sprint_id"] == out["sprintId"] for t in tasks.values())
    assert call(st, "sprint-list", {"projectId": out["projectId"]})["data"]["sprints"][0]["status"] == "active"
    assert call(st, "project-start", {"divisionId": div, "workflowId": wf, "name": "Story one"})["ok"] is False  # the name is taken


# ---- task brief and the LM Studio runner
import threading  # noqa: E402
from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: E402


class FakeLmStudio:
    """A local HTTP server speaking LM Studio's chat API: replies come from a queue, requests are kept."""

    def __init__(self):
        self.replies, self.requests, self.finishes = [], [], []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                text = outer.replies.pop(0) if outer.replies else "{}"
                model, finish = body["model"] + "-q4", outer.finishes.pop(0) if outer.finishes else "stop"
                if body.get("stream"):  # the runner streams: server-sent chunks, the last one with the usage
                    sse = lambda o: b"data: " + json.dumps(o).encode() + b"\n\n"  # noqa: E731
                    data = (sse({"model": model, "choices": [{"delta": {"content": text}, "finish_reason": None}]}) + sse({"model": model, "choices": [{"delta": {}, "finish_reason": finish}]})
                            + sse({"model": model, "choices": [], "usage": {"total_tokens": 100}}) + b"data: [DONE]\n\n")
                else:
                    data = json.dumps({"model": model, "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}], "usage": {"total_tokens": 100}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def lm(monkeypatch):
    f = FakeLmStudio()
    monkeypatch.setenv("CHAKRA_LMSTUDIO_URL", f.url)
    monkeypatch.setenv("CHAKRA_LMSTUDIO_MODEL", "qwen")
    yield f
    f.close()


def work(st, schema='{"type":"object","required":["title","beats"]}', **tkw):
    """A division whose specialist has a skill and a genre rules file, and one task from a template."""
    d = make(st)["data"]
    ctx, content = dataclasses.replace(st.ctx(), db=sdb(st)), st.registry.get("skills")
    sk = {c: "" for c in content.columns} | {"id": "SK001", "name": "five-point-beats", "status": "active"}
    from chakra_backend import studio as stu
    stu._store_no_commit(ctx, content, sk)
    ctx.db.commit()
    vfs.write(ctx, "skills/SK001.md", "Write five beats.")
    pack_id = call(st, "division-show", {"divisionId": d["divisionId"]})["data"]["division"]["genre_pack_id"]
    vfs.write(ctx, f"genres/{pack_id}/rules.md", "Pressure on perception.")
    spec = specialist(d, "Plot")
    t = tpl(st, spec["role_template_id"], outputSchema=schema, skillIds="SK001", **tkw)
    pid = call(st, "project-create", {"name": "Run", "divisionId": d["divisionId"]})["data"]["projectId"]
    task = call(st, "task-add", {"projectId": pid, "fromTemplateId": t, "record": {"assignee_id": spec["id"]}})["data"]["task"]
    return d, pid, task, spec


def test_brief_holds_persona_rules_skills_and_task(st):
    d, pid, task, spec = work(st)
    b = call(st, "task-brief", {"projectId": pid, "taskId": task["id"]})["data"]
    assert spec["name"] in b["system"] and "Pressure on perception." in b["system"] and "Write five beats." in b["system"] and "Psychological thriller" in b["system"]
    assert "Define motivation" in b["user"] and "# Output format" in b["user"] and b["schema"].startswith("{")
    assert [s["name"] for s in b["skills"]] == ["five-point-beats"] and b["warnings"] == []
    assert b == call(st, "task-brief", {"projectId": pid, "taskId": task["id"]})["data"]  # the same brief, the same version
    tiny = call(st, "task-brief", {"projectId": pid, "taskId": task["id"], "contextTokens": 6050})
    assert not tiny["ok"] and "split it" in tiny["error"]["message"]


def test_brief_fills_placeholders_and_includes_earlier_work(st, lm):
    d, pid, task, spec = work(st)
    other = call(st, "task-add", {"projectId": pid, "record": {"title": "Second", "assignee_id": spec["id"], "objective": "Use {context_text}", "depends_on": [task["id"]]}})["data"]["task"]
    miss = call(st, "task-brief", {"projectId": pid, "taskId": other["id"]})["data"]
    assert any("context_text" in w for w in miss["warnings"]) and any("has no output yet" in w for w in miss["warnings"])
    lm.replies = ['{"title": "T", "beats": []}']
    call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    b = call(st, "task-brief", {"projectId": pid, "taskId": other["id"], "variables": {"context_text": "THE STORY"}})["data"]
    assert "Use THE STORY" in b["user"] and '"beats"' in b["user"] and b["warnings"] == []


def test_run_success_saves_artifact_logs_and_awaits_review(st, lm):
    d, pid, task, spec = work(st)
    lm.replies = ['{"title": "T", "beats": [1]}']
    _r = call(st, "task-run", {"projectId": pid, "taskId": task["id"]}); assert _r["ok"], _r
    out = _r["data"]
    assert (out["outcome"], out["status"], out["attempts"], out["model"]) == ("success", "done", 1, "qwen-q4")
    req = lm.requests[0]
    assert req["model"] == "qwen" and req["messages"][0]["role"] == "system" and req["response_format"]["json_schema"]["schema"]["required"] == ["title", "beats", "promptNotes"]
    row = next(t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if t["id"] == task["id"])
    assert (row["status"], row["review_status"], row["runtime"], row["attempts"]) == ("done", "pending", "lmstudio", "1")
    log = call(st, "worklog-list", {"projectId": pid})["data"]["entries"][0]
    assert (log["employee_id"], log["runtime"], log["outcome"], log["tokens"], log["input_versions"]) == (spec["id"], "lmstudio", "success", "100", out["promptVersion"])
    assert call(st, "artifact-read", {"projectId": pid, "path": out["outputRef"]})["data"]["content"] == '{"title": "T", "beats": [1]}'


def test_run_retries_with_findings_and_keeps_every_version(st, lm):
    d, pid, task, spec = work(st)
    lm.replies = ["not json at all", '{"title": "T"}', '{"title": "T", "beats": []}']
    out = call(st, "task-run", {"projectId": pid, "taskId": task["id"]})["data"]
    assert (out["outcome"], out["attempts"]) == ("success", 3)
    assert "not valid JSON" in lm.requests[1]["messages"][-1]["content"] and "missing key 'beats'" in lm.requests[2]["messages"][-1]["content"]
    assert len(call(st, "artifact-history", {"projectId": pid, "path": out["outputRef"]})["data"]["versions"]) == 3
    assert call(st, "worklog-list", {"projectId": pid})["data"]["entries"][0]["retries"] == "2"


def test_run_that_never_passes_is_blocked_for_a_person_or_another_harness(st, lm):
    d, pid, task, spec = work(st, retryMax="1")
    lm.replies = ["nope", "still nope"]
    out = call(st, "task-run", {"projectId": pid, "taskId": task["id"]})["data"]
    assert (out["outcome"], out["status"], out["attempts"]) == ("needs_fix", "blocked", 2)
    log = call(st, "worklog-list", {"projectId": pid})["data"]["entries"][0]
    assert log["outcome"] == "needs_fix" and "not valid JSON" in log["validation"]


def test_run_when_lm_studio_is_down_logs_and_returns_the_task(st, monkeypatch):
    d, pid, task, spec = work(st)
    monkeypatch.setenv("CHAKRA_LMSTUDIO_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("CHAKRA_LMSTUDIO_MODEL", "qwen")
    out = call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    assert not out["ok"] and "cannot reach the local model server" in out["error"]["message"]
    row = next(t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if t["id"] == task["id"])
    assert row["status"] == "blocked" and row["blocker_kind"] == "ai_unavailable"  # a failed model run blocks the task; the next run tries again
    assert call(st, "worklog-list", {"projectId": pid})["data"]["entries"][0]["outcome"] == "failed"


def test_run_refuses_a_task_not_meant_for_lm_studio_or_without_a_model(st, lm, monkeypatch):
    d, pid, task, spec = work(st, runtimes="claude")
    assert "may only run on claude" in call(st, "task-run", {"projectId": pid, "taskId": task["id"]})["error"]["message"]
    monkeypatch.delenv("CHAKRA_LMSTUDIO_MODEL")
    t2 = call(st, "task-add", {"projectId": pid, "record": {"title": "Free", "assignee_id": spec["id"]}})["data"]["task"]
    assert "no model" in call(st, "task-run", {"projectId": pid, "taskId": t2["id"]})["error"]["message"]
    lm.replies = ["a free-text answer"]
    assert call(st, "task-run", {"projectId": pid, "taskId": t2["id"], "model": "gemma"})["data"]["outputRef"].endswith(".md")  # no schema: plain text
    assert lm.requests[-1]["model"] == "gemma" and "response_format" not in lm.requests[-1]


# ---- each app owns its studio
def test_an_app_sees_and_changes_only_its_own_studio(st):
    d, pid = project(st)  # KathaSutra's division and project
    narada = {"appId": "app2", "actorId": "e1"}
    assert call(st, "division-list", who=narada)["data"]["items"] == []
    assert call(st, "template-list", who=narada)["data"]["items"] == []
    assert call(st, "employee-list", who=narada)["data"]["items"] == []
    assert call(st, "project-list", who=narada)["data"]["projects"] == []
    assert call(st, "project-show", {"projectId": pid}, who=narada)["error"]["code"] == "not_found"
    assert call(st, "task-add", {"projectId": pid, "record": {"title": "x"}}, who=narada)["error"]["code"] == "not_found"
    assert call(st, "division-show", {"divisionId": d["divisionId"]}, who=narada)["error"]["code"] == "not_found"
    # its own work is stamped with its own app, and it cannot name another app's
    mine = call(st, "template-add", {"name": "Market Lead", "section": "Market", "department": "Market", "level": "lead"}, who=narada)["data"]["role_template"]
    assert mine["app"] == "naradasutra"
    assert call(st, "template-add", {"name": "Spy", "app": "kathasutra", "section": "s", "department": "d", "level": "lead"}, who=narada)["error"]["code"] == "forbidden"
    assert [r["name"] for r in call(st, "template-list", who=narada)["data"]["items"]] == ["Market Lead"]
    assert "Market Lead" not in [r["name"] for r in call(st, "template-list")["data"]["items"]]  # KathaSutra does not see it
    assert "Market Lead" in [r["name"] for r in call(st, "template-list", who={})["data"]["items"]]  # the CLI on this machine sees every app


class FakeComfy:
    """A local HTTP server speaking the ComfyUI calls the portrait maker uses."""

    def __init__(self):
        self.graphs = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def _send(self, data: bytes):
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.startswith("/object_info"):
                    self._send(json.dumps({"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["other.safetensors", "juggernautXL_ragnarok.safetensors"]]}}}}).encode())
                elif self.path.startswith("/history/"):
                    self._send(json.dumps({"p1": {"outputs": {"8": {"images": [{"filename": "x.png", "subfolder": "", "type": "output"}]}}}}).encode())
                else:
                    self._send(b"\x89PNG-fake")

            def do_POST(self):
                outer.graphs.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["prompt"])
                self._send(b'{"prompt_id": "p1"}')

            def log_message(self, *_a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def test_portraits_prompt_saved_picture_cached_and_profile_lists_tasks(st):
    d = make(st)["data"]
    emps = call(st, "division-show", {"divisionId": d["divisionId"]})["data"]["employees"]
    out = call(st, "portrait-prompts", {"divisionId": d["divisionId"]})["data"]["items"]
    assert len(out) == len(emps) and len({o["prompt"] for o in out}) > 1  # one prompt each, small changes between people
    # every prompt names a European hair colour and style, and both vary between people
    assert all(any(c in o["prompt"] for c in portraits.HAIR_COLORS) and any(s in o["prompt"] for s in portraits.HAIR_STYLES) for o in out)
    assert len({next(c for c in portraits.HAIR_COLORS if c in o["prompt"]) for o in out}) > 1
    assert call(st, "portrait-prompts", {"divisionId": d["divisionId"]})["data"]["items"] == out  # repeatable
    comfy = FakeComfy()
    try:
        who = emps[0]["id"]
        assert call(st, "portrait-status", {"baseUrl": comfy.url})["data"]["checkpoint"] == "juggernautXL_ragnarok.safetensors"
        assert call(st, "portrait-get", {"employeeId": who})["data"]["image"] == ""
        first = call(st, "portrait-generate", {"employeeId": who, "baseUrl": comfy.url})["data"]
        assert first["cached"] is False
        assert call(st, "portrait-get", {"employeeId": who})["data"]["image"].startswith("data:image/png;base64,")
        assert call(st, "portrait-generate", {"employeeId": who, "baseUrl": comfy.url})["data"]["cached"] is True
        assert len(comfy.graphs) == 1 and comfy.graphs[0]["2"]["inputs"]["text"] == out[0]["prompt"]
        call(st, "portrait-generate", {"employeeId": who, "baseUrl": comfy.url, "force": True})
        assert len(comfy.graphs) == 2
    finally:
        comfy.close()
    down = call(st, "portrait-status", {"baseUrl": "http://127.0.0.1:9"})["data"]
    assert down["reachable"] is False
    tid = call(st, "tasktemplate-add", {"roleTemplateId": emps[0]["role_template_id"], "title": "Name the motive", "inputSpec": "a scene", "outputSchema": "one line"})["data"]["task_template"]["id"]
    prof = call(st, "employee-get", {"employeeId": emps[0]["id"]})["data"]["employee"]
    assert [t["id"] for t in prof["tasks"]] == [tid] and prof["tasks"][0]["input_spec"] == "a scene" and prof["skills"] == []


def test_directors_and_section_head_are_shared_by_every_division(st):
    app_dir = role(st, "App Director", "director", "App")
    crea = role(st, "Creative Director", "director", "Creative", reportsToLevel="director")
    head = call(st, "template-add", {"name": "Plot Section Head", "app": "kathasutra", "section": "Plot", "department": "Plot", "level": "head", "reportsToLevel": "director"})["data"]["role_template"]["id"]
    bad = call(st, "division-create", {"name": "X", "app": "kathasutra", "genrePackId": pack(st), "roleTemplateIds": [*team(st), app_dir]})
    assert not bad["ok"] and "shared by every division" in bad["error"]["message"]
    first = make(st, "Thriller")["data"]  # a division made before the shared people exist
    made = call(st, "app-team-create", {"roleTemplateIds": [crea, head, app_dir]})["data"]["employees"]
    assert [e["level"] for e in made] == ["director", "director", "head"]  # the top director first
    top = made[0]
    assert top["reports_to"] == "" and all(e["reports_to"] == top["id"] for e in made[1:])
    assert call(st, "app-team-create", {"roleTemplateIds": [app_dir]})["data"]["employees"] == []  # one person per role
    shown = call(st, "division-show", {"divisionId": first["divisionId"]})["data"]
    owner = next(e for e in shown["employees"] if e["level"] == "owner")
    assert owner["reports_to"] == made[2]["id"]  # existing division owner now reports to the section head
    assert {e["level"] for e in shown["shared"]} == {"director", "head"} and len(shown["shared"]) == 3
    second = make(st, "Crime", ids=team(st), genre=pack(st, "Heist"))["data"]  # a later division: same shared people, own owner under the head
    assert next(e for e in call(st, "division-show", {"divisionId": second["divisionId"]})["data"]["employees"] if e["level"] == "owner")["reports_to"] == made[2]["id"]
    pid = call(st, "project-create", {"name": "With directors", "divisionId": first["divisionId"]})["data"]["projectId"]
    members = call(st, "project-show", {"projectId": pid})["data"]["members"]
    assert len(members) == 9 and {m["employeeId"] for m in members} >= {e["id"] for e in made}
    # a person of one division may report to a director
    emp = specialist(first)
    assert call(st, "employee-update", {"employeeId": emp["id"], "reportsTo": top["id"]})["ok"]


def test_skills_are_added_with_their_text_and_divisions_retire_with_their_people(st):
    s = call(st, "skill-add", {"name": "Review feedback", "description": "How to review", "text": "Say pass or rework.\nName the place."})["data"]["skill"]
    assert vfs.read(dataclasses.replace(st.ctx(), db=sdb(st)), f"skills/{s['id']}.md").startswith("Say pass or rework.")
    call(st, "skill-update", {"skillId": s["id"], "text": "New text."})
    assert vfs.read(dataclasses.replace(st.ctx(), db=sdb(st)), f"skills/{s['id']}.md") == "New text.\n"
    d = make(st)["data"]
    gone = call(st, "division-retire", {"divisionId": d["divisionId"]})["data"]["division"]
    assert gone["status"] == "retired" and all(e["status"] == "retired" for e in call(st, "employee-list", {"divisionId": d["divisionId"], "includeRetired": True})["data"]["items"])
    assert d["divisionId"] not in [x["id"] for x in call(st, "division-list")["data"]["items"] if x["status"] == "active"]


def test_profile_shows_responsibility_stages_and_genre_tasks(st):
    thriller, romance = pack(st), pack(st, "Romantic drama")
    ids = team(st)
    call(st, "template-update", {"id": ids[3], "responsibility": "Give every character a believable motive."})
    s1 = call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "position": 1, "name": "Pitch"})["data"]["stage"]["id"]
    s2 = call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "position": 2, "name": "Bible"})["data"]["stage"]["id"]
    call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "position": 3, "name": "Events"})
    add = lambda title, **kw: call(st, "tasktemplate-add", {"roleTemplateId": ids[3], "title": title, **kw})["data"]["task_template"]["id"]  # noqa: E731
    a, b = add("Name the motive", stage=[s2]), add("Plan the crime", stage=[s2], genres=[thriller])
    c = add("Plan the love story", stage=[s1, s2], genres=[romance])
    make(st, "Thriller", ids, thriller)
    emp = next(e for e in call(st, "employee-list")["data"]["items"] if e["role_template_id"] == ids[3])
    p = call(st, "employee-get", {"employeeId": emp["id"]})["data"]["employee"]
    assert p["responsibility"] == "Give every character a believable motive." and p["active"] is True
    assert [t["id"] for t in p["tasks"]] == [a, b] and c not in [t["id"] for t in p["tasks"]]  # the romance task is not shown to a thriller person
    assert [(s["name"], s["active"], s["tasks"]) for s in p["stages"]] == [("Pitch", False, 0), ("Bible", True, 2), ("Events", False, 0)]
    assert p["tasks"][0]["stages"] == [s2] and p["tasks"][0]["active"] is True


def test_name_list_refuses_special_characters(st):
    vfs.write(dataclasses.replace(st.ctx(), db=sdb(st)), "names.json", json.dumps({"first": ["Zoë", "Eva"], "last": ["O'Neil", "Black"]}))
    bad = make(st)
    assert not bad["ok"] and "no spaces or special characters" in bad["error"]["message"]


def test_division_grow_adds_missing_roles_for_the_genre_only(st):
    thriller, romance = pack(st), pack(st, "Romantic drama")
    ids = team(st)
    a, b = make(st, "Thriller", ids, thriller)["data"], make(st, "Romance", ids, romance)["data"]  # two more roles appear after both exist
    lead = role(st, "Setting Lead", "lead", "Setting")
    spec = role(st, "Location Specialist", "specialist", "Setting")
    heat = role(st, "Heat Specialist", "specialist", "Character", genres=[romance])
    out = call(st, "division-grow", {"divisionId": a["divisionId"]})["data"]["employees"]
    assert sorted(e["role_template_id"] for e in out) == sorted([lead, spec])
    boss = {e["role_template_id"]: e for e in out}
    assert boss[spec]["reports_to"] == boss[lead]["id"] and boss[lead]["level"] == "lead"
    out2 = call(st, "division-grow", {"divisionId": b["divisionId"]})["data"]["employees"]
    assert sorted(e["role_template_id"] for e in out2) == sorted([lead, spec, heat])
    assert call(st, "division-grow", {"divisionId": a["divisionId"]})["data"]["employees"] == []  # nothing left to add


def test_docs_are_okf_markdown_and_the_bundle_verifies(st, tmp_path):
    import subprocess, sys
    d = make(st)["data"]
    emp = d["employees"][3]  # a specialist
    skill = call(st, "skill-add", {"name": "Plot craft", "description": "How to plot.", "text": "Place each beat."})["data"]["skill"]["id"]
    call(st, "template-update", {"id": emp["role_template_id"], "responsibility": "Make motives believable.", "skillIds": [skill]})
    tid = call(st, "tasktemplate-add", {"roleTemplateId": emp["role_template_id"], "title": "Name the motive", "objective": "Find why.", "inputSpec": "a scene", "outputSchema": "one line"})["data"]["task_template"]["id"]
    md = call(st, "doc-get", {"kind": "employee", "id": emp["id"]})["data"]["markdown"]
    assert md.startswith("---\ntype: Employee\n") and "# Core responsibility\nMake motives believable." in md and "# Portrait prompt\n" in md
    assert f"[Name the motive](../tasks/{tid}.md)" in md and f"(../skills/{skill}.md)" in md
    task = call(st, "doc-get", {"kind": "task", "id": tid})["data"]["markdown"]
    assert "type: Task" in task and f"(../employees/{emp['id']}.md)" in task and "# Input\na scene" in task and "# Expected output\none line" in task
    assert "type: Skill" in call(st, "doc-get", {"kind": "skill", "id": skill})["data"]["markdown"]
    assert call(st, "doc-get", {"kind": "pet", "id": "x"})["ok"] is False
    out = call(st, "docs-export", {"app": "kathasutra"})["data"]
    assert out["employees"] == len(d["employees"]) and out["tasks"] >= 1 and out["skills"] >= 1
    r = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[2] / "scripts" / "verify_knowledge.py"), out["folder"]], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_project_memory_is_appended_and_workflow_show_lists_steps(st):
    d = make(st)["data"]
    emps = {e["role_template_id"]: e for e in d["employees"]}
    rids = list(emps)[:2]
    stage = call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "position": 1, "name": "Pitch"})["data"]["stage"]["id"]
    tts = [call(st, "tasktemplate-add", {"roleTemplateId": r, "title": f"Step {i}", "objective": "o", "inputSpec": "in", "outputSchema": "out", "stage": [stage]})["data"]["task_template"]["id"] for i, r in enumerate(rids)]
    wf = call(st, "workflow-add", {"name": "Flow", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tts[0]}, {"key": "b", "taskTemplateId": tts[1], "dependsOn": ["a"], "stage": stage}]})["data"]["workflow"]["id"]
    shown = call(st, "workflow-show", {"workflowId": wf, "divisionId": d["divisionId"]})["data"]
    assert [(s["order"], s["key"], s["stage"], s["who"]["id"], s["input"], s["output"], s["dependsOn"]) for s in shown["steps"]] == [
        (1, "a", "Pitch", emps[rids[0]]["id"], "in", "out", []), (2, "b", "Pitch", emps[rids[1]]["id"], "in", "out", ["a"])]
    assert [s["name"] for s in shown["stages"]] == ["Pitch"]
    pid = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "P"})["data"]["projectId"]
    assert {t["stage"] for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"]} == {stage}  # steps and team plans keep the stage
    assert call(st, "memory-get", {"projectId": pid})["data"]["content"] == ""
    call(st, "memory-add", {"projectId": pid, "text": "The lead is a nurse.", "by": "Eva Black"})
    call(st, "memory-add", {"projectId": pid, "text": "No guns."})
    mem = call(st, "memory-get", {"projectId": pid})["data"]["content"]
    assert mem.startswith("# Project memory") and "Eva Black: The lead is a nurse." in mem and mem.rstrip().endswith("No guns.")
    first = call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"][0]
    assert "# Project memory" in call(st, "task-brief", {"projectId": pid, "taskId": first["id"]})["data"]["user"]
    ctx = dataclasses.replace(st.ctx(), db=sdb(st))
    for p in (r["id"] for r in call(st, "genre-list", {})["data"]["items"]):
        vfs.write(ctx, f"genres/{p}/Plot/Pitch.md", "STAGE DIRECTION")
        vfs.write(ctx, f"genres/{p}/Plot/Pitch.qa.md", "CHECKER RUBRIC")
    system = call(st, "task-brief", {"projectId": pid, "taskId": first["id"]})["data"]["system"]
    assert "STAGE DIRECTION" in system and "CHECKER RUBRIC" not in system  # the rubric is for QA tasks only


def test_every_run_is_logged_with_its_prompt_attempts_and_cut_off_answers(st, lm):
    d, pid, task, spec = work(st)
    lm.replies = ['{"title": "T"', '{"title": "T", "beats": []}']
    lm.finishes = ["length", "stop"]  # the first answer ran out of tokens
    out = call(st, "task-run", {"projectId": pid, "taskId": task["id"]})["data"]
    runs = call(st, "run-list", {"projectId": pid})["data"]["runs"]
    assert [(r["id"], r["outcome"], r["attempts"], r["cutOff"], r["employee"]["id"]) for r in runs] == [(out["runId"], "success", 2, True, spec["id"])]
    run = call(st, "run-get", {"projectId": pid, "runId": out["runId"]})["data"]["run"]
    assert run["system"] and run["user"] and run["model"] and run["endpoint"] and [s[0] for s in run["sections"]["user"]][0] == "The task" and run["sections"]["system"][0][0] == "The employee and the rules"
    a1, a2 = run["attempts"]
    assert a1["finishReason"] == "length" and a1["cutOff"] and any("cut off" in f for f in a1["findings"]) and a1["usage"]["total"] == 100
    assert a2["finishReason"] == "stop" and a2["findings"] == [] and [m["role"] for m in a2["sent"]] == ["assistant", "user"] and a2["answer"].startswith('{"title"')
    assert call(st, "run-get", {"projectId": pid, "runId": "../x"})["ok"] is False


def test_qa_measures_signoff_and_feedback_are_kept_with_who_and_which_harness(st, lm):
    d, pid, task, spec = work(st)
    lm.replies = ['{"title": "T", "beats": [1]}']
    call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    role = spec["role_template_id"]
    check_t = tpl(st, role, title="Measure the stage", kind="qa_check", runtimes="deterministic", outputSchema="json report")
    sign_t = tpl(st, role, title="Sign off the stage", kind="qa_signoff", outputSchema='{"type":"object","required":["verdict","score","summary","problems"]}')
    add = lambda t, deps: call(st, "task-add", {"projectId": pid, "fromTemplateId": t, "record": {"assignee_id": spec["id"], "depends_on": deps, "stage": "ST9"}})["data"]["task"]  # noqa: E731
    check, sign = add(check_t, [task["id"]]), None
    sign = add(sign_t, [check["id"]])
    assert check["kind"] == "qa_check"
    out = call(st, "task-run", {"projectId": pid, "taskId": check["id"]})["data"]
    assert (out["model"], out["status"], out["attempts"]) == ("qa-measures", "done", 0)
    report = json.loads(call(st, "artifact-read", {"projectId": pid, "path": out["outputRef"]})["data"]["content"])
    item = report["items"][0]
    assert report["checked"] == 1 and item["taskId"] == task["id"] and {m["id"] for m in item["metrics"]} >= {"present", "json", "cut_off", "retries", "repeat_lines"}
    assert next(m for m in item["metrics"] if m["id"] == "cut_off")["pass"] is True and item["excerpt"].startswith('{"title"')
    lm.replies = [json.dumps({"verdict": "rework", "score": 55, "summary": "Flat beats.", "problems": [{"taskId": task["id"], "what": "Beats are flat.", "fix": "Raise the stakes."}]})]
    done = call(st, "task-run", {"projectId": pid, "taskId": sign["id"]})["data"]
    assert done["status"] == "todo" and "rework" in done["findings"][0] and done["reopened"]  # the work and its checks run again
    so = call(st, "signoff-list", {"projectId": pid})["data"]["signoffs"]
    assert len(so) == 1 and (so[0]["verdict"], so[0]["score"], so[0]["stage"], so[0]["by"]["employeeId"], so[0]["harness"]["runtime"]) == ("rework", 55, "ST9", spec["id"], "lmstudio") and so[0]["at"]
    fb = call(st, "feedback-list", {"employeeId": spec["id"]})["data"]
    assert fb["summary"]["bySource"] == {"qa": 1} and "Beats are flat. Fix: Raise the stakes." in fb["items"][0]["text"] and fb["items"][0]["task_id"] == task["id"]
    assert next(t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if t["id"] == task["id"])["status"] == "todo"  # QA reopened it
    brief = call(st, "task-brief", {"projectId": pid, "taskId": task["id"]})["data"]
    assert "Raise the stakes." in brief["user"] and "Feedback to act on" in [n for n, _ in brief["sections"]["user"]]
    lm.replies = ['{"title": "T2", "beats": [1, 2]}']
    call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    assert call(st, "feedback-list", {"employeeId": spec["id"], "status": "open"})["data"]["items"] == []  # passed again: the note counts as acted on
    mine = call(st, "feedback-add", {"employeeId": spec["id"], "text": "Too slow to start.", "rating": 2, "category": "quality"})["data"]["feedback"]
    assert mine["source"] == "user" and mine["status"] == "open"
    assert not call(st, "feedback-add", {"employeeId": spec["id"], "text": "x", "rating": 9})["ok"] and not call(st, "feedback-add", {"text": "nobody"})["ok"]
    call(st, "feedback-update", {"feedbackId": mine["id"], "status": "applied"})
    after = call(st, "feedback-list", {"employeeId": spec["id"]})["data"]["summary"]
    assert after["total"] == 2 and after["open"] == 0  # the QA note was applied by the rerun, mine was just marked applied


def test_qa_specialist_review_goes_to_the_maker_of_the_work_it_targets(st, lm):
    d, pid, task, spec = work(st)
    lm.replies = ['{"title": "T", "beats": [1]}']
    call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    role = spec["role_template_id"]
    work_t = next(t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if t["id"] == task["id"])["task_template_id"]
    rev_t = tpl(st, role, title="Review the beats", kind="qa_review", reviews=[work_t], outputSchema='{"type":"object","required":["scores","strengths","problems"]}')
    assert call(st, "tasktemplate-list", {})["data"]["items"][-1]["reviews"] == work_t
    rev = call(st, "task-add", {"projectId": pid, "fromTemplateId": rev_t, "record": {"assignee_id": spec["id"], "depends_on": [task["id"]]}})["data"]["task"]
    lm.replies = [json.dumps({"scores": {"hook": 4}, "strengths": [], "problems": [{"taskId": task["id"], "what": "No hook.", "fix": "Open on the threat."}]})]
    call(st, "task-run", {"projectId": pid, "taskId": rev["id"]})
    fb = call(st, "feedback-list", {"employeeId": spec["id"]})["data"]["items"]
    assert len(fb) == 1 and fb[0]["task_id"] == task["id"] and fb[0]["source"] == "qa" and "Open on the threat." in fb[0]["text"]


def test_audit_round_takes_its_tasks_from_the_audit_workflow_and_notes_join_the_input(st, lm):
    d, pid, task, spec = work(st)
    role = spec["role_template_id"]
    schema = '{"type":"object","required":["verdict","score","summary","weakSteps","issues"]}'
    keep = tpl(st, role, title="Audit A", kind="audit", outputSchema=schema)
    tpl(st, role, title="Audit B (not in the workflow)", kind="audit", outputSchema=schema)
    elsewhere = tpl(st, role, title="Work this project does not have")
    other = tpl(st, role, title="Audit C (of that work)", kind="audit", outputSchema=schema, reviews=[elsewhere])
    chief = tpl(st, role, title="Consolidate the audit", kind="audit_report", outputSchema=schema)
    steps = [{"key": "a", "taskTemplateId": keep, "dependsOn": [], "note": "Judge faithfulness to the source."}, {"key": "chief", "taskTemplateId": chief, "dependsOn": ["a"]}, {"key": "c", "taskTemplateId": other, "dependsOn": []}]
    call(st, "workflow-add", {"name": "Post-audit of a generated plot", "app": "kathasutra", "kind": "audit", "steps": steps})
    started = call(st, "plot-audit", {"projectId": pid})["data"]
    assert len(started["auditTasks"]) == 2  # A and the chief; B is not a step, C has nothing to read here
    aud = next(t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if t["id"] == started["auditTasks"][0])
    assert "Judge faithfulness to the source." in aud["inputs"]


def test_audit_round_opens_fix_and_verify_tasks_and_a_fixed_output_replaces_the_weak_one(st, lm):
    d, pid, task, spec = work(st)
    lm.replies = ['{"title": "T", "beats": [1]}']
    call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    role = spec["role_template_id"]
    tasks = lambda: call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"]  # noqa: E731
    work_t = next(t for t in tasks() if t["id"] == task["id"])["task_template_id"]
    out_schema = '{"type":"object","required":["verdict","score","summary","weakSteps","issues"]}'
    tpl(st, role, title="Audit the result", kind="audit", reviews=[work_t], outputSchema=out_schema)
    tpl(st, role, title="Consolidate the audit", kind="audit_report", outputSchema=out_schema)
    rev_t = tpl(st, role, title="Review the beats in depth", kind="qa_review", reviews=[work_t], outputSchema='{"type":"object","required":["scores","strengths","problems"]}')
    rev = call(st, "task-add", {"projectId": pid, "fromTemplateId": rev_t, "record": {"assignee_id": spec["id"], "depends_on": [task["id"]]}})["data"]["task"]
    lm.replies = ['{"scores": {}, "strengths": ["ok"], "problems": []}']  # QA passes the weak work
    call(st, "task-run", {"projectId": pid, "taskId": rev["id"]})
    started = call(st, "plot-audit", {"projectId": pid})["data"]
    aud, chief = started["auditTasks"]
    assert started["round"] == 1 and next(t for t in tasks() if t["id"] == chief)["depends_on"] == aud
    assert task["id"] in next(t for t in tasks() if t["id"] == aud)["depends_on"]  # aimed at the work it is for
    assert not call(st, "plot-audit", {"projectId": pid})["ok"]  # the round is still open
    issue = {"taskId": task["id"], "severity": "high", "what": "Beats are flat.", "fix": "Raise the stakes.", "alsoUpdate": []}
    low = {"taskId": task["id"], "severity": "low", "what": "Word choice.", "fix": "Polish."}
    lm.replies = [json.dumps({"verdict": "fix", "score": 60, "summary": "Weak beats.", "weakSteps": [{"taskId": task["id"], "why": "flat"}], "issues": [issue]})]
    call(st, "task-run", {"projectId": pid, "taskId": aud})
    assert [t for t in tasks() if t.get("kind") == "fix"] == []  # specialists only report; the chief opens the backlog
    lm.replies = [json.dumps({"verdict": "fix", "score": 60, "summary": "Weak beats.", "weakSteps": [], "issues": [issue, low]})]
    call(st, "task-run", {"projectId": pid, "taskId": chief})
    fb = call(st, "feedback-list", {"source": "audit"})["data"]["items"]
    assert sorted(r["category"] for r in fb) == ["missed", "quality"] and all("Beats are flat." in r["text"] for r in fb)  # the maker and the QA that passed it are both told
    assert "Missed by your check" in next(r for r in fb if r["category"] == "missed")["text"]
    fixes = [t for t in tasks() if t.get("kind") == "fix"]
    verify = [t for t in tasks() if t["title"].startswith("Verify the fix")]
    assert len(fixes) == 1 and len(verify) == 1 and verify[0]["depends_on"] == fixes[0]["id"]  # the low issue is polish: not worked
    assert fixes[0]["depends_on"] == task["id"] and f"Fixes: {task['id']}" in fixes[0]["inputs"] and fixes[0]["assignee_id"] == spec["id"]
    lm.replies = ['{"title": "T2", "beats": [1, 2, 3]}']
    assert call(st, "task-run", {"projectId": pid, "taskId": fixes[0]["id"]})["ok"]
    now = next(t for t in tasks() if t["id"] == task["id"])
    assert "T2" in call(st, "artifact-read", {"projectId": pid, "path": now["output_ref"]})["data"]["content"]  # the fix replaced the weak output
    lm.replies = [json.dumps({"scores": {}, "strengths": [], "problems": [{"taskId": fixes[0]["id"], "what": "Still flat.", "fix": "More."}]})]
    call(st, "task-run", {"projectId": pid, "taskId": verify[0]["id"]})
    assert next(t for t in tasks() if t["id"] == fixes[0]["id"])["status"] == "todo"  # QA sent the fix back
    rounds = call(st, "audit-status", {"projectId": pid})["data"]["rounds"]
    assert rounds[0]["verdict"] == "fix" and len(rounds[0]["issues"]) == 2 and rounds[0]["open"]


def test_hr_metrics_and_plan_come_from_the_work_log(st, lm):
    d, pid, task, spec = work(st)
    lm.replies = ['{"title": "T", "beats": [1]}']
    call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    m = call(st, "hr-metrics", {})["data"]
    e = next(x for x in m["employees"] if x["employeeId"] == spec["id"])
    assert e["runs"] == 1 and e["tasks"] == 1 and e["firstTimeRate"] == 1.0 and e["feedback"]["open"] == 0 and m["totals"]["runs"] == 1
    assert [x["key"] for x in m["model"]] and [x["key"] for x in m["project"]][0].startswith(pid)
    assert call(st, "hr-settings-get", {})["data"] == {"hourlyCost": 10.0, "currency": "INR"}
    assert not call(st, "hr-settings-set", {"hourlyCost": -1})["ok"] and not call(st, "hr-settings-set", {"currency": "rupee"})["ok"]
    assert call(st, "hr-settings-set", {"hourlyCost": 36, "currency": "inr"})["data"] == {"hourlyCost": 36.0, "currency": "INR"}
    wl = call(st, "worklog-list", {"projectId": pid})["data"]["entries"][0]
    assert wl["tokens"] == "100" and wl["tokens_in"] == "" and wl["tokens_out"] == "" and wl["started_at"] and wl["ended_at"]  # in and out were not reported: blank, not 0
    tl = call(st, "time-list", {"projectId": pid})["data"]["entries"]
    assert len(tl) == 1 and tl[0]["employee_id"] == spec["id"] and tl[0]["task_id"] == task["id"] and "lmstudio" in tl[0]["note"]  # an AI employee's time sits in the same TimeLog as a person's
    assert call(st, "report-timesheet", {"projectId": pid, "groupBy": "person"})["ok"]
    assert e["avgTokens"] == 100 and call(st, "hr-metrics", {})["data"]["totals"]["localCost"] >= 0
    tt = next(t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if t["id"] == task["id"])["task_template_id"]
    rev = tpl(st, spec["role_template_id"], title="Review the beats in depth", kind="qa_review", reviews=[tt], outputSchema="{}")
    wf = call(st, "workflow-add", {"name": "Flow", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tt}, {"key": "b", "taskTemplateId": rev, "dependsOn": ["a"]}]})["data"]["workflow"]["id"]
    paths = call(st, "hr-plan", {"workflowId": wf})["data"]["paths"]
    assert paths["fast"]["steps"] == 1 and paths["balanced"]["steps"] == 1 and paths["full"]["steps"] == 2 and paths["full"]["tokens"] >= paths["fast"]["tokens"]
    assert paths["full"]["longestChainS"] >= paths["fast"]["longestChainS"]


def test_hr_review_evidence_findings_register_and_owner_decision(st, lm):
    d, pid, task, spec = work(st)
    lm.replies = ['{"title": "T", "beats": [1]}']
    call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    role = spec["role_template_id"]
    ev_t = tpl(st, role, title="Collect the evidence", kind="hr_evidence", runtimes="deterministic", outputSchema="json")
    rep_t = tpl(st, role, title="Consolidate the HR review", kind="hr_report", outputSchema='{"type":"object","required":["summary","findings"]}')
    add = lambda t, deps, inputs="": call(st, "task-add", {"projectId": pid, "fromTemplateId": t, "record": {"assignee_id": spec["id"], "depends_on": deps, "inputs": inputs}})["data"]["task"]  # noqa: E731
    ev = add(ev_t, [], f"Review project {pid}. Scope: the whole project.")
    out = call(st, "task-run", {"projectId": pid, "taskId": ev["id"]})["data"]
    data = json.loads(call(st, "artifact-read", {"projectId": pid, "path": out["outputRef"]})["data"]["content"])
    assert data["project"]["id"] == pid and data["totals"]["runs"] >= 1 and data["hourlyCost"] == 10.0 and data["sample"]["runs"] >= 1 and data["stages"] is not None
    rep = add(rep_t, [ev["id"]])
    lm.replies = [json.dumps({"summary": "Fine.", "findings": [{"priority": "high", "area": "Character", "what": "Motivation drift.", "evidence": "3 notes", "recommend": "Tighten the task."},
                                                                  {"priority": "weird", "area": "Flow", "what": "Slow.", "evidence": "x", "recommend": "y"}]})]
    call(st, "task-run", {"projectId": pid, "taskId": rep["id"]})
    items = call(st, "hr-register-list", {})["data"]["items"]
    assert [i["priority"] for i in items] == ["high", "medium"] and items[0]["status"] == "proposed" and items[0]["by"] == spec["id"]  # unknown priority becomes medium
    assert not call(st, "hr-register-update", {"itemId": items[0]["id"], "status": "proposed"})["ok"]
    assert call(st, "hr-register-update", {"itemId": items[0]["id"], "status": "approved", "note": "Do it this week."})["data"]["item"]["status"] == "approved"
    fb = call(st, "feedback-list", {"employeeId": spec["id"], "source": "user"})["data"]["items"]
    assert any("Owner approved" in r["text"] and "this week" in r["text"] for r in fb)  # the director is told the decision
    assert "no HR division" in call(st, "hr-review", {"projectId": pid})["error"]["message"]


CLAUDE_OUT = '{"type":"system","subtype":"init"}'+'\n' + json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "ok", "duration_api_ms": 1201, "num_turns": 1, "session_id": "s1", "total_cost_usd": 0.1,
    "usage": {"input_tokens": 2, "output_tokens": 4, "cache_creation_input_tokens": 24763, "cache_read_input_tokens": 15195, "output_tokens_details": {"thinking_tokens": 0}}, "modelUsage": {"claude-sonnet-5-5": {}}})
CODEX_OUT = "\n".join(json.dumps(x) for x in [{"type": "thread.started", "thread_id": "t1"}, {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}},
    {"type": "turn.completed", "usage": {"input_tokens": 18862, "cached_input_tokens": 15488, "output_tokens": 5, "reasoning_output_tokens": 0}}])
AGY_OUT = json.dumps({"event": "result", "result": {"conversation_id": "c1", "status": "SUCCESS", "response": "ok\n", "duration_seconds": 3.4, "num_turns": 1,
                                                     "usage": {"input_tokens": 11235, "output_tokens": 22, "thinking_tokens": 20, "cache_read_tokens": 0, "total_tokens": 11257}}})


def test_harness_output_is_normalised_per_harness_and_missing_is_none():
    from chakra_backend import harness
    from chakra_backend.errors import ChakraError
    c = harness.parse_claude(CLAUDE_OUT)
    assert (c["answer"], c["model"], c["tokens"]["in"], c["tokens"]["total"], c["reportedCostUsd"]) == ("ok", "claude-sonnet-5-5", 2, 2 + 4 + 24763 + 15195, 0.1)  # Claude counts its cache apart
    x = harness.parse_codex(CODEX_OUT)
    assert (x["tokens"]["in"], x["tokens"]["cacheRead"], x["tokens"]["total"], x["model"]) == (18862 - 15488, 15488, 18862 + 5, None)  # Codex has the cache inside its input
    a = harness.parse_agy(AGY_OUT)
    assert (a["answer"], a["tokens"]["total"], a["tokens"]["reasoning"], a["tokens"]["cacheWrite"], a["apiMs"]) == ("ok", 11257, 20, None, 3400)
    for bad, fn in (("not json", harness.parse_claude), ("{}", harness.parse_codex), ("", harness.parse_agy)):
        with pytest.raises(ChakraError):
            fn(bad)


def test_task_runs_on_a_cli_harness_with_its_own_telemetry(st, lm, monkeypatch):
    from chakra_backend import harness
    d, pid, task, spec = work(st)
    seen = {}

    def fake(h, prompt, model, workdir, timeout):
        seen.update(h=h, prompt=prompt, model=model, workdir=str(workdir))
        return harness.parse_claude(CLAUDE_OUT) | {"elapsedMs": 2500, "harness": h}
    monkeypatch.setattr(harness, "execute", fake)
    assert not call(st, "task-run", {"projectId": pid, "taskId": task["id"], "harness": "vim"})["ok"]
    out = call(st, "task-run", {"projectId": pid, "taskId": task["id"], "harness": "claude", "model": "sonnet"})["data"]
    assert seen["h"] == "claude" and seen["model"] == "sonnet" and "Pressure on perception." in seen["prompt"] and task["id"] in seen["workdir"]
    assert out["outcome"] == "needs_fix" and out["model"] == "claude-sonnet-5-5"  # "ok" is not the JSON the task asked for: the usual checks apply to every harness
    wl = call(st, "worklog-list", {"projectId": pid})["data"]["entries"]
    assert [w["runtime"] for w in wl] == ["claude"] and wl[0]["tokens"] == str(3 * (2 + 4 + 24763 + 15195)) and wl[0]["tokens_in"] == "6" and wl[0]["tokens_out"] == "12" and wl[0]["retries"] == "2"  # one row per run, its attempts summed


def test_a_cli_harness_starts_and_finishes_a_task_and_the_sheet_gets_time_and_tokens(st, tmp_path):
    d, pid, task, spec = work(st)
    tasks = lambda: call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"]  # noqa: E731
    me = {"projectId": pid, "actorId": spec["id"]}
    assert not call(st, "task-start", me | {"taskId": task["id"], "harness": "vim"})["ok"]
    ex = call(st, "task-start", me | {"taskId": task["id"], "harness": "claude", "model": "sonnet"})["data"]["executionId"]
    assert next(t for t in tasks() if t["id"] == task["id"])["status"] == "doing"
    assert not call(st, "task-start", me | {"taskId": task["id"], "harness": "claude"})["ok"]  # one running execution per task
    call(st, "artifact-save", me | {"taskId": task["id"], "path": f"{task['id']}/out.json", "content": '{"title": "T", "beats": [1]}', "reason": "claude run"})
    sess = tmp_path / "s.jsonl"  # a message repeats while it streams: counted once
    msg = {"type": "assistant", "message": {"id": "m1", "model": "claude-sonnet-5-5", "usage": {"input_tokens": 3, "output_tokens": 50, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 200}}}
    sess.write_text("\n".join(json.dumps(x) for x in [{"type": "user"}, msg, msg, {"type": "assistant", "message": {"id": "m2", "model": "claude-sonnet-5-5", "usage": {"input_tokens": 1, "output_tokens": 10}}}]), "utf-8")
    assert not call(st, "task-finish", me | {"executionId": ex, "outcome": "done"})["ok"]
    out = call(st, "task-finish", me | {"executionId": ex, "outcome": "success", "sessionFile": str(sess), "outputRef": f"{task['id']}/out.json", "summary": "wrote beats"})["data"]
    assert out["status"] == "done" and out["tokens"] == {"in": 4, "out": 60, "cacheRead": 1000, "cacheWrite": 200, "total": 1264} and out["tokenSource"] == "session file"
    row = next(r for r in call(st, "worklog-list", {"projectId": pid})["data"]["entries"] if r["harness_ref"] == ex)
    assert (row["runtime"], row["model"], row["tokens"], row["outcome"]) == ("claude", "claude-sonnet-5-5", "1264", "success") and "started" in row["note"] and "ended" in row["note"] and "out 60" in row["note"]
    assert next(t for t in tasks() if t["id"] == task["id"])["output_ref"] == f"{task['id']}/out.json"
    assert row["tokens_in"] == "4" and row["tokens_out"] == "60" and row["started_at"] and row["ended_at"] >= row["started_at"]
    assert any(t["employee_id"] == spec["id"] and "claude" in t["note"] for t in call(st, "time-list", {"projectId": pid})["data"]["entries"])  # and the hours are in the TimeLog
    assert not call(st, "task-finish", me | {"executionId": ex, "outcome": "success"})["ok"]  # already finished
    # no session file and no numbers: the tokens are unknown, not 0
    t2 = call(st, "task-add", {"projectId": pid, "fromTemplateId": task["task_template_id"], "record": {"assignee_id": spec["id"]}})["data"]["task"]
    ex2 = call(st, "task-start", me | {"taskId": t2["id"], "harness": "codex"})["data"]["executionId"]
    r2 = call(st, "task-finish", me | {"executionId": ex2, "outcome": "failed"})["data"]
    assert r2["tokens"]["total"] is None and r2["status"] == "todo" and r2["tokenSource"] == "unavailable"
    assert not call(st, "task-finish", me | {"executionId": call(st, "task-start", me | {"taskId": t2["id"], "harness": "codex"})["data"]["executionId"], "outcome": "success", "sessionFile": str(sess)})["ok"]  # no codex reader yet


def test_any_harness_can_hand_in_a_qa_signoff(st):
    d, pid, task, spec = work(st)
    t = tpl(st, spec["role_template_id"], title="Sign off", kind="qa_signoff", runtimes="claude;human", outputSchema="{}")
    sign = call(st, "task-add", {"projectId": pid, "fromTemplateId": t, "record": {"assignee_id": spec["id"], "depends_on": [task["id"]]}})["data"]["task"]
    ans = json.dumps({"verdict": "pass", "score": 91, "summary": "Good.", "problems": []})
    out = call(st, "signoff-record", {"projectId": pid, "taskId": sign["id"], "answer": ans, "runtime": "claude", "model": "opus"})["data"]["signoff"]
    assert (out["verdict"], out["harness"]) == ("pass", {"runtime": "claude", "model": "opus"})
    assert not call(st, "signoff-record", {"projectId": pid, "taskId": task["id"], "answer": ans, "runtime": "claude"})["ok"]


def test_studio_map_and_dharma_sees_every_app(st):
    d = make(st)["data"]
    emps = {e["role_template_id"]: e for e in d["employees"]}
    rids = list(emps)[:2]
    stage = call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "position": 1, "name": "Pitch"})["data"]["stage"]["id"]
    tts = [call(st, "tasktemplate-add", {"roleTemplateId": r, "title": f"Step {i}", "objective": "o", "inputSpec": "in", "outputSchema": "out", "stage": [stage]})["data"]["task_template"]["id"] for i, r in enumerate(rids)]
    call(st, "workflow-add", {"name": "Flow", "app": "kathasutra", "section": "Plot", "steps": [{"key": "a", "taskTemplateId": tts[0]}, {"key": "b", "taskTemplateId": tts[1], "dependsOn": ["a"]}]})
    mine = call(st, "studio-map")["data"]["apps"]
    assert [a["app"] for a in mine] == ["kathasutra"]  # a product app sees only its own
    assert mine[0]["name"] in ("kathasutra", "KathaSutra")  # shown as the App tab spells it when the app is registered, else the slug
    plot = next(x for x in mine[0]["sections"] if x["section"] == "Plot")
    assert [s["name"] for s in plot["stages"]] == ["Pitch"] and plot["workflows"][0]["steps"] == 2 and plot["workflows"][0]["stages"] == [{"id": stage, "name": "Pitch", "steps": 2}]
    assert plot["divisions"][0]["people"] == len([e for e in d["employees"] if e["division_id"]]) and plot["workflows"][0]["kinds"] == {"work": 2}
    dharma = {"appId": "app2", "actorId": "e1"}
    for name in ("Dharma", "Riddhi"):  # the apps that manage every app's studio
        st._db.execute("UPDATE c_apps SET name = ? WHERE id = 'app2'", (name,))
        st._db.commit()
        assert [a["app"] for a in call(st, "studio-map", who=dharma)["data"]["apps"]] == ["kathasutra", "chitrakathasutra", "vani", "naradasutra"]
    assert len(call(st, "employee-list", who=dharma)["data"]["items"]) == len(call(st, "employee-list")["data"]["items"]) > 0  # Dharma sees the people of every app
    assert [a["app"] for a in call(st, "studio-map", {"app": "vani"}, who=dharma)["data"]["apps"]] == ["vani"]
    st._db.execute("UPDATE c_apps SET name = 'Samanvaya' WHERE id = 'app2'")
    st._db.commit()
    for command in ("studio-map", "employee-list"):  # in Dharma it is for people: nothing about AI employees
        assert call(st, command, who=dharma)["error"]["code"] == "forbidden"
    assert call(st, "employee-list", {"dataSource": "virtual"}, who=dharma)["data"]["items"]  # inside Riddhi


def test_codex_session_file_is_read_with_cached_input_split_out(tmp_path):
    from chakra_backend import execution
    f = tmp_path / "rollout.jsonl"
    ev = lambda tot: json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": tot}}})  # noqa: E731
    f.write_text("\n".join([json.dumps({"type": "turn_context", "payload": {"model": "gpt-x"}}),
                            ev({"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 5, "total_tokens": 105}),
                            ev({"input_tokens": 250, "cached_input_tokens": 190, "cache_write_input_tokens": 0, "output_tokens": 30, "total_tokens": 280})]), "utf-8")
    assert execution.read_codex_session(str(f)) == {"in": 60, "out": 30, "cacheRead": 190, "cacheWrite": 0, "total": 280, "model": "gpt-x"}


def test_every_registered_app_can_have_a_studio_and_is_listed(st):
    st._db.execute("UPDATE c_apps SET name = 'Vyasa' WHERE id = 'app2'")  # another app in the app master data
    st._db.commit()
    assert not call(st, "stage-add", {"app": "arpana", "section": "Ops", "position": 1, "name": "x"}, who={})["ok"]  # the organisation's own apps have no AI studio
    assert call(st, "stage-add", {"app": "vyasa", "section": "Ops", "position": 1, "name": "Intake"}, who={})["ok"]
    assert not call(st, "stage-add", {"app": "unknownapp", "section": "Ops", "position": 1, "name": "x"}, who={})["ok"]  # not registered
    apps = [a["app"] for a in call(st, "studio-map", who={})["data"]["apps"]]
    assert "vyasa" in apps and "arpana" not in apps and {"kathasutra", "vani"} <= set(apps)
    ops = next(a for a in call(st, "studio-map", {"app": "vyasa"}, who={})["data"]["apps"])["sections"]
    assert [x["section"] for x in ops] == ["Ops"] and ops[0]["stages"][0]["name"] == "Intake"


def vcall(st, group, cmd, req=None, who=OWNER):
    """A call as a tool inside Riddhi makes it: the host marks the call's data source as virtual."""
    return st.call(group, cmd, {**who, **(req or {}), "dataSource": "virtual"})


def vrows(st, content, **kw):
    out = vcall(st, "content", "get", {"content": content, **kw})
    assert out["ok"], out
    return out["data"]["rows"]


def test_tools_inside_riddhi_read_the_virtual_workforce_not_the_company(st):
    d = make(st)["data"]
    ids = {e["id"] for e in d["employees"]}
    company = st.call("content", "get", {**OWNER, "content": "employees"})["data"]["rows"]
    assert {r["id"] for r in company} == {"e1", "e2"} or not ids & {r["id"] for r in company}  # the company's people are not the virtual ones
    emps = vrows(st, "employees")
    assert {e["id"] for e in emps} == ids and all(e["email"] == "" and "password_hash" not in e for e in emps)  # AI employees never sign in
    assert {e["department_id"] for e in emps} <= {"kathasutra-plot"} | {e["department_id"] for e in emps}
    assert "kathasutra-plot" in {x["id"] for x in vrows(st, "departments")}  # departments are the app's feature areas
    assert {x["name"] for x in vrows(st, "designations")} >= {"Plot Product Owner", "Character Lead", "Arc Specialist"}  # designation is the role
    teams = vrows(st, "teams")
    assert [t["name"] for t in teams] == ["kathasutra-plot-psychological-thriller"]  # app - feature - genre
    assert {r["team_id"] for r in vrows(st, "employee_teams")} == {teams[0]["id"]} and len(vrows(st, "employee_teams")) == len(ids)
    assert vrows(st, "app_teams") == [{"app_id": "app1", "team_id": teams[0]["id"], "status": "active"}]  # the team may use its app; the app is the company's
    assert [a["name"] for a in vrows(st, "apps") if a["id"] == "app1"] == ["KathaSutra"]  # app ids and names are imported from the company
    for na in ("holidays", "leaves", "app_employees"):
        assert vrows(st, na) == []


def test_riddhi_data_is_read_only_and_attendance_does_not_apply(st):
    make(st)
    bad = vcall(st, "content", "create", {"content": "employees", "record": {"name": "X"}})
    assert not bad["ok"] and bad["error"]["code"] == "virtual_read_only"
    assert vcall(st, "attendance", "get", {"year": 2026})["data"] == {"cells": [], "dirty": 0}  # nobody has worked yet
    assert [k["short_key"] for k in vrows(st, "attendance_keys")] == ["W"]
    assert vcall(st, "attendance", "status", {"year": 2026})["data"]["configured"] is False
    no = vcall(st, "attendance", "set", {"year": 2026, "month": 1, "day": 1, "employeeId": "e1", "key": "P"})
    assert not no["ok"] and no["error"]["code"] == "not_applicable"
    assert vcall(st, "quarantine", "count")["data"] == {"count": 0}


def test_projects_inside_riddhi_are_the_studios_and_the_company_stays_untouched(st):
    d = make(st)["data"]
    pid = call(st, "project-create", {"name": "Virtual film", "divisionId": d["employees"][0]["division_id"]})["data"]["projectId"]
    mine = vcall(st, "project", "list")["data"]["projects"]
    assert [p["id"] for p in mine] == [pid] and mine[0]["members"] == len(d["employees"])
    assert [p["id"] for p in vrows(st, "projects")] == [pid] and len(vrows(st, "project_members")) == len(d["employees"])
    assert pid not in {p["id"] for p in st.call("project", "list", OWNER)["data"]["projects"]}  # the company's projects are not these
    made = vcall(st, "project", "create", {"name": "Nope"})
    assert not made["ok"] and made["error"]["code"] == "virtual_start_from_division"
    assert vcall(st, "project", "prepare", {"projectId": pid})["data"]["prepared"] is True


def test_a_tool_inside_riddhi_sees_every_studio(st):
    make(st)
    nara = {"appId": "app2", "actorId": "e1"}  # NaradaSutra's own studio
    rids = [call(st, "template-add", {"name": n, "app": "naradasutra", "section": "Plot", "department": "Plot", "level": lv, "goalTemplate": "Own {role} for {genre}."}, who=nara)["data"]["role_template"]["id"]
            for n, lv in (("PO", "owner"), ("L", "lead"))]
    g = call(st, "genre-add", {"name": "Comedy"}, who=nara)["data"]["genre_pack"]["id"]
    assert call(st, "division-create", {"name": "Other", "app": "naradasutra", "genrePackId": g, "roleTemplateIds": rids}, who=nara)["ok"]
    st._db.execute("UPDATE c_apps SET name = 'Yojana' WHERE id = 'app1'")  # the calling tool is Yojana, an internal app with no studio of its own
    st._db.commit()
    assert len(vrows(st, "teams")) == 2
    assert {d["app"] for d in vcall(st, "studio", "division-list")["data"]["items"]} == {"kathasutra", "naradasutra"}


# ---- profile, workflow and stage bundles, graph
def _flow(st):
    d = make(st)["data"]
    emps = {e["role_template_id"]: e for e in d["employees"]}
    roles = list(emps)[:2]
    tts = [call(st, "tasktemplate-add", {"roleTemplateId": r, "title": f"Step {i}", "objective": "o", "runtimes": "claude"})["data"]["task_template"]["id"] for i, r in enumerate(roles)]
    sg = call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "name": "Draft"})["data"]["stage"]["id"]
    steps = [{"key": "a", "taskTemplateId": tts[0], "stage": sg}, {"key": "b", "taskTemplateId": tts[1], "dependsOn": ["a"], "stage": sg}]
    return d, emps, roles, tts, sg, steps


def test_workflow_kind_defaults_validates_and_two_kinds_share_a_stage(st):
    d, emps, roles, tts, sg, steps = _flow(st)
    gen = call(st, "workflow-add", {"name": "Generate", "app": "kathasutra", "steps": steps})["data"]["workflow"]
    aud = call(st, "workflow-add", {"name": "Audit", "app": "kathasutra", "kind": "audit", "steps": steps})["data"]["workflow"]
    assert gen["kind"] == "generate" and aud["kind"] == "audit"
    assert not call(st, "workflow-add", {"name": "X", "app": "kathasutra", "kind": "bogus", "steps": steps})["ok"]
    s = next(x for x in call(st, "stage-workflows", {"app": "kathasutra"})["data"]["stages"] if x["id"] == sg)
    assert {(w["name"], w["kind"]) for w in s["workflows"]} == {("Generate", "generate"), ("Audit", "audit")}  # several workflows pass through one stage


def test_workflow_get_lists_who_may_do_each_step_and_profile_get_bundles_the_employee(st):
    d, emps, roles, tts, sg, steps = _flow(st)
    wf = call(st, "workflow-add", {"name": "Flow", "app": "kathasutra", "steps": steps})["data"]["workflow"]["id"]
    got = call(st, "workflow-get", {"workflowId": wf})["data"]
    assert [s["agents"][0]["id"] for s in got["steps"]] == [emps[r]["id"] for r in roles] and got["workflow"]["kind"] == "generate"
    pid = call(st, "project-start", {"workflowId": wf, "divisionId": d["divisionId"], "name": "Run"})["data"]["projectId"]
    me = emps[roles[0]]["id"]
    prof = call(st, "profile-get", {"employeeId": me})["data"]
    assert prof["employee"]["id"] == me and prof["employee"]["division"] and [w["id"] for w in prof["workflows"]] == [wf]
    assert {a["projectId"] for a in prof["assignments"]} == {pid} and prof["feedback"] == [] and prof["employee"]["tasks"]


def test_graph_query_links_people_roles_tasks_and_filters_by_word(st):
    d, emps, roles, tts, sg, steps = _flow(st)
    call(st, "workflow-add", {"name": "Flow", "app": "kathasutra", "steps": steps})
    g = call(st, "graph-query", {"app": "kathasutra"})["data"]
    kinds = {n["kind"] for n in g["nodes"]}
    assert {"employee", "role", "task", "workflow"} <= kinds and {"has_role", "does", "step_of"} <= {e["rel"] for e in g["edges"]}
    small = call(st, "graph-query", {"app": "kathasutra", "q": "Step 0"})["data"]
    assert any(n["name"] == "Step 0" for n in small["nodes"]) and len(small["nodes"]) < len(g["nodes"])
    md = call(st, "doc-get", {"kind": "employee", "id": emps[roles[0]]["id"]})["data"]["markdown"]
    assert "# Portrait image" in md


def test_workflow_get_shows_who_did_each_step_so_far(st):
    d, pid, task, spec = work(st)
    tid = task["task_template_id"]
    wf = call(st, "workflow-add", {"name": "One", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tid}]})["data"]["workflow"]["id"]
    assert call(st, "workflow-get", {"workflowId": wf})["data"]["steps"][0]["runs"] == []  # nothing done yet: the screen shows no history, not an error
    me = {"projectId": pid, "actorId": spec["id"]}
    ex = call(st, "task-start", me | {"taskId": task["id"], "harness": "claude", "model": "sonnet"})["data"]["executionId"]
    call(st, "task-finish", me | {"executionId": ex, "outcome": "failed", "tokensIn": 5, "tokensOut": 7, "summary": "x"})
    runs = call(st, "workflow-get", {"workflowId": wf})["data"]["steps"][0]["runs"]
    assert len(runs) == 1 and runs[0]["employeeId"] == spec["id"] and runs[0]["employee"] == spec["name"] and (runs[0]["tokensIn"], runs[0]["tokensOut"]) == (5, 7)


def test_riddhi_attendance_is_days_worked_with_hours_and_tokens(st):
    d, pid, task, spec = work(st)
    me = {"projectId": pid, "actorId": spec["id"]}
    ex = call(st, "task-start", me | {"taskId": task["id"], "harness": "claude"})["data"]["executionId"]
    call(st, "task-finish", me | {"executionId": ex, "outcome": "failed", "tokensIn": 5, "tokensOut": 7, "summary": "x"})
    year = __import__("datetime").datetime.fromtimestamp(st.clock[0], __import__("datetime").timezone.utc).year  # the test clock, not the real one
    cells = vcall(st, "attendance", "get", {"year": year})["data"]["cells"]
    assert len(cells) == 1 and cells[0]["employeeId"] == spec["id"] and cells[0]["key"] == "W" and cells[0]["runs"] == 1 and cells[0]["tokens"] == 12
    assert vcall(st, "attendance", "get", {"year": year, "employeeId": "nobody"})["data"]["cells"] == []


def test_employee_hire_adds_one_person_under_the_right_boss_and_app_info_tells_riddhi_apart(st):
    d = make(st)["data"]
    div = d["employees"][0]["division_id"]
    spec = next(e for e in d["employees"] if e["level"] == "specialist")
    before = len(call(st, "employee-list", {"divisionId": div})["data"]["items"])
    out = call(st, "employee-hire", {"divisionId": div, "roleTemplateId": spec["role_template_id"], "name": "Zed Test"})["data"]["employee"]
    lead = next(e for e in d["employees"] if e["level"] == "lead" and e["department"] == spec["department"])
    assert out["name"] == "Zed Test" and out["reports_to"] == lead["id"] and out["division_id"] == div and out["status"] == "active"
    assert len(call(st, "employee-list", {"divisionId": div})["data"]["items"]) == before + 1
    owner_role = next(e for e in d["employees"] if e["level"] == "owner")["role_template_id"]
    assert not call(st, "employee-hire", {"divisionId": div, "roleTemplateId": owner_role})["ok"]  # only lead and specialist roles can be hired
    assert "dataSource" not in st.call("app", "info", OWNER)["data"] and vcall(st, "app", "info")["data"]["dataSource"] == "virtual"


def test_a_story_is_handed_over_once_and_built_part_by_part(st, lm, monkeypatch):
    d, pid, _, spec = work(st)
    stage = lambda n, i: call(st, "stage-add", {"app": "kathasutra", "section": "Comics", "position": i, "name": n})["data"]["stage"]["id"]
    once, per = stage("Visual identity", 1), stage("Shot script", 2)
    role = spec["role_template_id"]
    rec = tpl(st, role, title="Write the story record")
    task = call(st, "task-add", {"projectId": pid, "fromTemplateId": rec, "record": {"assignee_id": spec["id"]}})["data"]["task"]
    assert not call(st, "story-handover", {"projectId": pid})["ok"]  # the record is not written yet
    lm.replies = [json.dumps({"chapters": [{"id": "C1", "title": "Door", "events": [{"id": "E1", "what": "Mara finds the key.", "changes": "Mara has the key"},
                  {"id": "E2", "what": "Mara opens the door."}]}], "cast": ["Mara", "Dev"], "places": [], "motifs": ["red thread"]})]
    call(st, "task-run", {"projectId": pid, "taskId": task["id"]})
    call(st, "task-update", {"projectId": pid, "taskId": task["id"], "record": {"status": "done"}})
    got = call(st, "story-handover", {"projectId": pid})
    assert got["ok"], got
    sid = got["data"]["storyId"]
    assert got["data"]["events"] == 2 and not call(st, "story-handover", {"projectId": pid})["ok"]  # frozen
    steps = [{"key": "look", "taskTemplateId": tpl(st, role, title="Assemble the visual bible"), "stage": once},
             {"key": "shot", "taskTemplateId": tpl(st, role, title="Draw"), "stage": per, "dependsOn": ["look"]}]
    from chakra_backend import story
    monkeypatch.setitem(story.SETUP, "Plot", ("Visual identity",))  # the test division is a plot one
    wf = call(st, "workflow-add", {"name": "Flow by part", "app": "kathasutra", "section": "Plot", "steps": steps})["data"]["workflow"]["id"]
    made = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "Book", "storyId": sid})
    assert made["ok"], made
    book, setup = made["data"]["projectId"], made["data"]["tasks"]
    rows = lambda: {t["id"]: t for t in call(st, "task-list", {"projectId": book, "scope": "all"})["data"]["tasks"]}
    assert list(setup) == ["look"] and "E2: Mara opens the door." in rows()[setup["look"]]["inputs"]  # setup only, with the story's overview
    assert not call(st, "part-add", {"projectId": book, "part": "E1"})["ok"]  # the setup is not finished
    one = call(st, "part-add", {"projectId": book, "part": "E1", "force": True})
    assert one["ok"], one
    shot = rows()[one["data"]["tasks"]["shot"]]
    assert _work_deps(rows(), shot) == [setup["look"]] and shot["title"] == "Draw · E1" and "Mara finds the key." in shot["inputs"]
    assert not call(st, "part-add", {"projectId": book, "part": "E1", "force": True})["ok"]
    assert call(st, "part-add", {"projectId": book, "part": "C1", "force": True})["ok"]  # widen to the whole chapter
    info = call(st, "story-project", {"projectId": book})["data"]
    assert info["story"]["parts"] == ["E1", "C1"] and info["story"]["chapters"][0]["events"][1]["id"] == "E2" and not info["canHandover"] and not info["world"]
    assert call(st, "story-project", {"projectId": pid})["data"]["handedOver"] == sid
    assert call(st, "story-list", {"divisionId": d["divisionId"]})["data"]["byPart"]
    assert not call(st, "part-add", {"projectId": book, "part": "world", "force": True})["ok"]  # not a game division
    text = story.slice_of(call(st, "story-show", {"app": "kathasutra", "storyId": sid})["data"]["story"], "E2")
    assert "Mara opens the door." in text and "Mara has the key" in text and "Dev" not in text  # only who is in the part


def test_milestones_and_work_items_are_for_ai_projects_only(st):
    d = make(st)["data"]
    pid = call(st, "project-create", {"name": "Planned", "divisionId": d["employees"][0]["division_id"]})["data"]["projectId"]
    at = {"projectId": pid}
    m = vcall(st, "project", "milestone-save", {**at, "name": "Beta", "goal": "usable"})["data"]["milestone"]
    w = vcall(st, "project", "item-save", {**at, "title": "Login", "milestoneId": m["id"]})["data"]["item"]
    assert (m["status"], w["status"], w["milestone_id"]) == ("open", "draft", m["id"])
    # a change keeps what it does not carry
    w2 = vcall(st, "project", "item-save", {**at, "itemId": w["id"], "status": "approved"})["data"]["item"]
    assert w2 == {**w, "status": "approved"}
    assert vcall(st, "task", "add", {**at, "record": {"title": "T", "item_id": w["id"]}})["data"]["task"]["item_id"] == w["id"]
    assert not vcall(st, "task", "add", {**at, "record": {"title": "T", "item_id": "W999"}})["ok"]
    assert [i["tasks"] for i in vcall(st, "project", "plan-list", at)["data"]["items"]] == [1]
    assert not vcall(st, "project", "item-save", {**at, "title": "x", "milestoneId": "M999"})["ok"]
    # a call that is not from Riddhi is refused
    for cmd in ("plan-list", "milestone-save", "item-save"):
        assert st.call("project", cmd, {**OWNER, **at, "name": "x", "title": "x"})["error"]["code"] == "not_applicable"


def _item(st):
    d = make(st)["data"]
    pid = call(st, "project-create", {"name": "Planned", "divisionId": d["divisionId"]})["data"]["projectId"]
    item = vcall(st, "project", "item-save", {"projectId": pid, "title": "Login", "acceptance": "works"})["data"]["item"]
    return d, pid, {"projectId": pid, "itemId": item["id"]}


def _final(tasks):
    return json.dumps({"plan": "# Plan\nTHE APPROACH", "tasks": tasks, "openItems": []})


def _agree(verdict="approve", notes="fine"):
    return json.dumps({"verdict": verdict, "notes": notes})


def _replies(started, last, said=None):
    """A model's answers for a round: notes, then the final plan, then what each of those below says."""
    ids = started["tasks"]
    n = ids.index(started["finalTaskId"])
    return [*("notes" for _ in ids[:n]), last, *(said or _agree() for _ in ids[n + 1:])]


def _run(st, lm, pid, ids, replies):
    lm.replies = list(replies)
    for tid in ids:
        out = call(st, "task-run", {"projectId": pid, "taskId": tid})
        assert out["ok"] and out["data"]["status"] == "done", out


def _run_all(st, lm, pid, started, last, said=None):
    _run(st, lm, pid, started["tasks"], _replies(started, last, said))


def _tasks_of(st, pid):
    return {t["id"]: t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"]}


def _one_task(st, pid):
    role = call(st, "project-show", {"projectId": pid})["data"]["roles"][0]["name"]
    return {"key": "a", "title": "T", "role": role, "objective": "o", "acceptance": "", "dependsOn": []}


def test_plan_is_consulted_agreed_by_everyone_below_approved_and_becomes_tasks(st, lm):
    d, pid, at = _item(st)
    started = call(st, "plan-start", at)["data"]
    rows = _tasks_of(st, pid)
    steps = [rows[i] for i in started["tasks"]]
    assert [t["kind"] for t in steps] == ["plan", "consult", "consult", "plan_final", "plan_approval", "plan_approval"]
    team = {e["id"] for e in d["employees"] if e["level"] == "specialist" and e["department"] == "Character"}
    assert {t["assignee_id"] for t in steps[1:3]} == team == {t["assignee_id"] for t in steps[4:]}  # the lead consults the team, and the team agrees
    assert "## Approach" in steps[0]["objective"] and "Accepted when: works" in steps[0]["inputs"]
    assert not call(st, "plan-start", at)["ok"]  # one round at a time
    assert not call(st, "plan-start", at | {"consultantIds": []})["ok"]
    assert "not finished" in call(st, "plan-approve", at)["error"]["message"]

    task = _one_task(st, pid)
    _run_all(st, lm, pid, started, _final([{**task, "key": "b", "title": "Second", "dependsOn": ["a"]}, {**task, "title": "First"}]))
    assert len(_tasks_of(st, pid)) == len(steps)  # nothing to execute before approval
    ai = {"appId": "app1", "actorId": specialist(d)["id"]}
    assert call(st, "plan-approve", at, who=ai)["error"]["code"] == "forbidden"

    done = call(st, "plan-approve", at)
    assert done["ok"], done
    first, second = done["data"]["created"]
    rows = _tasks_of(st, pid)
    assert rows[first]["title"] == "First" and rows[first]["item_id"] == at["itemId"] and rows[first]["assignee_id"]
    assert rows[second]["depends_on"] == f"{started['finalTaskId']};{first}"
    assert "THE APPROACH" in call(st, "task-brief", {"projectId": pid, "taskId": first})["data"]["user"]
    assert rows[started["finalTaskId"]]["review_status"] == "approved"
    assert vcall(st, "project", "plan-list", {"projectId": pid})["data"]["items"][0]["status"] == "approved"
    assert not call(st, "plan-approve", at)["ok"]  # approving twice must not create the tasks twice


def test_one_refusal_redoes_the_round_and_after_three_it_goes_up(st, lm):
    d, pid, at = _item(st)
    started = call(st, "plan-start", at)["data"]
    plan = _final([_one_task(st, pid)])
    n = started["tasks"].index(started["finalTaskId"])
    round_ = [*("notes" for _ in range(n)), plan, _agree(), _agree("revise", "no tests")]  # one agrees, one does not
    lm.replies = round_ * 3
    out = call(st, "plan-run", at)["data"]
    assert (out["state"], out["created"], out["notes"]) == ("revise", [], "no tests") and len(out["ran"]) == 3 * len(round_)
    rows = _tasks_of(st, pid)
    drafts = sorted((t for t in rows.values() if t["kind"] == "plan"), key=lambda t: t["id"])
    assert len(drafts) == 3 and "no tests" in drafts[1]["inputs"]  # each redo hears why
    up = next(t for t in rows.values() if t["kind"] == "consult_up")
    owner = next(e for e in d["employees"] if e["level"] == "owner")
    assert up["assignee_id"] == owner["id"] and "no tests" in up["inputs"]  # the lead takes it to the level above
    assert "not agreed" in call(st, "plan-approve", at)["error"]["message"]
    assert call(st, "plan-start", at | {"notes": "add tests"})["ok"]


def test_an_unusable_plan_creates_nothing(st, lm):
    d, pid, at = _item(st)
    started = call(st, "plan-start", at)["data"]
    _run_all(st, lm, pid, started, _final([{**_one_task(st, pid), "role": "Nobody"}]))
    assert "Nobody" in call(st, "plan-approve", at)["error"]["message"]
    assert len(_tasks_of(st, pid)) == len(started["tasks"])


def test_idea_to_milestones_epics_stories_and_a_team_lead(st, lm):
    d = make(st)["data"]
    pid = call(st, "project-create", {"name": "Top down", "divisionId": d["divisionId"]})["data"]["projectId"]
    at = {"projectId": pid}
    lead = next(x for x in d["employees"] if x["level"] == "lead")
    wf = call(st, "workflow-add", {"name": "Make", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tpl(st, lead["role_template_id"]), "dependsOn": []}]})["data"]["workflow"]["id"]
    call(st, "plan-settings", at | {"idea": "A thriller people finish"})

    def hand_over(target, last):
        started = call(st, "plan-start", at | target)["data"]
        assert "A thriller people finish" in _tasks_of(st, pid)[started["tasks"][0]]["inputs"]
        lm.replies = _replies(started, json.dumps({"openItems": []} | last))
        ran = call(st, "plan-run", at | target)["data"]
        assert (ran["state"], ran["created"]) == ("ready", []), ran  # a person still has to approve
        out = call(st, "plan-approve", at | target)
        assert out["ok"], out
        return out["data"]["created"]

    m = hand_over({}, {"plan": "p", "milestones": [{"name": "Beta", "goal": "usable"}], "workflow": f"Make ({wf})"})[0]
    assert call(st, "plan-settings", at)["data"]["workflowId"] == wf  # the product owner chose how the product is made
    e = hand_over({"milestoneId": m}, {"plan": "p", "epics": [{"title": "Accounts", "goal": "people can return"}]})[0]
    w = hand_over({"epicId": e}, {"plan": "p", "items": [{"title": "Sign up", "description": "d"}]})[0]
    hand_over({"itemId": w, "track": "detail"}, {"plan": "p", "description": "in depth", "acceptance": "a", "teamLead": f"{lead['name']} ({lead['id']})"})
    status = call(st, "plan-status", at)["data"]
    item = next(i for i in status["items"] if i["id"] == w)
    assert (item["milestone_id"], item["epic_id"], item["description"], item["lead_id"], item["status"]) == (m, e, "in depth", lead["id"], "ready")
    work = call(st, "plan-start", at | {"itemId": w})["data"]
    assert _tasks_of(st, pid)[work["tasks"][0]]["assignee_id"] == lead["id"]  # the lead the story was given to plans its tasks


def test_qa_and_audit_have_their_own_plans_and_wait_for_the_work(st, lm):
    d, pid, at = _item(st)
    plan = _final([_one_task(st, pid)])
    lead = next(e["id"] for e in d["employees"] if e["level"] == "lead")
    assert "leadId" in call(st, "plan-start", at | {"track": "qa"})["error"]["message"]  # this team has no QA person: say who
    q = call(st, "plan-start", at | {"track": "qa", "leadId": lead})["data"]
    _run_all(st, lm, pid, q, plan)
    assert "work plan first" in call(st, "plan-approve", at | {"track": "qa"})["error"]["message"]
    w = call(st, "plan-start", at)["data"]
    _run_all(st, lm, pid, w, plan)
    built = call(st, "plan-approve", at)["data"]["created"]
    check = call(st, "plan-approve", at | {"track": "qa"})["data"]["created"][0]
    assert _tasks_of(st, pid)[check]["depends_on"] == ";".join([q["finalTaskId"], *built])


def test_agreement_alone_creates_the_work_only_when_the_project_says_so(st, lm):
    d, pid, at = _item(st)
    ai = {"appId": "app1", "actorId": specialist(d)["id"]}
    assert not call(st, "plan-settings", {"projectId": pid, "approver": "lead"}, who=ai)["ok"]
    assert call(st, "plan-settings", {"projectId": pid, "approver": "lead"})["data"] == {"approver": "lead"}
    started = call(st, "plan-start", at)["data"]
    lm.replies = _replies(started, _final([_one_task(st, pid)]))
    one = call(st, "plan-run", at | {"max": 1})["data"]
    assert (one["ran"], one["state"]) == (started["tasks"][:1], "planning")
    out = call(st, "plan-run", at)["data"]
    assert out["state"] == "approved" and len(out["created"]) == 1, out


def _team_flow(st):
    d = make(st)["data"]
    chosen = [next(e for e in d["employees"] if e["level"] == "specialist" and e["department"] == dept) for dept in ("Character", "Plot")]
    templates = [call(st, "tasktemplate-add", {"roleTemplateId": e["role_template_id"], "title": f"Work of {e['department']}", "objective": "o",
                                               "inputSpec": "the idea"})["data"]["task_template"]["id"] for e in chosen]
    wf = call(st, "workflow-add", {"name": "Make", "app": "kathasutra", "section": "Plot",
                                   "steps": [{"key": "a", "taskTemplateId": templates[0], "dependsOn": []}, {"key": "b", "taskTemplateId": templates[1], "dependsOn": ["a"]}]})
    return d, wf["data"]["workflow"]["id"]


def test_every_team_plans_and_agrees_before_its_work(st, lm):
    d, wf = _team_flow(st)
    assert [s["team"] for s in call(st, "workflow-show", {"workflowId": wf})["data"]["steps"]] == ["Character", "Plot"]
    call(st, "workflow-planning", {"workflowId": wf, "template": "## Why this way"})
    made = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "Planned teams"})["data"]
    pid = made["projectId"]
    rows = _tasks_of(st, pid)
    work = rows[made["tasks"]["a"]]
    gate = [rows[i] for i in work["depends_on"].split(";")]
    assert [t["kind"] for t in gate] == ["plan_final", "plan_approval"]
    draft = next(t for t in rows.values() if t["kind"] == "plan" and "Character" in t["title"])
    assert "## Why this way" in draft["objective"] and "Work of Character" in draft["inputs"]
    for cmd in ("task-run", "task-start"):  # whatever a screen thinks is runnable
        assert "agreed plan" in call(st, cmd, {"projectId": pid, "taskId": work["id"], "harness": "claude" if cmd == "task-start" else "lmstudio"})["error"]["message"]

    # the team refuses: the work now waits for a new round, not for the refused one
    mine = sorted((t for t in rows.values() if t.get("plan_for") == draft["plan_for"]), key=lambda t: t["id"])
    _run(st, lm, pid, [t["id"] for t in mine], ["draft", "notes", "final", _agree("revise", "too vague")])
    rows = _tasks_of(st, pid)
    waits = [rows[i] for i in rows[made["tasks"]["a"]]["depends_on"].split(";")]
    assert [t["kind"] for t in waits] == ["plan_final", "plan_approval"] and all(t["status"] == "todo" for t in waits)
    again = next(t for t in rows.values() if t["kind"] == "plan" and t["plan_for"] == draft["plan_for"] and t["id"] != draft["id"])
    assert "too vague" in again["inputs"]

    # the same workflow builds one story of an existing project
    item = vcall(st, "project", "item-save", {"projectId": pid, "title": "Chapter one"})["data"]["item"]
    run = call(st, "workflow-run", {"projectId": pid, "workflowId": wf, "itemId": item["id"]})
    assert run["ok"], run
    rows = _tasks_of(st, pid)
    assert all(rows[i]["item_id"] == item["id"] for i in run["data"]["tasks"].values())
    assert not call(st, "workflow-run", {"projectId": pid, "workflowId": wf, "itemId": item["id"]})["ok"]


def test_a_deviation_goes_up_the_line_one_level_at_a_time(st, lm):
    d, wf = _team_flow(st)
    made = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "Deviation"})["data"]
    pid, tid = made["projectId"], made["tasks"]["a"]
    by = {e["id"]: e for e in d["employees"]}
    rows = _tasks_of(st, pid)
    key = next(t["plan_for"] for t in rows.values() if t["kind"] == "plan_final" and "Character" in t["title"])
    _run(st, lm, pid, sorted(i for i, t in rows.items() if t.get("plan_for") == key), [_answers(), _agree()])
    lm.replies = ["DEVIATION: the idea does not say who the hero is"]
    out = call(st, "task-run", {"projectId": pid, "taskId": tid})["data"]
    rows = _tasks_of(st, pid)
    up = rows[out["askedAbove"]]
    assert out["status"] == "todo" and out["askedAbove"] in rows[tid]["depends_on"] and "who the hero is" in up["inputs"]
    assert by[up["assignee_id"]]["level"] == "lead" and by[up["assignee_id"]]["department"] == "Character"
    higher = call(st, "consult-up", {"projectId": pid, "taskId": up["id"], "question": "this changes the product"})["data"]
    assert by[_tasks_of(st, pid)[higher["taskId"]]["assignee_id"]]["level"] == "owner"
    top = call(st, "consult-up", {"projectId": pid, "taskId": higher["taskId"], "question": "only a person can say"})["data"]
    assert top == {"taskId": "", "forPerson": True} and _tasks_of(st, pid)[higher["taskId"]]["status"] == "blocked"


def _answers(about="A hero returns home"):
    return json.dumps({"this_input_is_about": about, "must_keep": ["the hero is nine"], "missing_or_assumed": [],
                       "risks": [{"task": "a", "risk": "tone drifts", "do": "keep it gentle"}], "change_to_standard_plan": "none"})


def test_the_standard_plan_comes_from_the_workflow_and_the_lead_only_fits_it_to_the_input(st, lm):
    d, wf = _team_flow(st)
    stages = call(st, "workflow-planning", {"workflowId": wf})["data"]["stages"]
    assert not call(st, "workflow-planning", {"workflowId": wf, "guidance": {"nowhere": "x"}})["ok"]
    call(st, "workflow-planning", {"workflowId": wf, "guidance": {"": "Never kill the dog.", **{s["id"]: "Stage rule." for s in stages}}})
    made = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "Framed"})["data"]
    pid = made["projectId"]
    rows = _tasks_of(st, pid)
    gate = [rows[i] for i in rows[made["tasks"]["a"]]["depends_on"].split(";")]
    assert [t["kind"] for t in gate] == ["plan_final", "plan_approval"]
    mine = [t for t in rows.values() if t.get("plan_for") == gate[0]["plan_for"]]
    assert len(mine) == 2  # one answer and one check, not draft, reviews, final and agreements

    def plan_of(task_id):
        ref = _tasks_of(st, pid)[task_id]["output_ref"]
        return call(st, "artifact-read", {"projectId": pid, "path": ref})["data"]["content"]

    _run(st, lm, pid, [gate[0]["id"]], [_answers()])
    plan = plan_of(gate[0]["id"])
    for part in ("A hero returns home", "- the hero is nine", "tone drifts → keep it gentle", "## Who does what, in order", "## Deliverables", "Never kill the dog."):
        assert part in plan, part
    _run(st, lm, pid, [gate[1]["id"]], [_agree("revise", "the age is missing")])
    assert "the hero is nine" in lm.requests[-1]["messages"][1]["content"]  # the check reads the joined plan
    rows = _tasks_of(st, pid)
    again = [rows[i] for i in rows[made["tasks"]["a"]]["depends_on"].split(";")]
    assert [t["kind"] for t in again] == ["plan_final", "plan_approval"] and again[0]["id"] != gate[0]["id"]
    assert "the age is missing" in again[0]["inputs"]
    _run(st, lm, pid, [t["id"] for t in again], [_answers("Second try"), _agree()])
    assert "Second try" in plan_of(again[0]["id"]) and "## Who does what, in order" in plan_of(again[0]["id"])
    out = call(st, "task-run", {"projectId": pid, "taskId": made["tasks"]["a"]})
    assert out["ok"] and "Second try" in lm.requests[-1]["messages"][1]["content"]  # the work reads the agreed plan


def _work_deps(tasks, row):
    """What a task waits for besides its team's plan."""
    return [d for d in row["depends_on"].split(";") if d and not tasks[d]["kind"].startswith(("plan", "consult"))]


def test_a_big_team_plans_and_a_failed_start_leaves_nothing_and_planners_have_a_skill(st, monkeypatch):
    d = make(st)["data"]
    emps = d["employees"]
    tt = call(st, "tasktemplate-add", {"roleTemplateId": emps[0]["role_template_id"], "title": "Long step", "objective": "o" * 3900, "inputSpec": "i" * 3900,
                                       "runtimes": "lmstudio"})["data"]["task_template"]["id"]
    wf = call(st, "workflow-add", {"name": "Big", "app": "kathasutra", "steps": [{"key": f"s{i}", "taskTemplateId": tt} for i in range(4)]})["data"]["workflow"]["id"]
    req = {"divisionId": d["divisionId"], "workflowId": wf, "name": "Big one"}

    real, made = studioprojects.task_add, []

    def fail_third(ctx, r):
        made.append(1)
        if len(made) == 3:
            raise ChakraError("validation_failed", "boom")
        return real(ctx, r)
    monkeypatch.setattr(studioprojects, "task_add", fail_third)
    assert not call(st, "project-start", req)["ok"]
    assert call(st, "project-list")["data"]["projects"] == []
    monkeypatch.setattr(studioprojects, "task_add", real)

    out = call(st, "project-start", req)  # the same name is free again, and the long task list fits
    assert out["ok"], out
    pid = out["data"]["projectId"]
    fill = next(t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if t["kind"] == "plan_final")
    brief = call(st, "task-brief", {"projectId": pid, "taskId": fill["id"]})["data"]
    assert "# Skill: Fit the standard plan to this input" in brief["system"] and "# Standard plan" in brief["user"]


def test_correction_is_verified_before_it_replaces_the_work_and_messages_are_signed(st, lm):
    d, pid, task, spec = work(st)
    run = lambda tid: call(st, "task-run", {"projectId": pid, "taskId": tid})["data"]  # noqa: E731
    lm.replies = ['{"title": "weak", "beats": [1]}']
    path = run(task["id"])["outputRef"]
    read = lambda: call(st, "artifact-read", {"projectId": pid, "path": path})["data"]["content"]  # noqa: E731
    note = call(st, "feedback-add", {"employeeId": spec["id"], "projectId": pid, "taskId": task["id"], "text": "Beat two is missing.", "priority": "critical"})["data"]["feedback"]
    status = lambda: next(f for f in call(st, "feedback-list", {})["data"]["items"] if f["id"] == note["id"])["status"]  # noqa: E731
    assert "critical" in call(st, "review-add", {"projectId": pid, "taskId": task["id"], "verdict": "approved"})["error"]["message"]

    fix, check = call(st, "feedback-correct", {"projectId": pid, "feedbackId": note["id"]})["data"]["tasks"]
    lm.replies = ['{"title": "better", "beats": [1, 2]}', '{"verdict": "revise", "notes": "Beat two is thin."}']
    run(fix)
    assert status() == "submitted" and "weak" in read()  # submitted is not adopted
    run(check)
    assert status() == "in_progress" and "weak" in read()  # refused: a second correction opened

    tasks = call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"]
    fix2, check2 = (next(t["id"] for t in tasks if t["kind"] == k and t["status"] == "todo") for k in ("correction", "verification"))
    brief = call(st, "task-brief", {"projectId": pid, "taskId": fix2})["data"]
    assert "# Skill: Correct your work" in brief["system"]
    lm.replies = ['{"title": "good", "beats": [1, 2]}', '{"verdict": "approve", "notes": "Gone."}']
    run(fix2)
    run(check2)
    assert status() == "applied" and "good" in read()

    sent = call(st, "message-list", {"projectId": pid})["data"]["messages"]
    assert sent and all(m["text"].endswith(f"— {m['from']['name']}, {m['from']['role']}") and m["from"]["role"] for m in sent)


def test_a_sprint_stops_at_its_limit_and_leaves_what_needs_a_person(st, lm):
    d, pid, task, spec = work(st)
    sprint = call(st, "sprint-create", {"projectId": pid, "name": "S", "start": "2026-01-01", "end": "2026-01-02"})["data"]["sprint"]["id"]
    person = call(st, "task-add", {"projectId": pid, "record": {"title": "Choose the cover", "assignee_id": spec["id"], "runtimes": "human"}})["data"]["task"]["id"]
    second = call(st, "task-add", {"projectId": pid, "record": {"title": "Next", "assignee_id": spec["id"]}})["data"]["task"]["id"]
    call(st, "task-plan", {"projectId": pid, "sprintId": sprint, "taskIds": [task["id"], person, second]})
    call(st, "sprint-start", {"projectId": pid, "sprintId": sprint})
    assert not call(st, "sprint-limits", {"projectId": pid, "tokens": -1})["ok"]
    assert not call(st, "sprint-limits", {"projectId": pid, "harness": "gpt"})["ok"]
    set_ = call(st, "sprint-limits", {"projectId": pid, "tokens": 100, "harness": "lmstudio"})["data"]
    assert set_["settings"]["tokens"] == 100.0 and set_["harnesses"][:5] == ["lmstudio", "opencode", "agy", "claude", "codex"]

    lm.replies = ['{"title": "T", "beats": [1]}']
    out = call(st, "sprint-run", {"projectId": pid})["data"]
    assert [r["taskId"] for r in out["ran"]] == [task["id"]] and out["stoppedBy"] == "tokens" and out["used"]["tokens"] == 100
    assert any("needs you" in w for w in out["waiting"]) and len(lm.requests) == 1

    estimate = call(st, "sprint-estimate", {"projectId": pid})["data"]
    assert estimate["tasksWithoutHistory"] == 1  # no history for this kind: unknown, not zero (the person's task is not counted)
    report = call(st, "sprint-report", {"projectId": pid})["data"]
    row = report["tasks"][0]
    assert report["tasksDone"] == 1 and 0 <= row["quality"] <= 100 and row["seconds"] >= 0 and row["tokens"] == 100 and row["harness"] == "lmstudio"
    assert call(st, "benchmarks", {})["data"]["rows"][0]["runs"] == 1


def test_opencode_runs_with_every_tool_denied_and_is_read_from_its_session(tmp_path, monkeypatch):
    from chakra_backend import harness
    export = json.dumps({"info": {"id": "ses_1", "model": {"providerID": "p", "id": "m"}, "tokens": {"input": 10, "output": 5, "reasoning": 1, "cache": {"read": 2, "write": 0}}},
                         "messages": [{"type": "user"}, {"type": "assistant", "content": [{"type": "reasoning", "text": "hm"}, {"type": "text", "text": "OK"}]}, {"type": "idle"}]})
    seen = []

    def fake(cmd, **kw):
        seen.append(cmd[1:3])
        return type("R", (), {"returncode": 0, "stderr": "", "stdout": export if cmd[1] == "session" else '{"type":"step","sessionID":"ses_1"}'})()
    monkeypatch.setattr(harness.shutil, "which", lambda name: name)
    monkeypatch.setattr(harness.subprocess, "run", fake)
    out = harness.execute("opencode", "brief", "p/m", tmp_path, 5)
    assert (out["answer"], out["model"], out["tokens"]["total"]) == ("OK", "p/m", 18)
    assert json.loads((tmp_path / "opencode.json").read_text())["permission"] == {"*": "deny"} and seen == [["run", "--standalone"], ["session", "export"]]


def test_a_list_of_every_other_cli_harness_also_allows_antigravity():
    from chakra_backend import delivery, studio
    task = {"runtimes": "lmstudio;claude;codex;opencode;human"}
    assert delivery.choose(task, {"harness": "agy", "model": ""}, {}) == ("agy", "")
    assert studio.runtimes_of("claude") == ["claude"] and studio.runtimes_of("") == []


def test_a_person_sees_projects_started_from_the_command_line(st):
    d = make(st)["data"]
    pid = call(st, "project-create", {"name": "From the CLI", "divisionId": d["divisionId"]}, who={})["data"]["projectId"]
    assert pid in [p["id"] for p in call(st, "project-list")["data"]["projects"]]  # the signed-in person of the app
    mine = {"appId": "app1", "actorId": specialist(d)["id"]}
    assert pid in [p["id"] for p in call(st, "project-list", who=mine)["data"]["projects"]]  # a member still sees it


def test_qa_is_given_the_plan_behind_the_work_it_checks():
    from chakra_backend import briefs

    rows = [{"id": "T1", "kind": "plan_final", "output_ref": "T1/plan.md", "depends_on": ""},
            {"id": "T2", "kind": "", "output_ref": "T2/work.md", "depends_on": "T1"},
            {"id": "T3", "kind": "qa_review", "depends_on": "T2"},
            {"id": "T4", "kind": "qa_signoff", "depends_on": "T3"}]

    class P:
        def rows(self, tab):
            return rows if tab == "Backlog" else []

    for check in (rows[2], rows[3]):
        assert [t["id"] for t in briefs._plans_of(P(), check)] == ["T1"]


def test_an_old_data_folder_is_never_given_a_second_empty_workforce(env):
    ctx = env.ctx()
    old = studio.studio_root(ctx).parent / "studio"
    old.mkdir(parents=True)
    (old / "dharma.sqlite").write_bytes(b"the real one")
    with pytest.raises(ChakraError, match="still at"):
        studio.studio_db(ctx)
    assert not (studio.studio_root(ctx) / "riddhi.sqlite").exists()


def test_planning_team_gives_an_app_its_planners_once(st):
    first = call(st, "planning-team", {"app": "kathasutra"})["data"]
    assert [e["level"] for e in first["employees"]] == ["director"] * 3 and len(first["roleTemplateIds"]) == 3  # manager, analyst, audit lead
    again = call(st, "planning-team", {"app": "kathasutra"})["data"]
    assert again["employees"] == [] and again["roleTemplateIds"] == first["roleTemplateIds"]  # nothing twice
    assert not call(st, "planning-team", {"app": "nope"})["ok"]


def test_a_riddhi_project_stays_paired_with_its_dharma_project_when_either_is_renamed(st):
    from chakra_backend import dhi, handover
    st.settings.set("projects_local_only", True)
    d = make(st)
    pid = call(st, "project-create", {"name": "DHI-CODE", "divisionId": d["data"]["divisionId"]})["data"]["projectId"]
    made = st.call("project", "create", {"appId": "app1", "actorId": "e1", "name": "DHI-CODE"})
    assert made["ok"], made
    sctx, cctx = handover._ctxs(st.ctx())
    assert handover._project(cctx, "DHI-CODE", sctx, pid)["id"] == made["data"]["projectId"]  # first use pairs them by name
    assert handover.pair_of(sctx, pid) == made["data"]["projectId"]
    ren = st.call("project", "update", {"appId": "app1", "actorId": "e1", "projectId": made["data"]["projectId"], "name": "Real name"})
    assert ren["ok"], ren
    assert handover._project(cctx, "DHI-CODE", sctx, pid)["name"] == "Real name"  # found by the pair, not by the old name
    row = next(x for x in handover.projects_list(st.ctx(), {})["projects"] if x["riddhi"] and x["riddhi"]["id"] == pid)
    assert row["dharma"]["name"] == "Real name"


def test_how_teams_plan_is_a_samanvaya_policy_row(st):
    from chakra_backend import planning
    s = st.ctx()
    assert planning.rule(s, "Plot")["backlog"] and planning.rule(s, "Plot")["max_rounds"] == 3 and not planning.rule(s, "Strategy")["backlog"]
    ok = st.call("policy", "save", {"dataSource": "virtual", "id": "planning:strategy", "kind": "planning", "name": "strategy", "data": {"backlog": True, "max_rounds": 2}})
    assert ok["ok"], ok
    got = planning.rule(s, "Strategy")
    assert (got["max_rounds"], got["max_audit_rounds"], got["backlog"]) == (2, 3, True)
    bad = st.call("policy", "save", {"dataSource": "virtual", "kind": "planning", "name": "x", "data": {"max_rounds": 0}})
    assert bad["error"]["code"] == "validation_failed"


def test_owner_review_points_stop_after_a_stage_and_can_be_switched_off(st):
    from chakra_backend import reviewpoints
    d = make(st)["data"]
    emps = {e["role_template_id"]: e for e in d["employees"]}
    s1 = call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "position": 1, "name": "Pitch", "description": "g", "output": "o"})["data"]["stage"]["id"]
    s2 = call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "position": 2, "name": "Bible", "description": "g", "output": "o"})["data"]["stage"]["id"]
    tts = [call(st, "tasktemplate-add", {"roleTemplateId": r, "title": f"T{r}", "objective": "o", "runtimes": "claude;lmstudio"})["data"]["task_template"]["id"] for r in list(emps)[:2]]
    wf = call(st, "workflow-add", {"name": "Two stages", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tts[0], "stage": s1}, {"key": "b", "taskTemplateId": tts[1], "dependsOn": ["a"], "stage": s2}]})["data"]["workflow"]["id"]
    out = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "Reviewed", "reviewAfter": [s1]})["data"]
    rows = lambda: {t["id"]: t for t in call(st, "task-list", {"projectId": out["projectId"], "scope": "all"})["data"]["tasks"]}  # noqa: E731
    t = rows()
    rev = next(x for x in t.values() if x["kind"] == "owner_review")
    a, b = t[out["tasks"]["a"]], t[out["tasks"]["b"]]
    assert rev["title"] == "Owner reviews: Pitch" and rev["runtimes"] == "human" and a["id"] in rev["depends_on"].split(";") and rev["id"] in b["depends_on"].split(";")
    assert call(st, "review-points", {"projectId": out["projectId"]})["data"]["after"] == [s1]
    gone = call(st, "review-points", {"projectId": out["projectId"], "stages": []})["data"]
    assert gone["removed"] == [rev["id"]] and rev["id"] not in rows()[b["id"]]["depends_on"].split(";") and rows()[rev["id"]]["status"] == "done"
    again = call(st, "review-points", {"projectId": out["projectId"], "stages": [s1]})["data"]
    new = next(x for x in rows().values() if x["id"] in again["added"])
    # a rejected review sends the stage back with the owner's comment
    sc = studio.studio_ctx(st.ctx())
    sctx = studioprojects._p(sc, {"projectId": out["projectId"], "appId": "app1", "actorId": "e1"})
    studioprojects.task_update(sc, {"projectId": out["projectId"], "appId": "app1", "actorId": "e1", "taskId": a["id"], "record": {"status": "done"}})
    back = reviewpoints.reject(sc, sctx, rows()[new["id"]], "Pitch is too thin", "e1")
    assert back == [a["id"]] and rows()[a["id"]]["status"] == "todo" and any(f["text"] == "Pitch is too thin" for f in studio._rows(sc, "feedback"))


def test_a_task_only_a_person_can_do_is_done_when_the_person_finishes(st):
    from chakra_backend import handover
    st.settings.set("projects_local_only", True)
    d = make(st)["data"]
    emps = {e["role_template_id"]: e for e in d["employees"]}
    r = list(emps)[0]
    tt = call(st, "tasktemplate-add", {"roleTemplateId": r, "title": "Owner approves", "objective": "o", "runtimes": "human"})["data"]["task_template"]["id"]
    wf = call(st, "workflow-add", {"name": "Human step", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tt}]})["data"]["workflow"]["id"]
    out = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "Human flow"})["data"]
    assert st.call("project", "create", {"appId": "app1", "actorId": "e1", "name": "Human flow"})["ok"]
    made = handover.create(studio.studio_ctx(st.ctx()), {"projectId": out["projectId"], "taskId": out["tasks"]["a"], "appId": "app1", "actorId": "e1"})
    done = handover.complete(st.ctx(), {"humanTaskRef": made["humanTaskRef"], "result": "ok", "actorId": "e1"})
    assert done["status"] == "done"  # it is not asked again


def test_a_story_closes_only_after_the_work_is_checked_against_its_approved_plan(st, lm):
    d, pid, at = _item(st)
    started = call(st, "plan-start", at)["data"]
    _run_all(st, lm, pid, started, _final([_one_task(st, pid)]))
    built = call(st, "plan-approve", at)["data"]["created"]
    rows = _tasks_of(st, pid)
    check = next(t for t in rows.values() if t["kind"] == "plan_check")
    assert check["assignee_id"] not in {rows[i]["assignee_id"] for i in [*built, started["finalTaskId"]]}  # not the planner, not the doer
    assert check["depends_on"].split(";") == [started["finalTaskId"], *built]

    def close():
        return vcall(st, "project", "item-save", {"projectId": pid, "itemId": at["itemId"], "status": "done"})

    def answer(verdict, status):
        return json.dumps({"verdict": verdict, "understanding": "a login", "checks": [{"planned": "T", "delivered": "x", "status": status, "evidence": "e"}]})

    assert "not been checked" in close()["error"]["message"]
    _run(st, lm, pid, [*built, check["id"]], ["work", answer("matches", "missing")])
    assert "missing: T" in close()["error"]["message"]  # a verdict of matches does not outvote a missing item
    assert call(st, "task-update", {"projectId": pid, "taskId": check["id"], "record": {"status": "todo"}})["ok"]
    _run(st, lm, pid, [check["id"]], [answer("matches", "met")])
    assert close()["ok"]


def test_a_plan_with_open_items_cannot_be_approved(st, lm):
    d, pid, at = _item(st)
    started = call(st, "plan-start", at)["data"]
    last = json.dumps({"plan": "p", "tasks": [_one_task(st, pid)], "openItems": ["which login provider?"]})
    _run_all(st, lm, pid, started, last)
    assert "which login provider?" in call(st, "plan-approve", at)["error"]["message"]
    assert len(_tasks_of(st, pid)) == len(started["tasks"])


def test_a_story_built_by_a_workflow_is_checked_and_can_wait_for_other_stories(st):
    d, pid, at = _item(st)
    lead = next(x for x in d["employees"] if x["level"] == "lead")
    wf = call(st, "workflow-add", {"name": "Track", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tpl(st, lead["role_template_id"]), "dependsOn": []}]})["data"]["workflow"]["id"]
    other = vcall(st, "project", "item-save", {"projectId": pid, "title": "Integration"})["data"]["item"]["id"]
    run = {"projectId": pid, "workflowId": wf}
    assert "no work to wait for" in call(st, "workflow-run", run | {"itemId": other, "after": [at["itemId"]]})["error"]["message"]
    first = call(st, "workflow-run", run | at)
    assert first["ok"], first
    second = call(st, "workflow-run", run | {"itemId": other, "after": [at["itemId"]]})
    assert second["ok"], second
    rows = _tasks_of(st, pid)
    mine = {t["id"] for t in rows.values() if t["item_id"] == at["itemId"]}
    step = rows[second["data"]["tasks"]["a"]]
    plan_or_step = [t for t in rows.values() if t["item_id"] == other]
    assert any(mine <= set(rows[d_]["depends_on"].split(";")) for d_ in [step["id"], *step["depends_on"].split(";")]) or any(mine <= set(t["depends_on"].split(";")) for t in plan_or_step)
    check = next(t for t in plan_or_step if t["kind"] == "plan_check")
    assert step["id"] in check["depends_on"].split(";") and check["assignee_id"] != step["assignee_id"]
    assert "not been checked" in vcall(st, "project", "item-save", {"projectId": pid, "itemId": other, "status": "done"})["error"]["message"]


def test_work_on_a_repository_is_a_story_in_the_repositorys_one_project(st):
    d, pid, _ = _item(st)
    lead = next(x for x in d["employees"] if x["level"] == "lead")
    wf = call(st, "workflow-add", {"name": "Repo track", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tpl(st, lead["role_template_id"]), "dependsOn": []}]})["data"]["workflow"]["id"]
    ask = {"name": "my-repo", "divisionId": d["divisionId"], "workflowId": wf, "title": "First change", "description": "Do it."}
    first = call(st, "repo-work", ask)
    assert first["ok"], first
    made = first["data"]["projectId"]
    second = call(st, "repo-work", ask | {"projectId": made, "name": "renamed-repo", "title": "Second change"})
    assert second["ok"] and second["data"]["projectId"] == made and second["data"]["storyId"] != first["data"]["storyId"], second
    rows = _tasks_of(st, made)
    assert rows[first["data"]["tasks"][0]]["sprint_id"] and rows[second["data"]["tasks"][0]]["sprint_id"] == rows[first["data"]["tasks"][0]]["sprint_id"]
    bad = call(st, "repo-work", ask | {"name": "never-made", "workflowId": "WF999"})
    assert not bad["ok"] and "never-made" not in [x["name"] for x in call(st, "project-list", {})["data"]["projects"]]


def test_repo_work_takes_the_chosen_product_owner_and_leaves_the_other_product_owners_out(st):
    d, _, _ = _item(st)
    leads = [x for x in d["employees"] if x["level"] == "lead"]
    ctx = studio.studio_ctx(st.ctx())
    for lead in leads[:2]:  # two product owners of the division's apps (section "Product")
        ctx.db.execute("UPDATE c_virtual_employees SET section = 'Product', level = 'owner' WHERE id = ?", (lead["id"],))
    ctx.db.commit()
    mine, other = leads[0]["id"], leads[1]["id"]
    wf = call(st, "workflow-add", {"name": "Repo track", "app": "kathasutra", "steps": [{"key": "a", "taskTemplateId": tpl(st, next(x for x in d["employees"] if x["id"] not in (mine, other))["role_template_id"]), "dependsOn": []}]})["data"]["workflow"]["id"]
    ask = {"name": "app-one", "divisionId": d["divisionId"], "workflowId": wf, "title": "Change", "description": "Do it."}
    made = call(st, "repo-work", ask | {"productOwnerId": mine})
    assert made["ok"], made
    members = {m["employeeId"]: m for m in call(st, "project-show", {"projectId": made["data"]["projectId"]})["data"]["members"]}
    assert members[mine]["isProductOwner"] and other not in members
    assert [i for i, m in members.items() if m["isProductOwner"]] == [mine]
    wrong = call(st, "repo-work", ask | {"name": "app-two", "productOwnerId": "VE9999"})
    assert not wrong["ok"] and "product owner" in wrong["error"]["message"]


def test_a_decided_proposal_is_done_without_an_artifact_review(st):
    d, pid = project(st)
    t = call(st, "task-add", {"projectId": pid, "record": {"title": "Proposal: dark mode", "kind": "proposal", "description": "Add a dark theme."}})["data"]["task"]["id"]
    assert call(st, "task-update", {"projectId": pid, "taskId": t, "record": {"status": "waiting_on_human"}})["ok"]
    done = call(st, "task-update", {"projectId": pid, "taskId": t, "record": {"status": "done", "output_ref": "approved"}})
    assert done["ok"] and done["data"]["task"]["review_status"] == "none" and done["data"]["task"]["output_ref"] == "approved"
