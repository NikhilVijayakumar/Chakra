# Decision record

Use the existing Chakra review and dispatch boundary with an approval ledger in Dhi SQLite for the advisory slice. Keep Dhi's source and the original evaluation in the Dhi repository. Keep the cross-repository task ledger in Chakra's existing OpenSpec store. The two repositories interoperate using the current named bridge and CLI envelope. A new workflow engine, project tracker or graph store is unnecessary for this rollout.

This is an implementation decision within the existing CLI and shared data architecture. No separate durable architecture decision is needed unless product dispatch introduces a new shared authority store.
