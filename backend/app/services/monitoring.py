from __future__ import annotations

import io
from typing import Any

import joblib
import numpy as np

from backend.app.services.supabase_storage import download_bytes


def _score_drift_with_ml(drifts: list[dict[str, Any]]) -> None:
    raw = download_bytes("cloud_drift_model.joblib")
    if not raw or not drifts:
        return
    try:
        model = joblib.load(io.BytesIO(raw))
        for d in drifts:
            open_cidr = 1 if "0.0.0.0/0" in d.get("issue", "") else 0
            iam_wild = 1 if "iam" in str(d.get("type", "")).lower() else 0
            pred = int(model.predict(np.array([[1, open_cidr, iam_wild, 1]]))[0])
            d["ml_drift_classification"] = "suspicious" if pred == 1 else "normal"
            d["ml_model_used"] = type(model).__name__
    except Exception:
        pass


def detect_cloud_drift(
    baseline_resources: list[dict[str, Any]],
    current_resources: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compare current cloud resources against approved baseline and flag security drift."""
    baseline_map = {(r.get("type"), r.get("name")): r for r in baseline_resources}
    drifts: list[dict[str, Any]] = []

    for cur in current_resources:
        key = (cur.get("type"), cur.get("name"))
        base = baseline_map.get(key)
        if base is None:
            drifts.append(
                {
                    "resource": cur.get("name"),
                    "type": cur.get("type"),
                    "issue": "Unapproved resource created outside ChainState",
                    "severity": "high",
                    "prompt": "Was this change made by you?",
                }
            )
            continue

        # Check security group open to 0.0.0.0/0 on sensitive ports
        if cur.get("type") == "aws_security_group":
            cur_ports = set(cur.get("ports", []))
            base_ports = set(base.get("ports", []))
            added_ports = sorted(cur_ports - base_ports)
            if added_ports or cur.get("cidr") == "0.0.0.0/0":
                drifts.append(
                    {
                        "resource": cur.get("name"),
                        "type": cur.get("type"),
                        "issue": f"Security group drift (added ports: {added_ports}, cidr={cur.get('cidr')})",
                        "severity": "critical" if any(p in {22, 3389, 5432} for p in added_ports) else "high",
                        "prompt": "Was this change made by you?",
                    }
                )

        if cur.get("public_access") and not base.get("public_access"):
            drifts.append(
                {
                    "resource": cur.get("name"),
                    "type": cur.get("type"),
                    "issue": "Resource changed to public access",
                    "severity": "critical",
                    "prompt": "Was this change made by you?",
                }
            )

    _score_drift_with_ml(drifts)
    return drifts
