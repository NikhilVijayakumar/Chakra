---
type: Concept
title: CLI framework adapter
description: A CLI application framework may own command dispatch and process lifecycle behind Chakra's stable JSON stdio contract.
status: draft
tags: [cli, architecture, framework, adapter]
generated: { by: opencode/big-pickle, at: 2026-12-01T00:00:00Z }
---

# Definition

A CLI application framework can own registration, request lifecycle, service
bootstrap, diagnostics, structured logging and job management for the Python
backend, while a thin adapter keeps the caller-facing protocol unchanged.

# Rules

- The [Chakra CLI contract](cli-contract.md) is the compatibility boundary:
  command names, the request JSON on standard input, the response envelope and
  `apiVersion` are unchanged for callers.
- Every backend command is registered with the framework as an action; action
  names are derived from the command pair and normalized to the framework's
  action-name grammar (hyphens become underscores). The framework's dispatch
  and lifecycle features are implementation details, not new caller
  requirements.
- Framework-native handshakes, help messages, events, error objects and exit
  codes are translated at the adapter boundary. Standard output carries only
  the Chakra envelope; diagnostics go to standard error.
- Service startup and teardown follow the framework's managed lifecycle, but
  secrets, cache ownership and the [write path](write-path.md) stay with the
  backend.
- The frozen executable bundles the framework with the backend; the published
  package is installed from PyPI at build time, and the runtime artifact needs
  no separate framework install or source checkout.
