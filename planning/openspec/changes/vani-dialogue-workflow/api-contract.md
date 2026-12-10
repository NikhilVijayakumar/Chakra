# Studio and Vani CLI contract

Project input is JSON with `projectId` for the existing Vani project and `segments` containing ordered objects with `id`, `speaker`, and `text`. Studio derives a stable graph identifier from its project/task IDs and normalized input. `vani dialogue submit-segments <projectId> --file <request>` atomically creates and pins the jobs. The request uses version 1 of `vani.dialogue-segments` with null delivery controls. `vani jobs list --graph-id <id>` resolves jobs in source order and reports render IDs. `vani dialogue list <projectId>` reports review decisions. `vani assets check --project-id <projectId>` verifies persisted audio against the recorded content digest.

Studio records a graph receipt, verified take manifest, QA sign-off and handoff. Failures report the Vani code or the first affected line. The audio remains in Vani.

[Write path](../../../../backend/knowledge/concepts/write-path.md)
