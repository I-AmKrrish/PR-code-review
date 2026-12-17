# Architecture & Tech Stack

## 1. High-Level System Flow

The bot operates as an asynchronous webhook-driven service. Incoming GitHub webhooks are validated and acknowledged immediately, while the heavy analysis pipeline runs in the background.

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

---

## 2. Pipeline Steps (1–8)
1. **Webhook Ingestion (`app/main.py`):** Receive `pull_request` event, verify `X-Hub-Signature-256`, deduplicate repeat deliveries, respond `202` immediately, and enqueue background processing.
2. **GitHub Fetch (`app/github.py`):** Authenticate as the GitHub App installation and fetch the PR diff and changed file contents.
3. **Diff Parsing (`app/diff.py`):** Parse unified diff into structured files, hunks, and valid right-hand-side line numbers where inline comments are allowed.
4. **Static Analysis (`app/static.py`):** Run **Ruff** (lint/bug patterns) and **Bandit** (security issues) on changed Python files without executing PR code.
5. **Context Retrieval (`app/retrieval.py`):** Split repository Python files by function and class (Tree-sitter or `ast`), query Chroma embeddings + keyword search for callers, referenced definitions, and related tests, and cap total context tokens.
6. **LLM Review (`app/review.py`):** Send diff, static findings, and retrieved context to a single swappable LLM function. Validate structured JSON (`file`, `line`, `category`, `severity`, `explanation`, `suggested_fix`) with Pydantic; retry once on invalid output.
7. **Filtering & Verification (`app/filters.py`):** Run optional second-pass check against code, merge static + LLM findings, drop duplicates, low-severity/low-confidence items, and lines outside the diff, flag missing tests, and enforce the per-PR comment cap.
8. **Publish & Log (`app/github.py`, `app/db.py`):** Post inline review comments + one summary comment on the PR and record run metrics in SQLite.

---

## 3. Folder & File Structure

```text
AI-CodeReview/
├── prd.md                      # Product requirements and scope
├── architecture.md             # System flow, folder layout, tech stack
├── rules.md                    # Coding rules, libraries, error handling, AI boundaries
├── phases.md                   # 8-week build roadmap & checklists
├── design.md                   # Customizable UI, comment format, schemas, dashboard
├── memory.md                   # Task updates & experiment log
└── review-bot/
    ├── app/
    │   ├── main.py             # FastAPI webhook endpoint, signature check, dashboard routes
    │   ├── github.py           # GitHub App JWT/installation auth, diff fetch, comment posting
    │   ├── diff.py             # Unified diff parser (files, hunks, line mapping)
    │   ├── retrieval.py        # AST/Tree-sitter chunking, Chroma indexing, keyword + vector search
    │   ├── static.py           # Ruff and Bandit runners & output normalization
    │   ├── review.py           # Prompts, swappable LLM call, Pydantic validation & retry
    │   ├── filters.py          # Second-pass check, deduplication, thresholds, comment cap
    │   └── db.py               # SQLite schema, run/cost/finding logging, dashboard queries
    ├── evals/
    │   ├── cases/              # 30–50 labeled PR test cases (~10 held-out)
    │   └── run.py              # Single-command eval runner (Recall, Precision, FA/PR, Cost/Time)
    ├── tests/                  # pytest unit & integration tests (mocked GitHub & LLM)
    ├── Dockerfile              # Container image for deployment
    ├── .github/
    │   └── workflows/
    │       └── ci.yml          # Automated pytest + lint + deploy pipeline
    └── README.md               # Problem, architecture diagram, setup, results, limitations
```

---

## 4. Tech Stack

| Area | Choice | Rationale |
| :--- | :--- | :--- |
| **Language** | Python 3.11+ | Best ecosystem for AST parsing, LLM SDKs, and static tools |
| **API Server** | FastAPI | Async-ready, fast webhook handling, built-in Pydantic validation |
| **GitHub Access** | GitHub App | Scoped permissions (`contents: read`, `pull_requests: write`), posts as a bot |
| **LLM** | Hosted API (structured output) or Ollama (local) | Kept swappable behind one function in `app/review.py` |
| **Validation** | Pydantic v2 | Enforces strict JSON schema on LLM findings |
| **Code Parsing** | Tree-sitter or Python `ast` | Splits Python files cleanly by function and class |
| **Retrieval** | Embedding model + Chroma + keyword search | Finds callers, definitions, and related tests |
| **Static Checks** | Ruff & Bandit | Fast, cheap, deterministic bug & security findings |
| **Storage** | SQLite | Lightweight persistence for reviews, costs, latency, feedback |
| **Testing** | `pytest` | Unit & integration tests with mocked external APIs |
| **Deployment** | Docker, GitHub Actions, small cloud host | Reproducible builds, automated CI/CD, always-on webhook target |
| **Local Tunnel (Dev)** | `smee.io` | Forwards GitHub webhooks to localhost during Week 1–6 development |
