## ADDED Requirements

### Requirement: Graph built from data definitions
The system SHALL build nodes and edges from `graph` rows of `policy` (source table or content, node kind, id, label, state, and edges with relation and target), per project or company-wide, and SHALL rebuild a scope without touching source tables.

### Requirement: Graph questions
The system SHALL answer upstream, downstream, neighbours, path, search, why-blocked, critical path, cycle check and stale outputs from the graph.
#### Scenario: Blocked chain
- **GIVEN** a blocked task with dependents
- **WHEN** why-blocked is asked for a downstream task
- **THEN** the chain up to the blocking task is returned with each state

### Requirement: Analysis
The system SHALL report, for a project, counts, dangling references, the longest chain, blocked impact, stale outputs and the context a task's dependencies would need compared with the model's context limit.

### Requirement: Graph view
The system SHALL show a graph in Samanvaya from `graph view` rows with drill-down, using a shared graph component.
