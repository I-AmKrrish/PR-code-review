import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from app.config import get_settings


def _resolve_db_path(db_path: Path | str | None = None) -> str:
    if db_path is not None:
        return str(db_path)
    return get_settings().db_path


@contextmanager
def _connect(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    resolved = _resolve_db_path(db_path)
    if resolved != ":memory:":
        Path(resolved).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    """Create SQLite tables for reviews, findings, and feedback if they do not exist."""
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                delivery_id TEXT,
                repo TEXT NOT NULL,
                pr_number INTEGER NOT NULL,
                head_sha TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'processing',
                files_count INTEGER NOT NULL DEFAULT 0,
                findings_count INTEGER NOT NULL DEFAULT 0,
                cost_usd REAL NOT NULL DEFAULT 0.0,
                latency_ms REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            );

            CREATE INDEX IF NOT EXISTS idx_reviews_delivery_id ON reviews(delivery_id);
            CREATE INDEX IF NOT EXISTS idx_reviews_pr_sha ON reviews(repo, pr_number, head_sha);

            CREATE TABLE IF NOT EXISTS findings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                review_id INTEGER NOT NULL,
                source TEXT NOT NULL,
                file TEXT NOT NULL,
                line INTEGER NOT NULL,
                category TEXT NOT NULL,
                severity TEXT NOT NULL,
                posted INTEGER NOT NULL DEFAULT 0,
                drop_reason TEXT,
                FOREIGN KEY (review_id) REFERENCES reviews(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_findings_review_id ON findings(review_id);

            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                finding_id INTEGER NOT NULL,
                reaction TEXT NOT NULL CHECK (reaction IN ('helpful', 'false_positive')),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                FOREIGN KEY (finding_id) REFERENCES findings(id) ON DELETE CASCADE
            );
            """
        )


def is_duplicate_review(
    delivery_id: str | None,
    repo: str,
    pr_number: int,
    head_sha: str,
    db_path: Path | str | None = None,
) -> bool:
    """Return True if this delivery_id or (repo, pr_number, head_sha) was already processed."""
    init_db(db_path)
    with _connect(db_path) as conn:
        if delivery_id:
            row = conn.execute(
                "SELECT 1 FROM reviews WHERE delivery_id = ? LIMIT 1",
                (delivery_id,),
            ).fetchone()
            if row is not None:
                return True
        if head_sha:
            row = conn.execute(
                "SELECT 1 FROM reviews WHERE repo = ? AND pr_number = ? AND head_sha = ? AND status IN ('processing', 'completed') LIMIT 1",
                (repo, pr_number, head_sha),
            ).fetchone()
            if row is not None:
                return True
    return False


def create_review(
    delivery_id: str | None,
    repo: str,
    pr_number: int,
    head_sha: str,
    status: str = "processing",
    files_count: int = 0,
    findings_count: int = 0,
    cost_usd: float = 0.0,
    latency_ms: float = 0.0,
    db_path: Path | str | None = None,
) -> int:
    """Insert a new review run and return its row ID."""
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO reviews (delivery_id, repo, pr_number, head_sha, status, files_count, findings_count, cost_usd, latency_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (delivery_id, repo, pr_number, head_sha, status, files_count, findings_count, cost_usd, latency_ms),
        )
        return int(cur.lastrowid)


def update_review(
    review_id: int,
    *,
    status: str | None = None,
    files_count: int | None = None,
    findings_count: int | None = None,
    cost_usd: float | None = None,
    latency_ms: float | None = None,
    db_path: Path | str | None = None,
) -> None:
    """Update fields on an existing review run."""
    updates: list[str] = []
    params: list[Any] = []
    for col, val in (
        ("status", status),
        ("files_count", files_count),
        ("findings_count", findings_count),
        ("cost_usd", cost_usd),
        ("latency_ms", latency_ms),
    ):
        if val is not None:
            updates.append(f"{col} = ?")
            params.append(val)
    if not updates:
        return
    params.append(review_id)
    with _connect(db_path) as conn:
        conn.execute(f"UPDATE reviews SET {', '.join(updates)} WHERE id = ?", params)


def record_findings(
    review_id: int,
    findings: list[dict[str, Any]],
    db_path: Path | str | None = None,
) -> list[int]:
    """Persist generated findings (posted and dropped) for a review run."""
    if not findings:
        return []
    init_db(db_path)
    ids: list[int] = []
    with _connect(db_path) as conn:
        for item in findings:
            cur = conn.execute(
                """
                INSERT INTO findings (review_id, source, file, line, category, severity, posted, drop_reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    str(item.get("source", "llm")),
                    str(item["file"]),
                    int(item["line"]),
                    str(item["category"]),
                    str(item["severity"]),
                    1 if item.get("posted", False) else 0,
                    item.get("drop_reason"),
                ),
            )
            ids.append(int(cur.lastrowid))
    return ids


def record_feedback(
    finding_id: int,
    reaction: Literal["helpful", "false_positive"],
    db_path: Path | str | None = None,
) -> int:
    """Record user feedback on a specific finding."""
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO feedback (finding_id, reaction) VALUES (?, ?)",
            (finding_id, reaction),
        )
        return int(cur.lastrowid)


def get_dashboard_kpis(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return aggregate KPI totals for the dashboard."""
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_reviews,
                COALESCE(SUM(findings_count), 0) AS total_findings_posted,
                COALESCE(AVG(cost_usd), 0.0) AS avg_cost_usd,
                COALESCE(AVG(latency_ms), 0.0) AS avg_latency_ms
            FROM reviews
            """
        ).fetchone()
    return {
        "total_reviews": int(row["total_reviews"]),
        "total_findings_posted": int(row["total_findings_posted"]),
        "avg_cost_usd": round(float(row["avg_cost_usd"]), 6),
        "avg_latency_ms": round(float(row["avg_latency_ms"]), 2),
    }


def get_recent_runs(limit: int = 20, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return the most recent review runs for the dashboard table."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, created_at, repo, pr_number, head_sha, files_count, findings_count, cost_usd, latency_ms, status
            FROM reviews
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "created_at": str(r["created_at"]),
            "repo": str(r["repo"]),
            "pr_number": int(r["pr_number"]),
            "head_sha": str(r["head_sha"]),
            "files_count": int(r["files_count"]),
            "findings_count": int(r["findings_count"]),
            "cost_usd": float(r["cost_usd"]),
            "latency_ms": float(r["latency_ms"]),
            "status": str(r["status"]),
        }
        for r in rows
    ]


def get_noise_breakdown(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return generated vs. posted vs. dropped findings breakdown by drop_reason and source."""
    init_db(db_path)
    with _connect(db_path) as conn:
        totals = conn.execute(
            """
            SELECT
                COUNT(*) AS total_generated,
                COALESCE(SUM(CASE WHEN posted = 1 THEN 1 ELSE 0 END), 0) AS total_posted,
                COALESCE(SUM(CASE WHEN posted = 0 THEN 1 ELSE 0 END), 0) AS total_dropped
            FROM findings
            """
        ).fetchone()

        reason_rows = conn.execute(
            """
            SELECT COALESCE(drop_reason, 'unknown') AS reason, COUNT(*) AS cnt
            FROM findings
            WHERE posted = 0
            GROUP BY COALESCE(drop_reason, 'unknown')
            ORDER BY cnt DESC
            """
        ).fetchall()

        source_rows = conn.execute(
            """
            SELECT
                source,
                COUNT(*) AS generated,
                COALESCE(SUM(CASE WHEN posted = 1 THEN 1 ELSE 0 END), 0) AS posted,
                COALESCE(SUM(CASE WHEN posted = 0 THEN 1 ELSE 0 END), 0) AS dropped
            FROM findings
            GROUP BY source
            ORDER BY source ASC
            """
        ).fetchall()

    return {
        "total_generated": int(totals["total_generated"]),
        "total_posted": int(totals["total_posted"]),
        "total_dropped": int(totals["total_dropped"]),
        "by_drop_reason": {str(r["reason"]): int(r["cnt"]) for r in reason_rows},
        "by_source": {
            str(r["source"]): {
                "generated": int(r["generated"]),
                "posted": int(r["posted"]),
                "dropped": int(r["dropped"]),
            }
            for r in source_rows
        },
    }
