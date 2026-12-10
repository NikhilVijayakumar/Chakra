# Vani production quality

## ADDED Requirements

### Requirement: Complete production before auditing

Every Vani workflow SHALL have specialist production tasks, QA evidence checks and sign-off. The Studio SHALL select the audit workflow for the originating production workflow and admit an audit only after production completes.

#### Scenario: Incomplete production

- **GIVEN** a Vani project with an unfinished production or QA task
- **WHEN** audit is requested
- **THEN** no audit tasks are created

### Requirement: Verify exact repair versions

A Vani audit SHALL bind report findings to exact production artifact versions. A separate verifier SHALL compare the candidate repair with the audited version and approve before adoption. A rejected or stale repair SHALL leave the original version in place. Repair of media evidence SHALL read the replacement from Vani.

#### Scenario: Rejected repair

- **GIVEN** a recorded audit issue and a completed candidate repair
- **WHEN** independent verification asks for rework
- **THEN** the original artifact remains current and repair returns to the queue

### Requirement: Run phase-specific model selections

Riddhi SHALL let an operator choose independent harnesses and models for Generate, Audit and Fix. Deterministic steps retain their fixed execution. The project SHALL show audit verdict and readiness. A change after a passing audit requires renewed audit evidence.

#### Scenario: Independent model review

- **GIVEN** distinct Generate, Audit and Fix runtimes in Riddhi
- **WHEN** each task is run
- **THEN** the selected phase's harness and model are sent to Chakra

[Write path](../../../../../../backend/knowledge/concepts/write-path.md)
