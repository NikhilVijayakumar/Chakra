"""The background service runs no model, and only one holds a data folder."""
import pytest

from chakra_backend import harness, services
from chakra_backend.errors import ChakraError


def test_no_model_runs_in_the_background(monkeypatch, tmp_path):
    monkeypatch.setenv("CHAKRA_NO_LLM", "1")
    with pytest.raises(ChakraError) as e:
        harness.execute("claude", "x", "", tmp_path, 1)
    assert e.value.code == "deferred"


def test_only_a_shipped_program_of_an_allowed_app_is_declared(monkeypatch, tmp_path):
    app = tmp_path / "karma" / "vani"
    app.mkdir(parents=True)
    (app / "chakra-app.json").write_text('{"service": {"command": ["run.exe"]}}', encoding="utf-8")
    monkeypatch.setenv("CHAKRA_APPS_DIR", str(tmp_path))
    assert [s[0] for s in services._declared()] == ["vani"]
    assert services.ALLOWED == ("dhi", "vyasa")
