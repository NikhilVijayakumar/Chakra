# Dhi workflow rollout

## Why

Dhi has eight live advisory definitions and several operational screens. The director-approved workflow model, wider Samanvaya catalog and reusable communication templates need a tracked cross-repository rollout so implementation can continue without session history.

## What changes

- Put director authorization before a workflow's first execution and honor the selected approval mode on later runs.
- Extend the authorization path from Dhi advisory requests to scheduled work and owning-app dispatch.
- Deliver the missing Dhi workflows by reusing existing product, analytics and review capabilities. Keep definitions, templates and policy in Samanvaya where supported.
- Use one Entertainment plot-to-product pilot to establish the release and review boundaries and choose which advanced graph capabilities to build next.

## Sources and repositories

This active change lives in Chakra on `develop`. Dhi commit `c77cdfc` on `develop` contains the three original suggestions (`docs/workflows/feebback.md`, `advanced-graph-workflow.md`, `human-ai-workflow.md`), the evaluation (`feedback-evaluation.md`), director decisions (`workflow-approval.md`), the reviewed workflow guide, implementation snapshot and approval UI. `docs/workflows/continuation.md` in Dhi points back here. Start with `tasks.md` when resuming on any harness. Product delivery workflows remain owned by the relevant app, with their definitions in the Riddhi studio store managed through Samanvaya.

## Scope boundaries

The advanced analytics document is input to prioritization. The evaluated rollout starts with versioned artifact impact and basic event evidence. A company digital twin, generalized optimization, formal process mining and AI CEO authority beyond approved scope stay deferred. Finance and licensing checks before production use existing specialists initially. Keep live data and credentials outside source repositories. [Shared data concept](../../../../knowledge/concepts/app-registry-and-shared-data.md) · [CLI contract](../../../../backend/knowledge/concepts/cli-contract.md) · [UI library boundary](../../../../frontend/knowledge/concepts/library-surface.md)
