from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from backend.app.core.config import settings
from backend.app.services.supabase_storage import download_bytes
from backend.app.services.waf_engine import WAFEngine
from ml.automl.all_models_report import build_all_models_report
from ml.automl.engine import AutoMLEngine
from ml.automl.report import generate_justification_report
from ml.datasets.github_stream_loader import stream_github_dataset
from ml.datasets.payloads_loader import build_waf_dataset

router = APIRouter(prefix="/api/waf", tags=["waf"])
waf_engine = WAFEngine(settings.models_dir / "waf_model_bundle.joblib")


class InspectRequest(BaseModel):
    method: str = "GET"
    path: str = "/"
    query: str = ""
    body: str = ""


class TrainRequest(BaseModel):
    clone_if_missing: bool = True
    max_per_category: int = 1200
    repo_full_name: str | None = None


@router.post("/inspect")
def inspect_request(req: InspectRequest) -> dict[str, Any]:
    """Inspect an HTTP request using the trained supervised + unsupervised WAF."""
    if not waf_engine.is_ready:
        raise HTTPException(
            status_code=503,
            detail="WAF model not trained yet. Call POST /api/waf/train first.",
        )
    combined = f"{req.method} {req.path}?{req.query} {req.body}".strip()
    return waf_engine.inspect(combined).to_dict()


@router.post("/train")
def train_waf_models(req: TrainRequest) -> dict[str, Any]:
    """Sync PayloadsAllTheThings, run AutoML, generate justification report, and reload WAF."""
    raw_dir = settings.data_dir / "raw" / "PayloadsAllTheThings"
    out_csv = settings.data_dir / "processed" / "waf_dataset.csv"
    report_html = settings.reports_dir / "waf_model_justification.html"

    df = build_waf_dataset(
        raw_dir,
        out_csv,
        clone_if_missing=req.clone_if_missing,
        max_per_category=req.max_per_category,
    )
    summary = AutoMLEngine().train_and_select(df, settings.models_dir)
    generate_justification_report(summary, report_html)
    waf_engine.reload()
    return {
        "status": "trained",
        "winner_supervised": summary["winner_supervised"],
        "winner_unsupervised": summary["winner_unsupervised"],
        "winner_semi_supervised": summary["winner_semi_supervised"],
        "dataset_rows": summary["dataset_rows"],
        "report_path": str(report_html),
    }


@router.get("/summary")
def get_automl_summary() -> dict[str, Any]:
    """Return the latest AutoML comparison summary JSON from Supabase Cloud or local fallback."""
    cloud_raw = download_bytes("waf_automl_summary.json")
    if cloud_raw:
        return json.loads(cloud_raw.decode("utf-8"))
    summary_path = settings.models_dir / "waf_automl_summary.json"
    if not summary_path.exists():
        raise HTTPException(status_code=404, detail="AutoML summary not generated yet.")
    return json.loads(summary_path.read_text(encoding="utf-8"))


@router.get("/history")
def get_training_history() -> dict[str, Any]:
    """Return all trained dataset repositories from Supabase Cloud or local fallback."""
    cloud_raw = download_bytes("training_history.json")
    if cloud_raw:
        return {"runs": json.loads(cloud_raw.decode("utf-8"))}
    history_path = settings.models_dir / "training_history.json"
    if history_path.exists():
        return {"runs": json.loads(history_path.read_text(encoding="utf-8"))}
    summary_path = settings.models_dir / "waf_automl_summary.json"
    if summary_path.exists():
        return {"runs": [json.loads(summary_path.read_text(encoding="utf-8"))]}
    return {"runs": []}


class StreamTrainRequest(BaseModel):
    repo_full_name: str = "wiz-sec/open-cvdb"
    branch: str = "main"


@router.post("/train-stream")
async def train_from_github_stream(req: StreamTrainRequest) -> dict[str, Any]:
    """Stream dataset files via GitHub API in memory (no git clone) and train AutoML models."""
    try:
        df = await stream_github_dataset(req.repo_full_name, branch=req.branch)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to stream {req.repo_full_name}: {exc}") from exc

    summary = AutoMLEngine().train_and_select(
        df,
        settings.models_dir,
        source_repo=req.repo_full_name,
        extraction_method="GitHub REST API Streaming (GITHUB_TOKEN)",
    )
    generate_justification_report(summary, settings.reports_dir / "waf_model_justification.html")
    build_all_models_report(settings.models_dir, settings.reports_dir)
    waf_engine.reload()
    return {
        "status": "trained_from_stream",
        "repo": req.repo_full_name,
        "learning_mode": summary["learning_mode"],
        "winner_model": summary["winner_model"],
        "dataset_rows": summary["dataset_rows"],
    }


@router.get("/report", response_class=HTMLResponse)
def get_justification_report() -> HTMLResponse:
    """Serve the latest AutoML Model Justification Report."""
    report_html = settings.reports_dir / "waf_model_justification.html"
    if not report_html.exists():
        raise HTTPException(status_code=404, detail="Report not generated yet.")
    return HTMLResponse(content=report_html.read_text(encoding="utf-8"))


@router.get("/all-models")
def get_all_models_summary() -> dict[str, Any]:
    """Return comparison results for every ML module (WAF, AWS Infra, Scanner, Drift)."""
    summary_path = settings.models_dir / "all_models_summary.json"
    if not summary_path.exists():
        return build_all_models_report(settings.models_dir, settings.reports_dir)
    return json.loads(summary_path.read_text(encoding="utf-8"))


@router.get("/all-models-report", response_class=HTMLResponse)
def get_all_models_report() -> HTMLResponse:
    """Serve the complete HTML Justification Report covering all ChainState ML models."""
    out_html = settings.reports_dir / "all_models_justification_report.html"
    if not out_html.exists():
        build_all_models_report(settings.models_dir, settings.reports_dir)
    return HTMLResponse(content=out_html.read_text(encoding="utf-8"))
