from pathlib import Path

from chakra_backend import harness, workguard


def test_an_employee_shell_runs_chakra_work_and_nothing_else(tmp_path, monkeypatch):
    assert workguard.allowed('chakra work log --project SP-1')
    assert workguard.allowed('chakra work task-create --title "Build; then check (twice)" --objective o')
    for bad in ("whoami", "cat secrets", "chakra work log; whoami", "chakra work log && cat x", "chakra work log | sh", "chakra work log > f",
                'chakra work log --project "$(whoami)"', "chakra work log --project `whoami`", "chakra work log\nwhoami", "CHAKRA_EMPLOYEE=x chakra work log", "chakra studio list", 'chakra work "'):
        assert not workguard.allowed(bad), bad
    monkeypatch.setattr(harness.shutil, "which", lambda name: name)
    acting = harness.command("claude", "", Path(tmp_path), "p", False, True)[0]
    assert acting[acting.index("--tools") + 1] == "Bash" and "workguard || exit 2" in acting[acting.index("--settings") + 1]
    plain = harness.command("claude", "", Path(tmp_path), "p")[0]
    assert plain[plain.index("--tools") + 1] == "" and "--settings" not in plain
