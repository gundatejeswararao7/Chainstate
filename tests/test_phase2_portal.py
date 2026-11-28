from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from backend.app.api.projects import ConnectProjectRequest, QuickScanRequest, connect_project, quick_code_scan
from backend.app.services.integrations import get_all_integrations_status
from backend.app.services.repo_scanner import scan_code_text


def test_code_scanner_detects_rce_sqli_and_aws_key() -> None:
    sample = """
import os
os.system(user_cmd)
query = "SELECT * FROM users WHERE id=" + uid
aws_key = "AKIA1234567890ABCDEF"
"""
    findings = scan_code_text("app/routes.py", sample)
    issues = {f.issue for f in findings}
    assert "Unsafe shell execution" in issues
    assert "Potential SQL injection" in issues
    assert "Hard-coded AWS access key" in issues


def test_ownership_confirmation_required() -> None:
    with pytest.raises(HTTPException) as exc:
        connect_project(
            ConnectProjectRequest(
                name="demo",
                source_type="github",
                repo_full_name="owner/demo",
                ownership_confirmed=False,
            )
        )
    assert exc.value.status_code == 400


def test_quick_scan_and_integrations_status(monkeypatch: pytest.MonkeyPatch) -> None:
    res = quick_code_scan(QuickScanRequest(file_path="main.py", code="eval(user_input)"))
    assert res["findings_count"] == 1
    assert res["prompt_next"] == "Close these backdoors and fix these issues?"

    monkeypatch.setattr("backend.app.core.config.settings.github_token", "")
    monkeypatch.setattr("backend.app.core.config.settings.supabase_url", "")
    monkeypatch.setattr("backend.app.core.config.settings.gemini_api_key", "")
    status = asyncio.run(get_all_integrations_status())
    assert set(status.keys()) == {"github", "supabase", "gemini", "aws", "waf_model_ready"}
