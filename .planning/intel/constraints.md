# Constraints

Extracted from non-cyclic SPEC documents (`design.md`).

## Model, Provider & Runtime Interface
- source: design.md
- type: protocol
- content:
  - Primary LLM Provider: `Google Gemini` (`google-genai` SDK with native structured output)
  - Model Name: `gemini-3.1-flash-lite`
  - Embedding Model: `gemini-embedding-001` (via `google-genai` SDK, single API key)
  - Background Execution: `FastAPI BackgroundTasks` (in-process, single-container V1)
  - PR Re-review (`synchronize`): Full PR diff review, deduplicating against existing bot comments on the PR
  - Repo Access: GitHub REST API for diffs/changed files (Week 1–3); shallow `git clone` in Week 4 if needed
  - Packaging: `pip` + `requirements.txt` + `venv`
  - Monthly Spend Cap: `$[TBD: e.g., $10.00]`
  - Swappable Interface (`app/review.py`): `async def call_llm(system_prompt: str, user_prompt: str) -> ReviewResponse`

## Structured Finding Schema (Pydantic)
- source: design.md
- type: schema
- content:
  ```python
  class Finding(BaseModel):
      file: str
      line: int
      category: Literal["bug", "security", "missing_test"]
      severity: Literal["high", "medium", "low"]
      confidence: float  # 0.0 to 1.0 (optional/used in Week 5 filtering)
      explanation: str
      suggested_fix: str
  ```

## Filtering & Threshold Defaults
- source: design.md
- type: nfr
- content:
  - Minimum Severity to Post: `medium` (drop `low` unless explicitly enabled)
  - Max Inline Comments per PR: `5`
  - Max Retrieval Context Budget: `4,000` tokens (caller functions + referenced definitions + related tests)
  - Max Diff Size: `50` files or `3,000` changed lines (truncate/skip generated files beyond this)
  - Retry Policy: `1` retry on Pydantic validation failure

## Bot Comment Presentation Contract
- source: design.md
- type: api-contract
- content:
  - Inline Comment Format: `**[BUG | HIGH]** \`app/example.py:42\`` with `**Why:**` and `**Suggested fix:**` Python code block.
  - PR Summary Comment Format: One summary comment per review run (`### AI Code Review Summary`) listing Files Reviewed, Findings Posted, Static Checks (Ruff, Bandit), Test Coverage Check, and Run Stats (latency, USD cost).

## SQLite Storage Schema (`app/db.py`)
- source: design.md
- type: schema
- content:
  - `reviews`: `id`, `delivery_id`, `repo`, `pr_number`, `head_sha`, `status`, `files_count`, `findings_count`, `cost_usd`, `latency_ms`, `created_at`
  - `findings`: `id`, `review_id`, `source` (`llm` | `ruff` | `bandit`), `file`, `line`, `category`, `severity`, `posted` (`bool`), `drop_reason` (`str | null`)
  - `feedback`: `id`, `finding_id`, `reaction` (`helpful` | `false_positive`), `created_at`

## Week 7 Dashboard Layout (`GET /dashboard`)
- source: design.md
- type: api-contract
- content:
  - Endpoint: `GET /dashboard` (lightweight single-page view served by FastAPI)
  - KPI Cards: Total PRs Reviewed, Total Findings Posted, Average Cost per Review (`$`), Average Response Time (`s`)
  - Recent Runs Table: Timestamp, Repo/PR#, Findings Count, Cost, Latency, Status
  - Noise / Filter Breakdown: Findings generated vs. findings dropped by filters
