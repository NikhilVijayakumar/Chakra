# Contract

A new section workflow starts with a JSON object carrying the Vani `projectId`, a production `brief`, and optional ordered `sourceIds`. The renderer calls the existing Studio task-run operation with `variables.vani_result` for evidence tasks. The task template declares its permitted Vani record category. The backend reads the exact project-scoped record using the configured Vani CLI and stores structured evidence with IDs, integrity and any applicable approval status. Subtitle export takes `cue ID@revision` and produces both formats in the Studio evidence artifact. Other original audio and production records stay in Vani.

[Write path](../../../../backend/knowledge/concepts/write-path.md)
