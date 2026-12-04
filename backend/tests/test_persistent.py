"""One real persistent adhara-sutra session over stdio, the way the Electron bridge drives it."""
import json
import os
import subprocess
import sys
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[1] / "src")


def session(tmp_path, requests):
    env = {**os.environ, "CHAKRA_HOME": str(tmp_path), "PYTHONPATH": SRC, "CHAKRA_ENV_FILE": str(tmp_path / "none.env")}
    lines = [{"kind": "request", "protocol_version": "1.0", "request_id": f"r{i}", "action": a, "payload": p}
             for i, (a, p) in enumerate([("system.hello", {"protocol_versions": ["1.0"]}), *requests])]
    out = subprocess.run([sys.executable, "-m", "chakra_backend", "--persistent"], input="\n".join(map(json.dumps, lines)) + "\n",
                         capture_output=True, text=True, env=env, timeout=60)
    return [json.loads(x) for x in out.stdout.splitlines()]


def test_persistent_session_serves_many_actions(tmp_path):
    r = session(tmp_path, [("meta.version", {}), ("auth.login", {"email": 5}), ("app.info", {"appId": "x"}), ("nope.nope", {}),
                           ("system.health", {})])
    hello, version, bad, domain, missing, health = r
    assert hello["success"] and version["data"]["apiVersion"] == 3
    assert bad["error"]["code"] == "ACTION_VALIDATION_FAILED"
    assert domain["error"]["code"] == "not_synced"  # a Chakra domain code, not a framework one
    assert missing["error"]["code"] == "ACTION_NOT_FOUND"
    assert health["data"]["status"] == "ok" and health["data"]["services"]["chakra_health"]["status"] == "ok"
