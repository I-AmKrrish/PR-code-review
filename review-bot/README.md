# AI Code Review Assistant (`review-bot`)

An automated GitHub App bot for Python repositories that reviews pull requests using static analysis (Ruff & Bandit), AST/vector+keyword repository context retrieval, and structured LLM review (`gemini-3.1-flash-lite` via `google-genai`), with noise filtering and an operational metrics dashboard.

---

## Problem Statement

Manual pull request (PR) reviews are time-consuming and often miss subtle bugs, security vulnerabilities, or missing test coverage—especially when reviewers lack immediate context on how changed functions interact with callers, definitions, and tests elsewhere in the repository.

`review-bot` automates first-pass PR review by:
1. Analyzing only changed diff hunks (anchoring inline comments to valid right-hand line numbers).
2. Retrieving relevant callers, referenced definitions, and related tests within a 4,000-token budget.
3. Combining deterministic static checks (**Ruff** and **Bandit**) with structured LLM findings.
4. Filtering noise (severity threshold, confidence cutoff, deduplication, missing-test flagging, and a 5-comment cap per PR) before posting inline comments and a single summary comment.

---

## Architecture

```mermaid
flowchart TD
    A[GitHub PR Opened / Updated] -->|POST /webhook| B[FastAPI Webhook Endpoint]
    B -->|Verify HMAC-SHA256 Signature| C{Valid & Not Duplicate?}
    C -->|No| D[Return 401 / 200 Ignored]
    C -->|Yes| E[Queue Background Job & Return 202]
    E --> F[Fetch PR Diff & Changed Files via GitHub App]
    F --> G[Parse Diff: Files, Hunks, Line Numbers]
    G --> H[Redact Secrets from Changed Code]
    H --> I[Run Static Checks: Ruff & Bandit]
    H --> J[Retrieve Context: Chroma Embeddings + Keyword Search]
    I --> K[LLM Review Call - Structured JSON + 1 Retry]
    J --> K
    K --> L[Second-Pass Check & Noise Filter]
    L -->|Dedupe, Severity Threshold, In-Diff Check, Max Comments| M[Post Inline Comments + Summary to PR]
    M --> N[(SQLite: Log Run, Findings, Cost, Latency)]
```

### Key Modules (`review-bot/app/`)
- `main.py`: FastAPI webhook endpoint (`POST /webhook`), HMAC-SHA256 verification, idempotency, background task orchestration, and `GET /dashboard` router mount.
- `github.py`: GitHub App JWT & installation token auth, PR diff/file fetching, inline/summary comment posting, and bounded rate-limit retries.
- `diff.py`: Unified diff parser into files, hunks, valid right-hand line numbers, and large-diff/generated-file truncation.
- `static.py`: Isolated Ruff & Bandit CLI runners on temp files (never executing PR code) normalized to the shared `Finding` schema.
- `retrieval.py`: Python `ast` function/class chunking, Chroma (`gemini-embedding-001`) + keyword search for callers, definitions, and tests capped at 4,000 tokens.
- `review.py`: Swappable `call_llm` interface with Pydantic `ReviewResponse` validation, 1 retry on validation failure, secret redaction, and `<untrusted_*>` prompt-injection delimiters.
- `filters.py`: Merges static + LLM findings, deduplicates (including `synchronize` re-reviews), enforces diff-line bounds, `medium` severity minimum, missing-test detection, and max 5 inline comments.
- `db.py` & `dashboard.py`: SQLite persistence (`reviews`, `findings`, `feedback`) and `GET /dashboard` HTML view (KPI cards, recent runs, and noise/filter breakdown).

---

## Setup & Running Locally

### 1. Prerequisites
- Python 3.11+
- A GitHub App with `contents: read` and `pull_requests: write` permissions
- A Google Gemini API key (`GEMINI_API_KEY`) for live LLM review and embeddings

### 2. Install Dependencies
```bash
cd review-bot
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

### 3. Configure Environment
Copy `.env.example` to `.env` and fill in your credentials:
```bash
cp .env.example .env
```
Required variables:
- `GITHUB_APP_ID`
- `GITHUB_WEBHOOK_SECRET`
- `GITHUB_PRIVATE_KEY_PATH` (or `GITHUB_PRIVATE_KEY`)
- `GEMINI_API_KEY`

### 4. Run the Server
```bash
uvicorn app.main:app --reload --port 8000
```
- Health check: `GET http://localhost:8000/health`
- Webhook endpoint: `POST http://localhost:8000/webhook`
- Metrics dashboard: `GET http://localhost:8000/dashboard`

### 5. Run with Docker
```bash
cd review-bot
docker build -t review-bot .
docker run --rm -p 8000:8000 --env-file .env review-bot
```

### 6. Run Tests & Evaluations
```bash
cd review-bot
pytest -q
ruff check app tests evals

# Run dev benchmark (30 PRs; uses offline mocked LLM when GEMINI_API_KEY is unset)
python -m evals.run --mode all
```

---

## Benchmark Results

Measured on the **30 dev PRs** in `evals/cases/dev/` (10 reversed bug-fix commits, 12 planted bugs/security/missing-test cases, 8 clean PRs) and **10 held-out PRs** in `evals/cases/held_out/`.

| Pipeline Configuration | Recall | Precision | False Alarms / Clean PR | Avg Cost / Review | Avg Latency |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Week 2 Baseline** (Offline Mocked LLM, 30 dev PRs) | 86.4% | 73.1% | 0.88 | $0.000090 | 0.001s |
| **Week 4 (+ Retrieval)** (Offline Mocked LLM, 30 dev PRs) | 90.9% | 41.7% | 1.38 | $0.000127 | 0.001s |
| **Week 5 (+ Static & Filters)** (Offline Mocked LLM, 30 dev PRs) | 90.9% | 47.6% | 0.50 | $0.000133 | 1.229s |
| **Week 5 Live Full** (`gemini-3.1-flash-lite`, 30 dev PRs) | **95.5%** | **58.3%** | **0.62** | **$0.000230** | **6.782s** |
| **Week 8 Held-Out Final** (`gemini-3.1-flash-lite`, 10 held-out PRs) | **85.7%** | **75.0%** | **0.33** | **$0.000217** | **7.040s** |

> **Note:** Offline rows reflect deterministic mocked LLM calls (with real AST chunking and Ruff/Bandit subprocess execution in Week 5). Live rows used `gemini-3.1-flash-lite` + `gemini-embedding-001` via the Gemini API.

---

## Known Limitations

- **Python Only (V1):** AST chunking, Ruff, and Bandit only support Python files; changes in other languages are not analyzed.
- **Single-Container Execution:** Uses FastAPI `BackgroundTasks` and local SQLite, which assumes a single-instance deployment without distributed job queues.
- **Diff Size Caps:** Diffs are truncated at 50 files or 3,000 changed lines (skipping generated/lock files) to bound token usage and latency.
- **Live API & Retrieval Caveat:** Live `gemini-3.1-flash-lite` precision, recall, and API latency depend on model behavior and network conditions, and live webhook runs currently analyze changed `.py` files fetched via the GitHub REST API rather than cloning the full repository.
- **No Automated Code Commits:** V1 posts inline suggestions and a summary comment only; it does not push commits or apply fixes directly.
