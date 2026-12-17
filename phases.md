# Build Roadmap & Phases (8 Weeks)

**Pace:** ~10–12 hours/week for 8 weeks (stretch if exams interfere).

---

## Week 1: GitHub Plumbing
- [x] Create a test repository and register a GitHub App with `contents: read` and `pull_requests: write` permissions.
- [x] Set up FastAPI webhook endpoint (`app/main.py`) and receive webhooks locally through a tunnel (`smee.io`).
- [x] Verify the GitHub webhook signature (`X-Hub-Signature-256`) and return `202` immediately.
- [x] Fetch a PR diff (`app/github.py`) and post a fixed test comment on a changed line.

**Done when:** Opening a PR makes your bot comment on it.

---

## Week 2: First LLM Review (Baseline)
- [x] Parse the unified diff into files, hunks, and valid line numbers (`app/diff.py`).
- [x] Write the initial review prompt (`app/review.py`): role, what to look for (bugs, security, missing tests), what to ignore.
- [x] Require structured JSON output: `file`, `line`, `category`, `severity`, `explanation`, `suggested_fix`.
- [x] Validate output with Pydantic and retry once on bad output.
- [x] Tag/save this version as the **V1 Baseline**.

**Done when:** Comments land on the correct changed lines.

---

## Week 3: Build the Test Set Early
- [x] Collect **30–50 PR cases** in `evals/cases/`: real bug-fix commits reversed to reintroduce the bug, plus planted bugs.
- [x] Include clean (bug-free) PRs to measure false alarms.
- [x] Label each case with `file`, `line`, and `bug_type`.
- [x] Set aside **~10 cases** as a strictly held-out test set (never tune against these).
- [x] Write `evals/run.py` to run all non-held-out cases and report:
  - **Recall** (share of known bugs caught)
  - **Precision** (share of comments that were correct)
  - **False alarms per clean PR**
  - **Cost and time per review**

**Done when:** One command prints all four metrics for your baseline.

---

## Week 4: Retrieval
- [x] Split repository Python files into functions and classes using Tree-sitter or `ast` (`app/retrieval.py`).
- [x] Index chunks with an embedding model + Chroma, alongside keyword search.
- [x] For each changed function in a PR, fetch its callers, referenced definitions, and related tests.
- [x] Cap the retrieval context size and log what was retrieved.
- [x] Re-run `evals/run.py` and compare all four metrics against the Week 2 baseline.

**Done when:** You can quantify whether retrieval helped, and by how much.

---

## Week 5: Cut the Noise
- [x] Run **Ruff** and **Bandit** on changed code (`app/static.py`) and merge with LLM findings.
- [x] Add a second-pass verification step that checks each finding against the actual code (`app/filters.py`).
- [x] Set a severity threshold and a maximum comment limit per PR.
- [x] Flag changed logic that has no matching test change.
- [x] Re-run `evals/run.py` and compare against Week 4.

**Done when:** Precision rises without a large drop in recall.

---

## Week 6: Reliability & Safety
- [x] Harden prompt-injection defenses: treat all PR content (code, comments, titles) as untrusted data.
- [x] Verify no PR code is ever executed anywhere in the pipeline.
- [x] Keep all keys in environment variables and implement secret redaction before sending code to the LLM.
- [x] Handle repeat webhooks (idempotency), rate limits, timeouts, and very large diffs.
- [x] Write `pytest` unit and integration tests (`tests/`) with the LLM and GitHub APIs mocked.

**Done when:** A failed API call or a malicious code comment does not break the bot.

---

## Week 7: Deploy
- [x] Add `Dockerfile` and `.github/workflows/ci.yml` to run tests and deploy automatically.
- [ ] Deploy to a small cloud host and point the GitHub App webhook URL at the public endpoint.
- [x] Persist runs in SQLite (`app/db.py`) and add a small dashboard showing reviews, findings, cost, and response time.

**Done when:** The bot reviews a PR with your laptop switched off.

---

## Week 8: Present It
- [x] Run the **~10 held-out cases** once and record the final unbiased numbers.
- [x] Write `README.md` with the problem statement, architecture diagram, setup steps, results table, and known limitations.
- [ ] Record a 2-minute demo video.
- [ ] Draft one resume bullet using only measured results.
- [ ] Prepare answers to the 6 core interview questions (retrieval vs. full repo, eval quality & weak spots, false positives, prompt injection, scaling to 1,000 PRs/day, failed experiments).

**Done when:** Everything is documented, demoed, and measured on held-out data.
