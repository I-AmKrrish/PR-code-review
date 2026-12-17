import hashlib
import hmac
import logging
import time
from collections import deque
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, status

from app.config import get_settings
from app.db import create_review, is_duplicate_review, record_findings, update_review
from app.diff import parse_unified_diff
from app.filters import (
    filter_and_merge_findings,
    format_inline_comment,
    format_summary_comment,
)
from app.github import GitHubClient
from app.retrieval import retrieve_context
from app.review import run_llm_review
from app.static import run_static_analysis

logger = logging.getLogger("review_bot")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="AI Code Review Bot", version="1.0.0")

try:
    from app.dashboard import dashboard_router

    app.include_router(dashboard_router)
except ImportError:
    logger.debug("Dashboard router not yet available; skipping mount.")

# Bounded in-memory deduplication for fast webhook rejection before SQLite check.
_seen_deliveries: deque[str] = deque(maxlen=500)


def verify_signature(payload_body: bytes, secret: str, signature_header: str | None) -> bool:
    """Verify GitHub X-Hub-Signature-256 HMAC header."""
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), payload_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


async def handle_pull_request_event(payload: dict[str, Any], delivery_id: str | None = None) -> None:
    """Background task: run full V1 review pipeline and persist metrics to SQLite."""
    started = time.perf_counter()
    settings = get_settings()
    repo_full_name = payload["repository"]["full_name"]
    pr = payload["pull_request"]
    pr_number = int(pr["number"])
    head_sha = str(pr["head"]["sha"])
    pr_title = str(pr.get("title") or "")
    pr_body = str(pr.get("body") or "")

    if is_duplicate_review(delivery_id, repo_full_name, pr_number, head_sha):
        logger.info("Skipping duplicate review for %s#%s (%s)", repo_full_name, pr_number, head_sha)
        return

    review_id = create_review(
        delivery_id=delivery_id,
        repo=repo_full_name,
        pr_number=pr_number,
        head_sha=head_sha,
        status="processing",
    )

    try:
        installation_id = int(payload["installation"]["id"])
        client = GitHubClient(
            app_id=settings.github_app_id,
            private_key_pem=settings.load_private_key(),
        )
        token = await client.get_installation_token(installation_id)
        diff_text = await client.get_pr_diff(token, repo_full_name, pr_number)
        parsed_diff = parse_unified_diff(
            diff_text,
            max_files=settings.max_diff_files,
            max_lines=settings.max_diff_lines,
        )

        # Fetch changed Python files for static analysis, AST chunking, and verification
        files_content: dict[str, str] = {}
        for diff_file in parsed_diff.files:
            if diff_file.path.endswith(".py"):
                content = await client.get_file_content(token, repo_full_name, diff_file.path, head_sha)
                if content is not None:
                    files_content[diff_file.path] = content

        static_result = run_static_analysis(files_content)
        changed_lines = {f.path: f.added_lines for f in parsed_diff.files}
        bounded_diff_text = parsed_diff.to_diff_text()
        retrieval_result = retrieve_context(
            repo_files=files_content,
            changed_files=files_content,
            changed_lines=changed_lines,
            diff_text=bounded_diff_text,
            token_budget=settings.retrieval_token_budget,
        )

        llm_response, cost_usd = await run_llm_review(
            diff_text=bounded_diff_text,
            pr_title=pr_title,
            pr_body=pr_body,
            retrieved_context=retrieval_result.context_text,
            static_findings=static_result.findings,
        )

        existing_raw = await client.list_pr_review_comments(token, repo_full_name, pr_number)
        existing_comments: set[tuple[str, int]] = {
            (str(c["path"]), int(c["line"]))
            for c in existing_raw
            if c.get("path") and c.get("line") is not None
        }

        filter_result = filter_and_merge_findings(
            llm_findings=llm_response.findings,
            static_findings=static_result.findings,
            parsed_diff=parsed_diff,
            files_content=files_content,
            existing_comments=existing_comments,
            min_severity=settings.min_severity,
            max_comments=settings.max_inline_comments,
        )

        actually_posted = []
        failed_posts = []
        for finding in filter_result.posted:
            try:
                await client.post_inline_comment(
                    token=token,
                    repo_full_name=repo_full_name,
                    pr_number=pr_number,
                    commit_id=head_sha,
                    path=finding.file,
                    line=finding.line,
                    body=format_inline_comment(finding),
                )
                actually_posted.append(finding)
            except Exception as exc:
                logger.warning("Failed to post inline comment on %s:%s: %s", finding.file, finding.line, exc)
                failed_posts.append((finding, "post_failed"))

        if failed_posts:
            filter_result.posted = actually_posted
            filter_result.dropped.extend(failed_posts)

        posted_count = len(actually_posted)
        latency_ms = (time.perf_counter() - started) * 1000.0
        summary_body = format_summary_comment(
            files_reviewed=len(parsed_diff.files),
            posted_findings=actually_posted,
            ruff_count=static_result.ruff_count,
            bandit_count=static_result.bandit_count,
            missing_test_files=filter_result.missing_test_files,
            latency_seconds=latency_ms / 1000.0,
            cost_usd=cost_usd,
            truncated=parsed_diff.truncated,
            skipped_files=parsed_diff.skipped_files,
        )
        await client.post_summary_comment(
            token=token,
            repo_full_name=repo_full_name,
            pr_number=pr_number,
            body=summary_body,
        )

        record_findings(review_id, filter_result.all_records_for_db())
        update_review(
            review_id,
            status="completed",
            files_count=len(parsed_diff.files),
            findings_count=posted_count,
            cost_usd=cost_usd,
            latency_ms=round(latency_ms, 2),
        )
        logger.info(
            "Completed review %s for %s#%s: %d posted, %.1fms",
            review_id,
            repo_full_name,
            pr_number,
            posted_count,
            latency_ms,
        )
    except Exception as exc:
        latency_ms = (time.perf_counter() - started) * 1000.0
        update_review(review_id, status="failed", latency_ms=round(latency_ms, 2))
        logger.exception("Review %s failed for %s#%s: %s", review_id, repo_full_name, pr_number, exc)


@app.get("/health")
async def health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}


@app.post("/webhook", status_code=status.HTTP_202_ACCEPTED)
async def webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: str | None = Header(default=None),
    x_github_delivery: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
) -> dict[str, str]:
    """Verify GitHub webhook signature, deduplicate, and enqueue PR processing."""
    settings = get_settings()
    body = await request.body()

    if not verify_signature(body, settings.github_webhook_secret, x_hub_signature_256):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature")

    if x_github_delivery:
        if x_github_delivery in _seen_deliveries:
            return {"status": "ignored", "reason": "duplicate_delivery"}
        _seen_deliveries.append(x_github_delivery)

    if x_github_event != "pull_request":
        return {"status": "ignored", "reason": f"event_{x_github_event}"}

    try:
        payload = await request.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload") from exc

    action = payload.get("action")
    if action not in {"opened", "synchronize"}:
        return {"status": "ignored", "reason": f"action_{action}"}

    background_tasks.add_task(handle_pull_request_event, payload, x_github_delivery)
    return {"status": "accepted"}
