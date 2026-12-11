"""A plot from brainstorm to the last sprint with a model that always agrees: the wiring, not the writing."""
import json

from chakra_backend import lmstudio

from test_studio import call, make, st  # noqa: F401  (fixtures)


def _fill(s):
    if "enum" in s:
        return s["enum"][0]
    if s.get("type") == "object":
        return {k: _fill(v) for k, v in s.get("properties", {}).items()}
    if s.get("type") == "array":
        item = s.get("items", {"type": "string"})
        return list(item["enum"]) if "enum" in item else [_fill(item)]
    return 1 if s.get("type") in ("number", "integer") else "x"


def _post(url, body, timeout):
    fmt = body.get("response_format")
    answer = json.dumps(_fill(fmt["json_schema"]["schema"])) if fmt else "written"
    return {"model": "fake", "choices": [{"message": {"content": answer}, "finish_reason": "stop"}], "usage": {"total_tokens": 1}}


def test_planning_then_a_sprint_per_milestone(st, monkeypatch):
    monkeypatch.setattr(lmstudio, "_post", _post)
    monkeypatch.setenv("CHAKRA_LMSTUDIO_MODEL", "fake")
    d = make(st)["data"]
    emps = {e["role_template_id"]: e for e in d["employees"]}
    roles = list(emps)[:2]
    tts = [call(st, "tasktemplate-add", {"roleTemplateId": r, "title": f"Step {i}", "objective": "o", "runtimes": "lmstudio"})["data"]["task_template"]["id"] for i, r in enumerate(roles)]
    stages = [call(st, "stage-add", {"app": "kathasutra", "section": "Plot", "name": n})["data"]["stage"]["id"] for n in ("Pitch", "Events")]
    steps = [{"key": "a", "taskTemplateId": tts[0], "stage": stages[0]}, {"key": "b", "taskTemplateId": tts[1], "stage": stages[1], "dependsOn": ["a"]}]
    wf = call(st, "workflow-add", {"name": "Two stages", "app": "kathasutra", "section": "Plot", "steps": steps})["data"]["workflow"]["id"]
    pid = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "Chain"})["data"]["projectId"]
    for _ in range(20):
        out = call(st, "sprint-run", {"projectId": pid, "max": 100})
        if not out["ok"] or not out["data"]["ran"]:
            break
    status = call(st, "plan-status", {"projectId": pid})["data"]
    rows = call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"]
    left = [(t["id"], t["status"], t["title"], t["depends_on"]) for t in rows if t["status"] != "done"]
    names = [s["name"] for s in status["sprints"]]
    print(out, names, left[:6])
    assert names[:3] == ["Planning", "Sprint 1 · Pitch", "Sprint 2 · Events"], (names, out, left[:6])
    assert all(t["status"] == "done" for t in rows if t.get("stage")), left[:6]
    assert [i["title"] for i in status["items"]], status
