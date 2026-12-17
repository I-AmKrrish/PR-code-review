# Document Synthesis Summary

**Mode:** `new`
**Precedence:** `ADR > SPEC > PRD > DOC`

## Classification Counts
- **Total classified documents:** 7 (`ADR`: 0, `SPEC`: 3, `PRD`: 1, `DOC`: 3, `UNKNOWN`: 0)
- **Synthesized (non-cyclic):** 4 (`prd.md`, `design.md`, `phases.md`, `review-bot/README.md`)
- **Excluded due to cross-reference cycles:** 3 (`architecture.md`, `memory.md`, `rules.md`)

## Extracted Intel Summary
- **Decisions locked:** 0 (0 ADRs classified) — see `.planning/intel/decisions.md`
- **Requirements extracted:** 14 (`REQ-fr-1-github-app-auth-webhook` through `REQ-fr-10-metrics-dashboard`, `REQ-nfr-security-safety`, `REQ-nfr-reliability`, `REQ-nfr-cost-control`, `REQ-nfr-testability`) from `prd.md` — see `.planning/intel/requirements.md`
- **Constraints extracted:** 6 (`Model, Provider & Runtime Interface` [protocol], `Structured Finding Schema (Pydantic)` [schema], `Filtering & Threshold Defaults` [nfr], `Bot Comment Presentation Contract` [api-contract], `SQLite Storage Schema (app/db.py)` [schema], `Week 7 Dashboard Layout (GET /dashboard)` [api-contract]) from `design.md` — see `.planning/intel/constraints.md`
- **Context topics:** 5 (`Build Roadmap & Progress (8 Weeks)`, `Implementation & Key Modules (review-bot/app/)`, `Setup & Local Execution`, `Benchmark Results`, `Known Limitations`) from `phases.md` and `review-bot/README.md` — see `.planning/intel/context.md`

## Conflicts & Status
- **Blockers:** 2 (cross-reference cycles involving `architecture.md`, `memory.md`, `rules.md`)
- **Warnings (competing variants):** 0
- **Info (auto-resolved):** 0
- **Conflict Report:** `.planning/INGEST-CONFLICTS.md`
- **Status:** BLOCKED — resolve cross-reference cycles in `.planning/INGEST-CONFLICTS.md` before routing to roadmapper.
