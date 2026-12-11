"""The ranking rules of a plot benchmark: first generation is ranked, a model does not count for itself, a judge counts once."""
import pytest

from chakra_backend import plotbench
from test_studio import call, make, specialist, st, tpl  # noqa: F401 (st is a fixture)


@pytest.fixture
def plot(st, monkeypatch):  # noqa: F811
    d = make(st)["data"]
    pid = call(st, "project-create", {"name": "P", "divisionId": d["divisionId"]})["data"]["projectId"]
    who = specialist(d)
    tid = call(st, "task-add", {"projectId": pid, "fromTemplateId": tpl(st, who["role_template_id"]), "record": {"assignee_id": who["id"]}})["data"]["task"]["id"]
    me = {"appId": "app1", "actorId": who["id"]}
    call(st, "artifact-save", {"projectId": pid, "taskId": tid, "path": f"{tid}/a.md", "content": "first", "reason": "claude haiku attempt 1: passed"}, who=me)
    call(st, "worklog-add", {"projectId": pid, "taskId": tid, "runtime": "claude", "model": "haiku", "outcome": "success", "outputRef": f"{tid}/a.md", "summary": "done"}, who=me)
    call(st, "task-update", {"projectId": pid, "taskId": tid, "record": {"status": "done", "output_ref": f"{tid}/a.md"}}, who=me)

    def ask(ctx, runtime, model, prompt, work):
        mark = 4 if "# The answer\nfirst" in prompt else 9
        return '{"scores": {' + ", ".join(f'"{n}": {mark}' for n, _, _ in plotbench.RUBRIC) + '}, "defects": ["flat -> raise the stakes"]}', model

    monkeypatch.setattr(plotbench, "_ask", ask)
    return pid, tid, me


def test_first_generation_is_ranked_and_a_model_does_not_count_for_itself(st, plot):  # noqa: F811
    pid, tid, me = plot
    call(st, "artifact-save", {"projectId": pid, "taskId": tid, "path": f"{tid}/a.md", "content": "fixed", "reason": "audit fix T9"}, who=me)
    for model in ("opus", "opus", "haiku"):  # the same judge twice, and the writer judging itself
        assert call(st, "benchmark-judge", {"projectId": pid, "taskId": tid, "harness": "claude", "model": model})["ok"]
    got = call(st, "benchmark-plot", {"projectId": pid})["data"]
    assert [(j["model"], j["self"], j["score"], j["afterScore"]) for j in got["judges"]] == [("opus", False, 40.0, 90.0), ("haiku", True, 40.0, 90.0)]
    assert (got["score"], got["afterScore"], got["writer"]["model"]) == (40.0, 90.0, "haiku")
    board = call(st, "benchmark-leaderboard")["data"]["genres"]
    assert [(w["rank"], w["model"], w["plots"], w["score"]) for w in board[0]["writers"]] == [(1, "haiku", 1, 40.0)]


def test_only_a_self_judge_leaves_the_plot_unranked(st, plot):  # noqa: F811
    pid, tid, _ = plot
    call(st, "benchmark-judge", {"projectId": pid, "taskId": tid, "harness": "claude", "model": "haiku"})
    assert call(st, "benchmark-plot", {"projectId": pid})["data"]["score"] is None
    assert call(st, "benchmark-leaderboard")["data"]["genres"] == []


def test_import_joins_a_fresh_project_and_is_refused_once_it_has_work(st):  # noqa: F811
    d = make(st)["data"]
    pid = call(st, "project-create", {"name": "Fresh", "divisionId": d["divisionId"]})["data"]["projectId"]
    template = tpl(st, specialist(d)["role_template_id"])
    wf = call(st, "workflow-add", {"name": "Plot: import a story", "app": "kathasutra", "kind": "import", "steps": [{"key": "a", "taskTemplateId": template}]})["data"]["workflow"]["id"]
    got = call(st, "workflow-run", {"projectId": pid, "workflowId": wf, "inputs": "The whole story."})
    assert got["ok"], got
    tasks = {t["id"]: t for t in call(st, "task-list", {"projectId": pid, "scope": "all"})["data"]["tasks"]}
    assert "The whole story." in tasks[got["data"]["tasks"]["a"]]["inputs"]
    first = got["data"]["allTasks"][0]
    call(st, "task-update", {"projectId": pid, "taskId": first, "record": {"status": "doing"}})
    again = call(st, "workflow-run", {"projectId": pid, "workflowId": wf, "inputs": "Another."})
    assert not again["ok"] and "already has work" in again["error"]["message"]


def test_a_plot_with_no_input_is_told_to_invent_one(st):  # noqa: F811
    d = make(st)["data"]
    template = tpl(st, specialist(d)["role_template_id"])
    wf = call(st, "workflow-add", {"name": "Plot: pitch to events", "app": "kathasutra", "kind": "generate", "section": "Plot", "steps": [{"key": "a", "taskTemplateId": template}]})["data"]["workflow"]["id"]
    got = call(st, "project-start", {"divisionId": d["divisionId"], "workflowId": wf, "name": "Empty", "inputs": {"story": ""}})
    assert got["ok"], got
    inputs = [t["inputs"] for t in call(st, "task-list", {"projectId": got["data"]["projectId"], "scope": "all"})["data"]["tasks"]]
    assert all("Invent an original" in x and '"story"' not in x for x in inputs), inputs
