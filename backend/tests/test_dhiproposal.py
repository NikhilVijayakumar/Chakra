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
    assert dhiapproval.is_director(d.ctx(), "e1")  # no Director designation on this machine: access to Dhi is enough
    assert not dhiapproval.is_director(d.ctx(), "nobody")
    said = {"recommend": "PASS worth a look"}
    asked = []

    def model(ctx, rt, m, system, user, web=False):
        asked.append((system, user))
        return said["recommend"] if "PASS or DISMISS" in user else "noted"

    monkeypatch.setattr(dhi, "model_answer", model)
    state = lambda tid: next(t for t in projects._rows(s, "SP-V", "Backlog") if t["id"] == tid)  # noqa: E731

    def shared(n, title, answer):  # what Vyasa's workflow leaves behind: a story, its draft and the owner's word
        projects._put(s, "SP-V", "Items", {"id": f"W{n}", "title": title, "status": "approved"})
        for tid, step, text in ((f"T{n}0", dhiproposal.DRAFT, "Add it."), (f"T{n}1", dhiproposal.SHARES, answer)):
            path = f"{tid}/out.md"
            projects._put(s, "SP-V", "Backlog", {c: "" for c in studioprojects.STUDIO.backlog} | {"id": tid, "title": step, "status": "done", "item_id": f"W{n}", "output_ref": path})
            studioprojects.artifact_save(s, {"projectId": "SP-V", "taskId": tid, "path": path, "content": text, "reason": "test"})

    def proposal(title):
        return next(t for t in projects._rows(s, "SP-V", "Backlog") if t.get("kind") == "proposal" and t["title"] == title)

    def decide(decision, **kw):
        item = next(i for i in ok(d, "review-list", APP)["items"] if i["kind"] != "workflow_start")
        ok(d, "review-decide", APP | {"projectId": item["projectId"], "taskId": item["taskId"], "decision": decision, **kw})
        return item

    shared(1, "Dark mode", "SHARE it is useful")
    assert len(dhiproposal.pick(d.ctx())) == 1 and dhiproposal.pick(d.ctx()) == []
    assert proposal("Dark mode")["status"] == "waiting_on_human"
    assert any("Software Architect of vyasa" in system for system, _ in asked)  # Vyasa's own people answered
    item = decide("approve")
    assert "Add it." in item["objective"] and "PASS worth" in item["objective"]
    assert (proposal("Dark mode")["status"], proposal("Dark mode")["output_ref"]) == ("done", "approved")
    assert any(i["title"] == "Build: Dark mode" for i in projects._rows(s, "SP-V", "Items"))  # active work

    shared(2, "Sounds", "SHARE")
    dhiproposal.pick(d.ctx())
    decide("reject", comment="not this year")
    assert proposal("Sounds")["output_ref"] == "declined" and "not this year" not in str(proposal("Sounds"))

    said["recommend"] = "DISMISS no need"
    shared(3, "Confetti", "SHARE")
    dhiproposal.pick(d.ctx())
    assert proposal("Confetti")["output_ref"] == "declined" and not ok(d, "review-list", APP)["items"]

    shared(4, "Kept", "DROP not worth it")
    assert dhiproposal.pick(d.ctx()) == [] and not any(t["title"] == "Kept" for t in projects._rows(s, "SP-V", "Backlog"))
    assert state("T41")["status"] == "done"
    d._db.execute("INSERT INTO c_designations (id, name, status, sync, is_dirty, is_deleted) VALUES ('dg1', 'Director', 'active', 0, 0, 0)")
    d._db.commit()
    assert not dhiapproval.is_director(d.ctx(), "e1")  # once the company names directors, only they are
