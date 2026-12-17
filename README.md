# AI Code Review Assistant (`review-bot`)

An automated GitHub App bot for Python repositories that reviews pull requests using deterministic static analysis (**Ruff** & **Bandit**), AST + vector/keyword repository context retrieval, and structured LLM review (**`gemini-3.1-flash-lite`** via `google-genai`), with multi-stage noise filtering, prompt-injection defenses, and an operational metrics dashboard.

---

## Why This Exists

Manual pull request reviews are time-consuming and often miss subtle logic bugs, security vulnerabilities, or missing test updates—especially when reviewers lack immediate context on how changed functions interact with callers, definitions, and tests elsewhere in the repository.

`review-bot` automates first-pass Python PR review by:
1. **Anchoring to the diff:** Parsing unified diffs into valid right-hand line numbers so inline comments only land on changed/context lines.
2. **Retrieving targeted context:** Chunking Python files with `ast` and searching for callers, referenced definitions, and related tests within a 4,000-token budget.
3. **Combining static + LLM signals:** Running Ruff and Bandit safely in an isolated temporary directory alongside a single swappable structured-output LLM call.
4. **Cutting noise ruthlessly:** Filtering low-severity, low-confidence, out-of-diff, and duplicate findings (including `synchronize` re-reviews), flagging missing test updates, and capping output at **5 inline comments per PR** plus **1 summary comment**.

---

## Architecture

```mermaid
flowchart TD
    A[GitHub PR Opened / Updated] -->|POST /webhook| B[FastAPI Webhook Endpoint]
    B -->|Verify HMAC-SHA256 Signature| C{Valid & Not Duplicate?}
    C -->|No| D[Return 401 / 400 / 200 Ignored]
    C -->|Yes| E[Queue Background Job & Return 202]
    E --> F[Fetch PR Diff & Changed .py Files via GitHub App]
    F --> G[Parse Diff: Files, Hunks, Valid Line Numbers]
    G --> H[Redact Secrets & Isolate Untrusted Data]
    H --> I[Run Static Checks: Ruff & Bandit]
    H --> J[Retrieve Context: AST + Chroma & Keyword Search]
    I --> K[LLM Review Call - Structured JSON + 1 Retry]
    J --> K
    K --> L[Second-Pass Verification & Noise Filter]
    L -->|In-Diff, Severity >= Medium, Confidence >= 0.5, Dedupe, Max 5| M[Post Inline Comments + Summary to PR]
    M --> N[(SQLite: Log Run, Findings, Cost, Latency)]
```

### Security & Reliability Guardrails
- **Zero Code Execution:** PR code is never imported, `eval()`ed, or executed; Ruff and Bandit run as isolated CLI subprocesses on static temp files.
- **Prompt-Injection Defense:** PR titles, descriptions, diffs, and retrieved context are wrapped in `<untrusted_*>` delimiters (with tag-breakout sanitization) and explicit system-prompt boundaries.
- **Secret Redaction:** API keys, tokens, bearer credentials, and private keys are redacted (`[REDACTED]`) before any LLM or embedding call.
- **Idempotency & Rate Limits:** Tracks `(delivery_id)` and `(repo, pr_number, head_sha)` in SQLite; handles GitHub `429`/`403` and Gemini transient errors with bounded backoff.

---

## Benchmark Results

Evaluated on **40 labeled Python PR cases** in `review-bot/evals/cases/`:
- **30 dev PRs** (`evals/cases/dev/`): 10 reversed bug-fix commits, 12 planted bugs/security/missing-test cases, and 8 clean PRs.
- **10 held-out PRs** (`evals/cases/held_out/`): strictly untouched during development and run once at Week 8.

| Pipeline Configuration | Recall | Precision | False Alarms / Clean PR | Avg Cost / Review | Avg Latency |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Week 2 Baseline** (Offline Mocked LLM, 30 dev PRs) | 86.4% | 73.1% | 0.88 | $0.000090 | 0.001s |
| **Week 4 (+ Retrieval)** (Offline Mocked LLM, 30 dev PRs) | 90.9% | 41.7% | 1.38 | $0.000127 | 0.001s |
| **Week 5 (+ Static & Filters)** (Offline Mocked LLM, 30 dev PRs) | 90.9% | 47.6% | 0.50 | $0.000133 | 1.229s |
| **Week 5 Live Full** (`gemini-3.1-flash-lite`, 30 dev PRs) | **95.5%** | **58.3%** | **0.62** | **$0.000230** | **6.782s** |
| **Week 8 Held-Out Final** (`gemini-3.1-flash-lite`, 10 held-out PRs) | **85.7%** | **75.0%** | **0.33** | **$0.000217** | **7.040s** |

> **Notes:** Offline rows use deterministic mocked LLM responses with real `ast` chunking, Ruff/Bandit subprocesses, and filtering. Live rows use `gemini-3.1-flash-lite` + `gemini-embedding-001` via the Gemini API.

---

## Project Structure

```text
AI-CodeReview/
├── prd.md                      # Product requirements and V1 scope
├── architecture.md             # System flow, module boundaries, tech stack
├── design.md                   # Schemas, thresholds, comment formats, dashboard spec
├── rules.md                    # Engineering rules, error handling, AI safety boundaries
├── phases.md                   # 8-week build roadmap
├── memory.md                   # Milestone log & experiment scoreboard
└── review-bot/
    ├── app/
    │   ├── main.py             # FastAPI webhook endpoint, HMAC check, background orchestration
    │   ├── config.py           # Pydantic settings (.env loading & defaults)
    │   ├── github.py           # GitHub App JWT/installation auth, diff/file fetch, commenting
    │   ├── diff.py             # Unified diff parser (hunks, valid lines, size/lockfile caps)
    │   ├── static.py           # Isolated Ruff & Bandit CLI runners normalized to Finding
    │   ├── retrieval.py        # Python AST chunking, keyword + per-run Chroma vector search
    │   ├── review.py           # Swappable call_llm boundary, secret redaction, Pydantic + retry
    │   ├── filters.py          # Second-pass verification, deduplication, thresholds, comment cap
    │   ├── db.py               # SQLite persistence (reviews, findings, feedback)
    │   └── dashboard.py        # HTML operational metrics dashboard (GET /dashboard)
    ├── evals/
    │   ├── cases/              # 30 dev + 10 held-out labeled PR benchmark cases
    │   └── run.py              # Single-command eval runner (Recall, Precision, FA/PR, Cost/Time)
    ├── tests/                  # 25 pytest unit & integration tests (mocked GitHub & LLM)
    ├── Dockerfile              # Non-root container image with healthcheck
    ├── ruff.toml               # Ruff lint configuration
    ├── requirements.txt        # Python dependencies
    └── .github/workflows/ci.yml# Automated Ruff, pytest, and offline eval CI
```

---

## Getting Started

### 1. Prerequisites
- **Python 3.11+**
- A **GitHub App** with `contents: read` and `pull_requests: write` permissions (subscribed to `pull_request` events)
- A **Google Gemini API key** (`GEMINI_API_KEY`)

### 2. Install & Configure
```bash
cd review-bot
python -m venv .venv

# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
cp .env.example .env
```

Fill in `review-bot/.env`:
- `GITHUB_APP_ID`
- `GITHUB_WEBHOOK_SECRET`
- `GITHUB_PRIVATE_KEY_PATH` (or inline `GITHUB_PRIVATE_KEY`)
- `GEMINI_API_KEY`

### 3. Run Locally
```bash
cd review-bot
uvicorn app.main:app --reload --port 8000
```
- **Health check:** `GET http://localhost:8000/health`
- **Webhook endpoint:** `POST http://localhost:8000/webhook` (forward GitHub webhooks locally with `smee.io` during development)
- **Metrics dashboard:** `GET http://localhost:8000/dashboard`

### 4. Run with Docker
```bash
cd review-bot
docker build -t review-bot .
docker run --rm -p 8000:8000 --env-file .env review-bot
```

### 5. Run Tests, Linting & Evaluations
```bash
cd review-bot
pytest -q
ruff check app tests evals

# Offline benchmark (30 dev PRs, deterministic mocked LLM + real AST/Ruff/Bandit/filters)
python -m evals.run --mode all

# Live Gemini benchmark (requires GEMINI_API_KEY)
python -m evals.run --mode full --live
```

---

## Known Limitations (V1)

- **Python Only:** AST chunking, Ruff, and Bandit analyze `.py` files only.
- **Single-Container Execution:** Uses FastAPI `BackgroundTasks` and local SQLite, suited for single-instance deployments rather than distributed worker queues.
- **Live Webhook Context Scope:** Live webhook runs fetch changed `.py` files via the GitHub REST API rather than cloning the entire repository.
- **Diff Size Caps:** Diffs are truncated at 50 files or 3,000 changed lines (lockfiles, binaries, and generated files are skipped).
- **Advisory Only:** Posts inline suggestions and a summary comment; never pushes commits or merges PRs automatically.
