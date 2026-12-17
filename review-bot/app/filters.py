from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from app.diff import ParsedDiff
from app.review import Finding

SEVERITY_RANK: dict[str, int] = {"high": 3, "medium": 2, "low": 1}

CATEGORY_LABELS: dict[str, str] = {
    "bug": "Bug",
    "security": "Security",
    "missing_test": "Missing Test",
}


@dataclass
class FilterResult:
    """Result of merging, verifying, deduplicating, and capping findings."""

    posted: list[Finding] = field(default_factory=list)
    dropped: list[tuple[Finding, str]] = field(default_factory=list)
    missing_test_files: list[str] = field(default_factory=list)

    def all_records_for_db(self) -> list[dict[str, Any]]:
        """Convert posted and dropped findings into dicts for app.db.record_findings."""
        records: list[dict[str, Any]] = []
        for f in self.posted:
            records.append(
                {
                    "source": f.source,
                    "file": f.file,
                    "line": f.line,
                    "category": f.category,
                    "severity": f.severity,
                    "posted": True,
                    "drop_reason": None,
                }
            )
        for f, reason in self.dropped:
            records.append(
                {
                    "source": f.source,
                    "file": f.file,
                    "line": f.line,
                    "category": f.category,
                    "severity": f.severity,
                    "posted": False,
                    "drop_reason": reason,
                }
            )
        return records


def _is_test_path(path: str) -> bool:
    name = PurePosixPath(path).name
    parts = PurePosixPath(path).parts
    return name.startswith("test_") or name.endswith("_test.py") or "tests" in parts


def detect_missing_tests(
    parsed_diff: ParsedDiff,
    files_content: dict[str, str] | None = None,
) -> list[str]:
    """Flag production Python files with changed lines when no matching test file was updated."""
    changed_py_files = [f for f in parsed_diff.files if f.path.endswith(".py") and f.added_lines]
    if not changed_py_files:
        return []

    test_files = [f.path for f in changed_py_files if _is_test_path(f.path)]
    prod_files = [
        f.path
        for f in changed_py_files
        if not _is_test_path(f.path) and PurePosixPath(f.path).name != "__init__.py"
    ]
    if not prod_files:
        return []

    if not test_files:
        return prod_files

    if not files_content:
        return []

    flagged: list[str] = []
    for prod_path in prod_files:
        stem = PurePosixPath(prod_path).stem
        matched = any(
            stem in t_path or (files_content.get(t_path) and stem in files_content[t_path])
            for t_path in test_files
        )
        if not matched:
            flagged.append(prod_path)
    return flagged


def verify_finding_against_code(
    finding: Finding,
    parsed_diff: ParsedDiff,
    files_content: dict[str, str] | None = None,
) -> tuple[bool, str | None]:
    """Second-pass verification of a finding against parsed diff hunks and source code."""
    if not finding.explanation.strip():
        return False, "empty_explanation"

    if not parsed_diff.is_valid_line(finding.file, finding.line):
        return False, "outside_diff"

    if finding.category == "missing_test" and _is_test_path(finding.file):
        return False, "failed_verification"

    if files_content and finding.file in files_content:
        lines = files_content[finding.file].splitlines()
        if finding.line < 1 or finding.line > len(lines):
            return False, "failed_verification"
        target_text = lines[finding.line - 1].strip()
        if not target_text and finding.category != "missing_test":
            return False, "failed_verification"

    return True, None


def filter_and_merge_findings(
    *,
    llm_findings: list[Finding],
    static_findings: list[Finding],
    parsed_diff: ParsedDiff,
    files_content: dict[str, str] | None = None,
    existing_comments: set[tuple[str, int]] | None = None,
    min_severity: str = "medium",
    min_confidence: float = 0.5,
    max_comments: int = 5,
    verify_fn: Callable[[Finding, dict[str, str] | None], bool] | None = None,
) -> FilterResult:
    """Merge static + LLM findings, verify against diff/code, deduplicate, and enforce thresholds."""
    result = FilterResult()
    result.missing_test_files = detect_missing_tests(parsed_diff, files_content)

    min_rank = SEVERITY_RANK.get(min_severity.lower(), 2)
    existing = existing_comments or set()

    # Static findings first so deterministic checks win deduplication ties
    combined = [*static_findings, *llm_findings]
    candidates: list[Finding] = []

    for finding in combined:
        ok, reason = verify_finding_against_code(finding, parsed_diff, files_content)
        if not ok:
            result.dropped.append((finding, reason or "failed_verification"))
            continue

        if verify_fn is not None and not verify_fn(finding, files_content):
            result.dropped.append((finding, "failed_verification"))
            continue

        if SEVERITY_RANK.get(finding.severity, 0) < min_rank:
            result.dropped.append((finding, "below_severity_threshold"))
            continue

        if finding.confidence < min_confidence:
            result.dropped.append((finding, "low_confidence"))
            continue

        if (finding.file, finding.line) in existing:
            result.dropped.append((finding, "already_commented"))
            continue

        # Deduplicate exact (file, line, category) or nearby (+-2 lines) with matching/cross-source overlap
        is_dup = False
        norm_expl = finding.explanation.strip().lower()
        for kept in candidates:
            if kept.file == finding.file and kept.category == finding.category:
                if kept.line == finding.line:
                    is_dup = True
                    break
                if abs(kept.line - finding.line) <= 2 and (
                    kept.explanation.strip().lower() == norm_expl or kept.source != finding.source
                ):
                    is_dup = True
                    break
        if is_dup:
            result.dropped.append((finding, "duplicate"))
            continue

        candidates.append(finding)

    # Sort highest severity, then highest confidence, then deterministic source priority
    candidates.sort(
        key=lambda f: (
            -SEVERITY_RANK.get(f.severity, 0),
            -f.confidence,
            0 if f.source in {"bandit", "ruff"} else 1,
            f.file,
            f.line,
        )
    )

    if len(candidates) > max_comments:
        result.posted = candidates[:max_comments]
        for extra in candidates[max_comments:]:
            result.dropped.append((extra, "over_comment_cap"))
    else:
        result.posted = candidates

    return result


def format_inline_comment(finding: Finding) -> str:
    """Format a Finding into the design.md markdown inline comment."""
    cat = finding.category.upper()
    sev = finding.severity.upper()
    return (
        f"**[{cat} | {sev}]** `{finding.file}:{finding.line}`\n\n"
        f"**Why:** {finding.explanation}\n\n"
        f"**Suggested fix:**\n"
        f"```python\n"
        f"{finding.suggested_fix}\n"
        f"```"
    )


def format_summary_comment(
    *,
    files_reviewed: int,
    posted_findings: list[Finding],
    ruff_count: int,
    bandit_count: int,
    missing_test_files: list[str],
    latency_seconds: float,
    cost_usd: float,
    truncated: bool = False,
    skipped_files: list[str] | None = None,
) -> str:
    """Format the top-level PR summary comment matching design.md."""
    counts: dict[str, int] = {}
    for f in posted_findings:
        label = CATEGORY_LABELS.get(f.category, f.category.title())
        counts[label] = counts.get(label, 0) + 1

    if counts:
        breakdown = ", ".join(f"{n} {label}" for label, n in counts.items())
        findings_line = f"{len(posted_findings)} inline comments ({breakdown})"
    else:
        findings_line = "0 inline comments"

    if missing_test_files:
        joined = ", ".join(f"`{p}`" for p in missing_test_files)
        test_line = f"⚠️ {joined} logic changed without matching test updates."
    else:
        test_line = "✅ Test coverage looks consistent with changed logic."

    lines = [
        "### AI Code Review Summary",
        "",
        f"- **Files Reviewed:** {files_reviewed}",
        f"- **Findings Posted:** {findings_line}",
        f"- **Static Checks:** Ruff ({ruff_count} issues), Bandit ({bandit_count} issues)",
        f"- **Test Coverage Check:** {test_line}",
        f"- **Run Stats:** {latency_seconds:.1f}s | ~${cost_usd:.4f}",
    ]

    if truncated and skipped_files:
        lines.append(f"- **Note:** Diff exceeded size limit; skipped {len(skipped_files)} file(s).")

    return "\n".join(lines)
