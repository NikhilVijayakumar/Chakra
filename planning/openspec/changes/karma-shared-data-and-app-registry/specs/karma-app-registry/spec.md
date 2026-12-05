# Spec: karma-app-registry

## Requirements
- R1 Chakra's database holds, for every installed app, its name, version, bundled CLI, chosen CLI and, for the variant, one data path; and the external apps. None of it is cache.
- R2 "Clear cache and resync", a sync, and a database schema rebuild leave the registry as it was.
- R3 Every hosted app receives the same data path (as `CHAKRA_COMMON_DATA` and `CHAKRA_APP_DATA`) and its own CLI location, injected by the host from the registry.
- R4 An app can have its CLI changed (a file chosen, or reset to the bundled one); no app can change the data path.
- R5 The data path can be changed only while the current folder holds nothing but hidden files; otherwise the request is refused with the reason.
- R6 Registry commands are refused for a hosted page.
- R7 External apps are stored in the registry; those saved before this change are imported once.

## Scenarios
- The owner clears the cache: the app list, CLI choices, data path and external apps are unchanged.
- KathaSutra writes `kathasutra/plot.okf`; Naradasutra opened next sees it under the same data path.
- The owner picks `D:\tools\vani-cli.cmd` for Vani; Vani opens with it, KathaSutra still uses its own.
- The owner tries to move the data folder while it has files: refused, "the data folder is not empty".
- A page calls `chakra.helpers.save`-style registry commands: `forbidden`.
