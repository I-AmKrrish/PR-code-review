# Product Requirements Document (PRD): AI Code Review Assistant

**Author:** Krrish  
**Date:** 17 December 2026  
**Status:** Draft (V1 Planning)

---

## 1. Problem & Goal
Manual pull request (PR) reviews are time-consuming and often miss subtle bugs, security vulnerabilities, or missing test coverage—especially when reviewers lack immediate context on how changed functions interact with the rest of the repository.

**Goal:** Build an automated GitHub App bot that reads a pull request, retrieves related code context from the repository, runs lightweight static analysis, and posts high-signal inline review comments plus a summary comment on bugs, security issues, and missing tests—then rigorously measure its quality and cost.

---

## 2. Scope

### Version 1 (In Scope)
- **Language Support:** Python repositories only (Python 3.11+).
- **Review Output:**
  - Inline review comments anchored to specific changed lines in the PR diff.
  - One top-level summary comment per PR review.
- **Focus Areas:**
  1. Bugs & logic errors
  2. Security issues
  3. Missing tests (flagging changed logic without matching test changes)
- **Evaluation:** A curated benchmark dataset of **30–50 pull requests** (including real reversed bug-fix commits, planted bugs, and clean PRs), with ~10 held-out cases never tuned against.
- **Deployment:** Containerized service deployed to a small cloud host with a CI/CD pipeline and a lightweight metrics dashboard (reviews, findings, cost, response time).

### Out of Scope (Leave for Later)
- Multi-language support beyond Python.
- Automated code fixing / committing suggestions directly to branches.
- Model fine-tuning.
- Complex multi-agent orchestration setups.

---

## 3. Target Users & Workflow
- **Primary User:** Repository maintainers and developers opening Python PRs on GitHub.
- **Trigger:** A PR is opened or updated (`pull_request` webhook events: `opened`, `synchronize`).
- **End-to-End Flow:**
  1. GitHub sends a signed webhook to the bot server.
  2. Server verifies the HMAC signature, responds immediately (`202 Accepted`), and queues the review job.
  3. Bot fetches the PR diff and changed files via GitHub App installation token.
  4. Bot runs static checks (**Ruff** and **Bandit**) on the changed Python code.
  5. Bot retrieves related functions, callers, and tests from the repository index.
  6. LLM reviews the diff + retrieved context and returns structured JSON findings.
  7. Filtering pipeline removes duplicates, low-confidence findings, findings outside the diff, and enforces severity/comment-count thresholds.
  8. Bot posts inline comments + summary comment to the PR and logs the run (tokens, cost, latency, findings) in SQLite.

---

## 4. Functional Requirements

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| **FR-1** | Authenticate as a GitHub App with scoped permissions (`contents: read`, `pull_requests: write`) and verify webhook signatures. | P0 |
| **FR-2** | Parse unified git diffs into files, hunks, and exact target line numbers. | P0 |
| **FR-3** | Run LLM review behind a single swappable function returning Pydantic-validated structured output (`file`, `line`, `category`, `severity`, `explanation`, `suggested_fix`). | P0 |
| **FR-4** | Retry once on malformed/invalid LLM JSON output before failing gracefully. | P0 |
| **FR-5** | Parse Python code by function and class (Tree-sitter or `ast`), index with embeddings (Chroma) + keyword search, and retrieve callers, definitions, and tests within a capped context budget. | P1 |
| **FR-6** | Run Ruff and Bandit on changed code and merge findings with LLM review. | P1 |
| **FR-7** | Apply a second-pass verification / noise filter (severity threshold, max comments per PR, deduplication, in-diff line check, missing-test check). | P1 |
| **FR-8** | Persist review runs, findings, costs, latency, and feedback in SQLite. | P1 |
| **FR-9** | Provide a CLI evaluation runner (`evals/run.py`) that scores the 30–50 PR benchmark in one command. | P0 |
| **FR-10** | Expose a lightweight dashboard showing reviews, findings, cost, and response time. | P2 |

---

## 5. Non-Functional Requirements
- **Security & Safety:**
  - Treat all PR content (code, comments, PR title/body) as **untrusted input** (prompt-injection defense).
  - **Never execute** any code from a PR.
  - Redact secrets/API keys before sending code to an LLM.
  - Store all credentials in environment variables.
- **Reliability:** Handle duplicate webhooks (idempotency), GitHub/LLM rate limits, request timeouts, and oversized diffs gracefully.
- **Cost Control:** Set API key spending limits from day one; cap retrieval context size and max comments per PR.
- **Testability:** Unit and integration tests in `pytest` with LLM and GitHub APIs mocked.

---

## 6. Success Metrics
Measured via `evals/run.py` against the benchmark set (and finally once against the ~10 held-out PRs):

| Metric | Definition | Goal |
| :--- | :--- | :--- |
| **Recall** | Share of known bugs the bot caught | Maximize without blowing up noise |
| **Precision** | Share of posted comments that were correct/valid | High signal; improve in Week 5 without large recall drop |
| **False Alarms per Clean PR** | Average comments posted on bug-free PRs | Minimize (low noise) |
| **Cost & Time per Review** | API cost (USD) and end-to-end latency (seconds) | Practical for everyday PRs |

---

## 7. Timeline & Constraints
- **Schedule:** 8 weeks at ~10–12 hours/week (flexible if exams interfere).
- **Budget:** Free tier / low-cost cloud host + capped LLM API spending limit (or local model via Ollama).
