"""Per-user data directory and CLI config file. Secrets are never returned to callers."""
from __future__ import annotations

import json
import os
from pathlib import Path

SECRET_KEYS = {"agentmail_api_key", "default_password", "google_refresh_token", "telegram_bot_token"}
KEYS = {"spreadsheet_id", "service_account_path", "agentmail_api_key", "agentmail_inbox_id", "otp_ttl_seconds", "default_password", "attendance_sheets",
        "oauth_client_path", "google_refresh_token", "google_account", "projects_root_folder", "projects_index_sheet",
        "telegram_bot_token", "dhi_workbooks"}


def _foreign_abs(v: str) -> bool:
    """A Windows drive path (E:/x) read on POSIX would become a relative dir named 'E:'."""
    return os.name != "nt" and len(v) > 2 and v[0].isalpha() and v[1] == ":" and v[2] in "/\\"


def load_env() -> None:
    """Load CHAKRA_* from CHAKRA_ENV_FILE or the nearest .env above the cwd; real env vars win.
    Relative *_PATH values resolve against the .env directory."""
    f = os.environ.get("CHAKRA_ENV_FILE")
    path = Path(f) if f else next((p / ".env" for p in [Path.cwd(), *Path.cwd().parents] if (p / ".env").is_file()), None)
    if not path or not path.is_file():
        return
    for line in path.read_text("utf-8-sig").splitlines():
        k, sep, v = line.partition("=")
        k, v = k.strip(), v.strip().strip("\"'")
        if not sep or not k.startswith("CHAKRA_") or k in os.environ:
            continue
        if (k.endswith("_PATH") or k in ("CHAKRA_HOME", "CHAKRA_DATA_ROOT")) and v and not Path(v).is_absolute() and not _foreign_abs(v):
            v = str((path.parent / v).resolve())
        os.environ[k] = v


def data_root_env() -> str:
    """The one data folder of every app (people, employees, products, Jnanasagara), from CHAKRA_DATA_ROOT in the .env or the environment; empty when it is not set. It is never written into a build."""
    v = os.environ.get("CHAKRA_DATA_ROOT", "").strip()
    return v if v and not _foreign_abs(v) else ""


def data_dir() -> Path:
    env = os.environ.get("CHAKRA_HOME")
    if env and not _foreign_abs(env):  # ponytail: a path for another OS is ignored, default location used
        return Path(env)
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "chakra"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "chakra"


class Settings:
    def __init__(self, home: Path | None = None) -> None:
        self.home = home or data_dir()
        self.path = self.home / "config.json"

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text("utf-8"))
        except FileNotFoundError:
            return {}

    def get(self, key: str, default=None):
        env = os.environ.get("CHAKRA_" + key.upper())
        return env if env not in (None, "") else self._read().get(key, default)

    def set(self, key: str, value) -> None:
        data = self._read()
        data[key] = value
        self.home.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), "utf-8")
