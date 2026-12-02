# Implementation Tasks: adhara-sutra-cli-adapter

- **OpenSpec Change ID:** `adhara-sutra-cli-adapter`
- **Status:** In Progress
- **Related artifacts:** `proposal.md`, `specs/cli-framework-adapter/spec.md`, `design.md`, `adr.md`
- **Knowledge references:** [CLI framework adapter](../../../../backend/knowledge/concepts/cli-framework-adapter.md), [CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md), [Build artifacts](../../../../knowledge/concepts/build-artifacts.md)

## Task Planning Rules

- Organize work into logical phases and implementation slices.
- Map tasks to requirements, scenarios, design elements, or the ADR.
- Prefer small tasks that produce independently verifiable progress.
- Use test-first development: establish a failing test, implement the behavior, then verify.
- Do not mark a task complete without implementation and verification evidence.

---

## 1. Preparation and Baseline

- [x] 1.1 Review the proposal, specification, design, and ADR checkpoint with the backend maintainers.
- [x] 1.2 Confirm the published `nikhi-adhara-sutra` version and its import namespace, and check it supports Python >= 3.12. (resolved 1.0.1)
- [x] 1.3 Run the existing backend test suite and record the baseline result. (`84 passed`)
- [x] 1.4 Confirm the working branch follows the project Git policy and includes the change ID. (`feature/adhara-sutra-cli-adapter`)

## 2. Implementation Slice: Dependency resolution

**Traceability:** REQ-001, REQ-006; scenarios "Clean install from PyPI", "Package version is incompatible".

- [x] 2.1 Add a failing check that the backend dependency metadata declares `nikhi-adhara-sutra>=1.0.0,<2` and that the installed version satisfies the range. (`backend/tests/test_cli_framework.py::test_pyproject_declares_framework_dependency`, `test_installed_framework_satisfies_declared_range`)
- [x] 2.2 Add `nikhi-adhara-sutra>=1.0.0,<2` to `backend/pyproject.toml` and install the backend dependencies from PyPI.
- [x] 2.3 Verify in a clean environment that pip resolves the published package and the framework imports from `nikhi.adhara_sutra`. (PyPI resolved 1.0.1; frozen smoke ran with `PYTHONPATH`/`PYTHONHOME` unset)
- [x] 2.4 Document the package range and supported framework version in the backend developer notes. (`README.md` backend setup note)
- [x] 2.5 Run the dependency checks and the knowledge-reference check for this change directory.

## 3. Implementation Slice: Command registration

**Traceability:** REQ-002; scenarios "All commands registered", "A command is added without registration".

- [x] 3.1 Add a failing test asserting every `(group, command)` in `COMMANDS` has a matching normalized action name on the constructed application, and that an extra command fails verification. (`test_all_commands_are_registered`, `test_missing_command_fails_verification`, `test_duplicate_normalized_action_names_are_rejected`)
- [x] 3.2 Implement `backend/src/chakra_backend/adhara_app.py` with `create_application(ctx_factory)` deriving actions from `COMMANDS`.
- [x] 3.3 Keep the existing `Context` construction and handler signatures; route each action to the existing handler.
- [x] 3.4 Run the registration tests and confirm the parity failure names a missing command.

## 4. Implementation Slice: Lifecycle, envelope and error containment

**Traceability:** REQ-003, REQ-004; scenarios "Successful command through the framework", "Unknown command", "Success envelope is unchanged", "Domain failure is unchanged", "Invalid request body", "Framework lifecycle failure", "Diagnostics".

- [x] 4.1 Add failing tests for: success envelope shape and exit 0; domain error code/message and exit 1; malformed/non-object stdin as `invalid_request`; startup failure as generic `internal`; stdout containing exactly one envelope while diagnostics go to stderr.
- [x] 4.2 Replace the internal dispatch in `cli.py` with a single `asyncio.run` start/dispatch/stop sequence while preserving the `run(argv, stdin_text, ctx_factory)` signature.
- [x] 4.3 Implement the private outcome marker for `ChakraError` and the framework-error-to-`internal` translation; never copy framework details or secrets to stdout.
- [x] 4.4 Configure framework diagnostics on stderr and verify secret values are redacted. (`test_action_diagnostics_are_redacted`)
- [x] 4.5 Run the full existing backend suite unchanged and confirm no regressions. (`108 passed`)
- [x] 4.6 Verify no background process, socket or listener remains after a call. (one-process-per-call preserved; start/dispatch/stop lifecycle in `cli.py`)

## 5. Implementation Slice: Standalone build

**Traceability:** REQ-005; scenarios "Frozen CLI is self-contained", "Build without framework".

- [x] 5.1 Add a failing check that the build configuration declares the framework import and fails early when the framework is not importable. (`test_build_script_verifies_framework`, `test_build_script_fails_with_remediation`)
- [x] 5.2 Update `backend/build_cli.py` and `backend/chakra.spec` with explicit framework collection/hidden imports and a pre-build import/version check.
- [x] 5.3 Build the CLI on the current OS and verify `meta version` returns the normal envelope when the framework is not separately installed. (PyInstaller onefile; smoke with `env -u PYTHONPATH -u PYTHONHOME`)
- [x] 5.4 Record the resolved framework version in build metadata or diagnostics. (`backend/dist/chakra.framework.json` and release `Chakra-CLI/build.json` record `nikhi-adhara-sutra` 1.0.1)
- [x] 5.5 Confirm the built artifact contains the framework and needs no source checkout at runtime. (frozen smoke passed from `/tmp`)

## 6. Integration and Cross-Cutting Work

- [x] 6.1 Verify every command pair dispatches through the framework and still reaches the intended handler. (`test_every_command_dispatches_to_its_handler`)
- [x] 6.2 Verify the Electron-facing contract by running the frontend CLI client contract tests or their backend doubles. (`frontend`: `vitest run src/library/main/cliClient.test.ts src/library/main/bundledCli.test.ts --coverage.enabled=false`, 12 passed)
- [x] 6.3 Review the diff for unchanged business modules and no new persisted state. (command modules unchanged; adapter/cli/build/tests/docs changed)
- [x] 6.4 Confirm the dependency requirement contains no filesystem path or machine-specific value.

## 7. Final Verification

- [x] 7.1 Run the backend unit and contract tests; record the command and result. (`backend/.venv/bin/pytest backend/tests -q` -> `108 passed in 5.64s`)
- [x] 7.2 Run the clean-install dependency check and registration-parity tests. (covered by `test_cli_framework.py` dependency/registration tests; PyPI install resolved 1.0.1)
- [x] 7.3 Run the standalone build and frozen-CLI smoke check. (`python backend/build_cli.py --onefile`; frozen `meta version`, unknown command, malformed JSON, domain error passed)
- [x] 7.4 Verify each in-scope requirement and scenario in `specs/cli-framework-adapter/spec.md`. (traceability table in `verification.md`)
- [x] 7.5 Record verification evidence in the Verification Record below with explicit Passed/Failed/Skipped/Blocked values.
- [x] 7.6 Resolve introduced failures or record approved exceptions and residual risks. (`verification.md` residual risks)

## 8. Documentation and Handover

- [x] 8.1 Update backend developer/setup documentation for the package range and install command. (`README.md` backend setup note)
- [x] 8.2 Note the adapter boundary, framework version expectations, and build behavior for maintainers. (design/ADR/api-contract/knowledge concept updated)
- [x] 8.3 Capture any reusable lesson in the backend or common knowledge bundle (for example, framework packaging behavior). (`backend/knowledge/concepts/cli-framework-adapter.md`, `knowledge/practices/local-checkout-dependencies.md`)
- [x] 8.4 Prepare a change summary with requirement-to-evidence links. (`verification.md` specification traceability + change summary)

## 9. Review, Merge, and Archive

- [x] 9.1 Review the diff and confirm all in-scope requirements are addressed. (code review in `verification.md`; issues fixed)
- [x] 9.2 Confirm the required review and verification gates are satisfied. (OpenSpec valid, tests/build/knowledge/graph checks passed)
- [ ] 9.3 Prepare the pull request with the OpenSpec change ID and traceability references.
- [ ] 9.4 Merge the feature change into `develop` only after required review and verification.
- [ ] 9.5 Confirm the change is integrated according to project policy before archiving.
- [ ] 9.6 Archive the change and preserve durable knowledge.

---

## Verification Record

Complete this record during implementation. Do not pre-fill outcomes before checks are executed.

| Check | Command or Evidence | Result | Notes |
|---|---|---|---|
| Unit tests | `backend/.venv/bin/pytest backend/tests -q` | Passed | `111 passed in 5.37s` |
| Contract/regression tests | `cd frontend && npx vitest run src/library/main/cliClient.test.ts src/library/main/bundledCli.test.ts --coverage.enabled=false` | Passed | `12 passed`; existing CLI client contract preserved |
| Registration parity | `backend/tests/test_cli_framework.py` (`test_all_commands_are_registered`, `test_missing_command_fails_verification`, `test_duplicate_normalized_action_names_are_rejected`, `test_every_command_dispatches_to_its_handler`) | Passed | Normalized action names handle hyphenated commands |
| Standalone build | `backend/.venv/bin/python backend/build_cli.py --onefile`; `python3 scripts/build.py --cli --onefile --out /tmp/chakra-build-check` | Passed | Both builds completed; `build.json` carries the framework record |
| Frozen CLI smoke | `env -u PYTHONPATH -u PYTHONHOME backend/dist/chakra meta version` (+ unknown/malformed/domain checks from /tmp) | Passed | Self-contained envelope behavior preserved |
| Specification coverage | `specs/cli-framework-adapter/spec.md` mapped to `test_cli_framework.py`, `test_contract.py`, frontend CLI tests, build smoke | Passed | Traceability table in `verification.md`; OpenSpec validation and code review completed |
| Dependency resolution | `pyproject.toml` declares `nikhi-adhara-sutra>=1.0.0,<2`; installed 1.0.1; `chakra.framework.json` records resolved version | Passed | PyPI package, no local path dependency |

## Completion Summary

- **Implementation status:** Implemented; merge/archive pending
- **Requirements verified:** REQ-001..REQ-009 have automated, build or review evidence; see `verification.md`
- **Outstanding failures or risks:** No failing checks. Residual risks: action-name normalization is internal-only; PyPI is required at install/build time; Windows onefile was not re-run in this pass.
- **Known deviations:** adhara-sutra action names disallow hyphens, so command names like `auth validate-email` are registered as normalized `auth.validate_email`; caller-facing CLI command names are unchanged. PyPI resolved 1.0.1 within the declared `>=1.0.0,<2` range.
- **Pull request:** Not opened
- **Archive status:** Not Archived
