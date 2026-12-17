import subprocess
from unittest.mock import patch

from app.static import run_static_analysis


def test_run_static_analysis_finds_ruff_and_bandit_issues_without_executing() -> None:
    # Includes code that would raise/write if executed, proving static-only execution
    bad_code = (
        "import os\n"
        "import subprocess\n"
        "\n"
        "def run_cmd(user_input: str) -> None:\n"
        "    unused_var = 123\n"
        "    subprocess.run(user_input, shell=True)\n"
        "    raise SystemExit('must never execute')\n"
    )
    res = run_static_analysis({"app/danger.py": bad_code})
    assert res.ruff_count >= 1 or res.bandit_count >= 1
    assert len(res.findings) == res.ruff_count + res.bandit_count
    assert all(f.file == "app/danger.py" for f in res.findings)
    assert any(f.source == "bandit" and f.category == "security" for f in res.findings)


def test_run_static_analysis_graceful_when_tools_missing() -> None:
    with patch("app.static.subprocess.run", side_effect=FileNotFoundError("not found")):
        res = run_static_analysis({"app/a.py": "x = 1\n"})
    assert res.findings == []
    assert res.ruff_count == 0
    assert res.bandit_count == 0


def test_run_static_analysis_graceful_on_timeout() -> None:
    with patch("app.static.subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="ruff", timeout=15)):
        res = run_static_analysis({"app/a.py": "x = 1\n"})
    assert res.findings == []
