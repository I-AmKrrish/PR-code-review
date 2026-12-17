# Project Memory & Task Update Log

> Use this file to track task progress, weekly milestones, evaluation scores, and experiment results (what worked and what didn't—essential for Week 8 interview prep).

---

## Current Status
- **Active Phase:** V1 Complete — Audit Fixes, CI/Docker & Docs Finalized (Week 8)
- **Last Updated:** 2026-12-17
- **Completed:**
  - Created core planning documentation: `prd.md`, `architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md`.
  - Implemented V1 pipeline in `review-bot/app/` (`diff.py`, `review.py`, `retrieval.py`, `static.py`, `filters.py`, `db.py`, `github.py`, `main.py`, `dashboard.py`).
  - Built 40 labeled PR benchmark cases in `review-bot/evals/cases/` (30 dev + 10 held-out) and `review-bot/evals/run.py`.
  - Ran Week 2, Week 4, Week 5 (offline + live Gemini), and Week 8 one-time held-out evaluation.
  - Addressed audit items (`app/retrieval.py` per-run Chroma isolation & offline embedding guard, `app/main.py` accurate failed-post DB tracking & JSON error handling, `app/github.py` URL encoding & pagination, `evals/run.py` Ruff `E402` cleanup).
  - Finalized `Dockerfile`, `.dockerignore`, `.github/workflows/ci.yml`, and `review-bot/README.md`.
- **Next Up:**
  - Deploy container to cloud host, verify live PR webhook end-to-end, record 2-minute demo video, and review Week 8 interview prep.

---

## Evaluation Scoreboard

| Version / Milestone | Recall | Precision | False Alarms / Clean PR | Avg Cost / Review | Avg Time / Review | Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Week 2 Baseline** | 86.4% | 73.1% | 0.88 | $0.000090 | 0.001s | Diff-only, offline mocked LLM on 30 dev PRs |
| **Week 4 (+ Retrieval)** | 90.9% | 41.7% | 1.38 | $0.000127 | 0.001s | +AST/keyword retrieval; catches missing_test, adds context noise before filtering |
| **Week 5 (+ Static & Filters)** | 90.9% | 46.5% | 0.50 | $0.000133 | 1.575s | +Ruff/Bandit + second-pass filter/cap; FA/CleanPR cut from 1.38 to 0.50 |
| **Week 5 (+ Static & Filters, Live Gemini)** | 95.5% | 58.3% | 0.62 | $0.000230 | 6.782s | Live `gemini-3.1-flash-lite` + `gemini-embedding-001` on 30 dev PRs |
| **Week 8 (Held-Out Set ~10 PRs)** | 85.7% | 75.0% | 0.33 | $0.000217 | 7.040s | Final one-time live `gemini-3.1-flash-lite` run on `evals/cases/held_out/` |

---

## Weekly Task Updates

### Week 1: GitHub Plumbing
- **Status:** Implemented (Pending Live Cloud Webhook Verification)
- **Updates:**
  - Implemented FastAPI `POST /webhook` with `X-Hub-Signature-256` HMAC verification and `202 Accepted` background processing (`app/main.py`).
  - Implemented GitHub App JWT/installation auth, PR diff fetching, and inline/summary comment posting (`app/github.py`).

### Week 2: First LLM Review
- **Status:** Completed
- **Updates:**
  - Implemented unified diff parser (`app/diff.py`) and single swappable `call_llm` boundary with Pydantic validation + 1 retry (`app/review.py`).
  - Measured Week 2 offline baseline on 30 dev PRs (Recall 86.4%, Precision 73.1%).

### Week 3: Build the Test Set Early
- **Status:** Completed
- **Updates:**
  - Created 30 dev PR cases (`evals/cases/dev/`) and 10 held-out PR cases (`evals/cases/held_out/`) plus single-command `evals/run.py`.

### Week 4: Retrieval
- **Status:** Completed
- **Updates:**
  - Implemented `ast` function/class/method chunking, keyword search, and per-run Chroma vector search (`app/retrieval.py`) capped at 4,000 tokens.

### Week 5: Cut the Noise
- **Status:** Completed
- **Updates:**
  - Added Ruff & Bandit isolated CLI runners (`app/static.py`) and second-pass verification, severity/confidence thresholds, deduplication, missing-test detection, and 5-comment cap (`app/filters.py`).
  - Measured live Gemini run on 30 dev PRs: Recall 95.5%, Precision 58.3%, FA/CleanPR 0.62.

### Week 6: Reliability & Safety
- **Status:** Completed
- **Updates:**
  - Added secret redaction, `<untrusted_*>` delimiters, non-executing static checks, SQLite idempotency, rate-limit retries, oversized diff truncation, and mocked pytest suite (`tests/`).

### Week 7: Deploy
- **Status:** Code & Container Ready (Pending Cloud Host Deploy)
- **Updates:**
  - Implemented SQLite persistence (`app/db.py`), `GET /dashboard` (`app/dashboard.py`), `Dockerfile`, `.dockerignore`, and `.github/workflows/ci.yml`.

### Week 8: Present It
- **Status:** In Progress (Held-Out Eval & README Complete)
- **Updates:**
  - Ran one-time live held-out evaluation on 10 PRs: Recall 85.7%, Precision 75.0%, FA/CleanPR 0.33, $0.000217/PR, 7.040s/PR.
  - Finalized `review-bot/README.md` with architecture, setup, benchmark table, and limitations; demo video and interview prep remain.

---

## Experiment Log (What Worked & What Didn't)
*Keep short notes on every prompt, retrieval, or threshold experiment.*

| Date | Experiment | Hypothesis | Result / Metrics Impact | Keep? |
| :--- | :--- | :--- | :--- | :---: |
| 2026-12-17 | Project Initialization | Establish PRD, architecture, rules, phases, design, and memory docs before coding | Docs created | Yes |
| 2026-12-17 | Week 2 Baseline (30 dev PRs, offline) | Diff-only LLM review establishes baseline recall & noise | Recall 86.4%, Precision 73.1%, FA/CleanPR 0.88, $0.000090, 0.001s | Yes |
| 2026-12-17 | Week 4 (+ AST/Keyword Retrieval) | Retrieving callers, definitions, and tests catches cross-file & missing-test bugs | Recall +4.5% (90.9%), but Precision 41.7% and FA/CleanPR 1.38 due to unfiltered context | Yes (with Week 5 filters) |
| 2026-12-17 | Week 5 (+ Ruff/Bandit & Filters) | Static checks + severity/confidence/dedupe/cap filters cut noise while preserving recall | Recall 90.9% (stable), Precision 46.5% (+4.8% vs W4), FA/CleanPR 0.50 (-64% vs W4), $0.000133, 1.575s | Yes |
| 2026-12-17 | Week 5 Live Eval (30 dev PRs, `gemini-3.1-flash-lite`) | Verify full V1 pipeline against live Gemini LLM & embeddings with 15-RPM pacing | Recall 95.5%, Precision 58.3%, FA/CleanPR 0.62, $0.000230/PR, 6.782s/PR | Yes |
| 2026-12-17 | Week 8 Final Held-Out Eval (10 PRs, `gemini-3.1-flash-lite`) | Measure unbiased generalization on untouched `evals/cases/held_out/` | Recall 85.7%, Precision 75.0%, FA/CleanPR 0.33, $0.000217/PR, 7.040s/PR | Yes |
