# Context

Running notes from non-cyclic DOC documents (`phases.md`, `review-bot/README.md`).

## Build Roadmap & Progress (8 Weeks)
- source: phases.md
- Pace: ~10–12 hours/week for 8 weeks (stretch if exams interfere).
- Week 1 (GitHub Plumbing): Complete — test repo & GitHub App (`contents: read`, `pull_requests: write`), FastAPI webhook (`app/main.py`) via `smee.io`, `X-Hub-Signature-256` verification returning `202`, PR diff fetch & test comment (`app/github.py`).
- Week 2 (First LLM Review Baseline): Complete — unified diff parser (`app/diff.py`), initial review prompt (`app/review.py`), structured JSON output, Pydantic validation + 1 retry, tagged V1 Baseline.
- Week 3 (Build the Test Set Early): Complete — 30–50 PR cases in `evals/cases/` (reversed bug-fix commits, planted bugs, clean PRs), ~10 held-out cases, `evals/run.py` reporting Recall, Precision, False alarms per clean PR, Cost and time per review.
- Week 4 (Retrieval): Complete — `app/retrieval.py` splitting Python files with Tree-sitter or `ast`, embedding + Chroma + keyword search, fetching callers/definitions/tests within capped context budget, eval comparison.
- Week 5 (Cut the Noise): Complete — Ruff & Bandit (`app/static.py`), second-pass verification (`app/filters.py`), severity threshold & max comments per PR, missing-test flagging, eval comparison.
- Week 6 (Reliability & Safety): Complete — prompt-injection defenses, no PR code execution, env vars + secret redaction, idempotency/rate limits/timeouts/large diffs, `pytest` unit and integration tests (`tests/`).
- Week 7 (Deploy): Partially complete — `Dockerfile`, `.github/workflows/ci.yml`, and SQLite persistence + dashboard (`app/db.py`) complete; cloud host deployment & public webhook URL pending.
- Week 8 (Present It): Partially complete — ~10 held-out cases run and `README.md` written; 2-minute demo video, resume bullet, and 6 core interview question answers pending.

## Implementation & Key Modules (`review-bot/app/`)
- source: review-bot/README.md
- `main.py`: FastAPI webhook endpoint (`POST /webhook`), HMAC-SHA256 verification, idempotency, background task orchestration, and `GET /dashboard` router mount.
- `github.py`: GitHub App JWT & installation token auth, PR diff/file fetching, inline/summary comment posting, and bounded rate-limit retries.
- `diff.py`: Unified diff parser into files, hunks, valid right-hand line numbers, and large-diff/generated-file truncation.
- `static.py`: Isolated Ruff & Bandit CLI runners on temp files (never executing PR code) normalized to the shared `Finding` schema.
- `retrieval.py`: Python `ast` function/class chunking, Chroma (`gemini-embedding-001`) + keyword search for callers, definitions, and tests capped at 4,000 tokens.
- `review.py`: Swappable `call_llm` interface with Pydantic `ReviewResponse` validation, 1 retry on validation failure, secret redaction, and `<untrusted_*>` prompt-injection delimiters.
- `filters.py`: Merges static + LLM findings, deduplicates (including `synchronize` re-reviews), enforces diff-line bounds, `medium` severity minimum, missing-test detection, and max 5 inline comments.
- `db.py` & `dashboard.py`: SQLite persistence (`reviews`, `findings`, `feedback`) and `GET /dashboard` HTML view.

## Setup & Local Execution
- source: review-bot/README.md
- Prerequisites: Python 3.11+, GitHub App (`contents: read`, `pull_requests: write`), `GEMINI_API_KEY`.
- Required `.env` variables: `GITHUB_APP_ID`, `GITHUB_WEBHOOK_SECRET`, `GITHUB_PRIVATE_KEY_PATH` (or `GITHUB_PRIVATE_KEY`), `GEMINI_API_KEY`.
- Server endpoints: `GET /health`, `POST /webhook`, `GET /dashboard` on port 8000 (`uvicorn app.main:app --reload --port 8000` or Docker).
- Tests & evals: `pytest -q`, `ruff check app tests evals`, `python -m evals.run --mode all`.

## Benchmark Results
- source: review-bot/README.md
- Measured on 30 dev PRs (`evals/cases/dev/`: 10 reversed bug-fix commits, 12 planted bugs/security/missing-test cases, 8 clean PRs) and 10 held-out PRs (`evals/cases/held_out/`):
  - Week 2 Baseline (Offline Mocked LLM, 30 dev PRs): Recall 86.4%, Precision 73.1%, False Alarms/Clean PR 0.88, Avg Cost $0.000090, Avg Latency 0.001s.
  - Week 4 (+ Retrieval) (Offline Mocked LLM, 30 dev PRs): Recall 90.9%, Precision 41.7%, False Alarms/Clean PR 1.38, Avg Cost $0.000127, Avg Latency 0.001s.
  - Week 5 (+ Static & Filters) (Offline Mocked LLM, 30 dev PRs): Recall 90.9%, Precision 46.5%, False Alarms/Clean PR 0.50, Avg Cost $0.000133, Avg Latency 1.575s.
  - Week 5 Live Full (`gemini-3.1-flash-lite`, 30 dev PRs): Recall 95.5%, Precision 58.3%, False Alarms/Clean PR 0.62, Avg Cost $0.000230, Avg Latency 6.782s.
  - Week 8 Held-Out Final (`gemini-3.1-flash-lite`, 10 held-out PRs): Recall 85.7%, Precision 75.0%, False Alarms/Clean PR 0.33, Avg Cost $0.000217, Avg Latency 7.040s.

## Known Limitations
- source: review-bot/README.md
- Python Only (V1): AST chunking, Ruff, and Bandit only support Python files.
- Single-Container Execution: Uses FastAPI `BackgroundTasks` and local SQLite without distributed job queues.
- Diff Size Caps: Truncated at 50 files or 3,000 changed lines.
- Live API & Retrieval Caveat: Live webhook runs analyze changed `.py` files fetched via GitHub REST API rather than cloning the full repository.
- No Automated Code Commits: V1 posts inline suggestions and a summary comment only.
