import json
import logging
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from app.review import Finding

logger = logging.getLogger("review_bot.static")

STATIC_TIMEOUT_SECONDS = 30


@dataclass
class StaticAnalysisResult:
    """Normalized static analysis results from Ruff and Bandit."""

    findings: list[Finding] = field(default_factory=list)
    ruff_count: int = 0
    bandit_count: int = 0


def _map_ruff_rule(code: str) -> tuple[str, str]:
    """Map a Ruff rule code to (category, severity)."""
    upper = (code or "").upper()
    if upper.startswith("S"):
        return "security", "high"
    if upper in {"E999", "F821", "F822", "F823"}:
        return "bug", "high"
    if upper.startswith(("B", "F")):
        return "bug", "medium"
    return "bug", "low"


def _resolve_tool_cmd(tool_name: str) -> list[str]:
    """Resolve CLI tool inside the active Python environment if available."""
    venv_tool = Path(sys.executable).parent / tool_name
    if sys.platform == "win32":
        exe = venv_tool.with_suffix(".exe")
        if exe.is_file():
            return [str(exe)]
    elif venv_tool.is_file():
        return [str(venv_tool)]
    return [tool_name]


def _run_ruff(temp_dir: Path, path_map: dict[Path, str]) -> list[Finding]:
    """Run Ruff CLI on static temp files and normalize output to Finding."""
    cmd = [*_resolve_tool_cmd("ruff"), "check", "--output-format", "json", str(temp_dir)]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=STATIC_TIMEOUT_SECONDS,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("Ruff execution skipped/failed: %s", exc)
        return []

    if not proc.stdout.strip():
        return []

    try:
        raw_items = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        logger.warning("Failed to parse Ruff JSON output: %s", exc)
        return []

    findings: list[Finding] = []
    for item in raw_items:
        filename = Path(item.get("filename", "")).resolve()
        rel_path = path_map.get(filename)
        if not rel_path:
            continue
        code = str(item.get("code") or "")
        message = str(item.get("message") or "Static analysis issue")
        loc = item.get("location") or {}
        line = int(loc.get("row") or 1)
        category, severity = _map_ruff_rule(code)
        fix_info = item.get("fix") or {}
        suggested_fix = str(fix_info.get("message") or f"Resolve Ruff {code}: {message}")
        findings.append(
            Finding(
                file=rel_path,
                line=max(1, line),
                category=category,  # type: ignore[arg-type]
                severity=severity,  # type: ignore[arg-type]
                confidence=0.9,
                explanation=f"[{code}] {message}" if code else message,
                suggested_fix=suggested_fix,
                source="ruff",
            )
        )
    return findings


def _run_bandit(temp_dir: Path, path_map: dict[Path, str]) -> list[Finding]:
    """Run Bandit CLI on static temp files and normalize output to Finding."""
    cmd = [*_resolve_tool_cmd("bandit"), "-r", "-f", "json", "-q", str(temp_dir)]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=STATIC_TIMEOUT_SECONDS,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("Bandit execution skipped/failed: %s", exc)
        return []

    if not proc.stdout.strip():
        return []

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        logger.warning("Failed to parse Bandit JSON output: %s", exc)
        return []

    findings: list[Finding] = []
    for item in payload.get("results", []):
        filename = Path(item.get("filename", "")).resolve()
        rel_path = path_map.get(filename)
        if not rel_path:
            continue
        raw_sev = str(item.get("issue_severity") or "MEDIUM").lower()
        severity = raw_sev if raw_sev in {"high", "medium", "low"} else "medium"
        raw_conf = str(item.get("issue_confidence") or "MEDIUM").lower()
        confidence = {"high": 0.95, "medium": 0.75, "low": 0.5}.get(raw_conf, 0.75)
        test_id = str(item.get("test_id") or "")
        issue_text = str(item.get("issue_text") or "Security issue detected")
        line = int(item.get("line_number") or 1)
        more_info = str(item.get("more_info") or "")
        suggested_fix = f"Address Bandit {test_id}: {issue_text}" + (f" ({more_info})" if more_info else "")
        findings.append(
            Finding(
                file=rel_path,
                line=max(1, line),
                category="security",
                severity=severity,  # type: ignore[arg-type]
                confidence=confidence,
                explanation=f"[{test_id}] {issue_text}" if test_id else issue_text,
                suggested_fix=suggested_fix,
                source="bandit",
            )
        )
    return findings


def run_static_analysis(files: dict[str, str]) -> StaticAnalysisResult:
    """Write Python files to an isolated temp directory and run Ruff & Bandit without executing PR code."""
    python_files = {path: content for path, content in files.items() if path.endswith(".py") and content is not None}
    if not python_files:
        return StaticAnalysisResult()

    with tempfile.TemporaryDirectory(prefix="review_bot_static_") as tmp:
        temp_root = Path(tmp).resolve()
        path_map: dict[Path, str] = {}
        for rel_path, content in python_files.items():
            safe_rel = Path(rel_path.lstrip("/\\"))
            target = (temp_root / safe_rel).resolve()
            if temp_root not in target.parents and target != temp_root:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            path_map[target] = rel_path

        ruff_findings = _run_ruff(temp_root, path_map)
        bandit_findings = _run_bandit(temp_root, path_map)

    return StaticAnalysisResult(
        findings=[*ruff_findings, *bandit_findings],
        ruff_count=len(ruff_findings),
        bandit_count=len(bandit_findings),
    )
