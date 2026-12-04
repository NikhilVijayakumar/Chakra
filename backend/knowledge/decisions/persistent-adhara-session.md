---
type: Decision
title: The CLI serves a persistent adhara-sutra session driven by the adhara bridge
description: Why Chakra's Electron main process keeps one long-lived CLI session over the adhara-sutra protocol instead of starting a process per call.
status: stable
tags: [cli, architecture, adhara-sutra, bridge]
generated: { by: claude-code/sonnet-5.5, at: 2026-12-04T00:00:00Z }
---

# Context

The earlier [CLI process per call](cli-process-per-call.md) decision accepted process start time per operation and named a daemon as the fallback. The CLI is now built on adhara-sutra, whose native protocol and Electron bridge are designed for a persistent session.

# Decision

`chakra --persistent` serves the adhara-sutra newline-delimited JSON protocol on standard input and output. The Electron main process holds one session through the adhara bridge and starts it on first use, restarts it after the process exits, and closes it on quit. The renderer still sees only an allowlisted operation set; the app identity is injected in main. Chakra domain failures keep their lowercase codes; framework failures use the framework's upper-case codes and the library maps them.

The one-shot form `chakra <group> <command>` with the JSON envelope stays as a compatibility entry point and for scripting. Both entry points call the same registered actions.

# Alternatives considered

- Keep one process per call: simple and isolated, but pays process start and reconnects the cache and Sheets client every call.
- Own daemon protocol (ports, authentication): more failure modes than the stdio session the framework already provides.

# Consequences

The cache connection and Sheets client are built once per session instead of once per call, and `system.health` reports cache health. Requests are sequential, so a long sync blocks other calls until it returns. The library now needs a CLI that supports `--persistent`; an older CLI is reported as incompatible. Reconsider jobs with progress events if sequential sync becomes a problem.
