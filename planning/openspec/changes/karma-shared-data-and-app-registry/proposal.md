# Change Proposal: karma-shared-data-and-app-registry

## 1. Problem and motivation
Karma's apps now share one body of data, written in OKF, and may read each other's. Today each hosted app gets two folders (`common` and its own), each app finds its CLI only through its manifest, and the programs added in the External apps tab sit in a plain file beside the window. Nothing in Chakra knows which CLI or which data folder an app really uses, and nothing keeps that knowledge safe: "Clear cache" empties the local database, and the rebuild on a schema change drops every table except `otp`.

## 2. Desired outcome
Chakra holds the registry: for every app (hosted and external) its name, version, CLI location and the shared data path, in its database, apart from the cache. It injects them into each app. An app may choose which CLI it runs; it may not choose data. The shared data folder can be moved only while no app has data in it. The registry survives "Clear cache", sync and schema rebuilds.

## 3. Scope
In scope:
- Chakra CLI: tables `app_registry`, `external_app` and `data_root` in the database, kept out of the cache clear and out of the schema rebuild; commands to read and change them.
- Host: reads the registry, injects the CLI path and the one data path into each app's environment, one folder for all apps of the variant.
- Shell UI: per-app settings (choose or reset the CLI; the data path shown, read only), a Karma data location that can be changed only while empty, External apps stored in the registry (the file written earlier is imported once).
- Documentation of the data rule for the apps (OKF, own subfolder, read others' freely).

Out of scope: converting each app's files to OKF (the apps own that), moving data between folders (the change is refused instead), syncing the registry to Google Sheets.

## 4. Success criteria
- "Clear cache and resync" leaves apps, CLI choices, the data path and external apps as they were.
- Two apps of Karma get the same data path; the second sees what the first wrote.
- Choosing another CLI for one app takes effect at its next open and affects no other app; "use the bundled one" reverts it.
- Changing the data location is refused while any file exists under the current one, with a message saying why.
- External apps added before this change appear after it.
