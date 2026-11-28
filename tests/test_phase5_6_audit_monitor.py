from __future__ import annotations

import json
from pathlib import Path

from backend.app.services.audit_chain import (
    anchor_merkle_batch,
    append_audit_log,
    verify_audit_chain,
)
from backend.app.services.monitoring import detect_cloud_drift


def test_cloud_drift_detection() -> None:
    baseline = [
        {"type": "aws_security_group", "name": "app-sg", "ports": [443]},
        {"type": "aws_s3_bucket", "name": "app-logs", "public_access": False},
    ]
    current = [
        {"type": "aws_security_group", "name": "app-sg", "ports": [443, 22], "cidr": "0.0.0.0/0"},
        {"type": "aws_s3_bucket", "name": "app-logs", "public_access": True},
        {"type": "aws_iam_user", "name": "backdoor-user"},
    ]
    drifts = detect_cloud_drift(baseline, current)
    assert len(drifts) == 3
    assert all(d["prompt"] == "Was this change made by you?" for d in drifts)


def test_audit_hash_chain_merkle_and_tamper_detection(tmp_path: Path) -> None:
    audit_file = tmp_path / "audit.json"
    append_audit_log(audit_file, "alice", "owner", "scan_started", "demo", "ok")
    append_audit_log(audit_file, "alice", "owner", "fix_approved", "demo", "yes")
    anchor = anchor_merkle_batch(audit_file)
    assert anchor["record_count"] == 2

    verified = verify_audit_chain(audit_file)
    assert verified["valid"] is True
    assert verified["tampered_indices"] == []

    # Simulate tampering with record 0
    raw = json.loads(audit_file.read_text(encoding="utf-8"))
    raw["logs"][0]["result"] = "tampered"
    audit_file.write_text(json.dumps(raw), encoding="utf-8")

    tampered = verify_audit_chain(audit_file)
    assert tampered["valid"] is False
    assert 0 in tampered["tampered_indices"]
