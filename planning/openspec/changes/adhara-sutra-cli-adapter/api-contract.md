# Interface and Data Contract: adhara-sutra-cli-adapter

Knowledge references: [Chakra CLI contract](../../../../backend/knowledge/concepts/cli-contract.md) (unchanged wire contract), [CLI framework adapter](../../../../backend/knowledge/concepts/cli-framework-adapter.md) (translation boundary), [Build artifacts](../../../../knowledge/concepts/build-artifacts.md) (bundled dependency).

## Operations

### Caller operation: `chakra <group> <command>`

Unchanged from the existing contract.

- **Input (stdin):** one UTF-8 JSON object, or empty input meaning `{}`. Non-object JSON and malformed JSON are rejected before any handler runs.
- **Action mapping:** the adapter maps `(group, command)` to a framework action name derived from the pair, with hyphens normalized to underscores because framework action names cannot contain hyphens (for example `meta.version`, `auth.login`, `auth.validate_email`, `quarantine.scan`).
- **Output (stdout):** exactly one JSON object, either
  - success: `{"ok": true, "data": <handler result>, "apiVersion": 3}`
  - failure: `{"ok": false, "error": {"code": "<stable code>", "message": "<safe message>"}, "apiVersion": 3}`
- **Exit code:** `0` on success, `1` on any handled failure, unchanged from the current CLI.
- **Preconditions:** the process receives argv and optional stdin; the command exists in the backend command table.
- **Postconditions:** no framework process, listener, socket or job survives the call.
- **Errors:** unknown group/command and malformed input use `invalid_request`. Handler domain errors keep their existing codes and messages. Framework/lifecycle failures use `internal` with a generic message.
- **Compatibility:** command names, envelope keys, `apiVersion` 3, error codes and exit semantics are frozen for this change. Additional fields are not added to the success envelope.

### Framework boundary operation: action dispatch

Internal to the backend; not callable by clients.

- **Input:** the framework application plus a single request:
  `{"kind": "request", "protocol_version": "1.0", "request_id": "<non-empty string>", "action": "<normalized action name>", "payload": <stdin object>}`.
- **Lifecycle:** the adapter starts the application (service bootstrap), dispatches exactly one request, then stops the application and closes resources in reverse order.
- **Output translation:** the framework response `{"kind": "response", ..., "success": bool, "data", "error"}` is discarded as an envelope and only `data` or the mapped error crosses back to the Chakra envelope.
- **Events and help:** framework events, `system.help` output and native `system.*` responses are never written to stdout by the Chakra CLI.
- **Validation:** the adapter verifies at construction time that the registered action set covers the backend command table; a missing action is a startup failure, not a caller error.

### Dependency declaration: `nikhi-adhara-sutra`

- **Owner:** backend dependency metadata (`backend/pyproject.toml`), resolved by pip from the configured package index (PyPI by default).
- **Meaning:** the published framework package, declared by name and a compatible range: `nikhi-adhara-sutra>=1.0.0,<2`.
- **Validation:** the installed version must satisfy the declared range; the backend requires Python >= 3.12, matching the package's `requires-python`.
- **Failure:** installation or build fails with a message naming `nikhi-adhara-sutra` and the required range; it must not fall back silently to an unrelated version or a local checkout.
- **Portability:** the requirement contains no filesystem path, credential or machine-specific value.

## Data and trust boundaries

- **Data ownership is unchanged.** The adapter does not take ownership of the SQLite cache, registry, Sheets client, mailer or settings. Handlers keep receiving the existing `Context`, constructed from the same `ctx_factory` used by tests.
- **Trust boundary:** stdin is untrusted caller input and is parsed only as JSON, then passed as the action payload. The adapter does not accept actor, credential or configuration overrides from stdin.
- **Secrets:** settings, API keys and service-account paths remain in the backend only. Framework error and diagnostic paths must not place secrets on stdout; diagnostics stay on stderr and are redacted.
- **Persistence:** no new database, table, migration or file format is introduced by the adapter. Framework state is in-process only.
- **Build input:** the PyPI-installed adhara-sutra package is bundled into the artifact; the built CLI must not require a separate activation or source checkout at runtime.
- **Electron IPC:** no IPC channel, event payload or client-side contract changes. No frontend migration is required.

## Open questions

None blocking. If adhara-sutra later changes its native protocol or adds mandatory handshake behavior, the adapter translation is the compatibility seam and must be re-verified.
