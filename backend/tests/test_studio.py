import json
import os

import pytest

from chakra_backend.localsheets import LocalSheets, RoutingSheets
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
    env.studio = tmp_path / "studio"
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
        assert (st.studio / "employees" / e["id"] / "knowledge").is_dir()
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
    (st.studio).mkdir(parents=True, exist_ok=True)
    (st.studio / "names.json").write_text(json.dumps({"first": ["Asha", "Bina"], "last": ["Rao"]}))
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


def test_studio_sync_needs_no_google_and_writes_workbooks(st):
    make(st)
    out = call(st, "sync")["data"]
    assert out["pushed"] > 0 and out["pendingLeft"] == 0 and all(r["ok"] for r in out["results"])
    ws = LocalSheets(st.studio)
    rows = ws.read("local:studio.xlsx", "VirtualEmployee")
    assert rows[0][:3] == ["id", "name", "division_id"] and len(rows) == 7
    assert call(st, "status")["data"]["dirty"] == 0


def test_locked_workbook_keeps_rows_dirty_then_syncs_later(st, monkeypatch):
    make(st)
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
    out = call(st, "sync")["data"]
    assert not all(r["ok"] for r in out["results"]) and out["pendingLeft"] > 0
    monkeypatch.setattr(os, "replace", real)
    out = call(st, "sync")["data"]
    assert all(r["ok"] for r in out["results"]) and out["pendingLeft"] == 0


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
    ws = LocalSheets(st.studio)
    assert ws.tab_names(f"local:projects/{pid}/project.xlsx") == ["Roles", "Members", "Sprints", "Backlog", "Archive", "TimeLog", "WorkLog", "Reviews"]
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


def test_project_rows_reach_the_local_workbook_and_survive_a_lock(st, monkeypatch):
    d, pid = project(st)
    call(st, "task-add", {"projectId": pid, "record": {"title": "Pitch check"}})
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
    out = call(st, "project-sync", {"projectId": pid})["data"]
    assert out["errors"] and out["pendingLeft"] > 0
    monkeypatch.setattr(os, "replace", real)
    out = call(st, "project-sync", {"projectId": pid})["data"]
    assert not out["errors"] and out["pendingLeft"] == 0
    rows = LocalSheets(st.studio).read(f"local:projects/{pid}/project.xlsx", "Backlog")
    assert rows[0][:2] == ["id", "title"] and rows[1][1] == "Pitch check"
    assert len(LocalSheets(st.studio).read(f"local:projects/{pid}/project.xlsx", "Members")) == 7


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


@pytest.mark.skipif(__import__("shutil").which("git") is None, reason="git not installed")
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


def test_artifact_save_without_git(st, monkeypatch):
    d, pid = project(st)
    monkeypatch.setattr("shutil.which", lambda _n: None)
    out = call(st, "artifact-save", {"projectId": pid, "path": "a.md", "content": "x", "reason": "r"})
    assert out["error"]["code"] == "git_unavailable"
    assert not (st.studio / "projects" / pid / "artifacts").exists()


# ---- porting
import hashlib  # noqa: E402
from pathlib import Path  # noqa: E402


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
            writes.store(st.ctx(), content, {**r, **cols})


def dbm_rows(st):
    from chakra_backend import db as dbm
    return dbm.effective_rows(st._db, st.registry.get("port_map"))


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
    assert rep["assets"] == 9 and Path(rep["path"]).is_file()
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
    assert call(st, "sync")["data"]["pendingLeft"] == 0
    assert (moved / "studio" / "studio.xlsx").is_file() and not (tmp_path / "studio" / "studio.xlsx").exists()
    assert (moved / "studio" / "employees").is_dir() is True
    assert call(st, "status")["data"]["folder"] == str(moved / "studio")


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
    assert b["depends_on"] == a["id"] and c["depends_on"] == f"{a['id']};{b['id']}" and "A short story." in a["inputs"] and "A short story." not in b["inputs"]  # only the first step carries the project input; later steps get the earlier steps' work
    assert all(t["sprint_id"] == out["sprintId"] for t in tasks.values())
    assert call(st, "sprint-list", {"projectId": out["projectId"]})["data"]["sprints"][0]["status"] == "active"
    assert call(st, "project-start", {"divisionId": div, "workflowId": wf, "name": "Story one"})["ok"] is False  # the name is taken


# ---- task brief and the LM Studio runner
import threading  # noqa: E402
from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: E402


class FakeLmStudio:
    """A local HTTP server speaking LM Studio's chat API: replies come from a queue, requests are kept."""

    def __init__(self):
        self.replies, self.requests = [], []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                text = outer.replies.pop(0) if outer.replies else "{}"
                data = json.dumps({"model": body["model"] + "-q4", "choices": [{"message": {"role": "assistant", "content": text}}], "usage": {"total_tokens": 100}}).encode()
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
    ctx, content = st.ctx(), st.registry.get("skills")
    sk = {c: "" for c in content.columns} | {"id": "SK001", "name": "five-point-beats", "status": "active"}
    from chakra_backend import studio as stu
    stu._store_no_commit(ctx, content, sk)
    ctx.db.commit()
    root = studio_root(st.ctx())
    (root / "skills").mkdir(parents=True, exist_ok=True)
    (root / "skills" / "SK001.md").write_text("Write five beats.", "utf-8")
    pack_id = call(st, "division-show", {"divisionId": d["divisionId"]})["data"]["division"]["genre_pack_id"]
    (root / "genres" / pack_id).mkdir(parents=True)
    (root / "genres" / pack_id / "rules.md").write_text("Pressure on perception.", "utf-8")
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
    out = call(st, "task-run", {"projectId": pid, "taskId": task["id"]})["data"]
    assert (out["outcome"], out["status"], out["attempts"], out["model"]) == ("success", "done", 1, "qwen-q4")
    req = lm.requests[0]
    assert req["model"] == "qwen" and req["messages"][0]["role"] == "system" and req["response_format"]["json_schema"]["schema"]["required"] == ["title", "beats"]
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
    assert not out["ok"] and "cannot reach LM Studio" in out["error"]["message"]
    row = next(t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"] if t["id"] == task["id"])
    assert row["status"] == "todo"
    assert call(st, "worklog-list", {"projectId": pid})["data"]["entries"][0]["outcome"] == "failed"


def test_run_refuses_a_task_not_meant_for_lm_studio_or_without_a_model(st, lm, monkeypatch):
    d, pid, task, spec = work(st, runtimes="claude")
    assert "may only run on claude" in call(st, "task-run", {"projectId": pid, "taskId": task["id"]})["error"]["message"]
    monkeypatch.delenv("CHAKRA_LMSTUDIO_MODEL")
    t2 = call(st, "task-add", {"projectId": pid, "record": {"title": "Free", "assignee_id": spec["id"]}})["data"]["task"]
    assert "model is required" in call(st, "task-run", {"projectId": pid, "taskId": t2["id"]})["error"]["message"]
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
    assert (studio_root(st.ctx()) / "skills" / f"{s['id']}.md").read_text("utf-8").startswith("Say pass or rework.")
    call(st, "skill-update", {"skillId": s["id"], "text": "New text."})
    assert (studio_root(st.ctx()) / "skills" / f"{s['id']}.md").read_text("utf-8") == "New text.\n"
    d = make(st)["data"]
    gone = call(st, "division-retire", {"divisionId": d["divisionId"]})["data"]["division"]
    assert gone["status"] == "retired" and all(e["status"] == "retired" for e in call(st, "employee-list", {"divisionId": d["divisionId"], "includeRetired": True})["data"]["items"])
    assert d["divisionId"] not in [x["id"] for x in call(st, "division-list")["data"]["items"] if x["status"] == "active"]
