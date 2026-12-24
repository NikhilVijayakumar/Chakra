"""Which models each harness offers, and the one the owner's own terminal uses.

Claude and Codex are run isolated from the owner's setup, which would also drop the model chosen in the terminal, so Chakra reads it
and passes it on. Antigravity and OpenCode are run with their own settings and use their terminal model by themselves.
"""
from __future__ import annotations

from . import calllog
import json
import os
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

CLAUDE_ALIASES = ("opus", "sonnet", "haiku", "fable")  # Claude Code has no command that lists models


def _home(variable: str, folder: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / folder)


def _json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _served_details(url: str) -> dict[str, dict]:
    try:
        with urllib.request.urlopen(f"{url}/models", timeout=3) as r:
            models = {}
            for model in json.loads(r.read()).get("data", []):
                mid = model["id"]
                limit = model.get("context_length") or (model.get("meta") or {}).get("n_ctx")
                if "embed" not in mid:
                    models[mid] = {
                        "provider": model.get("owned_by"),
                        "context": limit if isinstance(limit, int) and limit > 0 else None,
                        "status": (model.get("status") or {}).get("value") if isinstance(model.get("status"), dict) else None,
                    }
            return models
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def served(url: str) -> list[str]:
    """The models a local server offers now; empty when it does not answer."""
    return list(_served_details(url))


def local_model(url: str, wanted: str) -> str:
    """A server that holds one model (Strata) runs that one, whatever was asked; otherwise the one asked for."""
    return local_configuration(url, wanted)[0]


def local_configuration(url: str, wanted: str) -> tuple[str, dict]:
    models = _served_details(url)
    mid = next(iter(models)) if len(models) == 1 else wanted
    calllog.note(context=models.get(mid, {}).get("context"))
    return mid, models.get(mid, {})


def _opencode_model() -> str:
    """OpenCode's last used model; "" when its configuration names one, which it then applies itself."""
    folder = Path.home() / ".config" / "opencode"
    for name in ("opencode.json", "opencode.jsonc"):
        try:
            if re.search(r'^  "model"\s*:', (folder / name).read_text("utf-8"), re.M):
                return ""
        except OSError:
            pass
    recent = _json(_home("XDG_STATE_HOME", ".local/state") / "opencode" / "model.json").get("recent") or [{}]
    return f"{recent[0]['providerID']}/{recent[0]['modelID']}" if recent[0].get("modelID") else ""


def terminal_model(harness: str) -> str:
    """The model the owner's terminal uses, where the run would not pick it up by itself; "" when none is saved."""
    if harness == "opencode":
        return _opencode_model()
    if harness == "claude":
        return str(_json(_home("CLAUDE_CONFIG_DIR", ".claude") / "settings.json").get("model") or "")
    if harness == "codex":
        try:
            text = (_home("CODEX_HOME", ".codex") / "config.toml").read_text("utf-8")
        except OSError:
            return ""
        found = re.search(r'^model\s*=\s*"([^"]+)"', text.split("\n[", 1)[0], re.M)  # the top level only, not a profile's
        return found.group(1) if found else ""
    return ""


def _lines(exe: str) -> list[str]:
    path = shutil.which(exe)
    if not path:
        return []
    try:
        done = subprocess.run([path, "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return done.stdout.splitlines() if done.returncode == 0 else []


LABELS = {"lmstudio": "Manas", "codex": "Codex", "agy": "Antigravity", "claude": "Claude", "opencode": "OpenCode"}  # what a screen shows; the id stays what is stored


def _entry(harness: str, models: list[str], default: str) -> dict:
    return {"harness": harness, "label": LABELS.get(harness, harness), "models": list(dict.fromkeys([*([default] if default else []), *models])), "default": default}


def listing(lmstudio_url: str, lmstudio_model: str) -> list[dict]:
    local = served(lmstudio_url)
    codex = [m["slug"] for m in _json(_home("CODEX_HOME", ".codex") / "models_cache.json").get("models", []) if m.get("visibility") == "list"]
    agy = dict(line.split("\t", 1) for line in _lines("agy") if "\t" in line)  # id -> name; the settings hold the name
    saved = str(_json(Path.home() / ".gemini" / "antigravity-cli" / "settings.json").get("model") or "")
    found = [_entry("lmstudio", local, local[0] if len(local) == 1 else lmstudio_model if lmstudio_model in local else ""),
            _entry("codex", codex, terminal_model("codex")),
            _entry("agy", list(agy), next((k for k, name in agy.items() if name.strip() == saved), "")),
            _entry("claude", list(CLAUDE_ALIASES), terminal_model("claude")),
            _entry("opencode", [x.strip() for x in _lines("opencode") if "/" in x and " " not in x.strip()], terminal_model("opencode"))]
    return found if local else found[1:] + found[:1]  # screens start on the first: not a local server that is not there
