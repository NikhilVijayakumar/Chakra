#!/usr/bin/env bash
set -euo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${1:-/home/dell/Apps}"
PYTHON="$SOURCE/backend/.venv/bin/python"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python3"
fi

"$PYTHON" "$SOURCE/scripts/build.py" --out "$TARGET" --no-pull --no-installer --yes
