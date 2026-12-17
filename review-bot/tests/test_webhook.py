import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.github import extract_first_changed_line
from app.main import _seen_deliveries, app


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_extract_first_changed_line() -> None:
    patch_text = "@@ -10,3 +10,4 @@ def foo():\n     x = 1\n+    y = 2\n     return x"
    assert extract_first_changed_line(patch_text) == 11


def test_webhook_rejects_invalid_signature() -> None:
    client = TestClient(app)
    with patch("app.main.get_settings", return_value=Settings(github_webhook_secret="topsecret")):
        resp = client.post(
            "/webhook",
            content=b'{"action": "opened"}',
            headers={"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": "sha256=bad"},
        )
    assert resp.status_code == 401


def test_webhook_accepts_valid_pr_and_deduplicates() -> None:
    _seen_deliveries.clear()
    client = TestClient(app)
    secret = "topsecret"
    payload = {
        "action": "opened",
        "installation": {"id": 1},
        "repository": {"full_name": "owner/repo"},
        "pull_request": {"number": 7, "head": {"sha": "abc123"}},
    }
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "X-GitHub-Event": "pull_request",
        "X-GitHub-Delivery": "delivery-1",
        "X-Hub-Signature-256": _sign(body, secret),
    }

    with (
        patch("app.main.get_settings", return_value=Settings(github_webhook_secret=secret)),
        patch("app.main.handle_pull_request_event", new_callable=AsyncMock) as mock_handler,
    ):
        resp1 = client.post("/webhook", content=body, headers=headers)
        resp2 = client.post("/webhook", content=body, headers=headers)

    assert resp1.status_code == 202
    assert resp1.json() == {"status": "accepted"}
    assert mock_handler.await_count == 1
    assert resp2.json() == {"status": "ignored", "reason": "duplicate_delivery"}


def test_webhook_rejects_malformed_json_with_400() -> None:
    _seen_deliveries.clear()
    client = TestClient(app)
    secret = "topsecret"
    body = b"{not-valid-json"
    headers = {
        "X-GitHub-Event": "pull_request",
        "X-GitHub-Delivery": "delivery-bad-json",
        "X-Hub-Signature-256": _sign(body, secret),
    }

    with patch("app.main.get_settings", return_value=Settings(github_webhook_secret=secret)):
        resp = client.post("/webhook", content=body, headers=headers)

    assert resp.status_code == 400
    assert resp.json()["detail"] == "Invalid JSON payload"
