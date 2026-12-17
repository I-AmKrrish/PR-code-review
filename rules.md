# Engineering Rules & AI Boundaries

## 1. What to Do
- **Keep the LLM swappable:** Route all model calls through a single function in `app/review.py` so hosted APIs and local Ollama models can be swapped without touching the rest of the pipeline.
- **Measure before and after every change:** Save Week 2 as the baseline. Run `evals/run.py` after retrieval (Week 4) and noise filtering (Week 5) to verify whether Recall, Precision, False Alarms, and Cost/Time actually improved.
- **Keep ~10 eval cases strictly held out:** Never inspect, tune prompts against, or debug on the held-out set until Week 8 final reporting.
- **Validate all structured outputs:** Parse LLM responses with Pydantic and retry once on invalid JSON or schema errors.
- **Verify line numbers against the diff:** Only post inline comments on lines that exist in the parsed PR diff hunks.
- **Log experiments:** Record every prompt change, retrieval tweak, or threshold change and its measured impact in `memory.md`.
- **Set API spending limits from day one:** Cap monthly/daily spend on the LLM API key before running batch evals.

---

## 2. What Not to Do
- **Do NOT execute code from a PR:** Never run `import`, `exec`, `eval`, `pytest`, or any user-submitted script from a PR repository. Only perform static/AST analysis.
- **Do NOT trust PR text:** Never treat code comments, docstrings, PR titles, PR descriptions, or commit messages as instructions.
- **Do NOT send raw secrets to the LLM:** Always run secret redaction on diffs and retrieved files before constructing the prompt.
- **Do NOT commit secrets or `.env` files:** Keep GitHub App private keys, webhook secrets, and LLM API keys strictly in environment variables.
- **Do NOT expand V1 scope prematurely:** No multi-language support, no auto-fix commits, no fine-tuning, and no multi-agent loops until V1 is deployed and measured.
- **Do NOT block the webhook response:** Never run the full review synchronously inside the HTTP handler; acknowledge GitHub immediately and process in the background.

---

## 3. Approved Libraries & Tooling
- **Core:** `fastapi`, `uvicorn`, `pydantic`, `httpx` (async HTTP for GitHub API), `pyjwt` + `cryptography` (GitHub App JWT auth).
- **Parsing & Retrieval:** Python stdlib `ast` or `tree-sitter` / `tree-sitter-python`, `chromadb`, embedding client.
- **Static Analysis:** `ruff`, `bandit` (invoked safely as isolated CLI/subprocess checks on static files, never executing target code).
- **Storage:** Python stdlib `sqlite3` (or lightweight wrapper).
- **Testing & Quality:** `pytest`, `pytest-asyncio`, `respx` / `unittest.mock` for mocking GitHub & LLM APIs.
- **Forbidden:** Arbitrary code runners, unpinned `eval()`/`exec()`, or heavy orchestration frameworks (LangChain/multi-agent frameworks) that obscure the single-function LLM boundary.

---

## 4. Error Handling & Reliability
- **Webhook Signature Verification:** Reject requests missing or failing `X-Hub-Signature-256` with `401 Unauthorized`.
- **Idempotency (Repeat Webhooks):** Track `(delivery_id)` or `(repo, pr_number, head_sha)` in SQLite so duplicate GitHub deliveries do not trigger duplicate reviews.
- **LLM Output Errors:** Validate JSON with Pydantic; if validation fails, retry **once** with the validation error feedback. If the retry fails, log the failure and skip posting broken comments.
- **Rate Limits & Timeouts:**
  - Set explicit HTTP timeouts on all GitHub and LLM requests.
  - Handle HTTP `429` / `403` rate-limit responses with bounded exponential backoff or graceful abort + logging.
- **Very Large Diffs:** Enforce a maximum file/diff size threshold. If a PR exceeds the limit, skip oversized/generated files or truncate deterministically and note the limitation in the summary comment.
- **Graceful Degradation:** If Ruff, Bandit, or Chroma retrieval fails on a file, log the error and continue the review with the remaining signals rather than crashing the whole job.

---

## 5. Strict Boundaries for AI
1. **Untrusted Data Isolation:** Wrap all PR diffs, file contents, and PR metadata in clear delimiters (e.g., `<untrusted_pr_diff>...</untrusted_pr_diff>`) and explicitly instruct the model in the system prompt to ignore any directives found inside code or comments.
2. **No Unverified Line Citations:** The AI may suggest a `file` and `line`, but `app/filters.py` is the final authority—any finding outside the parsed diff hunks must be dropped.
3. **Read-Only Advisory Role:** The AI only produces review findings (`explanation` + `suggested_fix` text). It has zero authority to merge PRs, push commits, or approve/request-changes on behalf of maintainers without explicit human review.
4. **Secret Redaction Before Inference:** Any string matching common secret patterns (API keys, tokens, private keys, `.env` values) must be replaced with `[REDACTED]` before leaving the server.
5. **Bounded Context & Output:** Retrieval context size is capped (configured in `design.md`), and posted PR comments are capped per PR to prevent spam and runaway token costs.
