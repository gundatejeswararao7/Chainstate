from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from backend.app.api.waf import waf_engine
from backend.app.core.config import settings
from backend.app.services.dataset_sync import verify_github_signature
from backend.app.services.repo_scanner import (
    scan_code_text,
    scan_github_repo,
    scan_zip_bytes,
)
from backend.app.services.scan_report import generate_scan_html_report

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
    source_type: str = "github"
    repo_full_name: str | None = None
    default_branch: str = "main"
    ownership_confirmed: bool = False
    scan_on_push: bool = True
    deploy_on_push: bool = False


class QuickScanRequest(BaseModel):
    project_id: str | None = None
    project_name: str = "Code Snippet"
    file_path: str = "app.py"
    code: str


class GitHubScanRequest(BaseModel):
    repo_full_name: str
    branch: str = "main"
    ownership_confirmed: bool = False


class FixDecisionRequest(BaseModel):
    approved: bool
    finding_indices: list[int] | None = None


def _persist_scan(
    project_name: str,
    trigger_type: str,
    findings: list[dict[str, Any]],
    project_id: str | None = None,
    commit_sha: str | None = None,
    commit_author: str | None = None,
    branch: str | None = None,
) -> dict[str, Any]:
    scan_id = str(uuid.uuid4())
    scan_record = {
        "id": scan_id,
        "project_id": project_id,
        "project_name": project_name,
        "trigger_type": trigger_type,
        "commit_sha": commit_sha,
        "commit_author": commit_author,
        "branch": branch,
        "findings_count": len(findings),
        "findings": findings,
        "fix_status": "pending" if findings else "clean",
        "report_url": f"/api/scans/{scan_id}/report",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "prompt_next": "Close these backdoors and fix these issues?" if findings else None,
    }
    report_path = settings.reports_dir / f"scan_{scan_id}.html"
    generate_scan_html_report(scan_record, report_path)

    store = _load_store()
    store["scans"].insert(0, scan_record)
    _save_store(store)
    return scan_record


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
    store["projects"].insert(0, project)
    _save_store(store)
    return project


@router.get("/projects")
def list_projects() -> dict[str, Any]:
    store = _load_store()
    return {"projects": store["projects"], "scans": store["scans"]}


@router.post("/scans/quick")
def quick_code_scan(req: QuickScanRequest) -> dict[str, Any]:
    """Run static weakness & secret scan on a submitted code snippet and generate report."""
    findings = [f.to_dict() for f in scan_code_text(req.file_path, req.code, waf=waf_engine)]
    return _persist_scan(req.project_name, "manual", findings, project_id=req.project_id)


@router.post("/scans/upload-zip")
async def scan_uploaded_zip(
    file: UploadFile = File(...),
    project_name: str = Form("Uploaded Project"),
    ownership_confirmed: bool = Form(False),
) -> dict[str, Any]:
    """Scan an uploaded ZIP archive in a temporary isolated directory and generate report."""
    if not ownership_confirmed:
        raise HTTPException(status_code=400, detail="Ownership confirmation is required.")
    raw = await file.read()
    findings = [f.to_dict() for f in scan_zip_bytes(raw, waf=waf_engine)]
    return _persist_scan(project_name, "zip_upload", findings)


@router.post("/scans/github")
def scan_github_repository(req: GitHubScanRequest) -> dict[str, Any]:
    """Shallow-clone a GitHub repo, scan all files & dependencies, and generate report."""
    if not req.ownership_confirmed:
        raise HTTPException(status_code=400, detail="Ownership confirmation is required.")
    try:
        findings = [
            f.to_dict()
            for f in scan_github_repo(req.repo_full_name, branch=req.branch, waf=waf_engine)
        ]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to clone/scan repo: {exc}") from exc
    return _persist_scan(req.repo_full_name, "github", findings)


@router.get("/scans/{scan_id}/report", response_class=HTMLResponse)
def get_scan_report(scan_id: str) -> HTMLResponse:
    """Serve the generated HTML Vulnerability Report for a scan."""
    report_path = settings.reports_dir / f"scan_{scan_id}.html"
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="Scan report not found.")
    return HTMLResponse(content=report_path.read_text(encoding="utf-8"))


@router.post("/scans/{scan_id}/fix")
def decide_scan_fixes(scan_id: str, req: FixDecisionRequest) -> dict[str, Any]:
    """Record client approval (Yes/No) to close backdoors and apply fixes."""
    store = _load_store()
    for scan in store["scans"]:
        if scan["id"] == scan_id:
            scan["fix_status"] = "approved_and_queued" if req.approved else "kept_open_by_client"
            _save_store(store)
            return {
                "scan_id": scan_id,
                "approved": req.approved,
                "fix_status": scan["fix_status"],
            }
    raise HTTPException(status_code=404, detail="Scan not found.")


class MonitorToggleRequest(BaseModel):
    repo_full_name: str
    branch: str = "main"
    enabled: bool = True


@router.post("/monitoring/enroll")
def enroll_project_monitoring(req: MonitorToggleRequest) -> dict[str, Any]:
    """Enroll or toggle continuous push-triggered ChainState Monitoring for a GitHub repo."""
    store = _load_store()
    for p in store["projects"]:
        if p.get("repo_full_name") == req.repo_full_name:
            p["monitoring_enabled"] = req.enabled
            p["status"] = "monitored" if req.enabled else "connected"
            _save_store(store)
            return p

    project = {
        "id": str(uuid.uuid4()),
        "name": req.repo_full_name.split("/")[-1],
        "source_type": "github",
        "repo_full_name": req.repo_full_name,
        "default_branch": req.branch,
        "ownership_confirmed": True,
        "scan_on_push": True,
        "deploy_on_push": False,
        "monitoring_enabled": req.enabled,
        "status": "monitored" if req.enabled else "connected",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    store["projects"].insert(0, project)
    _save_store(store)
    return project


@router.post("/webhooks/github/repo")
async def github_repo_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str = Header(default="push"),
) -> dict[str, Any]:
    """Receive push / pull_request webhooks, scan changed files, and generate per-project report."""
    raw_body = await request.body()
    if not verify_github_signature(
        raw_body, x_hub_signature_256, settings.github_webhook_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid GitHub webhook signature")

    if x_github_event not in {"push", "pull_request"}:
        return {"status": "ignored", "event": x_github_event}

    payload = await request.json()
    repo_name = payload.get("repository", {}).get("full_name")
    branch = payload.get("ref", "").replace("refs/heads/", "") or "main"
    head_commit = payload.get("head_commit") or {}
    commit_sha = head_commit.get("id")
    commit_author = (head_commit.get("author") or {}).get("name")

    changed_files: list[str] = []
    for commit in payload.get("commits", []):
        changed_files.extend(commit.get("added", []))
        changed_files.extend(commit.get("modified", []))
    unique_files = sorted(set(changed_files))

    findings: list[dict[str, Any]] = []
    if repo_name and unique_files:
        headers = {"Accept": "application/vnd.github.raw+json"}
        if settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"
        async with httpx.AsyncClient(timeout=15.0) as client:
            for file_path in unique_files[:20]:
                url = f"https://api.github.com/repos/{repo_name}/contents/{file_path}"
                params = {"ref": commit_sha} if commit_sha else {}
                resp = await client.get(url, headers=headers, params=params)
                if resp.status_code == 200:
                    for f in scan_code_text(file_path, resp.text, waf=waf_engine):
                        findings.append(f.to_dict())

    scan_record = _persist_scan(
        project_name=repo_name or "github-push",
        trigger_type="push",
        findings=findings,
        commit_sha=commit_sha,
        commit_author=commit_author,
        branch=branch,
    )

    return {
        "status": "scanned",
        "event": x_github_event,
        "repo": repo_name,
        "branch": branch,
        "commit_sha": commit_sha,
        "commit_author": commit_author,
        "changed_files": unique_files,
        "scan_id": scan_record["id"],
        "findings_count": scan_record["findings_count"],
        "report_url": scan_record["report_url"],
    }
