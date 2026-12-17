import asyncio
import logging
import re
import time
from typing import Any
from urllib.parse import quote

import httpx
import jwt

logger = logging.getLogger("review_bot.github")

GITHUB_API_BASE = "https://api.github.com"
DEFAULT_TIMEOUT = 15.0
HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def create_app_jwt(app_id: str, private_key_pem: str) -> str:
    """Create a short-lived GitHub App JWT signed with RS256."""
    now = int(time.time())
    payload = {
        "iat": now - 60,
        "exp": now + 540,
        "iss": str(app_id),
    }
    return jwt.encode(payload, private_key_pem, algorithm="RS256")


def extract_first_changed_line(patch: str) -> int | None:
    """Return the first added/modified right-hand line number from a file patch."""
    current_line: int | None = None
    for raw_line in patch.splitlines():
        match = HUNK_HEADER_RE.match(raw_line)
        if match:
            current_line = int(match.group(1))
            continue
        if current_line is None:
            continue
        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            return current_line
        if not raw_line.startswith("-"):
            current_line += 1
    return None


class GitHubClient:
    """Async GitHub App REST client for PR diffs, files, and comments."""

    def __init__(self, app_id: str, private_key_pem: str, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.app_id = app_id
        self.private_key_pem = private_key_pem
        self.timeout = timeout

    def _app_headers(self) -> dict[str, str]:
        token = create_app_jwt(self.app_id, self.private_key_pem)
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _install_headers(self, token: str, accept: str = "application/vnd.github+json") -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def _request(self, method: str, url: str, *, headers: dict[str, str], json: Any = None) -> httpx.Response:
        """Execute an HTTP request with timeout and bounded rate-limit retry."""
        backoff = 1.0
        for attempt in range(3):
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.request(method, url, headers=headers, json=json)
            if resp.status_code in {429, 403} and (
                resp.status_code == 429 or resp.headers.get("X-RateLimit-Remaining") == "0"
            ):
                if attempt < 2:
                    retry_after = resp.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else backoff
                    delay = min(delay, 10.0)
                    logger.warning("GitHub rate limit (%s) on %s; retrying in %.1fs", resp.status_code, url, delay)
                    await asyncio.sleep(delay)
                    backoff *= 2
                    continue
            resp.raise_for_status()
            return resp
        raise RuntimeError(f"GitHub request failed after retries: {method} {url}")

    async def get_installation_token(self, installation_id: int) -> str:
        """Exchange the App JWT for an installation access token."""
        url = f"{GITHUB_API_BASE}/app/installations/{installation_id}/access_tokens"
        resp = await self._request("POST", url, headers=self._app_headers())
        return resp.json()["token"]

    async def get_pr_diff(self, token: str, repo_full_name: str, pr_number: int) -> str:
        """Fetch the raw unified diff for a pull request."""
        url = f"{GITHUB_API_BASE}/repos/{repo_full_name}/pulls/{pr_number}"
        headers = self._install_headers(token, accept="application/vnd.github.v3.diff")
        resp = await self._request("GET", url, headers=headers)
        return resp.text

    async def get_pr_files(self, token: str, repo_full_name: str, pr_number: int) -> list[dict[str, Any]]:
        """Fetch the list of changed files and patches for a pull request."""
        url = f"{GITHUB_API_BASE}/repos/{repo_full_name}/pulls/{pr_number}/files"
        headers = self._install_headers(token)
        resp = await self._request("GET", url, headers=headers)
        return resp.json()

    async def get_file_content(self, token: str, repo_full_name: str, path: str, ref: str) -> str | None:
        """Fetch raw file content at a given git ref, returning None if unavailable."""
        encoded_path = quote(path.lstrip("/"), safe="/")
        encoded_ref = quote(ref, safe="")
        url = f"{GITHUB_API_BASE}/repos/{repo_full_name}/contents/{encoded_path}?ref={encoded_ref}"
        headers = self._install_headers(token, accept="application/vnd.github.raw")
        try:
            resp = await self._request("GET", url, headers=headers)
            return resp.text
        except httpx.HTTPError as exc:
            logger.warning("Could not fetch file %s@%s: %s", path, ref, exc)
            return None

    async def list_pr_review_comments(self, token: str, repo_full_name: str, pr_number: int) -> list[dict[str, Any]]:
        """List existing inline review comments on a PR for synchronize deduplication."""
        url = f"{GITHUB_API_BASE}/repos/{repo_full_name}/pulls/{pr_number}/comments?per_page=100"
        headers = self._install_headers(token)
        try:
            resp = await self._request("GET", url, headers=headers)
            return resp.json()
        except httpx.HTTPError as exc:
            logger.warning("Could not list existing PR comments for #%s: %s", pr_number, exc)
            return []

    async def post_inline_comment(
        self,
        token: str,
        repo_full_name: str,
        pr_number: int,
        commit_id: str,
        path: str,
        line: int,
        body: str,
    ) -> dict[str, Any]:
        """Post an inline review comment on a specific right-hand line of a PR diff."""
        url = f"{GITHUB_API_BASE}/repos/{repo_full_name}/pulls/{pr_number}/comments"
        headers = self._install_headers(token)
        payload = {
            "body": body,
            "commit_id": commit_id,
            "path": path,
            "line": line,
            "side": "RIGHT",
        }
        resp = await self._request("POST", url, headers=headers, json=payload)
        return resp.json()

    async def post_summary_comment(
        self,
        token: str,
        repo_full_name: str,
        pr_number: int,
        body: str,
    ) -> dict[str, Any]:
        """Post a top-level summary comment on the pull request."""
        url = f"{GITHUB_API_BASE}/repos/{repo_full_name}/issues/{pr_number}/comments"
        headers = self._install_headers(token)
        resp = await self._request("POST", url, headers=headers, json={"body": body})
        return resp.json()
