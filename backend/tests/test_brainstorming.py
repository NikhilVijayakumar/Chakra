import json

from test_studio import OWNER, _item, _run, _tasks_of, call, lm, make, st, tpl


def test_story_brainstorming_runs_independently_decides_and_hands_off(st, lm):
    division, pid, target = _item(st)
    people = [e["id"] for e in division["employees"] if e["department"] == "Character"][:2]
    started = call(st, "brainstorm-start", target | {
        "scope": "story", "objective": "Explore sign-in alternatives", "constraints": "Work on a shared device",
        "participantIds": people, "strategy": "human-collaborative",
    })
    assert started["ok"], started
    session = started["data"]["session"]
    ids = [t["taskId"] for t in session["tasks"]]
    ref = {"projectId": pid, "sessionId": session["id"]}
    handoff = target | {"brainstormingId": session["id"]}
    assert len(ids) == 10
    assert all(row["assignee_id"] in people for row in _tasks_of(st, pid).values())
    assert not call(st, "plan-start", handoff)["ok"]
    assert not call(st, "task-run", {"projectId": pid, "taskId": ids[2]})["ok"]
    _run(st, lm, pid, ids[:1], ["PRIVATE FIRST IDEA"])
    second = call(st, "task-brief", {"projectId": pid, "taskId": ids[1]})
    assert second["ok"] and "PRIVATE FIRST IDEA" not in second["data"]["user"], second
    _run(st, lm, pid, ids[1:3], ["Second idea", "Consolidated ideas"])
    assert not call(st, "task-run", {"projectId": pid, "taskId": ids[3]})["ok"]
    assert call(st, "brainstorm-feedback", ref | {"feedback": "Avoid shared secrets"})["ok"]
    review_brief = call(st, "task-brief", {"projectId": pid, "taskId": ids[3]})["data"]
    assert "Avoid shared secrets" in review_brief["user"]
    recommendation = {"options": [{"id": "A", "approach": "Use passkeys", "tradeoffs": "Requires enrollment"}],
                      "recommendedId": "A", "rationale": "Works with shared devices"}
    _run(st, lm, pid, ids[3:], ["Trade-offs"] * (len(ids) - 4) + [json.dumps(recommendation)])
    result = call(st, "brainstorm-show", ref)["data"]["session"]
    assert result["status"] == "awaiting_decision"
    assert result["usage"]["tokens"] > 0
    decision = ref | {"decision": "approved", "optionId": "A", "rationale": "Fewer shared credentials"}
    assert call(st, "brainstorm-decide", decision, who=OWNER | {"actorId": people[0]})["error"]["code"] == "forbidden"
    assert not call(st, "brainstorm-decide", decision | {"optionId": "missing"})["ok"]
    assert call(st, "brainstorm-decide", decision)["data"]["session"]["decision"]["recommendationVersion"] == 1
    assert not call(st, "brainstorm-decide", decision)["ok"]
    plan = call(st, "plan-start", handoff)
    assert plan["ok"], plan
    plan_data = plan["data"]
    draft = _tasks_of(st, pid)[plan_data["tasks"][0]]
    for text in ("Use passkeys", "Requires enrollment", "Fewer shared credentials", "Work on a shared device"):
        assert text in draft["inputs"]
    assert call(st, "brainstorm-list", ref)["data"]["sessions"][0]["planningReferences"] == [plan_data["finalTaskId"]]


def test_workflow_can_pin_employee_and_rejects_another_divisions_assignment(st):
    first = make(st)["data"]
    roles = [e["role_template_id"] for e in first["employees"]]
    second = make(st, "Another division", ids=roles)["data"]
    assigned = first["employees"][0]
    template = tpl(st, assigned["role_template_id"])
    step = {"key": "first", "taskTemplateId": template, "assigneeId": assigned["id"]}
    flow = call(st, "workflow-add", {"app": "kathasutra", "name": "Fixed employee", "steps": [step]})
    assert flow["ok"], flow
    wf = {"workflowId": flow["data"]["workflow"]["id"]}
    assert call(st, "workflow-get", wf)["data"]["steps"][0]["who"]["id"] == assigned["id"]
    assert not call(st, "workflow-update", wf | {"steps": [step | {"assigneeId": first["employees"][1]["id"]}]})["ok"]
    assert not call(st, "project-start", wf | {"name": "Wrong team", "divisionId": second["divisionId"]})["ok"]
    result = call(st, "project-start", wf | {"name": "Right team", "divisionId": first["divisionId"]})
    assert result["ok"], result
    made = result["data"]
    assert _tasks_of(st, made["projectId"])[made["tasks"]["first"]]["assignee_id"] == assigned["id"]
    assert call(st, "workflow-update", wf | {"steps": [step | {"assigneeId": ""}]})["ok"]
    assert call(st, "project-start", wf | {"name": "Resolve by role", "divisionId": second["divisionId"]})["ok"]


def test_defined_brainstorm_workflow_assigns_roles_and_records_actual_contributors(st, lm):
    division, pid, target = _item(st)
    first, second = division["employees"][:2]
    steps = [
        {"key": "ideas", "taskTemplateId": tpl(st, first["role_template_id"], title="Propose options")},
        {"key": "recommend", "taskTemplateId": tpl(st, second["role_template_id"], title="Recommend an option"), "dependsOn": ["ideas"]},
    ]
    config = {"app": "kathasutra", "kind": "brainstorm", "steps": steps}
    flow = call(st, "workflow-add", config | {"name": "Explore options"})["data"]["workflow"]["id"]
    later = call(st, "workflow-add", config | {"name": "Separate exploration"})["data"]["workflow"]["id"]
    wf = {"workflowId": flow}
    picked = call(st, "workflow-get", wf | {"divisionId": division["divisionId"]})["data"]
    assert [p["employeeId"] for p in picked["participants"]] == [first["id"], second["id"]]
    assert picked["contributors"] == []
    run = call(st, "workflow-run", target | wf)
    assert run["ok"], run
    ids = run["data"]["tasks"]
    assert run["data"]["allTasks"] == list(ids.values())
    assert not call(st, "task-run", {"projectId": pid, "taskId": ids["recommend"]})["ok"]
    _run(st, lm, pid, list(ids.values()), ["Several approaches", "A recommendation based on the approaches"])
    from test_studio import vcall
    assert vcall(st, "project", "plan-list", {"projectId": pid})["data"]["items"][0]["status"] == "draft"
    history = call(st, "workflow-get", wf)["data"]
    assert {e["employeeId"] for e in history["contributors"]} == {first["id"], second["id"]}
    assert [s["runs"][0]["employeeId"] for s in history["steps"]] == [first["id"], second["id"]]
    assert call(st, "workflow-get", {"workflowId": later})["data"]["contributors"] == []
