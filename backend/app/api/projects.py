from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

from backend.app.core.config import settings
from backend.app.services.dataset_sync import verify_github_signature
from backend.app.services.repo_scanner import scan_code_text

router = APIRouter(prefix="/api", tags=["projects"])

STORE_PATH = settings.data_dir / "projects_store.json"


def _load_store() -> dict[str, Any]:
    if not STORE_PATH.exists():
        return {"projects": [], "scans": []}
    try:
        return json.loads(STORE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"projects": [], "scans": []}


def _save_store(store: dict[str, Any]) -> None:
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORE_PATH.write_text(json.dumps(store, indent=2), encoding="utf-8")


class ConnectProjectRequest(BaseModel):
    name: str
    source_type: str = "github"  # github | zip | existing
    repo_full_name: str | None = None
    default_branch: str = "main"
    ownership_confirmed: bool = False
    scan_on_push: bool = True
    deploy_on_push: bool = False


class QuickScanRequest(BaseModel):
    project_id: str | None = None
    file_path: str = "app.py"
    code: str


@router.post("/projects/connect")
def connect_project(req: ConnectProjectRequest) -> dict[str, Any]:
    """Connect a GitHub/ZIP/existing project after verifying ownership confirmation."""
    if not req.ownership_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Ownership or authorization confirmation is required before scanning.",
        )

    store = _load_store()
    project = {
        "id": str(uuid.uuid4()),
        "name": req.name,
        "source_type": req.source_type,
        "repo_full_name": req.repo_full_name,
        "default_branch": req.default_branch,
        "ownership_confirmed": True,
        "scan_on_push": req.scan_on_push,
        "deploy_on_push": req.deploy_on_push,
        "status": "connected",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    store["projects"].append(project)
    _save_store(store)
    return project


@router.get("/projects")
def list_projects() -> dict[str, Any]:
    store = _load_store()
    return {"projects": store["projects"], "scans": store["scans"]}


@router.post("/scans/quick")
def quick_code_scan(req: QuickScanRequest) -> dict[str, Any]:
    """Run static weakness & secret scan on submitted code snippet."""
    findings = [f.to_dict() for f in scan_code_text(req.file_path, req.code)]
    scan_record = {
        "id": str(uuid.uuid4()),
        "project_id": req.project_id,
        "trigger_type": "manual",
        "findings_count": len(findings),
        "findings": findings,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "prompt_next": "Close these backdoors and fix these issues?" if findings else None,
    }
    store = _load_store()
    store["scans"].append(scan_record)
    _save_store(store)
    return scan_record


@router.post("/webhooks/github/repo")
async def github_repo_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str = Header(default="push"),
) -> dict[str, Any]:
    """Receive push / pull_request webhooks for connected user repositories."""
    raw_body = await request.body()
    if not verify_github_signature(
        raw_body, x_hub_signature_256, settings.github_webhook_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid GitHub webhook signature")

    if x_github_event not in {"push", "pull_request"}:
        return {"status": "ignored", "event": x_github_event}

    payload = await request.json()
    repo_name = payload.get("repository", {}).get("full_name")
    changed_files: list[str] = []
    for commit in payload.get("commits", []):
        changed_files.extend(commit.get("added", []))
        changed_files.extend(commit.get("modified", []))

    return {
        "status": "scan_queued",
        "event": x_github_event,
        "repo": repo_name,
        "branch": payload.get("ref", "").replace("refs/heads/", ""),
        "commit_sha": (payload.get("head_commit") or {}).get("id"),
        "changed_files": sorted(set(changed_files)),
    }
