# Specifications: adhara-sutra-cli-adapter

## ADDED Requirements

### Requirement: Framework dependency resolution

The system SHALL resolve the adhara-sutra framework from the published `nikhi-adhara-sutra` package on PyPI, declared by package name and a compatible version range. See [CLI framework adapter](../../../../../../backend/knowledge/concepts/cli-framework-adapter.md) and [Chakra CLI contract](../../../../../../backend/knowledge/concepts/cli-contract.md).

#### Scenario: Clean install from PyPI

- **GIVEN** a clean environment with no local adhara-sutra checkout
- **WHEN** the backend dependencies are installed
- **THEN** `nikhi-adhara-sutra` is resolved from PyPI within the declared version range
- **AND** the framework imports from `nikhi.adhara_sutra`

#### Scenario: Package version is incompatible

- **GIVEN** the declared version range excludes the version available on the index
- **WHEN** installation or dependency verification runs
- **THEN** it fails with a message naming `nikhi-adhara-sutra` and the required range
- **AND** it does not silently substitute an unrelated installed package

### Requirement: Command registration parity

The system SHALL register every backend command in the existing command table as an adhara-sutra action, and SHALL reject a build or test start when a command has no registration.

#### Scenario: All commands registered

- **GIVEN** the backend command table contains a set of `(group, command)` pairs
- **WHEN** the framework application is constructed
- **THEN** an action exists for every pair, named from the pair with hyphens normalized to underscores because framework action names cannot contain hyphens
- **AND** an inverse check over the registered actions finds no backend command missing

#### Scenario: A command is added without registration

- **GIVEN** the command table contains a pair that has no registered action
- **WHEN** registration verification runs
- **THEN** it fails and names the missing pair

### Requirement: Framework-owned request lifecycle

The system SHALL use the framework to dispatch each CLI call, bootstrap and tear down services, and produce the response, within a single process per call, consistent with [CLI process per call](../../../../../../backend/knowledge/decisions/cli-process-per-call.md).

#### Scenario: Successful command through the framework

- **GIVEN** a valid group and command with a valid JSON request body
- **WHEN** the CLI runs
- **THEN** the framework starts the application, dispatches the action with the request as payload, stops the application, and returns the handler result
- **AND** the process exits with code 0
- **AND** exactly one JSON envelope is written to standard output

#### Scenario: Unknown command

- **GIVEN** an unknown group or command
- **WHEN** the CLI runs
- **THEN** the result is a Chakra error envelope with code `invalid_request`
- **AND** the process exits non-zero
- **AND** no framework handshake or framework error envelope is written to standard output

### Requirement: Contract preservation

The system SHALL preserve the caller-facing CLI contract: command names, stdin request interpretation, `{ok, data|error, apiVersion}` response shape, `apiVersion` value 3 and existing error codes.

#### Scenario: Success envelope is unchanged

- **GIVEN** any command that previously returned data
- **WHEN** it is invoked through the adapted CLI
- **THEN** the response contains `ok: true`, the same `data` and `apiVersion: 3`
- **AND** the process exits with code 0

#### Scenario: Domain failure is unchanged

- **GIVEN** a command handler raises a Chakra domain error with a stable code and message
- **WHEN** the command is invoked through the adapted CLI
- **THEN** the response contains `ok: false`, the original error code and message, and `apiVersion: 3`
- **AND** the process exits with code 1

#### Scenario: Invalid request body

- **GIVEN** standard input is not a JSON object
- **WHEN** a command is invoked
- **THEN** the response is an `invalid_request` error envelope
- **AND** handler code is not executed

### Requirement: Framework error and log containment

The system SHALL translate framework-native responses, events, help output and errors into the Chakra envelope and SHALL keep framework diagnostics on standard error with secrets redacted.

#### Scenario: Framework lifecycle failure

- **GIVEN** the framework fails during application startup
- **WHEN** a command is invoked
- **THEN** the CLI returns a generic internal error envelope without framework internals or secrets
- **AND** the process exits non-zero

#### Scenario: Diagnostics

- **GIVEN** a command runs and the framework emits diagnostics or events
- **WHEN** output is inspected
- **THEN** standard output contains only the Chakra envelope
- **AND** diagnostic records on standard error redact secret values

### Requirement: Self-contained standalone build

The system SHALL bundle the framework into the standalone executable, following [Build artifacts](../../../../../../knowledge/concepts/build-artifacts.md), so the built CLI runs without an adhara-sutra source checkout.

#### Scenario: Frozen CLI is self-contained

- **GIVEN** a built CLI artifact
- **AND** the adhara-sutra package is not installed in the environment that runs it
- **WHEN** `meta version` is invoked
- **THEN** the command succeeds with the normal envelope
- **AND** the framework version is available in diagnostics or the build record

### Requirement: Dependency and build diagnostics

The system SHALL fail early, with a remediation message, when the framework dependency is missing or incompatible at development install time or build time.

#### Scenario: Build without framework

- **GIVEN** the framework package is not importable
- **WHEN** the standalone build script runs
- **THEN** it stops before producing an artifact and names the missing `nikhi-adhara-sutra` dependency and its required version range

### Requirement: No behavioral regression

The system SHALL keep every existing backend test outcome unchanged except where the change explicitly adds registration checks.

#### Scenario: Existing suite

- **GIVEN** the unchanged backend test suite
- **WHEN** it runs against the adapted CLI
- **THEN** all previously passing tests pass

### Requirement: Startup cost bound

The system SHALL NOT add a long-lived process or background service to normal command execution; the adapter runs within the existing one-process-per-call model.

#### Scenario: Process model

- **GIVEN** a normal command invocation
- **WHEN** the process exits
- **THEN** no framework process, listener or port remains

No numeric latency target is introduced because none has been agreed for this change.
