---
type: Concept
title: Build artifacts
description: Development and release builds produce a Chakra CLI and a consumable npm package.
status: draft
tags: [build, release, cli, library]
generated: { by: claude-code/sonnet-5.5, at: 2026-11-08T00:00:00Z }
---

# Definition

`scripts/build.py` builds Chakra for the machine it runs on. A release produces the two things consuming apps need: the CLI, installed separately, and the UI library, installed as an npm tarball. A dev build produces the CLI folder and a consumable UI library tarball together without a standalone UI application or installer.

# Rules

- A release writes `Chakra-CLI/` (executable, runtime files, launcher, optional `config/.env`, `build.json`), the npm tarball, and on Windows a per-user installer.
- A dev build writes the CLI folder and the npm tarball to the product folder; it does not produce an installer or a reference-app launcher.
- On Windows, `scripts/build_windows.ps1` delegates to the shared build script; `-Dev` selects development output and `-BuildPath` overrides the configured folder.
- A build fills empty CLI settings from the local Chakra `.env`; populated settings in an existing output are preserved. Applications invoking the executable receive its adjacent `config/.env` through `CHAKRA_ENV_FILE`.
- Rebuilding the CLI preserves its configuration and user files while replacing the packaged runtime.
- The installer keeps the CLI's settings and cache in the user's application data (`%APPDATA%\chakra` on Windows, `CHAKRA_HOME` overrides), so upgrades and uninstall do not lose them.
- Output base locations come from the command line, then the machine's environment or `.env`, then `dist/` for release and `dev-build/` for development; artifacts live in a `Chakra` product folder beneath the base, without duplicating an existing `Chakra` suffix.
- Built outputs are never committed. An app takes the tarball and points at the CLI from its settings screen.
