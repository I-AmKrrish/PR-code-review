from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import get_dashboard_kpis, get_noise_breakdown, get_recent_runs, init_db
from app.main import app, handle_pull_request_event
from app.review import Finding, ReviewResponse

SAMPLE_PR_DIFF = """diff --git a/app/auth.py b/app/auth.py
--- a/app/auth.py
+++ b/app/auth.py
@@ -1,3 +1,5 @@
 def login(user: str) -> str:
+    if user == "":
+        return "guest"
     return user
"""


@pytest.mark.asyncio
async def test_handle_pull_request_event_end_to_end(tmp_path: Path) -> None:
    db_file = tmp_path / "pipeline.db"
    init_db(db_file)
    settings = Settings(
        github_app_id="12345",
        github_webhook_secret="sec",
        github_private_key="dummy-pem",
        db_path=str(db_file),
    )

    mock_llm_resp = ReviewResponse(
        findings=[
            Finding(
                file="app/auth.py",
                line=2,
                category="security",
                severity="high",
                confidence=0.92,
                explanation="Empty username falls back to guest access",
                suggested_fix="Raise ValueError on empty username",
                source="llm",
            ),
            # Should be dropped because line 99 is outside diff
            Finding(
                file="app/auth.py",
                line=99,
                category="bug",
                severity="high",
                confidence=0.9,
                explanation="Out of bounds",
                suggested_fix="N/A",
                source="llm",
            ),
        ],
        summary="1 security issue found",
    )

    payload = {
        "action": "opened",
        "installation": {"id": 99},
        "repository": {"full_name": "owner/repo"},
        "pull_request": {
            "number": 42,
            "title": "Allow empty login fallback",
            "body": "Test PR",
            "head": {"sha": "deadbeef"},
        },
    }

    with (
        patch("app.main.get_settings", return_value=settings),
        patch("app.db.get_settings", return_value=settings),
        patch("app.retrieval.get_settings", return_value=settings),
        patch("app.review.get_settings", return_value=settings),
        patch("app.github.GitHubClient.get_installation_token", new=AsyncMock(return_value="tok")),
        patch("app.github.GitHubClient.get_pr_diff", new=AsyncMock(return_value=SAMPLE_PR_DIFF)),
        patch(
            "app.github.GitHubClient.get_file_content",
            new=AsyncMock(return_value="def login(user: str) -> str:\n    if user == '':\n        return 'guest'\n    return user\n"),
        ),
        patch("app.github.GitHubClient.list_pr_review_comments", new=AsyncMock(return_value=[])),
        patch("app.github.GitHubClient.post_inline_comment", new=AsyncMock(return_value={"id": 1})) as mock_inline,
        patch("app.github.GitHubClient.post_summary_comment", new=AsyncMock(return_value={"id": 2})) as mock_summary,
        patch("app.review.call_llm", new=AsyncMock(return_value=mock_llm_resp)),
        patch("app.retrieval._embed_texts", return_value=None),
    ):
        await handle_pull_request_event(payload, delivery_id="deliv-42")
        # Duplicate delivery should be skipped by SQLite idempotency
        await handle_pull_request_event(payload, delivery_id="deliv-42")

    assert mock_inline.await_count == 1
    assert mock_summary.await_count == 1

    kpis = get_dashboard_kpis(db_path=db_file)
    assert kpis["total_reviews"] == 1
    assert kpis["total_findings_posted"] == 1

    runs = get_recent_runs(db_path=db_file)
    assert runs[0]["status"] == "completed"
    assert runs[0]["pr_number"] == 42


def test_health_and_dashboard_routes(tmp_path: Path) -> None:
    db_file = tmp_path / "dash.db"
    init_db(db_file)
    settings = Settings(db_path=str(db_file))

    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}

    with patch("app.db.get_settings", return_value=settings):
        resp = client.get("/dashboard")
    assert resp.status_code == 200
    assert "Total PRs Reviewed" in resp.text or "dashboard" in resp.text.lower()


@pytest.mark.asyncio
async def test_handle_pull_request_event_records_post_failed_when_inline_post_raises(tmp_path: Path) -> None:
    db_file = tmp_path / "post_fail.db"
    init_db(db_file)
    settings = Settings(
        github_app_id="12345",
        github_webhook_secret="sec",
        github_private_key="dummy-pem",
        db_path=str(db_file),
    )
    mock_llm_resp = ReviewResponse(
        findings=[
            Finding(
                file="app/auth.py",
                line=2,
                category="security",
                severity="high",
                confidence=0.92,
                explanation="Empty username falls back to guest access",
                suggested_fix="Raise ValueError on empty username",
                source="llm",
            ),
        ],
        summary="1 security issue found",
    )
    payload = {
        "action": "opened",
        "installation": {"id": 99},
        "repository": {"full_name": "owner/repo"},
        "pull_request": {
            "number": 43,
            "title": "Test post fail",
            "body": "",
            "head": {"sha": "beef1234"},
        },
    }

    with (
        patch("app.main.get_settings", return_value=settings),
        patch("app.db.get_settings", return_value=settings),
        patch("app.retrieval.get_settings", return_value=settings),
        patch("app.review.get_settings", return_value=settings),
        patch("app.github.GitHubClient.get_installation_token", new=AsyncMock(return_value="tok")),
        patch("app.github.GitHubClient.get_pr_diff", new=AsyncMock(return_value=SAMPLE_PR_DIFF)),
        patch(
            "app.github.GitHubClient.get_file_content",
            new=AsyncMock(return_value="def login(user: str) -> str:\n    if user == '':\n        return 'guest'\n    return user\n"),
        ),
        patch("app.github.GitHubClient.list_pr_review_comments", new=AsyncMock(return_value=[])),
        patch("app.github.GitHubClient.post_inline_comment", new=AsyncMock(side_effect=RuntimeError("422"))),
        patch("app.github.GitHubClient.post_summary_comment", new=AsyncMock(return_value={"id": 2})) as mock_summary,
        patch("app.review.call_llm", new=AsyncMock(return_value=mock_llm_resp)),
        patch("app.retrieval._embed_texts", return_value=None),
    ):
        await handle_pull_request_event(payload, delivery_id="deliv-43")

    assert mock_summary.await_count == 1
    kpis = get_dashboard_kpis(db_path=db_file)
    assert kpis["total_findings_posted"] == 0
    noise = get_noise_breakdown(db_path=db_file)
    assert noise["total_posted"] == 0
    assert noise["by_drop_reason"].get("post_failed") == 1
