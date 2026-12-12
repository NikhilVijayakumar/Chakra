# Change Proposal: chakra-graph

## 1. Problem and Motivation
Work, people and knowledge are linked in our tables (task dependencies, stories, epics, employees, workflow steps, artifact versions) but nothing connects them for a person, Dhi or an AI employee. A long task chain (60+ steps) either cuts dependency text blindly or sends too much; nobody can ask "why is this late?" or "what does this change affect?" without reading hundreds of records. Design notes: `dhi/docs/brainstorming/graph.md`, `graph-implementation.md`.

## 2. Desired Outcome
- One reusable graph store and engine in Chakra (SQLite, Python standard library). No new Python dependency.
- Graph definitions are data (`policy` rows): which table rows become which nodes and edges, and which views to show. Adding a graph needs no code.
- Queries: upstream, downstream, neighbours, path, search, why-blocked, critical path, cycles, stale outputs.
- An analysis of a real project that says, from our own data, whether the graph would help (sizes, chains, blockers, stale outputs, context cut today).
- A graph component in Prati (Cytoscape.js) and a Samanvaya graph screen with views and drill-down.

## 3. Scope
In: engine and structural builders (Mode 1) for the AI suite (Riddhi database); queries; analysis; Prati component; Samanvaya screen; data-defined tools (rows, output, count, check, graph) so templates and AI employees can use the graph.
Out: MCP; NetworkX on content graphs until they exist (it is used now for workflow and employee analysis); template-driven and semantic content graphs; LightRAG/Graphiti; Dharma (human suite) builders and the Dhi joined view; authored (reviewed) facts; automatic regeneration; wiring the context resolver into every brief.

## 4. Decisions
- Derived rows (nodes and edges) can be dropped and rebuilt per scope; nothing authored is stored yet.
- Node ids are `kind:project/value` (project scope) or `kind:value` (global, such as employees).
- The graph never changes the source tables. Results are advice: review tasks, not regeneration.
- Judged by our real data (SPRJ004, SPRJ012) and by the owner's virtual employees, not by a synthetic benchmark.

## 5. Traceability
OpenSpec Change ID: `chakra-graph`. Related: `workflow-evolution-and-templates`, `human-ai-handover-and-review`.
