"""Claude Code PreToolUse hook for an AI employee at work: its shell runs one plain `chakra work ...` command and nothing else.

`--allowedTools` is not enough, Claude Code lets read-only commands through by itself, which would let an employee read any file. Exit 2 refuses the call.
"""
from __future__ import annotations

import json
import shlex
import sys


def allowed(command: str) -> bool:
    if any(c in command for c in "$`\n\r"):  # substitution works inside double quotes, and a new line starts another command
        return False
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        words = list(lex)
    except ValueError:
        return False
    return words[:2] == ["chakra", "work"] and not any(w and set(w) <= set("();<>|&") for w in words)


def main() -> int:
    try:
        ok = allowed(str(json.load(sys.stdin)["tool_input"]["command"]))
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        sys.stderr.write("Only a single `chakra work <verb> --field value` command is allowed, on one line, without $ or backticks.\n")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
