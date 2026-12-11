from chakra_backend import modellist


def test_the_terminal_model_is_read_from_the_owners_setup(tmp_path, monkeypatch):
    (tmp_path / "settings.json").write_text('{"model": "sonnet"}', "utf-8")
    (tmp_path / "config.toml").write_text('model = "gpt-6-sol"\n[profiles.x]\nmodel = "other"\n', "utf-8")
    (tmp_path / "models_cache.json").write_text('{"models": [{"slug": "gpt-6-luna", "visibility": "list"}, {"slug": "hidden", "visibility": "hide"}]}', "utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(modellist, "_lines", lambda exe: [])
    monkeypatch.setattr(modellist, "_opencode_model", lambda: "")
    assert (modellist.terminal_model("claude"), modellist.terminal_model("codex")) == ("sonnet", "gpt-6-sol")
    got = {e["harness"]: e for e in modellist.listing("http://127.0.0.1:9", "")}
    assert got["codex"]["models"] == ["gpt-6-sol", "gpt-6-luna"] and got["claude"]["models"][0] == "sonnet"
    assert got["lmstudio"] == {"harness": "lmstudio", "models": [], "default": ""}


def test_a_server_with_one_model_runs_it_whatever_was_asked(monkeypatch):
    monkeypatch.setattr(modellist, "served", lambda url: ["strata-model"])
    assert modellist.local_model("x", "something-else") == "strata-model"
    monkeypatch.setattr(modellist, "served", lambda url: ["a", "b"])
    assert modellist.local_model("x", "b") == "b"
