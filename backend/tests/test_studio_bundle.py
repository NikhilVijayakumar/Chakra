"""Tests for Chakra studio bundle-push and bundle-pull (chakra-bundle/1)."""

from test_studio import st  # noqa: F401


def test_bundle_push_and_pull_round_trip(st):
    payload = {
        "schema_version": "chakra-bundle/1",
        "app_id": "vyasa",
        "scope": {"id": "desktop-1", "name": "Desktop", "objective": "Deliver", "technologies": ["electron"]},
        "skills": [{"id": "okf-capture", "title": "OKF Capture", "description": "Capture", "instructions": "Write OKF."}],
        "divisions": [{"id": "desktop-1-core-1", "name": "Core", "stages": [{"name": "build", "position": 1, "output": "app"}]}],
        "role_templates": [{"id": "desktop-1-dev-1", "name": "Dev", "level": "specialist", "goal": "Code", "responsibility": "Build", "reports_to_level": "lead", "skills": ["okf-capture"]}],
        "task_templates": [{"id": "desktop-1-build-1", "role_id": "desktop-1-dev-1", "title": "Build", "objective": "Build", "input": "Spec", "output_schema": "App", "acceptance_criteria": ["Runs"], "stage_ref": {"team_id": "desktop-1-core-1", "position": 1}, "kind": "work", "skills": ["okf-capture"]}],
        "workflows": [{"id": "desktop-1-flow-1", "name": "Flow", "kind": "delivery", "steps": [{"key": "build", "task_id": "desktop-1-build-1", "depends_on": []}]}],
        "virtual_employees": [{"id": "desktop-1-grace-1", "name": "Grace", "team_id": "desktop-1-core-1", "role_id": "desktop-1-dev-1", "goal": "Code", "backstory": "Dev", "skills": ["okf-capture"], "knowledge_paths": ["docs/guide.md"]}],
        "projects": [{"project_id": "proj-1", "scope_id": "desktop-1", "name": "Alpha"}],
    }

    res1 = st.call("studio", "bundle-push", payload)
    assert res1["ok"] is True
    assert res1["data"]["imported"]["divisions"] == 1
    assert res1["data"]["imported"]["virtual_employees"] == 1
    assert res1["data"]["imported"]["workflows"] == 1

    # Idempotent repeat push inserts 0 duplicates
    res2 = st.call("studio", "bundle-push", payload)
    assert res2["data"]["imported"]["divisions"] == 0 and res2["data"]["imported"]["virtual_employees"] == 0

    pulled = st.call("studio", "bundle-pull", {"app_id": "vyasa", "scope_id": "desktop-1"})["data"]
    assert pulled["schema_version"] == "chakra-bundle/1"
    assert [d["id"] for d in pulled["divisions"]] == ["desktop-1-core-1"]
    assert [e["id"] for e in pulled["virtual_employees"]] == ["desktop-1-grace-1"]
    assert [w["id"] for w in pulled["workflows"]] == ["desktop-1-flow-1"]


def _seed(st):
    st.call("studio", "bundle-push", {
        "schema_version": "chakra-bundle/1", "app_id": "vyasa",
        "skills": [{"id": "sk1", "title": "S", "description": "short", "instructions": "FULL BODY"}],
        "role_templates": [{"id": "r1", "name": "Dev", "category": "c", "department": "d", "skills": ["sk1"]}],
        "task_templates": [{"id": "t1", "role_id": "r1", "title": "B", "skills": ["sk1"],
                            "acceptance_criteria": ["Runs", "Fast"], "validation_rules": ["lint"]}],
    })
    return st.call("studio", "bundle-pull", {"app_id": "all"})["data"]


def test_bundle_export_keeps_task_fields_and_skill_text(st):
    out = _seed(st)
    task = next(t for t in out["task_templates"] if t["id"] == "t1")
    assert task["role_id"] == "r1" and task["skills"] == ["sk1"]
    assert task["acceptance_criteria"] == ["Runs", "Fast"] and task["validation_rules"] == ["lint"]
    assert next(s for s in out["skills"] if s["id"] == "sk1")["instructions"] == "FULL BODY"
    assert out["chakra"]["documents"]["skills/sk1.md"] == "FULL BODY"


def test_bundle_restore_is_lossless_and_overwrites_only_when_asked(st):
    out = _seed(st)
    # same studio again: nothing to do
    same = st.call("studio", "bundle-push", out)["data"]
    assert not same["conflicts"] and not any(same["imported"].values())

    row = next(r for r in out["chakra"]["rows"]["role_templates"] if r["id"] == "r1")
    row["rubric"] = "new rubric"
    out["chakra"]["documents"]["skills/sk1.md"] = "NEW BODY"
    kept = st.call("studio", "bundle-push", out)["data"]
    assert kept["conflicts"] == {"role_templates": ["r1"], "documents": ["skills/sk1.md"]}

    done = st.call("studio", "bundle-push", out | {"overwrite": True})["data"]
    assert done["imported"]["role_templates"] == 1 and done["imported"]["documents"] == 1
    assert st.call("studio", "bundle-pull", {"app_id": "all"})["data"]["chakra"] == out["chakra"]


def test_bundle_restore_refuses_unsafe_input(st):
    for bad in ({"documents": {"../x": "y"}}, {"documents": {"projects/p/a": "y"}}, {"rows": {"employees": []}},
                {"rows": {"virtual_employees": [{"id": "v", "portrait_path": "/etc/passwd"}]}}):
        assert st.call("studio", "bundle-push", {"schema_version": "chakra-bundle/1", "chakra": bad})["ok"] is False
