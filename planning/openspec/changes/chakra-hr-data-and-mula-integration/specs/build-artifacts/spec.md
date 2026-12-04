# Capability: build-artifacts


## ADDED Requirements

### Requirement: Release artifacts
One command, `python scripts/build.py`, SHALL build the release artifacts for the current machine: the CLI folder `Chakra-CLI/` containing the executable, its runtime files, `chakra.cmd` (or `chakra.sh`), a `config/.env` created once and a `build.json`; the npm package tarball; and, on Windows, the per-user installer `Chakra-CLI-Setup-<version>.exe`. The layout and rules are recorded in [Build artifacts](../../../../../../knowledge/concepts/build-artifacts.md).

#### Scenario: Release build
- **WHEN** the release build runs on Windows
- **THEN** the output folder contains `Chakra-CLI/`, `Chakra-CLI-Setup-<version>.exe` and `nikhilvijayakumar-chakra-ui-<version>.tgz`

#### Scenario: Built CLI answers
- **WHEN** `<out>/Chakra-CLI/chakra.cmd meta version` runs
- **THEN** it reports the built version with the currently supported `apiVersion`

#### Scenario: Installer upgrade
- **GIVEN** a CLI installed by the installer
- **WHEN** a newer installer runs and the CLI is used again
- **THEN** its settings and cache under `%APPDATA%\chakra` are unchanged

### Requirement: Development build
`python scripts/build.py --dev` SHALL build the CLI folder and a consumable npm tarball in the Chakra product folder, without producing an installer or a reference-app launcher.

#### Scenario: Dev build
- **WHEN** the dev build runs
- **THEN** the output folder contains `Chakra-CLI/` and the npm tarball, and no installer or reference-app launcher is produced

### Requirement: Configurable outputs
Release output locations SHALL use `--out`, then a `CHAKRA_BUILD_*` environment setting, then `./dist`. Development output SHALL use `--out`, then `CHAKRA_DEV_DIR`, then `./dev-build`. Artifacts SHALL be placed in a `Chakra` product folder inside the selected base, unless the base itself is already named `Chakra`. Paths SHALL NOT be hardcoded to one machine.

#### Scenario: No configuration
- **GIVEN** no build variables are set and no `--out` is given
- **WHEN** the build runs
- **THEN** a release writes into `dist/Chakra/` and a development build writes into `dev-build/Chakra/` at the repository root

### Requirement: Windows PowerShell entry point
Windows users SHALL be able to select development or release builds and CLI or UI library parts through `scripts/build_windows.ps1`. The entry point SHALL use the same configured output paths as the shared build script.

#### Scenario: Development build
- **GIVEN** `CHAKRA_DEV_DIR` is configured
- **WHEN** the user runs the PowerShell script with `-Dev`
- **THEN** it builds development artifacts into that directory without creating a release installer.

#### Scenario: Existing CLI configuration
- **GIVEN** an output CLI folder already contains `config/.env`
- **WHEN** the CLI is rebuilt
- **THEN** the existing configuration and unrelated user files are preserved.

#### Scenario: Configured product folder
- **GIVEN** the configured output base is already named `Chakra`
- **WHEN** a development or release build runs
- **THEN** it uses that folder without adding a second `Chakra` folder.

### Requirement: CLI configuration in consuming applications
The build SHALL populate empty CLI runtime settings from the Chakra repository `.env` for the spreadsheet ID, service-account path, and configured email provider. Existing nonempty settings in an output CLI folder SHALL be preserved. A consuming application invoking the executable directly SHALL load its adjacent `config/.env` unless `CHAKRA_ENV_FILE` is explicitly set.

#### Scenario: Build configured CLI
- **GIVEN** the Chakra `.env` contains CLI settings and the output CLI has empty or placeholder settings
- **WHEN** the development or release CLI build runs
- **THEN** the CLI output receives the configured values without adding those values to source code or build logs.

#### Scenario: App invokes selected CLI
- **GIVEN** an app selects a CLI executable with an adjacent `config/.env`
- **WHEN** the Chakra UI library verifies or invokes the CLI
- **THEN** the library sets `CHAKRA_ENV_FILE` for the child process so the CLI loads that file.
