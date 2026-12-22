"""Run a task on a CLI harness (Claude Code, Codex, Antigravity) and turn its output into one normalised record.

Chakra gives the harness the task brief on standard input, in an empty work folder and with the person's own settings, hooks and skills switched off,
so the run is the employee's work and nothing else (a plain `claude` loads about 40,000 tokens of the owner's setup for a one-word answer; isolated it loads 3,000).
Chakra times the run itself. Tokens come from what the harness reports; a number the harness does not report is None, never 0.
`tokens.total` is everything the model processed: for Claude input + output + both cache counts; for Codex input (cache already inside it) + output; for Antigravity its own total.
Model names come from the harness when it says (Claude, OpenCode); otherwise they are the model asked for. OpenCode's run stream carries no usage, so its answer and tokens
are read from `opencode session export` after the run.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import modellist, runbeat
from .errors import ChakraError

HARNESSES = ("opencode", "agy", "claude", "codex")
DENY_ALL = '{"permission":{"*":"deny"}}'  # OpenCode allows every tool by default; this file in the empty work folder turns them all off
MAX_ARG = 30000  # a Windows command line holds about 32,000 characters; Claude and Codex read the prompt from standard input, Antigravity takes it as an argument


def _events(out: str) -> list[dict]:
    rows = []
    for line in out.splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if isinstance(o, dict):
            rows.append(o)
    return rows


def _n(v):
    return int(v) if isinstance(v, (int, float)) else None


def _tokens(inp, out, cache_read=None, cache_write=None, reasoning=None, total=None) -> dict:
    return {"in": inp, "out": out, "cacheRead": cache_read, "cacheWrite": cache_write, "reasoning": reasoning, "total": total}


def parse_claude(out: str) -> dict:
    res = next((e for e in reversed(_events(out)) if e.get("type") == "result"), None)
    if not res:
        raise ChakraError("runtime_error", "Claude Code gave no result event")
    if res.get("is_error") or res.get("subtype") != "success":
        raise ChakraError("runtime_error", f"Claude Code failed: {str(res.get('result') or res.get('subtype'))[:300]}")
    u = res.get("usage") or {}
    i, o, cr, cw = (_n(u.get(k)) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    parts = [x for x in (i, o, cr, cw) if x is not None]
    return {"answer": str(res.get("result") or ""), "model": ", ".join((res.get("modelUsage") or {}).keys()) or None, "sessionId": res.get("session_id"),
            "tokens": _tokens(i, o, cr, cw, _n((u.get("output_tokens_details") or {}).get("thinking_tokens")), sum(parts) if parts else None),
            "apiMs": _n(res.get("duration_api_ms")), "turns": _n(res.get("num_turns")), "reportedCostUsd": res.get("total_cost_usd"), "costBasis": "list price, not what a subscription charges"}


def parse_codex(out: str) -> dict:
    ev = _events(out)
    bad = next((e for e in ev if e.get("type") in ("error", "turn.failed")), None)
    done = [e for e in ev if e.get("type") == "turn.completed"]
    msgs = [e["item"]["text"] for e in ev if e.get("type") == "item.completed" and (e.get("item") or {}).get("type") == "agent_message"]
    # ponytail: Codex sometimes exits cleanly after its final answer without the closing turn.completed event; the answer stands, its token counts are then 0
    if bad or (not done and not msgs):
        raise ChakraError("runtime_error", f"Codex failed: {json.dumps(bad)[:300] if bad else 'no turn completed'}")
    us = [e.get("usage") or {} for e in done]
    s = lambda k: sum(u.get(k) or 0 for u in us)  # noqa: E731
    cached = s("cached_input_tokens")
    inp, out_t = s("input_tokens"), s("output_tokens")
    return {"answer": msgs[-1] if msgs else "", "model": None, "sessionId": next((e.get("thread_id") for e in ev if e.get("type") == "thread.started"), None),
            "tokens": _tokens(inp - cached, out_t, cached, _n(s("cache_write_input_tokens")), s("reasoning_output_tokens"), inp + out_t), "apiMs": None, "turns": len(done), "reportedCostUsd": None, "costBasis": ""}


def parse_agy(out: str) -> dict:
    res = next((e for e in reversed(_events(out)) if e.get("event") == "result"), None)
    r = (res or {}).get("result") or {}
    if not res or r.get("status") != "SUCCESS":
        raise ChakraError("runtime_error", f"Antigravity failed: {str(r.get('status') or 'no result event')}")
    u = r.get("usage") or {}
    return {"answer": str(r.get("response") or "").strip(), "model": None, "sessionId": r.get("conversation_id"),
            "tokens": _tokens(_n(u.get("input_tokens")), _n(u.get("output_tokens")), _n(u.get("cache_read_tokens")), None, _n(u.get("thinking_tokens")), _n(u.get("total_tokens"))),
            "apiMs": int(r["duration_seconds"] * 1000) if isinstance(r.get("duration_seconds"), (int, float)) else None, "turns": _n(r.get("num_turns")), "reportedCostUsd": None, "costBasis": ""}


def parse_opencode(export: str) -> dict:
    try:
        data = json.loads(export)
        info = data["info"]
        replies = [m for m in data["messages"] if m.get("type") == "assistant"]
        last = replies[-1]
    except (ValueError, KeyError, IndexError, TypeError):
        raise ChakraError("runtime_error", "OpenCode gave no reply") from None
    if last.get("error"):
        raise ChakraError("runtime_error", f"OpenCode failed: {str(last['error'].get('message') or last['error'].get('type'))[:300]}")
    u = info.get("tokens") or {}
    cache = u.get("cache") or {}
    i, o, r, cr, cw = (_n(x) for x in (u.get("input"), u.get("output"), u.get("reasoning"), cache.get("read"), cache.get("write")))
    parts = [x for x in (i, o, r, cr, cw) if x is not None]
    model = info.get("model") or {}
    return {"answer": "".join(c.get("text", "") for c in last.get("content") or [] if c.get("type") == "text").strip(),
            "model": "/".join(x for x in (model.get("providerID"), model.get("id")) if x) or None, "sessionId": info.get("id"),
            "tokens": _tokens(i, o, cr, cw, r, sum(parts) if parts else None), "apiMs": None, "turns": len(replies), "reportedCostUsd": info.get("cost"), "costBasis": ""}


def _guard() -> str:
    """Settings for an employee at work: every shell call passes workguard.py first."""
    me = f'"{Path(sys.executable).as_posix()}"' + ("" if getattr(sys, "frozen", False) else " -m chakra_backend.cli")  # the built CLI is its own program
    run = f"{me} workguard || exit 2"  # a guard that cannot start must refuse, not let through
    return json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": run}]}]}})


def command(harness: str, model: str, work: Path, prompt: str, web: bool = False, acting: bool = False, look: str = "") -> tuple[list[str], str | None]:
    """The command line and what goes to its standard input. Raises when the harness is not installed."""
    exe = shutil.which({"claude": "claude", "codex": "codex", "agy": "agy", "opencode": "opencode"}[harness])
    if not exe:
        raise ChakraError("runtime_error", f"{harness} is not installed or not on the PATH")
    m = ["--model", model] if model else []
    if web and harness not in ("claude", "codex"):
        raise ChakraError("validation_failed", "web research runs on claude or codex: Antigravity cannot be limited to web search")
    if harness == "opencode":
        (work / "opencode.json").write_text(DENY_ALL, encoding="utf-8")
        return [exe, "run", "--standalone", "--format", "json", *m], prompt
    if harness == "claude":  # no tools, no skills, no MCP, only project settings (there are none in the empty folder): the owner's own setup stays out
        allowed = (["Bash(chakra work:*)"] if acting else []) + (["WebSearch", "WebFetch"] if web else [])  # an employee at work may run `chakra work`, nothing else
        names = ",".join(a.split("(")[0] for a in allowed)
        tools = ["--tools", names, "--allowedTools", ",".join(allowed)] if allowed else ["--tools", ""]
        if look:  # may read one folder and nothing else: reads inside it need no permission, everything outside is refused; secrets are denied by name
            tools = ["--tools", "Read,Grep,Glob", "--add-dir", look, "--disallowedTools", "Read(**/.env*),Read(**/*.pem),Read(**/*.key),Read(**/*secret*),Read(**/*credential*)"]
        return [exe, "-p", "--output-format", "stream-json", "--verbose", *tools, "--disable-slash-commands", "--strict-mcp-config", "--no-session-persistence",
                "--setting-sources", "project", *(["--settings", _guard()] if acting else []), *m], prompt
    if harness == "codex":
        # web: search only, with the shell off, so a hostile page cannot make it read local files
        extra = ["--disable", "shell_tool", "--disable", "unified_exec", "-c", 'web_search="live"'] if web else []
        return [exe, "exec", *extra, "--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "--ephemeral", "-s", "read-only", "-c", 'approval_policy="never"', "-C", str(look or work), *(["-m", model] if model else []), "-"], prompt
    if len(prompt) > MAX_ARG:
        raise ChakraError("validation_failed", f"the brief is {len(prompt):,} characters; Antigravity takes it as an argument and fits {MAX_ARG:,}. Use claude or codex for this task")
    return [exe, "-p", prompt, "--output-format", "stream-json", *m], None


PARSERS = {"claude": parse_claude, "codex": parse_codex, "agy": parse_agy, "opencode": parse_opencode}


def _kill(proc: subprocess.Popen) -> None:
    """End the harness and the programs it started (on Windows `kill` alone leaves its children running)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        proc.kill()


def _run(cmd: list[str], stdin: str | None, work: Path, timeout: float, env: dict | None) -> subprocess.CompletedProcess:
    """`subprocess.run` with captured text output and a timeout, but the output is read as it arrives: every line the harness prints says it is
    still working (`runbeat.touch`), which a background run needs to tell a long task from a stuck one. The result and the timeout are the same."""
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", cwd=work, **({"env": env} if env else {}))
    out: list[str] = []
    err: list[str] = []

    def drain(stream, into: list[str], beat: bool) -> None:
        for line in stream:
            into.append(line)
            if beat:
                runbeat.touch()

    readers = [threading.Thread(target=drain, args=(proc.stdout, out, True), daemon=True), threading.Thread(target=drain, args=(proc.stderr, err, False), daemon=True)]
    for r in readers:
        r.start()
    if stdin is not None:
        try:
            proc.stdin.write(stdin)
            proc.stdin.close()
        except OSError:  # it ended before it read everything: its exit code and output say why
            pass
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill(proc)
        proc.wait()
        raise subprocess.TimeoutExpired(cmd, timeout) from None
    finally:
        for r in readers:
            r.join(10)
    return subprocess.CompletedProcess(cmd, proc.returncode, "".join(out), "".join(err))


def background() -> bool:
    """True inside the background service, which may run no model (services.py)."""
    return os.environ.get("CHAKRA_NO_LLM") == "1"


def execute(harness: str, prompt: str, model: str, work: Path, timeout: float, web: bool = False, env: dict | None = None, look: str = "", _again: bool = False) -> dict:
    """One run: the normalised record plus `elapsedMs`, measured by Chakra. The work folder is empty so no project file or setting is picked up.
    `env` (claude only) names the employee at work, who may then run `chakra work` itself."""
    if background():
        raise ChakraError("deferred", "this needs a model: run it from Chakra's notifications")
    work.mkdir(parents=True, exist_ok=True)
    model = model or modellist.terminal_model(harness)  # isolating the run must not change which model the owner chose
    cmd, stdin = command(harness, model, work, prompt, web, bool(env), look)
    if env:
        here = Path(sys.executable).parent  # where the `chakra` command is
        env = os.environ | env | {"PATH": os.pathsep.join((str(here), str(here / "Scripts"), os.environ.get("PATH", "")))}
    t0 = time.monotonic()
    try:
        done = _run(cmd, stdin, work, timeout, env)
    except subprocess.TimeoutExpired as e:
        raise ChakraError("runtime_error", f"{harness} did not finish in {timeout:.0f}s") from e
    except OSError as e:
        raise ChakraError("runtime_error", f"cannot start {harness}: {e}") from e
    elapsed = int((time.monotonic() - t0) * 1000)
    try:
        out = done.stdout
        if harness == "opencode":
            events = _events(out)
            error = next((e.get("error") or {} for e in events if e.get("type") == "error"), None)
            if error is not None:
                raise ChakraError("runtime_error", f"OpenCode failed: {str(error.get('message') or error.get('type'))[:300]}")
            session = next((e["sessionID"] for e in events if e.get("sessionID")), "")
            if not session:
                raise ChakraError("runtime_error", "OpenCode started no session")
            out = subprocess.run([cmd[0], "session", "export", session], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=work, timeout=120, stdin=subprocess.DEVNULL).stdout
        rec = PARSERS[harness](out)
    except ChakraError as e:
        if done.returncode:
            raise ChakraError("runtime_error", f"{harness} exited {done.returncode}: {(done.stderr or done.stdout)[-300:].strip()}") from None
        if "no turn completed" in e.message and harness == "codex" and not _again:  # it started a turn and exited cleanly with nothing; that has passed on a second go
            return execute(harness, prompt, model, work, timeout, web, env, look, _again=True)
        if "no turn completed" in e.message:  # it exited cleanly with no answer: say what it did print, or that it printed nothing
            raise ChakraError("runtime_error", f"{e.message} (it printed {len(done.stdout)} characters; stderr: {done.stderr[-300:].strip() or 'empty'}; stdout end: {done.stdout[-200:].strip() or 'empty'})") from None
        raise
    rec["model"] = rec["model"] or model or None
    return rec | {"elapsedMs": elapsed, "harness": harness}
