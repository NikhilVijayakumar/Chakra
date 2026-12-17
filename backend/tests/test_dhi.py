import sqlite3
import importlib.util
import json
from pathlib import Path

import pytest

from chakra_backend import dhi, dhiapproval, dhirun, dhitelegram, studio

_spec = importlib.util.spec_from_file_location("dhi_studio_seed", Path(__file__).resolve().parents[2] / "scripts" / "dhi_studio_seed.py")
seed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(seed)

APP = {"appId": "app1", "actorId": "e1"}  # a signed-in person with access to the app


@pytest.fixture
def d(synced):
    synced.settings.set("telegram_bot_token", "T")
    synced.mailer.mails = []
    synced.sheets.tabs["App"][1][1] = "Dhi"
    synced.sheets.tabs["App"][1][5] = "200"  # newer than the cached row
    synced.sheets.tabs["Designation"][1] = ["g1", "Director", "active", "200"]
    synced.call("sync", "run")
    return synced


def ok(env, cmd, req):
    out = env.call("dhi", cmd, req)
    assert out["ok"], out
    return out["data"]


def approve_start(env, req):
    approval = ok(env, "advise", APP | req)["approval"]
    assert approval["status"] == "pending"
    ok(env, "review-decide", APP | {"projectId": "start", "taskId": approval["id"], "decision": "approve"})
    said = dhi.model_answer

    def with_ceo(ctx, rt, m, system, user, web=False, **kw):  # the CEO creates the project; the rest is the test's model
        return user.split("yours to change:\n", 1)[1] if "has no project yet" in user else said(ctx, rt, m, system, user, web, **kw)

    dhi.model_answer = with_ceo
    try:
        dhiapproval.dispatch(env.ctx())
    finally:
        dhi.model_answer = said
    active = next(item for item in ok(env, "review-list", APP)["dispatches"] if item["id"] == approval["id"])
    assert active["status"] == "started", active
    return dhi.get(env.ctx(), "runs", active["runId"])


def code(env, cmd, req):
    return env.call("dhi", cmd, req)["error"]["code"]



def test_workflow_start_decision_is_atomic_across_connections(tmp_path, monkeypatch):
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from threading import Barrier, local
    from types import SimpleNamespace

    from chakra_backend.errors import ChakraError

    path = tmp_path / "approval.sqlite"
    current = local()
    ctx = SimpleNamespace(now=lambda: 1_700_000_000)
    monkeypatch.setattr(dhi, "db", lambda _: current.db)
    monkeypatch.setattr(dhi, "allowed", lambda _, actor: {"company"})
    monkeypatch.setattr(dhi, "log", lambda *args: None)
    monkeypatch.setattr(dhiapproval, "is_director", lambda _, actor: actor in {"first", "second"})
    barrier = Barrier(2)

    def open_db():
        db = sqlite3.connect(path, timeout=5)
        db.row_factory = sqlite3.Row
        current.db = db
        return db

    with closing(open_db()):
        approval = dhiapproval.request_service_notice(ctx, {"kind": "test"}, "2026-12-15", "Test", "Brief", ["company"])["approval"]

    def decide(actor):
        with closing(open_db()):
            barrier.wait(timeout=5)
            try:
                decision = dhiapproval.decide(ctx, actor, approval["id"], "approve", "one_time", "")
                return decision["approvalStatus"]
            except ChakraError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(decide, ["first", "second"])) == ["queued", "validation_failed"]
    with closing(open_db()):
        changed = dhiapproval.change_standing(ctx, "second", approval["id"], "ai_decides", "2030-01-01")
        assert changed["approvalStatus"] == "ai_decides"
        approval_row = current.db.execute("SELECT status,decided_by,grant_by FROM workflow_approvals").fetchone()
        assert approval_row["decided_by"] in {"first", "second"}
        assert (approval_row["status"], approval_row["grant_by"]) == ("queued", "second")
        assert dhiapproval.standing(ctx, "first")[0]["expiresOn"] == "2030-01-01"


def test_reference_to_private_workflow_input_cannot_cross_projects(d):
    from chakra_backend import dhiproduct
    from chakra_backend.errors import ChakraError

    ctx = d.ctx()
    scope = sorted(dhi.allowed(ctx, "cli"))
    private = "Private release brief"
    marker = dhiproduct.store_input(ctx, "source", scope, private)
    assert private not in marker and dhiproduct.resolve_input(ctx, "source", "e1", marker)[0] == private
    with pytest.raises(ChakraError, match="does not belong"):
        dhiproduct.resolve_input(ctx, "different", "e1", marker)


def test_only_a_person_decides(d):
    rec = ok(d, "propose", {"title": "Publish the novel first", "summary": "Shortest path"})["recommendation"]
    assert code(d, "decide", {"id": rec["id"], "decision": "approved"}) == "forbidden"  # the CLI, an agent
    assert code(d, "decide", APP | {"actorId": "e2", "id": rec["id"], "decision": "approved"}) == "forbidden"  # inactive
    assert ok(d, "decide", APP | {"id": rec["id"], "decision": "approved"})["recommendation"]["decided_by"] == "e1"
    plan = {"kind": "monthly_plans", "record": {"month": "2026-12", "product": "70", "status": "approved"}}
    assert code(d, "record-save", plan) == "forbidden"
    row = ok(d, "record-save", APP | plan)["row"]
    assert code(d, "record-save", {"kind": "monthly_plans", "id": row["id"], "record": {"product": "10"}}) == "forbidden"
    assert code(d, "record-delete", {"kind": "monthly_plans", "id": row["id"]}) == "forbidden"
    assert code(d, "record-save", APP | {"kind": "monthly_plans", "record": {"month": "x", "product": "90", "rnd": "20"}}) == "validation_failed"


def test_external_work_is_the_signed_in_persons(d):
    me = dhi.employees(d.ctx())["e1"]
    row = ok(d, "record-save", APP | {"kind": "external_work", "record": {"what": "Drafted the pitch in an assistant", "person": "Someone Else", "hours": "3",
                                                                            "division": "KathaSutra Plot - Romantic drama", "tool": "assistant", "why_outside": "no_tool_yet"}})["row"]
    assert row["person"] == me and row["status"] == "in_progress" and row["brought_back"] == "no"  # not who the form said
    again = ok(d, "record-save", APP | {"kind": "external_work", "id": row["id"], "record": {"what": row["what"], "person": "Another", "status": "done"}})["row"]
    assert again["person"] == me and again["status"] == "done" and again["hours"] == "3"
    assert code(d, "record-save", APP | {"kind": "external_work", "record": {"what": "x", "hours": "many"}}) == "validation_failed"
    assert code(d, "record-save", APP | {"kind": "external_work", "record": {"what": "x", "tool": "magic"}}) == "validation_failed"


def test_external_hours_reach_kaala_once(d):
    seed.seed(studio.studio_ctx(d.ctx()))
    proj = d.call("project", "create", APP | {"name": "Dhi", "link": "existing-sheet"})
    assert proj["ok"], proj
    rec = {"what": "Costed the plan in a spreadsheet", "hours": "3", "division": "Dhi Finance", "tool": "spreadsheet"}
    row = ok(d, "record-save", APP | {"kind": "external_work", "record": rec})["row"]
    assert row["kaala"].startswith("posted:")
    total = lambda: d.call("report", "timesheet", APP | {"projectId": proj["data"]["projectId"]})["data"]["total"]  # noqa: E731
    assert total() == 3
    ok(d, "record-save", APP | {"kind": "external_work", "id": row["id"], "record": {**rec, "what": "Costed the plan in a spreadsheet, again"}})
    assert total() == 3  # saved again, not posted twice
    ok(d, "record-save", APP | {"kind": "external_work", "id": row["id"], "record": {**rec, "hours": "5"}})
    assert total() == 5  # a changed number replaces the entry
    assert code(d, "record-save", APP | {"kind": "external_work", "record": {**rec, "division": "Nowhere"}}) == "validation_failed"
    other = ok(d, "record-save", APP | {"kind": "external_work", "record": {**rec, "division": "Dhi Legal", "hours": "0"}})["row"]
    assert other["kaala"] == "no hours"
    rep = ok(d, "external-report", APP)
    assert rep["total"] == 2 and rep["hours"] == 5 and rep["steps"][0]["division"] in ("Dhi Finance", "Dhi Legal")


def test_ext_chat_logs_for_the_linked_person(d, monkeypatch):
    queue, sent = [], []

    def api(token, method, body, timeout=30):
        if method == "getUpdates":
            return list(queue)
        sent.append((str(body["chat_id"]), body["text"]))
        return {}

    monkeypatch.setattr(dhitelegram, "api", api)
    seed.seed(studio.studio_ctx(d.ctx()))
    msg = lambda n, text, chat=7: {"update_id": n, "message": {"chat": {"id": chat, "type": "private"}, "text": text}}  # noqa: E731
    secret = ok(d, "telegram-link", APP)["code"]
    queue[:] = [msg(1, "/ext", chat=9), msg(2, f"/start {secret}")]
    ok(d, "tick", {})
    assert not [t for c, t in sent if c == "9"]  # a stranger's /ext is not read
    answers = ["/ext", "dhi fin", "Costed it", "2", "1.5", "-"]
    for n, text in enumerate(answers, 10):
        queue[:] = [msg(n, text)]
        ok(d, "tick", {})
    rows = ok(d, "record-list", APP | {"kind": "external_work"})["rows"]
    assert len(rows) == 1 and rows[0]["person"] == dhi.employees(d.ctx())["e1"] and rows[0]["division"] == "Dhi Finance"
    assert rows[0]["tool"] == "spreadsheet" and rows[0]["hours"] == "1.5" and rows[0]["status"] == "in_progress"
    assert "Recorded EXT001" in sent[-1][1]
    queue[:] = [msg(20, "/ext"), msg(21, "nothing like this")]
    ok(d, "tick", {})
    assert sent[-1][1] == "No match." and len(ok(d, "record-list", APP | {"kind": "external_work"})["rows"]) == 1


def test_own_database(d):
    ok(d, "record-save", APP | {"kind": "profile", "record": {"attribute": "State", "value": "Kerala"}})
    assert (dhi.root(d.ctx()) / "dhi.sqlite").is_file()
    assert ok(d, "dashboard", APP)["pending"] == []


def shared_text(ctx) -> str:
    """Everything in the database all apps share."""
    sdb = studio.studio_db(ctx)
    return "".join(str(tuple(r)) for (t,) in sdb.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() for r in sdb.execute(f"SELECT * FROM {t}"))


def test_studio_employees_run_the_workflow_and_dhi_data_stays_home(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    seed.seed(studio.studio_ctx(d.ctx()))  # safe to run again
    team = ok(d, "team", APP)
    assert len({e["role"] for e in team["employees"]}) == len(team["employees"])
    ok(d, "record-save", APP | {"kind": "finance", "record": {"description": "SECRET-GPU", "amount": "5"}})
    seen = []
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: seen.append((system, user)) or json.dumps({"title": "T", "summary": "S", "risks": ["a", "b"]}))
    wf = {w["name"]: w for w in team["workflows"]}
    run = approve_start(d, {"workflow": wf["Licensing assessment"]["name"], "question": "q"})
    rec = dhi.get(d.ctx(), "recommendations", run["recommendation"])
    assert rec["status"] == "proposed" and rec["risks"] == "- a\n- b" and rec["review"]
    assert len(seen) == wf["Licensing assessment"]["steps"] and not any("SECRET-GPU" in u for _, u in seen)
    seen.clear()
    approve_start(d, {"workflow": "Financial review", "question": "q"})
    assert seen and all("SECRET-GPU" in u for _, u in seen)
    assert "SECRET-GPU" not in shared_text(d.ctx())


def test_talk_to_another_apps_employee_and_improve_them(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    sctx = studio.studio_ctx(d.ctx())
    d.sheets.tabs["App"].append(["app3", "Vani", "", "", "active", "300"])
    d.call("sync", "run")
    role = studio._simple_add("role_templates")(sctx, {"name": "Voice Lead", "app": "vani", "section": "Audio", "department": "Voice", "level": "director", "responsibility": "Voices."})["role_template"]
    other = studio.app_team_create(sctx, {"app": "vani", "roleTemplateIds": [role["id"]]})["employees"][0]
    mine = ok(d, "team", APP)["employees"][0]
    assert other["id"] in [c["id"] for c in ok(d, "colleagues", APP)["colleagues"]]
    seen = []
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: seen.append(system + user) or "reply")
    ok(d, "record-save", APP | {"kind": "finance", "record": {"description": "SECRET-GPU", "amount": "5"}})
    said = ok(d, "talk", APP | {"fromId": mine["id"], "toId": other["id"], "text": "What slowed you?"})["conversation"]
    assert said["reply"] == "reply" and "SECRET-GPU" not in seen[0]  # the colleague gets the question, not Dhi's data
    assert code(d, "feedback-give", {"fromId": mine["id"], "toId": other["id"], "text": "x"}) == "forbidden"
    ok(d, "feedback-give", APP | {"fromId": mine["id"], "toId": other["id"], "text": "Say the sample size"})
    ok(d, "talk", APP | {"fromId": mine["id"], "toId": other["id"], "text": "again"})
    assert "Say the sample size" in seen[-1]  # feedback changes how the employee answers


def test_weekly_hours_by_telegram(d, monkeypatch):
    from datetime import datetime
    queue, sent = [], []

    def api(token, method, body, timeout=30):
        if method == "getUpdates":
            return list(queue)
        sent.append((body["chat_id"], body["text"]))
        return {}

    monkeypatch.setattr(dhitelegram, "api", api)
    msg = lambda n, text, chat=7: {"update_id": n, "message": {"chat": {"id": chat, "type": "private"}, "text": text}}  # noqa: E731
    d.clock[0] = datetime(2026, 12, 13, 9).timestamp()  # a Sunday morning; the week is Sunday to Saturday
    secret = ok(d, "telegram-link", APP)["code"]
    queue[:] = [msg(1, "/hours 6", chat=9), msg(2, f"/start {secret}")]
    ok(d, "tick", {})
    assert [t for c, t in sent if str(c) == "9"] == []  # a stranger's hours are ignored
    mine = [t for c, t in sent if str(c) == "7"]
    assert mine[0] == "Linked. Dhi's notifications will arrive here."
    assert not [t for _, t in sent if "how many hours" in t]
    ok(d, "tick", {})  # schedule collection sees the newly linked recipient on the next tick
    start = next(i for i in ok(d, "review-list", APP)["items"] if i["title"] == "Sunday availability")
    ok(d, "review-decide", APP | {"projectId": "start", "taskId": start["taskId"], "decision": "approve"})
    ok(d, "tick", {})  # Sunday: the linked person is asked once, by name
    asked = [t for c, t in sent if str(c) == "7" and "how many hours" in t]
    assert len(asked) == 1 and "week" in asked[0]
    queue[:] = [msg(3, "/hours 6 novel"), msg(4, "/hours 400"), msg(5, "6")]  # not the form; too many; the answer
    ok(d, "tick", {})
    row = [r for r in dhi.rows(d.ctx(), "capacity") if r["week"] == "2026-12-13"]
    assert len(row) == 1 and row[0]["hours"] == 6 and row[0]["person"] == dhi.employees(d.ctx())["e1"]
    assert any("Recorded 6 h" in t for _, t in sent) and any("between 0 and 168" in t for _, t in sent)
    queue[:] = [msg(6, "/hours 4")]  # a change replaces, never adds a second row
    ok(d, "tick", {})
    assert [r["hours"] for r in dhi.rows(d.ctx(), "capacity")] == [4]
    d.clock[0] = datetime(2026, 12, 13, 18).timestamp()  # evening: no repeat for someone who answered
    before = len(sent)
    ok(d, "tick", {})
    assert not any("Reminder" in t for _, t in sent[before:])


def test_telegram(d, monkeypatch):
    queue, sent = [], []

    def api(token, method, body, timeout=30):
        if method == "getUpdates":
            return list(queue)
        sent.append((body["chat_id"], body["text"]))
        return {}

    monkeypatch.setattr(dhitelegram, "api", api)
    msg = lambda n, text, chat=7: {"update_id": n, "message": {"chat": {"id": chat, "type": "private"}, "text": text}}  # noqa: E731

    queue[:] = [msg(1, "/hours 5", chat=9), msg(2, "/start wrong", chat=9)]
    ok(d, "tick", {})
    assert sent == []  # strangers get no answer

    assert code(d, "telegram-link", APP | {"personId": "someone"}) == "forbidden"  # your own only
    secret = ok(d, "telegram-link", APP)["code"]
    queue[:] = [msg(3, f"/start {secret}"), msg(4, "/hours 5 novel"), msg(5, "/approve rec001")]
    ok(d, "tick", {})
    ok(d, "propose", {"title": "A", "summary": "B"})
    queue[:] = []
    ok(d, "tick", {})
    assert [t.split(chr(10))[0] for _, t in sent] == ["Linked. Dhi's notifications will arrive here.", "cli recommends REC001: A"]
    assert ok(d, "record-list", APP | {"kind": "capacity"})["rows"] == []  # not a chat
    assert dhi.rows(d.ctx(), "recommendations")[0]["status"] == "proposed"
    assert {m["person"] for m in ok(d, "message-list", APP)["messages"]} == {"e1"}

    ok(d, "record-save", APP | {"kind": "schedules", "id": "SCH001", "record": {"status": "on"}})
    queue[:] = []
    d.clock[0] = 10_000_000
    assert ok(d, "tick", {})["ran"] == ["SCH001"]
    assert ok(d, "tick", {})["ran"] == []
    ok(d, "record-save", APP | {"kind": "schedules", "id": "SCH001", "record": {"frequency": "daily"}})  # editable after it ran


def test_sheets_mirror(d):
    ok(d, "settings-save", APP | {"workbooks": {"finance": "fin"}})
    ok(d, "record-save", APP | {"kind": "budgets", "record": {"item": "GPU"}})
    assert ok(d, "sheets-push", APP)["pushed"] == ["Budgets", "Revenue and expenses"]
    ok(d, "sheets-push", APP)
    assert len(d.sheets.tabs["Budgets"]) == 2  # replaced, not appended twice
    assert "T" != ok(d, "telegram-status", APP).get("token")


def test_companies_are_separate_and_can_be_moved(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    got = ok(d, "companies", APP)
    assert got["group"] == "Bavans Group of Companies" and [c["name"] for c in got["companies"]] == ["Bavans Entertainment", "Bavans Software Solution"]
    ent, soft = (c["id"] for c in got["companies"])
    ok(d, "record-save", APP | {"company": soft, "kind": "finance", "record": {"description": "SECRET-SOFT", "amount": "7"}})
    assert ok(d, "record-list", APP | {"company": ent, "kind": "finance"})["rows"] == []
    assert ok(d, "dashboard", APP | {"company": soft})["revenue"] == 7
    seen = []
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: seen.append(user) or '{"title": "T", "summary": "S"}')
    approve_start(d, {"company": ent, "workflow": "Financial review", "question": "q"})
    assert not any("SECRET-SOFT" in u for u in seen)
    run = approve_start(d, {"workflow": "Financial review", "question": "q"})  # the whole group
    rec = dhi.get(d.ctx(), "recommendations", run["recommendation"])
    assert any("SECRET-SOFT" in u for u in seen) and rec["scope"] == [ent, soft]

    # whoever has Dhi sees every company; an old access list is ignored
    dhi.save(d.ctx(), "companies", soft, {**dhi.get(d.ctx(), "companies", soft), "employees": ["someone"]}, "test", "test")
    assert [c["id"] for c in ok(d, "companies", APP)["companies"]] == [ent, soft]
    assert rec["id"] in [r["id"] for r in ok(d, "recommendation-list", APP)["recommendations"]]

    assert code(d, "export", {}) == "forbidden"
    data = ok(d, "export", APP)["data"]
    assert [c["name"] for c in data["companies"]] == ["Bavans Entertainment", "Bavans Software Solution"]
    data["companies"][0]["name"] = "Nikhil Company"
    assert ok(d, "import", APP | {"data": data})["companies"] == ["Nikhil Company", "Bavans Software Solution (imported)"]
    new = next(c for c in ok(d, "companies", APP)["companies"] if c["name"] == "Nikhil Company")
    assert len(ok(d, "record-list", APP | {"company": new["id"], "kind": "portfolio"})["rows"]) == 6
    assert ok(d, "group-save", APP | {"name": "Nikhil Group"})["group"] == "Nikhil Group"
    assert code(d, "company-delete", APP | {"id": new["id"]}) == "validation_failed"


def test_a_company_has_its_own_virtual_employees(d):
    seed.seed(studio.studio_ctx(d.ctx()))
    sctx = studio.studio_ctx(d.ctx())
    d.sheets.tabs["App"].append(["app3", "Vani", "", "", "active", "300"])
    d.call("sync", "run")
    role = studio._simple_add("role_templates")(sctx, {"name": "Voice Lead", "app": "vani", "section": "Audio", "department": "Voice", "level": "director", "responsibility": "Voices."})["role_template"]
    studio.app_team_create(sctx, {"app": "vani", "roleTemplateIds": [role["id"]]})
    ent, soft = ok(d, "companies", APP)["companies"]
    assert ent["virtualEmployees"] == 0 and soft["virtualEmployees"] > 0
    assert {c["app"] for c in ok(d, "colleagues", APP | {"company": soft["id"]})["colleagues"]} == {"dhi", "vani"}
    assert ok(d, "colleagues", APP | {"company": ent["id"]})["colleagues"] == []
    assert code(d, "company-save", APP | {"id": ent["id"], "record": {"apps": ["vani"]}}) == "validation_failed"


def test_company_name_comes_from_the_environment(d, monkeypatch):
    monkeypatch.delenv("CHAKRA_COMPANY_NAME", raising=False)
    ent = ok(d, "companies", APP)["companies"][0]
    monkeypatch.setenv("CHAKRA_COMPANY_NAME", "Nikhil")
    got = ok(d, "companies", APP)
    assert got["group"] == "Nikhil Group of Companies" and [c["name"] for c in got["companies"]] == ["Nikhil Entertainment", "Nikhil Software Solution"]
    ok(d, "company-save", APP | {"id": ent["id"], "record": {"name": "Nikhil Entertainment", "description": "x"}})  # saved, not renamed
    ok(d, "group-save", APP | {"name": "Nikhil Group of Companies"})
    ok(d, "company-save", APP | {"id": got["companies"][1]["id"], "record": {"name": "Dev Tools"}})
    monkeypatch.setenv("CHAKRA_COMPANY_NAME", "Asha")
    got = ok(d, "companies", APP)
    assert got["group"] == "Asha Group of Companies" and [c["name"] for c in got["companies"]] == ["Asha Entertainment", "Dev Tools"]


def test_in_riddhi_dhi_lists_no_people_and_other_tools_stay_out(d):
    here = APP | {"dataSource": "virtual"}
    names = [p["id"] for p in ok(d, "schema", here)["people"]]
    got = ok(d, "companies", here)
    assert names == ["e1"] and "people" not in got and "teams" not in got
    row = ok(d, "record-save", here | {"kind": "operations_log", "record": {"entry": "waiting for a quote"}})["row"]
    assert row["person"]  # stamped with the signed-in person
    d.sheets.tabs["App"].append(["app3", "Samanvaya", "", "", "active", "300"])
    d.call("sync", "run")
    assert code(d, "dashboard", here | {"appId": "app3"}) == "forbidden"


def test_mail_for_those_who_ask(d):
    d.settings.set("telegram_bot_token", "")
    assert ok(d, "mail-prefer", APP | {"on": True})["mail"] is True
    ok(d, "propose", {"title": "A", "summary": "B"})
    assert ok(d, "tick", {})["sent"] == 1  # no bot token needed for mail
    (to, subject, text), = d.mailer.mails
    assert to.lower() == "asha@x.com" and subject == "[Dhi] cli recommends REC001: A" and "A person decides it in Dhi." in text
    assert [(m["channel"], m["status"]) for m in ok(d, "message-list", APP)["messages"]] == [("mail", "sent")]
    ok(d, "mail-prefer", APP | {"on": False})
    assert code(d, "send", APP | {"text": "x"}) == "validation_failed"


def test_team_lists_only_leaders_and_one_owner_per_product(d):
    seed.seed(studio.studio_ctx(d.ctx()))
    team = ok(d, "team", APP)
    assert {"Virtual CEO", "Operations Director"} <= {x["role"] for x in team["leaders"]}
    assert all(x["later"] for x in team["leaders"] if x["section"] in ("Finance", "Legal", "Funding"))
    assert [p["product"] for p in team["products"]][:2] == ["Plot", "Novel"] and team["products"][-1]["needs"] == ["Novel", "Comics", "Film"]


def test_products_carry_task_progress(d):
    seed.seed(studio.studio_ctx(d.ctx()))
    for p in ok(d, "team", APP)["products"]:
        assert set(p["tasks"]) == {"total", "done", "human_open", "human_hours"}


def test_watch_sends_one_digest_a_day_of_what_needs_a_person(d, monkeypatch):
    from chakra_backend import dhiwatch
    sdb = studio.studio_db(d.ctx())
    sdb.execute("INSERT INTO c_studio_projects (id, name, division_id, creator_id, status, is_deleted) VALUES ('P1', 'Plot test', 'D', 'e1', 'active', 0)")
    for tid, status in (("T1", "blocked"), ("T2", "done"), ("T3", "todo")):
        sdb.execute("INSERT INTO project_rows (project_id, tab, row_id, data, is_deleted) VALUES ('P1', 'Backlog', ?, ?, 0)", (tid, json.dumps({"id": tid, "title": "Sign off " + tid, "status": status, "task_template_id": ""})))
    assert [i["task"] for i in ok(d, "watch", APP)["items"]] == ["T1"]  # T2 is done but is not a sign-off step
    keys = []
    monkeypatch.setattr(dhi, "notify_all", lambda ctx, key, text, scope=(): keys.append(key) or 0)
    assert dhiwatch.digest(d.ctx()) == 1 and dhiwatch.digest(d.ctx()) == 1
    assert len(set(keys)) == 1 and keys[0].startswith("watch:")  # the outbox keeps one row per key: a day's digest goes out once


def test_chat_keeps_a_thread_and_uses_the_chosen_harness(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    boss = ok(d, "team", APP)["leaders"][0]
    seen = []
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: seen.append((rt, user)) or f"answer {len(seen)}")
    assert code(d, "chat-send", {"toId": boss["id"], "text": "hi"}) == "forbidden"  # a person signed in only
    first = ok(d, "chat-send", APP | {"toId": boss["id"], "text": "What is waiting?", "harness": "claude"})
    assert first["replies"][0]["text"] == "answer 1" and seen[0][0] == "claude"
    ok(d, "chat-send", APP | {"toId": boss["id"], "text": "and then?", "harness": "codex"})
    assert seen[1][0] == "codex" and "What is waiting?" in seen[1][1] and "answer 1" in seen[1][1]  # the thread is remembered
    thread = ok(d, "chat-messages", APP | {"toId": boss["id"]})["messages"]
    assert [m["who"] for m in thread] == ["person", "employee", "person", "employee"]
    mine = next(p for p in ok(d, "chat-people", APP)["people"] if p["id"] == boss["id"])
    assert mine["last"]["text"] == "answer 2"
    assert code(d, "chat-send", APP | {"toId": "VE-nobody", "text": "x"}) == "validation_failed"


def test_chat_approval_card_is_answered_once_by_a_person(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    boss = ok(d, "team", APP)["leaders"][0]
    said = iter(["Here is the plan.\nAPPROVAL: Take Novel live\n## Plan\n- step one\n- step two", "Understood, I start with step one."])
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: next(said))
    out = ok(d, "chat-send", APP | {"toId": boss["id"], "text": "Take Novel live"})["replies"]
    assert [m["who"] for m in out] == ["employee", "approval"] and out[1]["status"] == "pending" and out[1]["title"] == "Take Novel live" and "step two" in out[1]["text"]
    assert code(d, "chat-decide", {"messageId": out[1]["id"], "decision": "approve"}) == "forbidden"
    assert code(d, "chat-decide", APP | {"messageId": out[1]["id"], "decision": "maybe"}) == "validation_failed"
    done = ok(d, "chat-decide", APP | {"messageId": out[1]["id"], "decision": "approve", "note": "go"})
    assert done["message"]["text"].startswith("Approved: Take Novel live") and done["replies"][0]["text"].startswith("Understood")
    card = next(m for m in ok(d, "chat-messages", APP | {"toId": boss["id"]})["messages"] if m["id"] == out[1]["id"])
    assert card["status"] == "approved" and card["note"] == "go"
    assert code(d, "chat-decide", APP | {"messageId": out[1]["id"], "decision": "reject"}) == "validation_failed"  # once


def test_chat_group_is_answered_by_the_operations_director(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    seen = []
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: seen.append((system, user)) or "ok")
    assert ok(d, "chat-people", APP)["people"][0]["id"] == "space:operations"
    r = ok(d, "chat-send", APP | {"toId": "space:operations", "text": "Plan the release"})["replies"][0]
    assert "Operations Director" in seen[0][0] and "group chat" in seen[0][1] and r["to_id"] == "space:operations"


def test_chat_people_lists_leaders_first(d):
    seed.seed(studio.studio_ctx(d.ctx()))
    levels = [p["level"] for p in ok(d, "chat-people", APP)["people"] if p["level"] != "space"]  # the group chat is always first
    assert levels == sorted(levels, key=studio.LEVELS.index) and levels[0] == "director"


def test_telegram_approval_buttons_answer_once_and_only_for_the_linked_person(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    boss = ok(d, "team", APP)["leaders"][0]
    queue, calls = [], []

    def api(token, method, body, timeout=30):
        calls.append((method, body))
        return list(queue) if method == "getUpdates" else {}

    monkeypatch.setattr(dhitelegram, "api", api)
    said = iter(["APPROVAL: Take Novel live\n## Plan\n- step one", "Understood, starting."])
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: next(said))
    secret = ok(d, "telegram-link", APP)["code"]
    queue[:] = [{"update_id": 1, "message": {"chat": {"id": 7, "type": "private"}, "text": f"/start {secret}"}}]
    ok(d, "tick", {})
    card = ok(d, "chat-send", APP | {"toId": boss["id"], "text": "Take Novel live", "harness": "claude"})["replies"][-1]
    queue[:] = []
    ok(d, "tick", {})
    sent = next(b for m, b in calls if m == "sendMessage" and "Take Novel live" in b["text"])
    buttons = sent["reply_markup"]["inline_keyboard"][0]
    assert [b["text"] for b in buttons] == ["Approve", "Reject"] and buttons[0]["callback_data"] == f"approve:{card['id']}"
    assert "step one" in sent["text"] and "#" not in sent["text"]  # a summary, without Markdown marks

    tap = lambda n, chat, data: {"update_id": n, "callback_query": {"id": f"q{n}", "data": data, "message": {"message_id": 5, "text": "orig", "chat": {"id": chat, "type": "private"}}}}  # noqa: E731
    queue[:] = [tap(2, 99, buttons[0]["callback_data"])]  # a stranger's chat
    ok(d, "tick", {})
    assert next(m for m in ok(d, "chat-messages", APP | {"toId": boss["id"]})["messages"] if m["id"] == card["id"])["status"] == "pending"
    queue[:] = [tap(3, 7, buttons[0]["callback_data"]), tap(4, 7, buttons[1]["callback_data"])]
    ok(d, "tick", {})
    done = next(m for m in ok(d, "chat-messages", APP | {"toId": boss["id"]})["messages"] if m["id"] == card["id"])
    assert done["status"] == "approved" and done["decided_by"] == "e1"  # the first tap answers; the second finds it answered
    answers = [b["text"] for m, b in calls if m == "answerCallbackQuery"]
    assert answers == ["Approved: Take Novel live", "Already answered."]
    assert any(m == "editMessageText" and b["text"].endswith("Approved: Take Novel live") for m, b in calls)


def test_telegram_mirrors_the_chat_both_ways(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    boss = ok(d, "team", APP)["leaders"][0]
    queue, calls = [], []
    ids = iter(range(100, 200))

    def api(token, method, body, timeout=30):
        calls.append((method, body))
        if method == "getUpdates":
            return list(queue)
        return {"message_id": next(ids)} if method == "sendMessage" else {}

    monkeypatch.setattr(dhitelegram, "api", api)
    asked = []
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: asked.append((rt, user)) or f"reply {len(asked)}")
    secret = ok(d, "telegram-link", APP)["code"]
    queue[:] = [{"update_id": 1, "message": {"chat": {"id": 7, "type": "private"}, "text": f"/start {secret}"}}]
    ok(d, "tick", {})
    msg = lambda n, text, chat=7, reply=None: {"update_id": n, "message": {"chat": {"id": chat, "type": "private"}, "text": text, **({"reply_to_message": {"message_id": reply}} if reply else {})}}  # noqa: E731
    queue[:] = [msg(2, "hello from the phone")]
    ok(d, "tick", {})
    assert any(m == "sendMessage" and b["text"] == "write to someone in Dhi first, or reply to one of their messages" for m, b in calls)  # no thread yet

    ok(d, "chat-send", APP | {"toId": boss["id"], "text": "from the app", "harness": "codex"})
    queue[:] = []
    ok(d, "tick", {})
    mine = [b for m, b in calls if m == "sendMessage" and b["text"].startswith(f"{boss['name']}: reply 1")]
    assert len(mine) == 1  # what the employee said in the app reached the phone, once
    ok(d, "tick", {})
    assert len([1 for m, b in calls if m == "sendMessage" and "reply 1" in b["text"]]) == 1

    queue[:] = [msg(3, "and from the phone", reply=100 + 1)]
    n = len(calls)
    ok(d, "tick", {})
    thread = ok(d, "chat-messages", APP | {"toId": boss["id"]})["messages"]
    assert [m["who"] for m in thread] == ["person", "employee", "person", "employee"] and thread[2]["text"] == "and from the phone"
    assert asked[-1][0] == "codex" and "from the app" in asked[-1][1]  # same thread, same harness, with its history
    assert any(m == "sendMessage" and "reply 2" in b["text"] for m, b in calls[n:])  # the answer comes back to the phone
    queue[:] = [msg(4, "stranger", chat=99)]
    ok(d, "tick", {})
    assert len(ok(d, "chat-messages", APP | {"toId": boss["id"]})["messages"]) == 4


def test_what_advisors_may_read_and_are_told_is_edited_in_samanvaya(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    ok(d, "record-save", APP | {"kind": "finance", "record": {"description": "SECRET-GPU", "amount": "5"}})
    seen = []
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: seen.append((system, user)) or json.dumps({"title": "T", "summary": "S"}))
    approve_start(d, {"workflow": "Financial review", "question": "q"})
    assert any("SECRET-GPU" in u for _, u in seen) and any("You advise; humans decide" in s for s, _ in seen)  # the seeded rows
    seen.clear()
    for kind, name, data in (("access", "finance", {"areas": ["company"]}), ("advice", "charter", {"text": "EDITED-CHARTER"})):
        assert d.call("policy", "save", {"dataSource": "virtual", "id": f"{kind}:{name}", "kind": kind, "name": name, "data": data})["ok"]  # editing a row, as the screen does
    approve_start(d, {"workflow": "Financial review", "question": "q"})
    assert seen and not any("SECRET-GPU" in u for _, u in seen) and all("EDITED-CHARTER" in s for s, _ in seen)
    assert d.call("policy", "save", {"dataSource": "virtual", "kind": "schedule", "name": "x", "data": {"frequency": "weekly", "action": "advise"}})["error"]["code"] == "validation_failed"


def test_dhi_messages_come_from_samanvaya(d):
    assert dhi.say(d.ctx(), "dhi-not-recorded", why="x") == "Not recorded: x"
    assert d.call("policy", "save", {"dataSource": "virtual", "id": "notice:dhi-not-recorded", "kind": "notice", "name": "dhi-not-recorded", "data": {"text": "Nope: {why}"}})["ok"]
    assert dhi.say(d.ctx(), "dhi-not-recorded", why="x") == "Nope: x"


def test_dhi_phases_are_workflow_data(d):
    spec = importlib.util.spec_from_file_location("dhi_phases_seed", Path(__file__).resolve().parents[2] / "scripts" / "dhi_phases_seed.py")
    phases = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(phases)
    s = studio.studio_ctx(d.ctx())
    seed.seed(s)
    assert len(phases.seed(s)) == len(seed.WORKFLOWS) + sum(x[2] != "other" for x in seed.ROLLOUT.values()) and phases.seed(s) == []  # every workflow once; again changes nothing
    tpl = {t["id"]: t for t in studio._rows(s, "task_templates")}
    for wf in (w for w in studio._rows(s, "workflows") if w["app"] == "dhi" and w["kind"] != "other"):
        steps = json.loads(wf["steps"])
        keys = [x["key"] for x in steps]
        assert keys[0] == "plan" and "permit" not in keys and keys[-2:] == ["audit", "owner_review"], keys
        human = [x["key"] for x in steps if tpl[x["taskTemplateId"]]["runtimes"] == "human"]
        assert human == ["owner_review"] and all(x.get("stage") for x in steps)
        assert all(x["dependsOn"] == ["plan"] for x in steps if x["key"].startswith("s"))


def test_owner_decisions_on_dhi_work_in_dhi_and_on_telegram(d, monkeypatch):
    from chakra_backend import dhireview, projects, studioprojects
    seed.seed(studio.studio_ctx(d.ctx()))
    s = studio.studio_ctx(d.ctx())
    tpl = next(t for t in studio._rows(s, "task_templates") if t["title"] == "Independent review")
    emp = next(e for e in studio._rows(s, "virtual_employees") if e["app"] == "dhi" and e["role_template_id"] == tpl["role_template_id"])
    div = next(x for x in studio._rows(s, "divisions") if x["app"] == "dhi")
    pid = studioprojects.project_create(s, {"name": "DHI-TEST", "divisionId": div["id"], "appId": "app1", "actorId": "e1"})["projectId"]
    base = {"projectId": pid, "appId": "app1", "actorId": "e1"}
    work = studioprojects.task_add(s, base | {"record": {"title": "Draft", "assignee_id": emp["id"], "status": "todo"}})["task"]["id"]
    studioprojects.task_update(s, base | {"taskId": work, "record": {"status": "done"}})
    own = studioprojects.task_add(s, base | {"record": {"title": "Owner reviews", "kind": "owner_review", "runtimes": "human", "assignee_id": emp["id"], "depends_on": work}})["task"]["id"]
    assert [i["taskId"] for i in dhireview.waiting(d.ctx())] == [own]
    assert ok(d, "review-list", APP)["items"][0]["work"][0]["title"] == "Draft"
    assert code(d, "review-decide", {"projectId": pid, "taskId": own, "decision": "maybe", **APP}) == "validation_failed"
    out = ok(d, "review-decide", APP | {"projectId": pid, "taskId": own, "decision": "reject", "comment": "Too thin"})
    assert out["sentBack"] == [work]
    assert next(t for t in projects._rows(s, pid, "Backlog") if t["id"] == work)["status"] == "todo" and dhireview.waiting(d.ctx()) == []
    studioprojects.task_update(s, base | {"taskId": work, "record": {"status": "done"}})
    assert dhireview.decide_by(d.ctx(), "e1", pid, own, "approve")["status"] == "done"  # from the linked Telegram chat
    assert code(d, "review-decide", APP | {"projectId": pid, "taskId": own, "decision": "approve"}) == "validation_failed"  # once


def test_a_dhi_run_is_tasks_in_yojana_and_waits_for_the_owner(d, monkeypatch):
    from chakra_backend import projects
    spec = importlib.util.spec_from_file_location("dhi_phases_seed", Path(__file__).resolve().parents[2] / "scripts" / "dhi_phases_seed.py")
    phases = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(phases)
    s = studio.studio_ctx(d.ctx())
    seed.seed(s)
    phases.seed(s)
    ok(d, "record-save", APP | {"kind": "finance", "record": {"description": "SECRET-GPU", "amount": "5"}})
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: json.dumps({"title": "T", "summary": "S", "risks": ["a", "b"]}))
    run = approve_start(d, {"workflow": "Financial review", "question": "q"})
    assert not run["recommendation"]
    rows = projects._rows(s, run["project_id"], "Backlog")
    assert "SECRET-GPU" not in json.dumps(rows)
    assert next(t for t in rows if t["title"] == "Plan the work as epics, stories and tasks")["status"] == "done"
    item = next(i for i in ok(d, "review-list", APP)["items"] if i["title"] == "Owner reviews the result")
    ok(d, "review-decide", APP | {"projectId": item["projectId"], "taskId": item["taskId"], "decision": "approve"})
    fin = dhi.get(d.ctx(), "runs", run["id"])
    assert fin["status"] == "finished" and dhi.get(d.ctx(), "recommendations", fin["recommendation"])["status"] == "proposed"


def test_a_dhi_run_is_discussed_handed_over_and_readable_in_yojana(d, monkeypatch):
    from chakra_backend import projects, studioprojects
    scripts = Path(__file__).resolve().parents[2] / "scripts"

    def load(name):
        spec = importlib.util.spec_from_file_location(name, scripts / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    s = studio.studio_ctx(d.ctx())
    seed.seed(s)
    load("dhi_phases_seed").seed(s)
    work = load("dhi_work_seed")
    assert work.seed(s) and work.seed(s) == []  # again changes nothing

    def model(ctx, rt, m, system, user, web=False):
        if "# Verify each of these tasks" in user:
            ids = user.split("with a verify line\n", 1)[1].split("\n", 1)[0].split(", ")
            return "Checked.\n```work\n" + "\n".join(json.dumps({"verb": "verify", "task": i, "verdict": "pass", "notes": "ok"}) for i in ids) + "\n```"
        task = user.split("Your task id: ", 1)[1].split(".", 1)[0]
        lead = next(line.split(":")[0][2:] for line in user.split("# People (use the id)\n", 1)[1].splitlines() if line.endswith("(lead)"))
        if "# Your task\nPlan the work and hand it to the leads" in user:
            minutes = user.split("Discuss with the people involved and decide what next (", 1)[1].split(")", 1)[0]
            return ("The plan.\n```work\n"
                    + json.dumps({"verb": "milestone-create", "name": "M", "goal": "G"}) + "\n"
                    + json.dumps({"verb": "epic-create", "milestone": "$1", "title": "E", "goal": "G", "minutes": minutes}) + "\n"
                    + json.dumps({"verb": "story-create", "epic": "$2", "title": "Story one", "description": "D", "acceptance": "A", "assignee": lead, "minutes": minutes}) + "\n```")
        if "# Your task\nPlan the story" in user:
            return "Discussed.\n```work\n" + "\n".join(json.dumps(x) for x in (
                {"verb": "minutes", "attendees": "team", "points": "p", "decisions": "d"},
                {"verb": "task-create", "title": "Build it", "objective": "o", "assignee": lead, "minutes": task})) + "\n```"
        return json.dumps({"title": "T", "summary": "S", "risks": ["a", "b"]})

    def costed(*a, **kw):
        reply = dhi.Answer(model(*a, **kw))
        reply.used = {"model": "m1", "total": 30, "prompt": 20, "completion": 10}
        return reply

    monkeypatch.setattr(dhi, "model_answer", costed)
    run = approve_start(d, {"workflow": "Financial review", "question": "q"})
    rows = {t["title"]: t for t in projects._rows(s, run["project_id"], "Backlog")}
    did = next(r for r in projects._rows(s, run["project_id"], "WorkLog") if r["task_id"] == rows["Build it"]["id"] and r["runtime"] != "deterministic")
    assert did["employee_id"] == rows["Build it"]["assignee_id"] and did["model"] == "m1" and int(did["tokens"]) >= 30 and did["duration_s"] and did["started_at"] and did["ended_at"]
    planning_task = rows["Plan the story: Story one"]
    assert planning_task["status"] == rows["Build it"]["status"] == "done", rows
    assert planning_task["output_ref"].endswith("minutes.md") and rows["Discuss with the people involved and decide what next"]["output_ref"].endswith("minutes.md")
    assert rows["Verify against the plan: independent review"]["status"] == "done" and rows["Owner reviews the result"]["status"] != "done"
    read = studioprojects.artifact_read(s, {"projectId": run["project_id"], "path": rows["Build it"]["output_ref"]})["content"]
    assert read.startswith("# Build it") and "By " in read
    log = projects._rows(s, run["project_id"], "WorkLog")
    assert any(r["task_id"] == rows["Build it"]["id"] and ": verified: pass" in r["summary"] for r in log)
    assert [m["name"] for m in projects._rows(s, run["project_id"], "Milestones")] == ["M"]  # only what the employees made
    project = next(r for r in studio._rows(s, "studio_projects") if r["id"] == run["project_id"])
    members = projects._rows(s, run["project_id"], "Members")
    assert project["name"] == "DHI-FINANCE" and members


def test_a_workflow_start_is_approved_from_telegram(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    queue, sent = [], []

    def api(token, method, body, timeout=30):
        if method == "getUpdates":
            return list(queue)
        sent.append(body)
        return {}

    monkeypatch.setattr(dhitelegram, "api", api)
    secret = ok(d, "telegram-link", APP)["code"]
    chat = {"id": 7, "type": "private"}
    queue[:] = [{"update_id": 1, "message": {"chat": chat, "text": f"/start {secret}"}}]
    ok(d, "tick", {})
    rid = ok(d, "advise", APP | {"workflow": "Financial review", "question": "why-text"})["approval"]["id"]
    queue[:] = []
    ok(d, "tick", {})
    card = next(b for b in sent if "why-text" in b.get("text", ""))
    assert "Financial review" in card["text"] and card["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == f"sa:{rid}"
    queue[:] = [{"update_id": 2, "callback_query": {"id": "1", "data": f"sr:{rid}", "message": {"chat": chat, "message_id": 5, "text": card["text"]}}}]
    ok(d, "tick", {"appId": "app1", "actorId": "e1"})  # reads the tap; dispatches nothing
    assert not ok(d, "review-list", APP)["items"] and "Rejected: Financial review" in sent[-1]["text"]


def test_a_run_stopped_in_the_middle_of_a_step_carries_on(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    calls = []

    def answer(ctx, rt, m, system, user, web=False):
        calls.append(user)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return json.dumps({"title": "T", "summary": "S", "risks": ["a"]})

    monkeypatch.setattr(dhi, "model_answer", answer)
    run = approve_start(d, {"workflow": "Licensing assessment", "question": "q"})
    assert not run["recommendation"]  # the step that broke is left on "doing"
    assert dhirun.carry_on(d.ctx()) == [run["id"]]
    assert dhi.get(d.ctx(), "runs", run["id"])["recommendation"]


def test_a_recommendation_is_decided_from_telegram(d, monkeypatch):
    sent = []
    updates = []

    def api(token, method, body, timeout=30):
        if method == "getUpdates":
            return list(updates)
        sent.append(body)
        return {}

    monkeypatch.setattr(dhitelegram, "api", api)
    secret = ok(d, "telegram-link", APP)["code"]
    updates[:] = [{"update_id": 1, "message": {"chat": {"id": 7, "type": "private"}, "text": f"/start {secret}"}}]
    ok(d, "tick", {})
    updates[:] = []
    ok(d, "propose", {"title": "A", "summary": "B"})
    ok(d, "tick", {})
    button = next(b for b in sent if "REC001" in b.get("text", ""))["reply_markup"]["inline_keyboard"][0][0]
    updates[:] = [{"update_id": 2, "callback_query": {"id": "c", "data": button["callback_data"], "message": {"message_id": 1, "chat": {"id": 7, "type": "private"}}}}]
    ok(d, "tick", {})
    assert dhi.rows(d.ctx(), "recommendations")[0]["status"] == "approved"


def test_the_board_says_where_a_run_stands_and_what_is_missing(d, monkeypatch):
    seed.seed(studio.studio_ctx(d.ctx()))
    monkeypatch.setattr(dhi, "model_answer", lambda ctx, rt, m, system, user, web=False: json.dumps({"title": "T", "summary": "S", "risks": ["a"]}))
    run = approve_start(d, {"workflow": "Licensing assessment", "question": "q"})
    board = ok(d, "board", APP)
    assert board["runs"][0]["id"] == run["id"] and board["runs"][0]["done"] == board["runs"][0]["total"]
    assert board["workflows"] and board["team"] and all(s["title"] for w in board["workflows"] for s in w["steps"])
    one = ok(d, "board", APP | {"runId": run["id"]})["run"]
    assert all(s["output"] and s["person"] for s in one["steps"]), [(s["title"], s["status"], s["person"], len(s["output"])) for s in one["steps"]]
    assert one["start"]["decidedBy"] and one["recommendation"]["status"] == "proposed"
    assert any(run["recommendation"] in m for m in one["missing"])


def test_operations_lists_divisions_for_entertainment_and_apps_for_software(d):
    seed.seed(studio.studio_ctx(d.ctx()))
    ops = ok(d, "board", APP | {"view": "operations"})
    for unit in ops["entertainment"]:
        if unit["group"] == "Comics":
            assert [s["stage"] for s in unit["stages"]] == ["Plot", "Write", "Produce", "Publish"]
    assert {p["name"] for p in ops["software"]} >= {"Amsha", "Prati"}


def test_product_map_lists_software_products(d):
    seed.seed(studio.studio_ctx(d.ctx()))
    products = ok(d, "product-map", APP)["products"]
    assert {p["name"] for p in products} >= {"Amsha", "Prati"}
