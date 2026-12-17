from pathlib import Path

from app.db import (
    create_review,
    get_dashboard_kpis,
    get_noise_breakdown,
    get_recent_runs,
    init_db,
    is_duplicate_review,
    record_feedback,
    record_findings,
    update_review,
)


def test_db_review_lifecycle_and_idempotency(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    init_db(db_file)

    assert not is_duplicate_review("del-1", "owner/repo", 1, "sha1", db_path=db_file)

    review_id = create_review(
        delivery_id="del-1",
        repo="owner/repo",
        pr_number=1,
        head_sha="sha1",
        status="processing",
        files_count=3,
        db_path=db_file,
    )
    assert review_id > 0

    # Duplicate by delivery_id
    assert is_duplicate_review("del-1", "owner/repo", 99, "other", db_path=db_file)
    # Duplicate by (repo, pr_number, head_sha)
    assert is_duplicate_review("del-2", "owner/repo", 1, "sha1", db_path=db_file)
    # Different head_sha on same PR is not duplicate
    assert not is_duplicate_review("del-2", "owner/repo", 1, "sha2", db_path=db_file)

    update_review(
        review_id,
        status="completed",
        findings_count=2,
        cost_usd=0.004,
        latency_ms=1250.0,
        db_path=db_file,
    )

    kpis = get_dashboard_kpis(db_path=db_file)
    assert kpis["total_reviews"] == 1
    assert kpis["total_findings_posted"] == 2
    assert kpis["avg_cost_usd"] == 0.004
    assert kpis["avg_latency_ms"] == 1250.0

    runs = get_recent_runs(limit=10, db_path=db_file)
    assert len(runs) == 1
    assert runs[0]["status"] == "completed"
    assert runs[0]["pr_number"] == 1


def test_db_findings_noise_breakdown_and_feedback(tmp_path: Path) -> None:
    db_file = tmp_path / "test_findings.db"
    review_id = create_review("del-10", "org/app", 5, "abc", status="completed", findings_count=1, db_path=db_file)

    ids = record_findings(
        review_id,
        [
            {
                "source": "llm",
                "file": "app/a.py",
                "line": 10,
                "category": "bug",
                "severity": "high",
                "posted": True,
                "drop_reason": None,
            },
            {
                "source": "ruff",
                "file": "app/a.py",
                "line": 12,
                "category": "bug",
                "severity": "low",
                "posted": False,
                "drop_reason": "below_min_severity",
            },
            {
                "source": "bandit",
                "file": "app/b.py",
                "line": 99,
                "category": "security",
                "severity": "high",
                "posted": False,
                "drop_reason": "outside_diff",
            },
        ],
        db_path=db_file,
    )
    assert len(ids) == 3

    fb_id = record_feedback(ids[0], "helpful", db_path=db_file)
    assert fb_id > 0

    breakdown = get_noise_breakdown(db_path=db_file)
    assert breakdown["total_generated"] == 3
    assert breakdown["total_posted"] == 1
    assert breakdown["total_dropped"] == 2
    assert breakdown["by_drop_reason"]["below_min_severity"] == 1
    assert breakdown["by_drop_reason"]["outside_diff"] == 1
    assert breakdown["by_source"]["llm"]["posted"] == 1
    assert breakdown["by_source"]["ruff"]["dropped"] == 1
