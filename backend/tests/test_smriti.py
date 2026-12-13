import pytest

FAKE = '''
class SmritiError(RuntimeError): pass
def load_cfg(path=None): return {"sources": ["a"]}
def status(cfg): return {"initialised": True, "sources": cfg["sources"]}
def sync(cfg, push=False):
    import os
    if os.environ.get("SMRITI_BUSY"): raise SmritiError("another sync is running")
    return {"ok": True, "pushed": push}
def verify(cfg): return {"ok": True, "missing": [], "changed": []}
'''


@pytest.fixture
def engine(tmp_path, monkeypatch):
    (tmp_path / "smriti.py").write_text(FAKE, "utf-8")
    monkeypatch.setenv("SMRITI_HOME", str(tmp_path))
    monkeypatch.delenv("SMRITI_CONFIG", raising=False)


def test_needs_smriti_home(env, monkeypatch):
    monkeypatch.delenv("SMRITI_HOME", raising=False)
    out = env.call("smriti", "status", {})
    assert not out["ok"] and out["error"]["code"] == "not_found"


def test_status_sync_verify_from_the_cli(env, engine):  # no app: the CLI, scheduler or an agent may sync
    assert env.call("smriti", "status", {})["data"]["initialised"]
    assert env.call("smriti", "sync", {})["data"]["pushed"] is True
    assert env.call("smriti", "sync", {"push": False})["data"]["pushed"] is False
    assert env.call("smriti", "verify", {})["data"]["ok"]


def test_a_refusal_is_a_plain_error(env, engine, monkeypatch):
    monkeypatch.setenv("SMRITI_BUSY", "1")
    out = env.call("smriti", "sync", {})
    assert not out["ok"] and out["error"]["code"] == "invalid_request" and "another sync" in out["error"]["message"]
