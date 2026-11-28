from __future__ import annotations

import io
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx
import joblib
import numpy as np

from backend.app.core.config import settings
from backend.app.services.supabase_storage import download_bytes, is_supabase_storage_configured


@dataclass
class WAFDecision:
    decision: str  # "allow" | "log" | "block"
    confidence: float
    anomaly_flagged: bool
    supervised_model: str
    unsupervised_model: str
    latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class WAFEngine:
    """Real-time ML WAF combining supervised classification and unsupervised anomaly detection."""

    def __init__(self, bundle_path: Path, block_threshold: float = 0.70) -> None:
        self.bundle_path = bundle_path
        self.block_threshold = block_threshold
        self._bundle: dict[str, Any] | None = None
        self.reload()

    def reload(self) -> bool:
        if self.bundle_path.exists():
            self._bundle = joblib.load(self.bundle_path)
            return True
        if is_supabase_storage_configured():
            raw = download_bytes("waf_model_bundle.joblib")
            if raw:
                self._bundle = joblib.load(io.BytesIO(raw))
                return True
        self._bundle = None
        return False

    @property
    def is_ready(self) -> bool:
        return self._bundle is not None

    def inspect(self, payload_text: str) -> WAFDecision:
        # If an external ML Model Service is connected, query it first
        if settings.ml_service_url:
            try:
                resp = httpx.post(
                    f"{settings.ml_service_url.rstrip('/')}/predict",
                    json={"text": payload_text},
                    timeout=5.0,
                )
                if resp.status_code == 200:
                    d = resp.json()
                    return WAFDecision(**d)
            except httpx.HTTPError:
                pass

        if not self._bundle:
            raise RuntimeError("WAF model bundle not loaded. Run /api/waf/train first.")

        t0 = time.perf_counter()
        featurizer = self._bundle["featurizer"]
        scaler = self._bundle["scaler"]
        active_name = self._bundle.get("active_model_name") or self._bundle.get("supervised_name")
        active_model = self._bundle.get("active_model") or self._bundle.get("supervised_model")
        mode = self._bundle.get("learning_mode", "supervised")

        X = featurizer.transform([payload_text])
        X_scaled = scaler.transform(X)

        use_scaled = active_name in {"Logistic Regression", "Linear SVM", "MLP"} or mode != "supervised"
        X_in = X_scaled if use_scaled else X

        if mode == "unsupervised":
            X_dense = X_scaled.toarray()
            if active_name == "Autoencoder":
                recon = float(np.mean((X_dense - active_model.predict(X_dense)) ** 2))
                anomaly = recon > 0.05
                prob = min(1.0, recon * 10.0)
            else:
                anomaly = int(active_model.predict(X_dense)[0]) == -1
                prob = 0.85 if anomaly else 0.1
        else:
            anomaly = False
            if hasattr(active_model, "predict_proba"):
                prob = float(active_model.predict_proba(X_in)[0, 1])
            elif hasattr(active_model, "decision_function"):
                raw = float(active_model.decision_function(X_in)[0])
                prob = float(1.0 / (1.0 + np.exp(-np.clip(raw, -20, 20))))
            else:
                prob = float(active_model.predict(X_in)[0])

        if prob >= self.block_threshold:
            decision = "block"
        elif prob >= 0.45 or anomaly:
            decision = "log"
        else:
            decision = "allow"

        latency_ms = (time.perf_counter() - t0) * 1000.0
        return WAFDecision(
            decision=decision,
            confidence=round(prob, 4),
            anomaly_flagged=anomaly,
            supervised_model=active_name if mode == "supervised" else "N/A",
            unsupervised_model=active_name if mode == "unsupervised" else "N/A",
            latency_ms=round(latency_ms, 3),
        )
