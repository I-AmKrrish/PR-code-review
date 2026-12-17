# Requirements

Extracted from non-cyclic PRD documents (`prd.md`).

## REQ-fr-1-github-app-auth-webhook
- source: prd.md
- description: Authenticate as a GitHub App with scoped permissions (`contents: read`, `pull_requests: write`) and verify webhook signatures (`pull_request` events: `opened`, `synchronize`), responding `202 Accepted` immediately and queuing the review job.
- acceptance: absent (Priority: P0)
- scope: GitHub App authentication, webhook ingestion

## REQ-fr-2-unified-diff-parsing
- source: prd.md
- description: Parse unified git diffs into files, hunks, and exact target line numbers.
- acceptance: absent (Priority: P0)
- scope: diff parsing

## REQ-fr-3-swappable-llm-review
- source: prd.md
- description: Run LLM review behind a single swappable function returning Pydantic-validated structured output (`file`, `line`, `category`, `severity`, `explanation`, `suggested_fix`).
- acceptance: absent (Priority: P0)
- scope: LLM review, structured output

## REQ-fr-4-llm-json-retry
- source: prd.md
- description: Retry once on malformed/invalid LLM JSON output before failing gracefully.
- acceptance: absent (Priority: P0)
- scope: LLM review, reliability

## REQ-fr-5-code-retrieval
- source: prd.md
- description: Parse Python code by function and class (Tree-sitter or `ast`), index with embeddings (Chroma) + keyword search, and retrieve callers, definitions, and tests within a capped context budget.
- acceptance: absent (Priority: P1)
- scope: code retrieval, Chroma, Python AST/Tree-sitter

## REQ-fr-6-static-analysis-merge
- source: prd.md
- description: Run Ruff and Bandit on changed code and merge findings with LLM review.
- acceptance: absent (Priority: P1)
- scope: Ruff, Bandit, static analysis

## REQ-fr-7-noise-filtering
- source: prd.md
- description: Apply a second-pass verification / noise filter (severity threshold, max comments per PR, deduplication, in-diff line check, missing-test check).
- acceptance: absent (Priority: P1)
- scope: filtering pipeline, inline comments, missing-test check

## REQ-fr-8-sqlite-persistence
- source: prd.md
- description: Persist review runs, findings, costs, latency, and feedback in SQLite.
- acceptance: absent (Priority: P1)
- scope: SQLite storage, telemetry

## REQ-fr-9-eval-runner
- source: prd.md
- description: Provide a CLI evaluation runner (`evals/run.py`) that scores the 30–50 PR benchmark in one command (measuring Recall, Precision, False Alarms per Clean PR, and Cost & Time per Review, with ~10 held-out PRs).
- acceptance: absent (Priority: P0)
- scope: evaluation suite, evals/run.py

## REQ-fr-10-metrics-dashboard
- source: prd.md
- description: Expose a lightweight dashboard showing reviews, findings, cost, and response time.
- acceptance: absent (Priority: P2)
- scope: dashboard

## REQ-nfr-security-safety
- source: prd.md
- description: Treat all PR content (code, comments, PR title/body) as untrusted input (prompt-injection defense); never execute any code from a PR; redact secrets/API keys before sending code to an LLM; store all credentials in environment variables.
- acceptance: absent
- scope: security, prompt-injection defense, secret redaction

## REQ-nfr-reliability
- source: prd.md
- description: Handle duplicate webhooks (idempotency), GitHub/LLM rate limits, request timeouts, and oversized diffs gracefully.
- acceptance: absent
- scope: reliability, idempotency, rate limits

## REQ-nfr-cost-control
- source: prd.md
- description: Set API key spending limits from day one; cap retrieval context size and max comments per PR.
- acceptance: absent
- scope: cost control

## REQ-nfr-testability
- source: prd.md
- description: Unit and integration tests in `pytest` with LLM and GitHub APIs mocked.
- acceptance: absent
- scope: testing, pytest
