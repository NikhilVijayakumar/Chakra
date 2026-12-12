- [x] 1.1 `graph_node` and `graph_edge` tables; `policy` kinds `graph` and `view` with defaults.
- [x] 1.2 `graph.py`: builders from data, rebuild, queries (upstream, downstream, neighbours, path, why_blocked, search), show, analyze.
- [x] 1.3 Analysis run on copies of SPRJ004 and SPRJ012 (see "What the real data showed" below).
- [x] 2.1 Prati `GraphExplorer` (Cytoscape.js) on branch `feature/graph-explorer` in Framework/Prati: tests, lint and build pass. Needs a Prati release and a version bump in Samanvaya before the screen runs.
- [x] 2.2 Samanvaya Graph screen (project and view pickers, drill-down, summary, what a node needs and what waits on it); typechecked against the local Prati build.
- [x] 2.3 `graph_analysis.py`: `analysis` rows run fixed NetworkX metrics (longest path, cycles, isolated, sources, sinks, most connected, bottlenecks, communities), once or per workflow. Default rows cover workflows and employees. NetworkX is a dependency (`pyproject.toml`, `chakra.spec`); Windows bundle not built yet. Samanvaya: "Analyse structure" button.
- [x] 3.1 Data-defined tools: `tool` rows of `policy` (primitives `rows`, `content`, `memory`, `count`, `graph`) in `tools.py`; defaults for epics, stories, tasks, feedback, memory, counts, upstream, downstream, blocked. Templates name tools from the rows; `evolve.retrieve` runs them.
- [x] 3.2 Context map in briefs: tools marked `auto` go into every task's brief; `upstream` lists indirect ancestors one line each (state and output path) when there are 3 or more. On SPRJ004 a task with 15 such ancestors gets 1.8k chars; brief built in 0.1 s.
- [x] 3.3 Persona fit report: graph rows for roles, skills, feedback and template links; analyses of group `fit` (roles/templates with no skills, unused skills, feedback by template/role/employee, tasks whose employee role differs from the template role). Samanvaya: "Check fit". Structural only; text conflicts between persona and task are not checked.
- [x] 3.4 Windows bundle built with NetworkX (backend/dist/chakra); analysis ran from the bundle.
- [x] 3.5 Toolsets: `toolset` rows (match on template, role, kind, section, level, department; tools, analysis groups, scope) resolved most-specific first and capped (`toolsets.py`); defaults for default, qa, audit, hr, director.
- [x] 3.6 `chakra ask` (`ask.py`, `cli.ask_main`): read-only plain text; help lists only the employee's tools; verbs: any toolset tool, search, output, analyse. Harness runtimes (claude, codex, agy, opencode) get a "Looking things up" section in the brief; the local model does not.
- [ ] 4.1 Owner verification with virtual employees; then tests, docs, commit, archive.

## What the real data showed (copies of the Riddhi database, 2026-12-12)
| | SPRJ012 (plot, 64 tasks) | SPRJ004 (pitch, 178 tasks) |
|---|---|---|
| Longest chain | 7 | 11 |
| Upstream tasks per task (avg / most) | 11 / 24 | 23 / 72 |
| Direct dependency text (avg / most) | 31k / 90k chars | 4.7k / 53k chars |
| Tasks cut today (room 102k chars) | 0 | 0 |
| Blocked, holding up others | none | 2 sign-offs hold up 40 and 33 |
| Outputs saved after a dependent ran | 0 | 148 (reviews that ran before an output was re-saved) |
- Context is not cut on either project at the 40k-token setting, so the graph is not needed for capacity here; it helps with relevance (a task has up to 72 upstream) and with the blocked and stale answers, which nothing showed before.
