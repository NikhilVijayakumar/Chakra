"""Products and divisions come from Dhi; research is a NaradaSutra project linked to the project it is for."""
from chakra_backend import insight, studio, studioprojects, vfs, workflows


def data(out):
    assert out["ok"], out
    return out["data"]


def _team(sctx, app, section, pack):
    role = studio._simple_add("role_templates")(sctx, {"name": f"{app} Lead", "app": app, "section": section, "department": "Market", "level": "owner", "responsibility": "Decide."})["role_template"]
    task = studio._simple_add("task_templates")(sctx, {"title": f"{app} research", "roleTemplateId": role["id"], "objective": "Research.", "stage": ""})["task_template"]
    div = studio.division_create(sctx, {"name": f"{app} {section}", "app": app, "genrePackId": pack, "roleTemplateIds": [role["id"]]})
    return div["divisionId"], task["id"]


def test_plot_is_done_by_the_direction_team_and_listed_first(synced):
    sctx = studio.studio_ctx(synced.ctx())
    pack = studio._simple_add("genre_packs")(sctx, {"name": "Romantic drama"})["genre_pack"]["id"]
    _, task = _team(sctx, "naradasutra", "Direction", pack)
    workflows.workflow_add(sctx, {"name": f"{insight.WORKFLOW} - Plot", "app": "naradasutra", "section": "Direction", "steps": [{"key": "s1", "taskTemplateId": task, "dependsOn": []}]})
    sctx.db.commit()
    me = {"actorId": "e1"}
    company = data(synced.call("dhi", "companies", me))["companies"][0]["id"]
    for product in ("Film", "Plot"):
        data(synced.call("dhi", "record-save", me | {"kind": "divisions", "company": company, "record": {"division": "Romantic drama", "product": product, "domain": "plot" if product == "Plot" else "films"}}))
    items = data(synced.call("insight", "divisions", me))["items"]
    assert [d["product"] for d in items] == ["Plot", "Film"]
    data(synced.call("insight", "research-start", me | {"divisionId": items[0]["id"]}))


def test_platform_research_is_done_once(synced):
    sctx = studio.studio_ctx(synced.ctx())
    pack = studio._simple_add("genre_packs")(sctx, {"name": "Romantic drama"})["genre_pack"]["id"]
    _, task = _team(sctx, "naradasutra", "Film", pack)
    workflows.workflow_add(sctx, {"name": "M13 Film: platform requirements and guidelines", "app": "naradasutra", "section": "Film", "steps": [{"key": "s1", "taskTemplateId": task, "dependsOn": []}]})
    sctx.db.commit()
    me = {"actorId": "e1"}
    company = data(synced.call("dhi", "companies", me))["companies"][0]["id"]
    data(synced.call("dhi", "record-save", me | {"kind": "divisions", "company": company, "record": {"division": "Romantic drama", "product": "Film"}}))
    need = me | {"divisionId": data(synced.call("insight", "divisions", me))["items"][0]["id"], "type": "platform"}
    data(synced.call("insight", "research-start", need))
    assert synced.call("insight", "research-start", need)["ok"] is False
    assert synced.call("insight", "research-start", need | {"type": "sales"})["error"]["code"] == "validation_failed"


def test_research_is_planned_in_naradasutra_and_handed_back_to_the_project(synced):
    ctx = synced.ctx()
    sctx = studio.studio_ctx(ctx)
    pack = studio._simple_add("genre_packs")(sctx, {"name": "Romantic drama"})["genre_pack"]["id"]
    _, task = _team(sctx, "naradasutra", "Film", pack)
    story_team, _ = _team(sctx, "kathasutra", "Plot", pack)
    workflows.workflow_add(sctx, {"name": f"{insight.WORKFLOW} - Film", "app": "naradasutra", "section": "Film", "steps": [{"key": "s1", "taskTemplateId": task, "dependsOn": []}]})
    source = studioprojects.project_create(sctx, {"name": "Rain story", "divisionId": story_team, "actorId": "e1"})["projectId"]
    workflows.workflow_add(sctx, {"name": f"{insight.ADVICE} - Film", "app": "naradasutra", "section": "Film", "steps": [{"key": "market", "taskTemplateId": task, "dependsOn": []}]})
    row = studioprojects.task_add(sctx, {"projectId": source, "actorId": "e1", "record": {"title": "Brainstorm: Rank and recommend options"}})["task"]
    studioprojects._p(sctx, {"projectId": source, "actorId": "e1"}).put("Backlog", row | {"status": "done", "output_ref": "rank.json"})
    studioprojects.artifact_save(sctx, {"projectId": source, "actorId": "e1", "path": "rank.json", "reason": "result",
                                        "content": '{"options":[{"id":"A","approach":"A letter","tradeoffs":"slow"}],"recommendedId":"A","rationale":"x"}'})
    vfs.write_json(sctx, f"projects/{source}/brainstorming/BS-1.json", {"id": "BS-1", "objective": "How to open", "decision": None, "tasks": [{"taskId": row["id"]}]})
    sctx.db.commit()
    me = {"actorId": "e1"}
    company = data(synced.call("dhi", "companies", me))["companies"][0]["id"]
    data(synced.call("dhi", "record-save", me | {"kind": "divisions", "company": company, "record": {"division": "Romantic drama", "product": "Film"}}))
    division = data(synced.call("insight", "divisions", me))["items"][0]
    assert division["product"] == "Film" and division["due"] == ["creative", "market"] and "notes" not in division  # Dhi's own fields stay in Dhi

    data(synced.call("insight", "decision-save", me | {"divisionId": division["id"], "kind": "market", "decision": "Aim at young adults."}))
    assert data(synced.call("insight", "divisions", me))["items"][0]["due"] == ["creative"]

    listed = data(synced.call("insight", "source-projects", me))["items"]
    assert [p["name"] for p in listed] == ["Rain story"] and listed[0]["brainstorms"][0]["options"][0]["approach"] == "A letter"
    need = me | {"divisionId": division["id"], "sourceProjectId": source}
    assert synced.call("insight", "research-start", need | {"title": "Rain"})["error"]["code"] == "validation_failed"  # the core idea comes first
    made = data(synced.call("insight", "research-start", need | {"title": "Rain", "setting": "Kochi", "premise": "Two strangers."}))["projectId"]
    got = data(synced.call("insight", "research-list", me | {"sourceProjectId": source}))["items"]
    assert [r["projectId"] for r in got] == [made] and got[0]["tasks"] and [s["status"] for s in got[0]["sprints"]] == ["active"]
    assert any(t["sprint"] for t in got[0]["tasks"])  # planned into the sprint
    assert synced.call("insight", "research-share", me | {"projectId": made})["error"]["code"] == "validation_failed"  # nothing found yet
    sctx = studio.studio_ctx(synced.ctx())  # a task of the research writes its result
    p = studioprojects._p(sctx, {"projectId": made, "actorId": "e1"})
    row = p.rows("Backlog")[0]
    p.put("Backlog", row | {"output_ref": "market.md"})
    studioprojects.artifact_save(sctx, {"projectId": made, "actorId": "e1", "path": "market.md", "content": "Make the lead a woman.", "reason": "result"})
    shared = data(synced.call("insight", "research-share", me | {"projectId": made}))
    sctx = studio.studio_ctx(synced.ctx())
    assert "Make the lead a woman." in studioprojects.artifact_read(sctx, {"projectId": source, "actorId": "e1", "path": shared["path"]})["content"]
    tasks = studioprojects.task_list(sctx, {"projectId": source, "actorId": "e1"})
    assert shared["taskId"] in str(tasks) and shared["path"] in str(tasks)  # the project sees it as a task of its own
    assert data(synced.call("insight", "research-share", me | {"projectId": made}))["taskId"] == shared["taskId"]  # once only
    assert synced.call("insight", "research-start", need | {"brainstormId": "BS-none"})["ok"] is False
    advice = data(synced.call("insight", "research-start", need | {"brainstormId": "BS-1"}))["projectId"]
    sctx = studio.studio_ctx(synced.ctx())  # the team is handed the decisions and the project's documents
    inputs = " ".join(t["inputs"] for t in studioprojects._p(sctx, {"projectId": advice, "actorId": "e1"}).rows("Backlog"))
    assert "Aim at young adults." in inputs and "A letter" in inputs and "rank.json" not in inputs and "--- Rain story:" in inputs
    assert "recommendedId" in data(synced.call("insight", "source-read", me | {"sourceProjectId": source}))["items"][0]["content"]
    assert synced.call("insight", "divisions", me | {"dataSource": "virtual"})["error"]["code"] == "forbidden"
    assert synced.call("insight", "divisions", {"actorId": "e2"})["error"]["code"] == "forbidden"


def test_a_division_is_ready_only_with_current_go_decisions_and_the_one_time_research(synced):
    sctx = studio.studio_ctx(synced.ctx())
    pack = studio._simple_add("genre_packs")(sctx, {"name": "Romantic drama"})["genre_pack"]["id"]
    _, task = _team(sctx, "naradasutra", "Film", pack)
    for name in ("M13 Film: platform requirements and guidelines", "M14 Film: channel rules review"):
        workflows.workflow_add(sctx, {"name": name, "app": "naradasutra", "section": "Film", "steps": [{"key": "s1", "taskTemplateId": task, "dependsOn": []}]})
    sctx.db.commit()
    me = {"actorId": "e1"}
    company = data(synced.call("dhi", "companies", me))["companies"][0]["id"]
    data(synced.call("dhi", "record-save", me | {"kind": "divisions", "company": company, "record": {"division": "Romantic drama", "product": "Film"}}))
    div = data(synced.call("insight", "divisions", me))["items"][0]["id"]
    one = lambda: data(synced.call("insight", "readiness", me))["items"][0]  # noqa: E731
    assert one()["missing"] == ["creative decision", "market decision", "platform research", "channels research"] and not one()["ready"]
    assert synced.call("insight", "decision-save", me | {"divisionId": div, "kind": "creative", "decision": "Soft light", "verdict": "maybe"})["error"]["code"] == "validation_failed"
    for kind in ("creative", "market"):
        data(synced.call("insight", "decision-save", me | {"divisionId": div, "kind": kind, "decision": "Proceed", "verdict": "go"}))
    assert one()["missing"] == ["platform research", "channels research"]
    for kind in ("platform", "channels"):
        try:
            data(synced.call("insight", "research-start", me | {"divisionId": div, "type": kind}))
        except AssertionError:
            pass  # the channels workflow needs a Publishing team; the platform one is enough to see the rule
    assert "platform research" not in one()["missing"]
    data(synced.call("insight", "decision-save", me | {"divisionId": div, "kind": "market", "decision": "Wait", "verdict": "hold"}))
    assert one()["blocked"] == ["market decision: hold"] and not one()["ready"]


def test_a_division_team_writes_its_direction_again_and_again(synced):
    sctx = studio.studio_ctx(synced.ctx())
    pack = studio._simple_add("genre_packs")(sctx, {"name": "Romantic drama"})["genre_pack"]["id"]
    _, task = _team(sctx, "naradasutra", "Film", pack)
    workflows.workflow_add(sctx, {"name": "M12 Film: product definition and creative direction", "app": "naradasutra", "section": "Film", "steps": [{"key": "s1", "taskTemplateId": task, "dependsOn": []}]})
    sctx.db.commit()
    me = {"actorId": "e1"}
    company = data(synced.call("dhi", "companies", me))["companies"][0]["id"]
    data(synced.call("dhi", "record-save", me | {"kind": "divisions", "company": company, "record": {"division": "Romantic drama", "product": "Film"}}))
    div = data(synced.call("insight", "divisions", me))["items"][0]["id"]
    data(synced.call("insight", "decision-save", me | {"divisionId": div, "kind": "creative", "decision": "Soft light", "verdict": "go"}))
    first = data(synced.call("insight", "research-start", me | {"divisionId": div, "type": "direction", "notes": "Now: warm tones"}))["projectId"]
    data(synced.call("insight", "research-start", me | {"divisionId": div, "type": "direction"}))  # direction is rewritten whenever it changes
    sctx = studio.studio_ctx(synced.ctx())
    inputs = " ".join(t["inputs"] for t in studioprojects._p(sctx, {"projectId": first, "actorId": "e1"}).rows("Backlog"))
    assert "creative and marketing direction" in inputs and "warm tones" in inputs and "Soft light" in inputs
