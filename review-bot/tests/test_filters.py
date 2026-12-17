from app.diff import parse_unified_diff
from app.filters import (
    detect_missing_tests,
    filter_and_merge_findings,
    format_inline_comment,
    format_summary_comment,
)
from app.review import Finding

DIFF_WITH_LOGIC = """diff --git a/app/billing.py b/app/billing.py
--- a/app/billing.py
+++ b/app/billing.py
@@ -1,3 +1,5 @@
 def total(x):
+    if x < 0:
+        return 0
     return x
"""


def test_filter_and_merge_enforces_diff_bounds_severity_dedupe_and_cap() -> None:
    parsed = parse_unified_diff(DIFF_WITH_LOGIC)
    files_content = {"app/billing.py": "def total(x):\n    if x < 0:\n        return 0\n    return x\n"}

    static_findings = [
        Finding(
            file="app/billing.py",
            line=2,
            category="bug",
            severity="high",
            confidence=0.95,
            explanation="Static bug",
            suggested_fix="Fix it",
            source="ruff",
        ),
    ]
    llm_findings = [
        # Duplicate of static finding on line 2/3 same category
        Finding(
            file="app/billing.py",
            line=3,
            category="bug",
            severity="high",
            confidence=0.9,
            explanation="Dup bug",
            suggested_fix="Fix it",
            source="llm",
        ),
        # Outside diff line
        Finding(
            file="app/billing.py",
            line=99,
            category="security",
            severity="high",
            confidence=0.9,
            explanation="Outside diff",
            suggested_fix="Fix",
            source="llm",
        ),
        # Below min severity (low)
        Finding(
            file="app/billing.py",
            line=4,
            category="security",
            severity="low",
            confidence=0.9,
            explanation="Low severity",
            suggested_fix="Fix",
            source="llm",
        ),
        # Valid security finding on line 3
        Finding(
            file="app/billing.py",
            line=3,
            category="security",
            severity="medium",
            confidence=0.85,
            explanation="Valid security note",
            suggested_fix="Validate input",
            source="llm",
        ),
    ]

    res = filter_and_merge_findings(
        llm_findings=llm_findings,
        static_findings=static_findings,
        parsed_diff=parsed,
        files_content=files_content,
        min_severity="medium",
        max_comments=5,
    )

    assert len(res.posted) == 2
    assert res.posted[0].source == "ruff"
    assert res.posted[1].explanation == "Valid security note"
    drop_reasons = {reason for _, reason in res.dropped}
    assert "duplicate" in drop_reasons
    assert "outside_diff" in drop_reasons
    assert "below_severity_threshold" in drop_reasons
    assert res.missing_test_files == ["app/billing.py"]


def test_filter_enforces_max_comments_cap_and_existing_comments() -> None:
    lines_block = "\n".join(f"+v{i} = {i}" for i in range(2, 22))
    diff = f"""diff --git a/app/a.py b/app/a.py
--- a/app/a.py
+++ b/app/a.py
@@ -1,1 +1,21 @@
 a = 1
{lines_block}
"""
    parsed = parse_unified_diff(diff)
    findings = [
        Finding(
            file="app/a.py",
            line=i,
            category="bug",
            severity="high",
            confidence=0.9,
            explanation=f"Issue {i}",
            suggested_fix="Fix",
            source="llm",
        )
        for i in (2, 6, 10, 14, 18)
    ]
    res = filter_and_merge_findings(
        llm_findings=findings,
        static_findings=[],
        parsed_diff=parsed,
        existing_comments={("app/a.py", 2)},
        max_comments=3,
    )
    assert len(res.posted) == 3
    reasons = [reason for _, reason in res.dropped]
    assert "already_commented" in reasons
    assert "over_comment_cap" in reasons


def test_detect_missing_tests_and_comment_formatting() -> None:
    parsed = parse_unified_diff(DIFF_WITH_LOGIC)
    assert detect_missing_tests(parsed) == ["app/billing.py"]

    f = Finding(
        file="app/billing.py",
        line=2,
        category="bug",
        severity="high",
        confidence=0.9,
        explanation="Negative input",
        suggested_fix="raise ValueError",
    )
    inline = format_inline_comment(f)
    assert "**[BUG | HIGH]** `app/billing.py:2`" in inline
    summary = format_summary_comment(
        files_reviewed=1,
        posted_findings=[f],
        ruff_count=0,
        bandit_count=0,
        missing_test_files=["app/billing.py"],
        latency_seconds=1.2,
        cost_usd=0.002,
    )
    assert "### AI Code Review Summary" in summary
    assert "`app/billing.py`" in summary
