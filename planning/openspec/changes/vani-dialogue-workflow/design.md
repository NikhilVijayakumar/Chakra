# Design

The existing Studio map, project start, virtual employee and task-run flows serve Vani without renderer changes. The submission and verification tasks execute fixed Vani CLI commands through Chakra; QA and handoff use the existing AI harness. Use the registered CLI or an explicit machine-level Vani CLI setting and the Karma shared data root. Preserve Vani's configured data override when supplied.

Vani's job dispatcher runs pending jobs across projects. The operator dispatches from Vani and reviews each take there. Studio verifies the results and available files before its AI tasks run. The workflow creates no voice decisions and makes no judgment about listening quality.

[App registry and shared data](../../../../knowledge/concepts/app-registry-and-shared-data.md)
