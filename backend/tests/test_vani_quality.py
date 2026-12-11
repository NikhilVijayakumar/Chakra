import json
from pathlib import Path

import pytest

from chakra_backend import audit, lmstudio, studio, studioprojects, workflows
from chakra_backend.cli import default_context
from chakra_backend.errors import ChakraError


@pytest.fixture
def vani(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    monkeypatch.setenv("CHAKRA_HOME", str(tmp_path))
    monkeypatch.setenv("CHAKRA_ENV_FILE", str(tmp_path / "no-env"))
    from vani_sections_seed import seed

    base = default_context()
    ctx = studio.studio_ctx(base)
    try:
        yield ctx, seed(ctx)
    finally:
        studio._OPEN.pop(studio.studio_root(base) / "riddhi.sqlite", None)
        ctx.db.close()
        base.db.close()


def test_all_vani_workflows_have_separate_audits(vani):
    ctx, catalog = vani
    assert len(catalog) == 10
    assert sum(len(section["workflowIds"]) for section in catalog.values()) == 16
    active = studio._rows(ctx, "workflows", app="vani", status="active")
    assert sum(w["kind"] == "audit" for w in active) == 16
    for section in catalog.values():
        for workflow_id in section["workflowIds"]:
            detail = workflows.workflow_show(ctx, {"workflowId": workflow_id, "divisionId": section["divisionId"]})
            assert len(detail["steps"]) == 8
            assert all(step["who"] and step["skills"] for step in detail["steps"])


def test_vani_repair_requires_independent_verification(vani, monkeypatch):
    ctx, catalog = vani
    team = catalog["Dialogue Assembly"]
    run = workflows.project_start(ctx, {"name": "Audit fixture", "divisionId": team["divisionId"],
        "workflowId": team["workflowIds"][0], "inputs": {"projectId": "fixture", "brief": "Preserve the script order."}})
    base = {"projectId": run["projectId"]}
    tasks = run["tasks"]
    with pytest.raises(ChakraError, match="Finish Vani production and QA"):
        audit.start(ctx, base)

    def save(task_id, body):
        path = f"{task_id}/result.json"
        studioprojects.artifact_save(ctx, base | {"taskId": task_id, "path": path, "content": body, "reason": "Audit test fixture."})
        studioprojects.task_update(ctx, base | {"taskId": task_id, "record": {"status": "done", "output_ref": path}})
        return path

    for key, task_id in tasks.items():
        save(task_id, '{"verdict":"pass"}' if key == "signoff" else '"Original"')
    target = tasks["craft"]
    source = f"{target}/result.json"
    def original():
        return studioprojects.artifact_read(ctx, base | {"path": source})["content"]

    round_tasks = audit.start(ctx, base)["auditTasks"]
    p = studioprojects._p(ctx, base)
    for task_id in round_tasks[:-1]:
        save(task_id, '{"verdict":"pass","issues":[]}')
    chief = studioprojects._own_task(p, round_tasks[-1])
    save(chief["id"], '{"verdict":"fix"}')
    report = {"verdict": "fix", "issues": [{"taskId": target, "severity": "high", "what": "Missing pause", "fix": "Record the pause."}]}
    log = {"id": "test", "employee": {"role": "Chief Auditor"}, "runtime": "lmstudio", "model": "qwen"}
    audit.record(ctx, p, chief, json.dumps(report), log)
    assert audit.record(ctx, p, chief, json.dumps(report), log)["opened"] == []
    rnd = audit.status(ctx, base)["rounds"][-1]
    reviewer, repair = next(iter(rnd["repairs"].items()))
    save(repair["fix"], '"Revised with pause"')
    assert audit.apply_fixes(ctx, p) == []
    assert original() == '"Original"'

    def verify(verdict):
        answer = json.dumps({"verdict": verdict, "score": 90, "summary": "Checked the pause.", "problems": []})
        monkeypatch.setattr(lmstudio, "_cold", lambda *_: None)
        monkeypatch.setattr(lmstudio, "_post", lambda *_: {
            "model": "gemma", "choices": [{"message": {"content": answer}, "finish_reason": "stop"}]})
        return lmstudio.run_task(ctx, base | {"taskId": reviewer, "model": "gemma"})["status"]

    assert verify("rework") == "todo"
    assert original() == '"Original"'
    save(repair["fix"], '"Revised with exact timing"')
    assert verify("pass") == "done"
    assert original() == '"Revised with exact timing"'
    assert not audit.status(ctx, base)["ready"]
