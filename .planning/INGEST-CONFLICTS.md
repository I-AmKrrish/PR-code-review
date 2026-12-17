## Conflict Detection Report

### BLOCKERS (2)

[BLOCKER] Cross-reference cycle: architecture.md <-> memory.md
  Found: architecture.md cross_refs includes memory.md, and memory.md cross_refs includes architecture.md (sources: .planning/intel/classifications/architecture-a1b2c3d4.json, .planning/intel/classifications/memory-a1b2c3d4.json)
  Expected: Acyclic cross_refs dependency graph (DAG) for synthesis; cyclic documents (architecture.md, memory.md, rules.md) were excluded from synthesis
  → Break the cycle by removing mutual cross_refs or excluding cyclic documents via --manifest before re-running ingest

[BLOCKER] Cross-reference cycle: memory.md <-> rules.md (and architecture.md -> rules.md -> memory.md -> architecture.md)
  Found: memory.md cross_refs includes rules.md, rules.md cross_refs includes memory.md, and architecture.md cross_refs includes rules.md (sources: .planning/intel/classifications/memory-a1b2c3d4.json, .planning/intel/classifications/rules-00000000.json, .planning/intel/classifications/architecture-a1b2c3d4.json)
  Expected: Acyclic cross_refs dependency graph (DAG) for synthesis; cyclic documents (architecture.md, memory.md, rules.md) were excluded from synthesis
  → Break the cycle by removing mutual cross_refs or excluding cyclic documents via --manifest before re-running ingest

### WARNINGS (0)

### INFO (0)
