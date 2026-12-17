# Design Document (Editable Specification)

> **Note:** This document captures tunable design choices, schemas, thresholds, and UI/comment formats. Feel free to edit any section below to match your preferences as the project evolves.

---

## 1. Model & Provider Choice *(Editable)*
- **Primary LLM Provider:** `Google Gemini` (`google-genai` SDK with native structured output)
- **Model Name:** `gemini-3.1-flash-lite`
- **Embedding Model:** `gemini-embedding-001` (via `google-genai` SDK, single API key)
- **Background Execution:** `FastAPI BackgroundTasks` (in-process, single-container V1)
- **PR Re-review (`synchronize`):** Full PR diff review, deduplicating against existing bot comments on the PR
- **Repo Access:** GitHub REST API for diffs/changed files (Week 1–3); shallow `git clone` in Week 4 if needed
- **Packaging:** `pip` + `requirements.txt` + `venv`
- **Monthly Spend Cap:** `$[TBD: e.g., $10.00]`
- **Swappable Interface (`app/review.py`):**
  ```python
  async def call_llm(system_prompt: str, user_prompt: str) -> ReviewResponse:
      ...
  ```

---

## 2. Structured Finding Schema (Pydantic)
Every finding returned by the LLM or normalized from Ruff/Bandit maps to this contract:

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

---

## 3. Filtering & Threshold Defaults *(Editable)*
- **Minimum Severity to Post:** `medium` (drop `low` unless explicitly enabled)
- **Max Inline Comments per PR:** `5` (keeps reviews concise and low-noise)
- **Max Retrieval Context Budget:** `4,000` tokens (caller functions + referenced definitions + related tests)
- **Max Diff Size:** `50` files or `3,000` changed lines (truncate/skip generated files beyond this)
- **Retry Policy:** `1` retry on Pydantic validation failure

---

## 4. Bot Comment Presentation *(Editable)*

### Inline Comment Format
```markdown
**[BUG | HIGH]** `app/example.py:42`

**Why:** <concise explanation of the bug or security risk>

**Suggested fix:**
```python
# concise fix or guidance
```
```

### PR Summary Comment Format
One summary comment posted per review run:
```markdown
### AI Code Review Summary

- **Files Reviewed:** 4
- **Findings Posted:** 2 inline comments (1 Bug, 1 Security)
- **Static Checks:** Ruff (0 issues), Bandit (1 issue)
- **Test Coverage Check:** ⚠️ `app/billing.py` logic changed without matching test updates.
- **Run Stats:** 1.8s | ~$0.004
```

---

## 5. SQLite Storage Schema (`app/db.py`) *(Editable)*
Minimal tables to support idempotency, evals, cost tracking, and the Week 7 dashboard:

- **`reviews`:** `id`, `delivery_id`, `repo`, `pr_number`, `head_sha`, `status`, `files_count`, `findings_count`, `cost_usd`, `latency_ms`, `created_at`
- **`findings`:** `id`, `review_id`, `source` (`llm` | `ruff` | `bandit`), `file`, `line`, `category`, `severity`, `posted` (`bool`), `drop_reason` (`str | null`)
- **`feedback`:** `id`, `finding_id`, `reaction` (`helpful` | `false_positive`), `created_at`

---

## 6. Week 7 Dashboard Layout *(Editable)*
A lightweight single-page view served by FastAPI (e.g., `GET /dashboard`):
- **KPI Cards:** Total PRs Reviewed, Total Findings Posted, Average Cost per Review (`$`), Average Response Time (`s`).
- **Recent Runs Table:** Timestamp, Repo/PR#, Findings Count, Cost, Latency, Status.
- **Noise / Filter Breakdown:** Findings generated vs. findings dropped by filters.
