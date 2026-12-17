import importlib.util
from pathlib import Path

from test_dhi import APP, d, ok, seed, studio  # noqa: F401 -- the same Dhi studio

from chakra_backend import dhi, dhiapproval, dhiproposal, handover, projects, studioprojects


def test_a_shared_proposal_is_discussed_in_dhi_and_any_director_decides(d, monkeypatch):  # noqa: F811
    spec = importlib.util.spec_from_file_location("dhi_proposal_seed", Path(__file__).resolve().parents[2] / "scripts" / "dhi_proposal_seed.py")
    flow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(flow)
    s = handover._ctxs(d.ctx())[0]
    d._db.execute("INSERT INTO c_apps (id, name, status, sync, is_dirty, is_deleted) VALUES ('appv', 'Vyasa', 'active', 0, 0, 0)")
    d._db.commit()
    seed.seed(studio.studio_ctx(d.ctx()))
    s.db.execute("INSERT INTO c_divisions (id, name, app, status, is_deleted) VALUES ('DV-V', 'Vyasa Engineering', 'vyasa', 'active', 0)")
    s.db.execute("INSERT INTO c_studio_projects (id, name, division_id, status, is_deleted) VALUES ('SP-V', 'Vyasa', 'DV-V', 'active', 0)")
    for i, role in enumerate(("General Product Owner", "Software Architect", "Business Analyst", "Design Lead")):
        s.db.execute("INSERT INTO c_role_templates (id, name, app, status, is_deleted) VALUES (?, ?, 'vyasa', 'active', 0)", (f"RT-V{i}", role))
        s.db.execute("INSERT INTO c_virtual_employees (id, name, app, role_template_id, division_id, status, is_deleted) VALUES (?, ?, 'vyasa', ?, 'DV-V', 'active', 0)",
                     (f"VE-V{i}", role, f"RT-V{i}"))
    s.db.commit()
    assert flow.seed(studio.studio_ctx(d.ctx())) == {"added": 2} and flow.seed(studio.studio_ctx(d.ctx())) == {"added": 0}
    phases_spec = importlib.util.spec_from_file_location("dhi_phases_seed", Path(__file__).resolve().parents[2] / "scripts" / "dhi_phases_seed.py")
    phases = importlib.util.module_from_spec(phases_spec)
    phases_spec.loader.exec_module(phases)
    assert phases.seed(studio.studio_ctx(d.ctx()))
    assert dhiapproval.is_director(d.ctx(), "e1")  # no Director designation on this machine: access to Dhi is enough
    assert not dhiapproval.is_director(d.ctx(), "nobody")
    said = {"recommend": "PASS worth a look"}
    asked = []

    def model(ctx, rt, m, system, user, web=False):
        if "has no project yet" in user:  # the CEO creates the project
            return user.split("yours to change:\n", 1)[1]
        asked.append((system, user))
        return said["recommend"] if "PASS or DISMISS" in user else "noted"

    monkeypatch.setattr(dhi, "model_answer", model)

    def send(title):  # what another app does: only save it
        return dhiproposal.send(handover._ctxs(d.ctx())[0], {"app": "vyasa", "appId": "appv", "actorId": "e1", "product": "Vyasa", "title": title, "description": "Add it."})["proposalId"]

    state = lambda pid: dhiproposal._row(d.ctx(), pid)["status"]  # noqa: E731

    def decide(decision, **kw):
        item = next(i for i in ok(d, "review-list", APP)["items"] if i["kind"] != "workflow_start")
        ok(d, "review-decide", APP | {"projectId": item["projectId"], "taskId": item["taskId"], "decision": decision, **kw})
        return item

    first = send("Dark mode")
    assert state(first) == "sent" and not asked and not ok(d, "review-list", APP)["items"]  # nothing happens until Dhi is opened
    ok(d, "intake", APP)
    assert state(first) == "with_directors"
    assert ok(d, "intake", APP)["taken"] == []
    assert any("Software Architect of vyasa" in system for system, _ in asked)
    item = decide("approve")
    assert "Add it." in item["objective"] and "PASS worth" in item["objective"] and state(first) == "approved"

    second = send("Sounds")
    ok(d, "intake", APP)
    decide("reject", comment="not this year")
    assert state(second) == "declined" and "not this year" not in str(dhiproposal._row(d.ctx(), second))

    said["recommend"] = "DISMISS no need"
    third = send("Confetti")
    ok(d, "intake", APP)
    assert state(third) == "declined" and not ok(d, "review-list", APP)["items"]
