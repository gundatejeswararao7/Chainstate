from __future__ import annotations

import hashlib
import hmac

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services.dataset_sync import is_human_author, verify_github_signature


def test_github_signature_and_author_filter() -> None:
    secret = "test_secret"
    body = b'{"hello":"world"}'
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_github_signature(body, sig, secret) is True
    assert verify_github_signature(body, "sha256=bad", secret) is False
    assert is_human_author("swisskyrepo", "swissky@example.com") is True
    assert is_human_author("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com") is False


def test_health_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
