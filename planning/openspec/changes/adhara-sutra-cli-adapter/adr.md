# Architecture Decision Record: adhara-sutra-cli-adapter

## 1. Decision Status

- **Status:** Proposed
- **Date:** 2026-12-01
- **OpenSpec Change ID:** `adhara-sutra-cli-adapter`
- **Decision owners:** Chakra backend maintainers
- **Related artifacts:** `proposal.md`, `design.md`, `specs/cli-framework-adapter/spec.md`

## 2. Decision Checkpoint

- [x] **New decision required:** This change introduces or alters a significant architectural decision.
- [ ] **Existing decision applies:** An existing ADR governs this decision.
- [ ] **No new ADR required:** The change does not introduce a significant architectural decision.

### Rationale

The existing [CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md) decision fixes process shape but not who implements dispatch, lifecycle, diagnostics and error handling. Adopting adhara-sutra as the workflow framework, and choosing to adapt it behind the current wire contract rather than adopt its protocol, is a durable architectural choice with dependency and packaging consequences.

---

## 3. Context and Problem

The backend CLI currently implements routing, lifecycle of per-call state, diagnostics and error containment itself. A framework (adhara-sutra) can own these concerns. The backend also has an external compatibility contract: Electron and tests depend on `chakra <group> <command>`, `{ok, data|error, apiVersion: 3}`, stable error codes and one process per call.

The decision must resolve two questions together: should the framework own CLI workflow, and should callers move to the framework's native protocol?

## 4. Decision Drivers

- Preserve the stable client contract and `apiVersion: 3`.
- Reduce locally maintained CLI plumbing (registration, lifecycle, diagnostics, error mapping).
- Keep business logic and the `COMMANDS` table as the source of truth.
- Keep the CLI one process per call.
- Keep dependency and build setup reproducible across Windows, Linux and CI by installing the published package.
- Keep the change reversible without a client release.

## 5. Options Considered

### Option A: Adapter over the existing contract

- **Description:** Add the published adhara-sutra package as a dependency, register every command as an action, and translate the framework outcome back to the existing Chakra envelope.
- **Advantages:** Framework owns workflow; no client change; existing tests remain meaningful; reversible.
- **Disadvantages:** Two layers to understand; translation code must be maintained; framework bundled into the artifact.
- **Risks and constraints:** Translation drift; framework lifecycle differences; PyInstaller collection.

### Option B: Adopt the framework's native protocol

- **Description:** Replace the CLI transport with adhara-sutra's handshake, action names, envelopes and exit codes; update Electron and tests.
- **Advantages:** No adapter layer; uses the framework as designed.
- **Disadvantages:** Breaking change for every consumer; requires frontend release coordinated with backend; invalidates the stable contract for little user-visible benefit.
- **Risks and constraints:** Contract version bump, migration work and rollback complexity.

### Option C: Keep the hand-written dispatcher

- **Description:** Do not add the framework; continue maintaining routing, lifecycle and diagnostics locally.
- **Advantages:** No new dependency or build surface.
- **Disadvantages:** Duplicates workflow concerns the framework is intended to manage; does not satisfy the intent.

### Option D: Declare the dependency without using it

- **Description:** Add the package to metadata and build but keep the existing dispatcher.
- **Advantages:** Minimal effort.
- **Disadvantages:** Adds weight without benefit; misleading dependency.

## 6. Decision

**Chosen option:** Option A — Adapter over the existing contract.

Add `nikhi-adhara-sutra>=1.0.0,<2` as a backend dependency, declared by package name and installed from PyPI. Construct one `Application` per CLI invocation, register every `(group, command)` in `COMMANDS` as a normalized action name (hyphens become underscores), let the framework start/dispatch/stop, and translate the result to the existing Chakra envelope. Callers, command names, error codes, `apiVersion: 3` and one-process-per-call behavior are unchanged. The framework is bundled into the standalone executable.

## 7. Decision Rationale

The adapter satisfies the intent (framework manages CLI workflow) while preserving the compatibility boundary that the client and tests rely on. Option B would impose a breaking migration on consumers for internal restructuring. Option C leaves the duplication the change exists to remove. Option D does not achieve the intent. The adapter is a small, testable seam, and keeping `COMMANDS` as the source of truth limits divergence.

## 8. Consequences

### Positive Consequences

- CLI workflow concerns are owned by the framework.
- No client or wire-contract change.
- Existing behavior tests keep protecting compatibility.
- The change is reversible by restoring the prior dispatcher.

### Negative Consequences and Trade-offs

- The backend gains a dependency and a bundled runtime component.
- Adapter translation must be tested and maintained.
- Per-call framework startup adds work to each invocation.
- A framework version mismatch can break the build or runtime and needs an explicit check.

### Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Translation drift | Contract break | Single translation function and contract tests |
| Framework API change | Build/runtime failure | Import/version check and pinned expectations |
| Missing frozen modules | Broken release | Explicit hidden imports and built-executable smoke test |
| Published package version drift or unavailability | Unreproducible or failed installs | Constrain the major range and record the resolved framework version in build metadata |

### Follow-up Work

- [ ] Implement the adapter, dependency resolution, build changes and tests.
- [ ] Document the declared package range in backend developer notes.
- [ ] Verify a frozen CLI after installing the framework from PyPI.

## 9. Implementation Guidance

- `COMMANDS` remains the single command registry; registration is derived from it, not duplicated by hand.
- The adapter must not change handler signatures or business modules.
- stdout carries only the Chakra envelope; framework diagnostics and errors stay on stderr and remain redacted.
- The dependency is declared by package name and range with no filesystem path.
- The runtime executable must not require a separate framework install or source checkout.

## 10. Validation and Review

- **Validation approach:** Contract tests, unchanged regression suite, registration parity, install-resolver tests and a frozen-build smoke run.
- **Required tests or evidence:** Existing suite passing; envelope/error tests; build artifact invocation; repository check for absolute paths.
- **Operational or quality attributes to observe:** Per-call startup remains practical; no lingering process or port.
- **Review conditions:** Backend maintainers review the adapter boundary and build changes.

## 11. Reversal and Reconsideration

- **Reconsider if:** Framework lifecycle adds unacceptable startup cost, the framework cannot be bundled reliably on Windows, or the adapter requires duplicating command semantics.
- **Reversal or migration considerations:** Restore the prior dispatcher from version control; the dependency and build changes can be removed without client changes.
- **Evidence that would trigger review:** Measured startup regression, repeated frozen-build failures, or contract drift found in review.

## 12. Traceability

- **OpenSpec Change ID:** `adhara-sutra-cli-adapter`
- **Related proposal:** `proposal.md`
- **Related design:** `design.md`
- **Related specifications:** `specs/cli-framework-adapter/spec.md`
- **Related ADRs:** [CLI process per call](../../../../backend/knowledge/decisions/cli-process-per-call.md)
- **Related issues or pull requests:** None

---

## Decision Summary

- **Decision:** Adopt adhara-sutra as the CLI workflow framework behind an adapter that preserves the Chakra wire contract.
- **Primary reason:** It delegates workflow concerns without a breaking client migration.
- **Key trade-off:** An extra dependency, adapter layer and bundled runtime in exchange for reduced local plumbing.
- **Review trigger:** Startup regression, build/portability failure, or adapter drift from the contract.
