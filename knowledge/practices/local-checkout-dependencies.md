---
type: Practice
title: Local checkout dependencies
description: Resolve a dependency developed beside its consumer from an environment-provided checkout, never from a committed machine-specific path.
status: draft
tags: [dependencies, development, build, portability]
generated: { by: opencode/big-pickle, at: 2026-12-01T00:00:00Z }
---

# Rule

Prefer a published package declared by name and compatible range. Use a local
checkout only when the dependency is unpublished or is being changed alongside
its consumer, and then take the checkout location from per-machine
configuration so absolute paths stay out of committed manifests and source.

# Rules

- A published dependency is declared by package name and version range and
  resolved from the package index; a local checkout is the exception.
- The checkout location comes from an environment variable or the machine's
  per-machine configuration file, with a documented example and no default
  pointing at a particular user's directory.
- Source installs and editable installs use that location; other environments
  may resolve the same package name from a package index.
- [Build artifacts](../concepts/build-artifacts.md) bundle the resolved library
  so the executable runs on a machine that has no source checkout.
- Missing or invalid configuration fails early with a remediation message,
  rather than falling back to an unrelated installed version of the package.
