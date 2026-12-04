def test_defaults_then_set_and_persist(env):
    assert env.call("prefs", "get")["data"] == {"theme": "dark", "language": "en"}
    assert env.call("prefs", "set", {"theme": "light"})["data"] == {"theme": "light", "language": "en"}
    assert env.call("prefs", "set", {"language": "hi"})["data"] == {"theme": "light", "language": "hi"}
    assert env.call("prefs", "get")["data"] == {"theme": "light", "language": "hi"}  # kept in the config file


def test_invalid_values_are_rejected_and_change_nothing(env):
    assert env.call("prefs", "set", {"theme": "pink"})["error"]["code"] == "validation_failed"
    assert env.call("prefs", "set", {"language": "../x"})["error"]["code"] == "validation_failed"
    assert env.call("prefs", "set", {"font": "big"})["error"]["code"] == "invalid_request"
    assert env.call("prefs", "set", {})["error"]["code"] == "invalid_request"
    assert env.call("prefs", "get")["data"] == {"theme": "dark", "language": "en"}
