from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from backend.app.core.config import settings
from backend.app.services.waf_engine import WAFEngine
from ml.automl.engine import AutoMLEngine
from ml.automl.report import generate_justification_report
from ml.datasets.payloads_loader import build_waf_dataset

app = FastAPI(title="ChainState ML Model Service", version="0.1.0")
_engine = WAFEngine(settings.models_dir / "waf_model_bundle.joblib")


class PredictRequest(BaseModel):
    text: str


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "model_ready": _engine.is_ready}


@app.post("/predict")
def predict(req: PredictRequest) -> dict[str, Any]:
    if not _engine.is_ready:
        raise HTTPException(status_code=503, detail="Model not trained yet.")
    return _engine.inspect(req.text).to_dict()


@app.get("/summary")
def summary() -> dict[str, Any]:
    path = settings.models_dir / "waf_automl_summary.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Summary not found.")
    return json.loads(path.read_text(encoding="utf-8"))


@app.post("/train")
def train() -> dict[str, Any]:
    raw_dir = settings.data_dir / "raw" / "PayloadsAllTheThings"
    out_csv = settings.data_dir / "processed" / "waf_dataset.csv"
    df = build_waf_dataset(raw_dir, out_csv, clone_if_missing=True, max_per_category=1200)
    res = AutoMLEngine().train_and_select(df, settings.models_dir)
    generate_justification_report(res, settings.reports_dir / "waf_model_justification.html")
    _engine.reload()
    return {"status": "trained", "winner_supervised": res["winner_supervised"]}
