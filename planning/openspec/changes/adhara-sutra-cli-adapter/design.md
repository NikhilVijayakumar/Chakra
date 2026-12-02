# Design: adhara-sutra-cli-adapter

## 1. Overview

### Purpose

Describe how adhara-sutra becomes the framework that manages backend CLI workflow while the caller contract defined by [Chakra CLI contract](../../../../backend/knowledge/concepts/cli-contract.md) stays intact.

### Scope

Dependency resolution and developer setup, a per-call adapter around `Application`, command-to-action registration, lifecycle and error translation, standalone packaging, and verification.

### Design Principles

- [CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md) is unchanged: one dispatch, one process, no daemon.
- [CLI framework adapter](../../../../backend/knowledge/concepts/cli-framework-adapter.md): the framework is an implementation seam, never a new caller protocol.
- Business handlers in `auth.py`, `sync.py`, `writes.py`, `quarantine.py`, `sheets.py`, `mailer.py`, `registry.py` and `appfeatures.py` remain untouched.
- The existing `ctx_factory` argument of `run()` remains the test seam and the production composition root.
- The dependency is the published package from PyPI, and distributed artifacts bundle it per [Build artifacts](../../../../knowledge/concepts/build-artifacts.md).

## 2. Context and Constraints

### Current State

- `cli.py` parses `argv`, reads stdin, resolves a handler from `COMMANDS`, calls `handler(ctx_factory(), req)` and prints one envelope. `main()` exits with the resulting code.
- `commands.py` is the single command table; `Context` carries settings, registry, database, Sheets client, mailer and clock.
- `chakra_entry.py` calls `cli.main()`; PyInstaller builds from it with a hand-written spec and `build_cli.py`.
- Tests invoke `run(argv, stdin_text, ctx_factory)` directly; Electron asserts `apiVersion === 3`.

### Constraints

- Technical: Python >= 3.12, matching `nikhi-adhara-sutra` 1.0.x (1.0.1 resolved); adhara-sutra's `Application.dispatch` requires `kind`, `protocol_version`, non-empty string `request_id`, object `payload`, and an already-started application.
- Security: stdin is untrusted; framework diagnostics must stay on stderr and be redacted; no secrets in stdout errors.
- Performance: one process per call and one framework startup/teardown per call; startup must stay within existing expectations. No numeric target is defined by this change.
- Compatibility: stdout shape, command names, error codes and exit codes are frozen; Electron is not changed.
- Operational: the dependency is installed from PyPI by pip; distributed executables must be self-contained on Windows and Linux.

### Existing Decisions and Conventions

- [CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md) remains authoritative.
- [Chakra CLI contract](../../../../backend/knowledge/concepts/cli-contract.md) remains the compatibility boundary.
- Build output conventions are recorded in [Build artifacts](../../../../knowledge/concepts/build-artifacts.md).

## 3. Requirements and Traceability

| Requirement or Spec Reference | Design Element | Verification Approach |
|---|---|---|
| REQ-001 dependency resolution | `pyproject.toml` package requirement | Clean-install smoke run; version check |
| REQ-002 registration parity | `adhara_app.py` application factory | Registration-parity test over `COMMANDS` |
| REQ-003 contract preservation | adapter in `cli.py` | Existing suite plus envelope assertions |
| REQ-004 error containment | error translation seam and logging setup | Error-path unit tests; stdout/stderr assertions |
| REQ-005 self-contained build | `build_cli.py`, `chakra.spec` | Frozen build + `meta version` smoke run |
| REQ-006 developer docs | backend docs | Documentation review |

## 4. Architecture and Design

### Architectural Approach

A thin adapter constructs one adhara-sutra `Application` per invocation, starts it, dispatches exactly one request, stops it, and translates the outcome to the Chakra envelope. The framework owns action registration, lifecycle, diagnostics and error containment; Chakra retains command semantics and the wire contract.

```text
argv + stdin
   │
   ▼
cli.run() ── validate group/command, parse JSON
   │
   ▼
adhara_app.create_application(ctx_factory)
   │  registers one action per COMMANDS entry
   ▼
asyncio.run: app.start() → app.dispatch(request) → app.stop()
   │
   ▼
translate response → {ok, data|error, apiVersion: 3} → stdout, exit code
```

### Components and Responsibilities

| Component | Responsibility | Dependencies |
|---|---|---|
| `backend/src/chakra_backend/adhara_app.py` (new) | Build the `Application`, register normalized action names derived from each command pair, translate `ChakraError` outcomes, expose `create_application(ctx_factory)` | `nikhi.adhara_sutra`, `commands.py`, `errors.py`, `cli.Context` |
| `backend/src/chakra_backend/cli.py` (modified) | Keep `Context`/`default_context`; replace internal dispatch with a call into the adapter; preserve `run()` signature and envelope | `adhara_app.py`, `commands.py` |
| `backend/src/chakra_backend/commands.py` (unchanged) | Single source of truth for command names and handlers | — |
| `backend/pyproject.toml` (modified) | Declare `nikhi-adhara-sutra>=1.0.0,<2` from PyPI | pip index |
| `backend/build_cli.py`, `backend/chakra.spec` (modified) | Include the framework in the frozen build; fail early if it is not importable; record the resolved version in `dist/chakra.framework.json` | PyInstaller |
| Backend developer documentation (modified) | State the package range and supported framework version | — |

### Interfaces and Contracts

- **Caller interface:** unchanged; see `api-contract.md`. `run(argv, stdin_text, ctx_factory) -> (dict, int)` keeps its signature so the existing tests remain valid.
- **Framework interface:** `Application(name, version)`, `app.action(name)`, `app.service(...)`, `app.start()`, `app.dispatch(request)`, `app.stop()`, `configure_logging()`. The adapter owns the mapping `(group, command) -> normalized action name`.
- **Context seam:** the adapter calls `ctx_factory()` once per process and makes the resulting `Context` available to action handlers. Business handlers keep `(ctx, req)`.
- **Error seam:** a handler wrapper catches `ChakraError` and returns a private outcome marker carrying `code` and `message`; the adapter converts that marker to the Chakra failure envelope. Other exceptions do not cross the framework boundary as details: they become `internal` / `RUNTIME_EXECUTION_FAILED` translation with a generic message.
- **Dependency interface:** `nikhi-adhara-sutra>=1.0.0,<2` is declared in project metadata and installed from PyPI; it is bundled at build time and never resolved from a filesystem path at runtime.

### Key Workflows

1. `run()` validates `argv` and JSON before constructing the application, preserving the existing `invalid_request` behavior.
2. The application is created with a supported protocol version and a synthesized non-empty `request_id`.
3. `start()` bootstraps services; the adapter verifies stored commands equal the registered action set.
4. `dispatch()` runs the action; success data or the private error marker is returned.
5. `stop()` runs in a `finally` block; the adapter emits exactly one envelope and returns the exit code.

## 5. Data and State Management

No new persisted state. The SQLite cache, registry, settings file and sheets contract are unchanged and remain owned by existing modules. Framework process state and session state are per call and discarded on exit. No migration is required. Build metadata may record the framework version for diagnostics, but it is not part of the caller contract.

## 6. Error Handling and Resilience

| Failure Scenario | Expected Behavior | Recovery or Mitigation |
|---|---|---|
| Unknown group/command | `invalid_request`, exit 1 | Validate before framework startup |
| Malformed or non-object stdin | `invalid_request`, exit 1 | Parse before dispatch; no handler runs |
| Domain `ChakraError` in handler | Original code and message, exit 1 | Private outcome marker translated by adapter |
| Unexpected handler exception | `internal` with generic message, exit 1; traceback to stderr only | Framework containment plus safe translation |
| Application startup failure | `internal` with generic message, exit 1 | `start()` failure caught; cleanup attempted |
| Shutdown failure after success | Success envelope already computed; shutdown error logged to stderr | `finally` cleanup; do not corrupt stdout |
| Missing or incompatible framework dependency at build | Build fails with remediation naming `nikhi-adhara-sutra` and the required range | Import/version check in the build script |

## 7. Security and Privacy

The trust boundary is unchanged: stdin is untrusted JSON, and only the command name selects behavior. The adapter does not read credentials from stdin and does not add secrets to the envelope. Framework logging is configured to stderr and its redaction applies to diagnostics; the adapter never copies framework error details into stdout. Existing credential handling, file permissions and sheet access stay in their current modules. No new external integration is introduced.

## 8. Quality Attributes

| Attribute | Requirement or Constraint | Design Response | Verification |
|---|---|---|---|
| Compatibility | apiVersion 3 and envelope unchanged | Single translation function with contract tests | Existing suite + adapter tests |
| Security | No secrets or internals on stdout | Error marker translation + stderr-only diagnostics | Error-path tests asserting keys |
| Maintainability | Business logic untouched | Adapter module plus unchanged `COMMANDS` | Diff review; registration-parity test |
| Reproducibility | Clean installs resolve the same published package | Package name and major range in metadata | Clean-install check and resolved-version record |
| Operability | One process per call | `asyncio.run` around start/dispatch/stop | Process-model test and design review |

## 9. Testing and Verification Strategy

### Behavioral Verification

Cover each scenario in `specs/cli-framework-adapter/spec.md`: registration parity, success and failure envelopes, malformed input, framework startup failure, stdout/stderr separation and build configuration.

### Test Strategy

- **Unit:** registration parity, action-name mapping, outcome/envelope translation, package requirement shape and resolved-version compatibility.
- **Contract/regression:** run the unchanged `backend/tests` suite against the adapted `run()`.
- **Integration:** invoke a handler through `Application.dispatch` with a fake `Context` and assert services start and stop.
- **Dependency:** install into a clean environment from PyPI and verify the resolved version satisfies the declared range.
- **Build:** run PyInstaller (or a spec-analysis check when a full build is too slow) and a frozen `meta version` smoke run; verify hidden imports include the framework.
- **Static review:** confirm the requirement contains no filesystem path and the build records the resolved framework version.

### Testability

`ctx_factory` remains injectable. The adapter accepts an application factory or builds one from `ctx_factory`, so tests can supply a fake application/response and observe translation without launching the framework. Dependency verification reads the installed package metadata, so it is testable without network access.

### Verification Evidence

Test command output, the parity assertion result, build output including hidden imports, and a recorded smoke invocation of the built executable. Implementation must record pass/fail/skip explicitly.

## 10. Implementation and Migration Considerations

### Implementation Order

1. Add the PyPI package requirement to dependency metadata and install it.
2. Add the adapter and register actions; switch `run()` to the adapter.
3. Add translation and containment tests; run the existing suite.
4. Update the build spec/script and verify a frozen CLI.
5. Update developer docs and close verification.

### Migration and Rollout

No data or client migration. Rollout is a backend release only; clients continue to use apiVersion 3. Rollback is reverting to the previous dispatcher, which is retained by version control.

### Documentation and Operations

Document the `nikhi-adhara-sutra>=1.0.0,<2` requirement and the framework version used by a build in the backend developer/setup notes. No runbook or monitoring change is needed because the process model is unchanged.

## 11. Architecture Decision Checkpoint

- **New ADR required:** Yes
- **Related ADRs:** [CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md) remains in force.
- **Decision rationale or checkpoint reference:** Choosing a second framework as the owner of CLI workflow, and choosing an adapter over a protocol migration, is a durable architectural decision recorded in `adr.md`.

## 12. Risks, Trade-offs, and Open Questions

### Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Framework API differs from the published 1.0.x surface | Adapter does not compile or behaves unexpectedly | Constrain the major range and add an import/version check at build time |
| Extra startup work per call | Slower CLI | Keep one action per call, no persistent services; measure startup in verification |
| Hidden imports missing in frozen build | Release artifact fails | Explicit `collect_submodules`/hidden imports and built-executable smoke test |
| Error translation drifts | Contract break | Single translation function with exhaustive error tests |

### Trade-offs

The adapter adds a second framework's lifecycle to a small CLI, increasing dependency and build surface. This is accepted because it delegates workflow concerns and is expected to reduce local plumbing; the wire contract keeps the change reversible.

### Open Questions

- [ ] None blocking. Exact PyInstaller collection strategy is an implementation detail to confirm against the installed framework version.

## 13. Traceability

- **OpenSpec Change ID:** `adhara-sutra-cli-adapter`
- **Proposal:** `proposal.md`
- **Specifications:** `specs/cli-framework-adapter/spec.md`
- **ADRs:** `adr.md`
- **Tasks:** `tasks.md`
- **Related existing architecture and documentation:** `backend/knowledge/architecture/python-service.md`, `backend/knowledge/concepts/cli-contract.md`, `backend/knowledge/decisions/cli-process-per-call.md`

## 14. Design Readiness Review

- [x] The design addresses the approved proposal and applicable specifications.
- [x] Component responsibilities and boundaries are clear.
- [x] Relevant interfaces, contracts, and workflows are defined.
- [x] Applicable data, failure, security, and quality concerns are addressed.
- [x] Testing and verification approaches are defined.
- [x] Existing architectural decisions and team conventions are respected.
- [x] The ADR checkpoint is complete.
- [x] Risks and unresolved questions are explicit.
- [x] The design is sufficiently detailed to derive implementation tasks.

**Status:** Ready for task breakdown
