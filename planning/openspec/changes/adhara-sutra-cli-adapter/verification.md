# Verification Record: adhara-sutra-cli-adapter

Knowledge references: [CLI framework adapter](../../../../backend/knowledge/concepts/cli-framework-adapter.md), [CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md), [Build artifacts](../../../../knowledge/concepts/build-artifacts.md).

## Environment and dependency

- Date: 2026-12-02
- Python: 3.12.3
- Framework: `nikhi-adhara-sutra` 1.0.1 resolved from PyPI; declared range `>=1.0.0,<2`
- Install: `backend/pyproject.toml` declares the package by name only; no local checkout, filesystem path or machine-specific setting is used.

## Automated checks

| Check | Command | Result |
|---|---|---|
| Backend suite | `backend/.venv/bin/pytest backend/tests -q` | Passed: `111 passed in 5.37s` |
| CLI framework tests | `backend/.venv/bin/pytest backend/tests/test_cli_framework.py -q` | Passed: `27 passed` |
| Frontend CLI contract | `cd frontend && npx vitest run src/library/main/cliClient.test.ts src/library/main/bundledCli.test.ts --coverage.enabled=false` | Passed: 2 files, 12 tests |
| OpenSpec validation | `openspec validate adhara-sutra-cli-adapter --store chakra-planning` | Valid |
| Common knowledge bundle | `python3 scripts/verify_knowledge.py knowledge` | 0 errors, 0 warnings |
| Backend knowledge bundle | `python3 scripts/verify_knowledge.py backend/knowledge` | 0 errors, 0 warnings |
| Knowledge references | `python3 scripts/verify_knowledge_references.py` over all change artifacts and the adapter concept | OK |
| Graph | `graphify update .` | 4080 nodes, 5142 edges, 311 communities |

## Registration and lifecycle

- `test_every_command_has_an_action` proves the registered action set equals the normalized `COMMANDS` set.
- `test_missing_action_is_reported` proves verification names a missing command.
- `test_duplicate_normalized_action_names_are_rejected` proves hyphen normalization cannot silently collapse two commands.
- `test_action_names_normalize_hyphens` and `test_every_command_dispatches_to_its_handler` prove every command pair, including `auth validate-email`, reaches its handler with the existing `Context`.
- `test_framework_lifecycle_wraps_the_call` proves the framework enters and exits the service resource for one call.

## Contract and containment

- `test_success_envelope_is_preserved` and `test_domain_error_is_preserved` prove the `{ok, data|error, apiVersion: 3}` envelope is unchanged.
- `test_contract.py` continues to cover malformed JSON, non-object JSON, unknown commands and internal error redaction.
- `test_startup_failure_is_internal` and `test_logging_failure_is_internal` prove framework setup failures stay generic `internal` envelopes.
- `test_action_diagnostics_are_redacted` proves exception diagnostics stay on stderr and the secret value does not appear there.

## Standalone build and frozen smoke

- `backend/.venv/bin/python backend/build_cli.py --onefile` completed and wrote `backend/dist/chakra.framework.json` with `{"framework":"nikhi-adhara-sutra","version":"1.0.1"}`.
- `python3 scripts/build.py --cli --onefile --out /tmp/chakra-build-check` completed. Its `Chakra-CLI/build.json` contains `"framework": {"framework": "nikhi-adhara-sutra", "version": "1.0.1"}`, and the release launcher answered `meta version` with the normal envelope.
- Run from `/tmp` with `PYTHONPATH` and `PYTHONHOME` unset:

| Invocation | Output |
|---|---|
| `chakra meta version` | `{"ok": true, "data": {"version": "0.4.0", "apiVersion": 3}, "apiVersion": 3}`, exit 0 |
| `chakra nope x` | `invalid_request` usage envelope, exit 1 |
| `chakra meta version` with malformed stdin | `invalid_request` stdin envelope, exit 1 |
| `chakra config get` with unknown key | `invalid_request` domain envelope, exit 1 |
| `chakra auth validate-email` with empty payload | `invalid_request` "required: email", exit 1 (hyphenated command dispatched) |

## Specification traceability

| Requirement | Evidence |
|---|---|
| Framework dependency resolution | `test_pyproject_declares_framework_dependency`, `test_installed_framework_satisfies_declared_range`, PyPI resolution to 1.0.1 |
| Command registration parity | `test_every_command_has_an_action`, `test_missing_action_is_reported`, `test_duplicate_normalized_action_names_are_rejected` |
| Framework-owned request lifecycle | `test_framework_lifecycle_wraps_the_call`, `test_every_command_dispatches_to_its_handler` |
| Contract preservation | `test_success_envelope_is_preserved`, `test_domain_error_is_preserved`, existing `test_contract.py` |
| Framework error and log containment | `test_startup_failure_is_internal`, `test_logging_failure_is_internal`, `test_action_diagnostics_are_redacted` |
| Self-contained standalone build | onefile build and frozen smoke table above; `test_spec_collects_framework_submodules`, `test_build_metadata_records_framework_version` |
| Dependency and build diagnostics | `test_build_script_fails_with_remediation`, `test_build_script_rejects_incompatible_framework`, `test_build_script_rejects_missing_distribution_metadata` |
| No behavioral regression | full backend suite 111 passed; frontend CLI contract 12 passed |
| Startup cost bound / process model | one `Application` per call, `asyncio.run` start/dispatch/stop, no daemon or listener added |

## Code review (2026-12-02)

Reviewed the uncommitted diff: `adhara_app.py`, `cli.py`, `build_cli.py`, `chakra.spec`, `scripts/build.py`, tests, planning artifacts and knowledge entries.

- Must-fix: none remaining.
- Fixed during review: `configure_logging()` moved inside the protected block so a logging setup failure still returns an `internal` envelope; build verification now reports missing distribution metadata and incompatible versions with the same remediation; release `build.json` now carries the framework record; tests added for each.
- Open questions: none blocking.
- Not reviewed: the rest of the frontend and business modules, which this change does not touch.

## Residual risks

- The internal normalized action name (`auth.validate_email`) differs from the caller command (`auth validate-email`). Callers never see it; a future direct adhara protocol consumer would.
- PyPI availability is required at dependency install/build time; the frozen artifact itself is self-contained.
- Windows onefile packaging was not re-run in this pass; the build script remains OS-neutral and the Linux onefile smoke passed.

## Change summary

The CLI now builds one adhara-sutra `Application` per invocation, registers every `COMMANDS` pair as an action, starts/dispatches/stops through the framework, and translates results back to the existing Chakra envelope. Business handlers, command names, error codes, `apiVersion: 3`, stdin/stdout behavior and the Electron-facing contract are unchanged. The framework is a declared PyPI dependency, verified before build and bundled into the frozen executable.
