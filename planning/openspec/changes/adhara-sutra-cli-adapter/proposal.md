# Change Proposal: adhara-sutra-cli-adapter

## 1. Problem and Motivation

### Current Situation

The Python backend is a standalone CLI with hand-written argument routing, JSON-over-stdio parsing, error envelopes and a PyInstaller build (`backend/src/chakra_backend/cli.py`, `backend/build_cli.py`). All command logic lives in `chakra_backend` modules and is dispatched by the `COMMANDS` table. The published package `nikhi-adhara-sutra` provides a CLI-first application framework (`nikhi.adhara_sutra`) that already owns action registration, service lifecycle, structured diagnostics, error mapping and managed jobs. It is currently not a dependency of Chakra.

### Problem

CLI workflow concerns (dispatch, lifecycle, diagnostics, error mapping, jobs) are implemented locally instead of using the framework that is meant to manage them. At the same time, the existing caller contract must not change: the Electron client and all backend tests depend on `chakra <group> <command>` with one JSON request on stdin and `{ok, data|error, apiVersion: 3}` on stdout.

### Evidence

- Verified: `backend/src/chakra_backend/cli.py` implements its own `run()` dispatcher and envelope; `backend/src/chakra_backend/commands.py` holds the 27-command table.
- Verified: `backend/tests/conftest.py` calls `run([group, cmd], json, ctx_factory)` and the frontend asserts `apiVersion === 3` in `frontend/src/library/main/cliClient.ts`.
- Verified: the `nikhi-adhara-sutra` package is published on PyPI in the 1.0.x line (1.0.1 resolved during implementation) and requires Python >= 3.12, matching the backend.
- Verified: the package exports `nikhi.adhara_sutra.Application` with `dispatch`, `service`, `job`, `map_error` and `configure_logging`, plus the `adhara` console script.
- Assumption: the 1.0.x line is the intended framework version; the dependency range must keep the adapter on a compatible major version.

Relevant knowledge: [CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md) fixes the one-process-per-call shape; [Chakra CLI contract](../../../../backend/knowledge/concepts/cli-contract.md) defines the wire compatibility boundary; [CLI framework adapter](../../../../backend/knowledge/concepts/cli-framework-adapter.md) records that framework workflow can sit behind that boundary; [Build artifacts](../../../../knowledge/concepts/build-artifacts.md) constrains the bundled CLI.

## 2. Desired Outcome

The Python CLI is built on adhara-sutra: the framework manages registration, request lifecycle, service bootstrap, diagnostics and error handling for every existing command, while callers see no protocol change.

### Goals

- [ ] Add `nikhi-adhara-sutra` as a backend dependency declared by package name and range, installed from PyPI.
- [ ] Register every existing Chakra command with an `Application`, so all CLI workflow goes through framework dispatch and lifecycle.
- [ ] Preserve the existing request/response envelope, command names, error codes, exit behavior and `apiVersion: 3`.
- [ ] Bundle the framework into the standalone PyInstaller CLI.

### Success Criteria

- [ ] The existing backend test suite passes unchanged against the adapted CLI.
- [ ] A contract check confirms every entry in `COMMANDS` is registered as an adhara action and produces the same envelope shape as before.
- [ ] A frozen CLI build succeeds and runs after installing the framework from PyPI.
- [ ] A clean environment can install the backend dependency from PyPI without a local path or editable install.

## 3. Scope

### In Scope

- `backend/` dependency metadata for the published `nikhi-adhara-sutra` package.
- CLI adapter module(s), command registration and error/logging translation.
- PyInstaller entry point, spec/build script hidden imports and data requirements.
- Backend tests for contract preservation, framework registration and build configuration.
- Developer documentation for the dependency range and framework version expectation.

### Out of Scope

- Changing the Electron client, IPC channels or `apiVersion`.
- Rewriting business logic in `auth`, `sync`, `writes`, `quarantine`, `sheets`, `mailer`, `registry` or `appfeatures`.
- Migrating to adhara-sutra's native wire protocol, persistent sessions or jobs for Chakra commands.
- Publishing or versioning a Chakra-specific fork of adhara-sutra.

### Constraints

- One process per call remains in force; no long-lived daemon.
- stdout carries exactly one Chakra JSON envelope; framework diagnostics go to stderr and are redacted.
- The backend supports Python >= 3.12 and Windows plus Linux builds; the published package requires >= 3.12 and must install on both platforms.
- Error messages must never expose credentials, codes or tokens.

## 4. Stakeholders and Impact

- **Primary stakeholders:** Chakra backend maintainers, release/build owner, consuming desktop apps.
- **Affected components or capabilities:** Python backend CLI, backend test suite, CLI build/packaging, developer environment setup.
- **Dependencies:** `nikhi-adhara-sutra` from PyPI (>= 1.0.0, < 2), setuptools, PyInstaller, existing backend dependencies.
- **Compatibility considerations:** Contract version 3 clients must keep working; the built executable must not need a source checkout at runtime.

## 5. Proposed Direction

Introduce a thin adapter at the CLI boundary. It builds one adhara-sutra `Application` per process call, registers a framework action for each command in the existing `COMMANDS` table, passes the incoming request as the action payload through framework lifecycle services, and translates the framework response back into the Chakra envelope. Business handlers stay unchanged and continue to receive the existing `Context`; the existing `ctx_factory` injection point remains for tests.

Dependency resolution declares `nikhi-adhara-sutra>=1.0.0,<2` in project metadata and installs it from PyPI, so every machine and CI resolves the same published artifact. The build bundles the framework so distributed executables are self-contained.

Alternatives considered: (a) switch callers to adhara-sutra's native protocol — rejected because it breaks the stable Electron contract; (b) add the dependency without using it for dispatch — rejected because it does not satisfy the intent; (c) resolve the framework from a per-machine local checkout — rejected because the package is published on PyPI and a checkout would make installs machine-specific.

## 6. Requirements Overview

| ID | Requirement | Expected Outcome | Priority |
|---|---|---|---|
| REQ-001 | Resolve the framework dependency from PyPI by package name and compatible range | Clean installs use the published package on every machine | Must |
| REQ-002 | Register all backend commands as framework actions | Framework dispatch handles every CLI command | Must |
| REQ-003 | Keep the caller-facing CLI contract unchanged | Existing tests and Electron client see identical envelopes | Must |
| REQ-004 | Route failures through framework error handling and adapter translation | Stable codes, redacted messages, non-zero exit on failure | Must |
| REQ-005 | Bundle the framework in the standalone build | Built CLI is self-contained | Must |
| REQ-006 | Document dependency and version expectation | Backend docs state the package range and supported framework version | Should |

## 7. Risks and Open Questions

### Risks

| Risk | Impact | Mitigation or Investigation |
|---|---|---|
| Framework lifecycle changes timing or ordering of service setup | Behavior change in auth/sync | Keep handlers and `Context` construction unchanged; verify full suite |
| Framework error objects leak details or change codes | Contract violation or secret exposure | Translate at adapter; redact; assert error code set in tests |
| PyInstaller misses framework modules | Broken release artifact | Explicit hidden imports plus a smoke run of the built executable |
| Published framework version drifts from expectations | Silent incompatibility | Pin a compatible major range and record the resolved framework version at build time |

### Assumptions

- The published package exposes the installed package name `nikhi-adhara-sutra` and the `nikhi.adhara_sutra` import namespace.
- The framework API used by the adapter is the 1.0.x surface (1.0.1 resolved during implementation); the dependency range constrains compatibility.

### Open Questions

- [ ] None blocking. Whether to expose adhara-sutra's version in `meta.version` data is a design detail, not a contract change.

## 8. Acceptance Summary

- [ ] All existing backend tests pass without modifying their expectations.
- [ ] New tests show every command is registered as an adhara action and the adapter preserves success/error envelopes.
- [ ] `pip install` resolves `nikhi-adhara-sutra` from PyPI in a clean environment, within the declared version range.
- [ ] A PyInstaller build includes the framework and the built CLI answers `meta version` correctly.

## 9. Traceability

- **OpenSpec Change ID:** `adhara-sutra-cli-adapter`
- **Proposed branch:** `feature/adhara-sutra-cli-adapter`
- **Related issues or references:** None
- **Related existing specifications:** None in this change set
- **Related ADRs:** `adr.md` (new decision in this change)

## 10. Readiness Review

- [x] The problem and motivation are clear.
- [x] Goals and success criteria are observable.
- [x] Scope and non-goals are explicit.
- [x] Stakeholders, constraints, and dependencies are identified.
- [x] Assumptions and unresolved questions are visible.
- [x] The proposal is consistent with existing specifications and project conventions.
- [x] Significant ambiguities were resolved with the requester before drafting.
- [x] The change has a stable OpenSpec ID and follows the project's Git discipline.

**Status:** Ready for specification and design
