from __future__ import annotations

import hashlib
import hmac
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services.dataset_sync import is_human_author, verify_github_signature
from backend.app.services.waf_engine import WAFEngine
from ml.automl.engine import AutoMLEngine
from ml.automl.report import generate_justification_report
from ml.datasets.payloads_loader import generate_benign_samples


def test_github_signature_and_author_filter() -> None:
    secret = "test_secret"
    body = b'{"hello":"world"}'
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_github_signature(body, sig, secret) is True
    assert verify_github_signature(body, "sha256=bad", secret) is False
    assert is_human_author("swisskyrepo", "swissky@example.com") is True
    assert is_human_author("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com") is False


def test_automl_report_and_waf_inference(tmp_path: Path) -> None:
    attacks = [
        "' OR 1=1 --",
        "' UNION SELECT username, password FROM users --",
        "<script>alert(document.cookie)</script>",
        "<img src=x onerror=alert(1)>",
        "; cat /etc/passwd",
        "../../../../etc/passwd",
        "http://169.254.169.254/latest/meta-data/",
        "{{7*7}}",
    ] * 15
    attack_df = pd.DataFrame(
        {"payload": attacks, "label": 1, "attack_type": "mixed", "source": "test"}
    )
    benign_df = generate_benign_samples(count=len(attack_df), seed=7)
    df = pd.concat([attack_df, benign_df], ignore_index=True)

    models_dir = tmp_path / "models"
    summary = AutoMLEngine().train_and_select(df, models_dir)
    assert summary["winner_supervised"]
    assert summary["winner_unsupervised"]

    report_path = tmp_path / "report.html"
    generate_justification_report(summary, report_path)
    assert report_path.exists()
    assert "Model Justification Report" in report_path.read_text(encoding="utf-8")

    waf = WAFEngine(models_dir / "waf_model_bundle.joblib")
    assert waf.is_ready
    sqli = waf.inspect("GET /users?id=1' OR 1=1 --")
    normal = waf.inspect("GET /api/v1/projects?page=1&limit=20")
    assert sqli.decision in {"block", "log"}
    assert sqli.confidence > normal.confidence


def test_health_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
