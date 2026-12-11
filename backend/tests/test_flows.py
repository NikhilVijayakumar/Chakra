from chakra_backend import db as dbm


def data(out):
    assert out["ok"], out
    return out["data"]


def test_the_organisations_workflows_say_which_person_does_what(synced):
    db = synced.ctx().db
    db.execute("UPDATE c_apps SET name = 'Yojana' WHERE id = 'app1'")
    db.commit()
    me = {"appId": "app1", "actorId": "e1"}
    found = data(synced.call("flow", "targets", me))
    assert [a["name"] for a in found["apps"]] == ["Yojana"] and found["people"] == [{"id": "e1", "name": "Asha"}]
    flow = me | {"kind": "app", "targetId": "app1", "name": "Leave", "steps": [{"title": "Approve", "employeeId": "e1"}]}
    made = data(synced.call("flow", "save", flow))["workflow"]
    assert made["steps"] == [{"title": "Approve", "employeeId": "e1", "note": ""}]
    assert data(synced.call("flow", "list", me | {"kind": "app", "targetId": "app1"}))["items"] == [made]
    assert synced.call("flow", "save", flow | {"steps": [{"title": "x", "employeeId": "VE001"}]})["error"]["code"] == "validation_failed"  # people only
    assert synced.call("flow", "save", flow | {"targetId": "nope"})["error"]["code"] == "validation_failed"
    assert synced.call("flow", "targets", me | {"dataSource": "virtual"})["error"]["code"] == "forbidden"
    assert synced.call("flow", "targets", me | {"actorId": "e2"})["error"]["code"] == "forbidden"  # not active
    assert "human_workflow" in dbm.KEEP  # not a cache of the sheet: it survives a rebuild
    assert data(synced.call("flow", "delete", me | {"id": made["id"]}))["deleted"]
