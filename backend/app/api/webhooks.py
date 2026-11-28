from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from backend.app.api.waf import waf_engine
from backend.app.core.config import settings
from backend.app.services.dataset_sync import (
    check_and_mark_repo_update,
    is_human_author,
    verify_github_signature,
)
from ml.automl.all_models_report import build_all_models_report
from ml.automl.engine import AutoMLEngine
from ml.automl.report import generate_justification_report
from ml.datasets.github_stream_loader import stream_github_dataset

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


def _run_payloads_sync_and_train(repo_full_name: str | None = None, branch: str = "main") -> None:
    """Stream updated repo from GitHub API, run AutoML, update reports & Supabase, and reload WAF."""
    target = repo_full_name or settings.payloads_repo
    df = asyncio.run(stream_github_dataset(target, branch=branch))
    summary = AutoMLEngine().train_and_select(
        df,
        settings.models_dir,
        source_repo=target,
        extraction_method="GitHub Webhook Push -> REST API Stream",
    )
    generate_justification_report(summary, settings.reports_dir / "waf_model_justification.html")
    build_all_models_report(settings.models_dir, settings.reports_dir)
    waf_engine.reload()


@router.post("/github/dataset")
async def github_dataset_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str = Header(default="push"),
) -> dict[str, Any]:
    """Receive GitHub push webhook for mirrored/owned dataset repos."""
    raw_body = await request.body()
    if not verify_github_signature(
        raw_body, x_hub_signature_256, settings.github_webhook_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid GitHub webhook signature")

    if x_github_event != "push":
        return {"status": "ignored", "reason": f"event={x_github_event}"}

    payload = await request.json()
    head_commit = payload.get("head_commit") or {}
    author = head_commit.get("author") or {}
    author_name = author.get("name", payload.get("pusher", {}).get("name", ""))
    author_email = author.get("email", "")

    if not is_human_author(author_name, author_email):
        return {
            "status": "skipped",
            "reason": "commit authored by bot",
            "author": author_name,
        }

    changed_files: list[str] = []
    for commit in payload.get("commits", []):
        changed_files.extend(commit.get("added", []))
        changed_files.extend(commit.get("modified", []))

    repo_name = payload.get("repository", {}).get("full_name")
    branch = payload.get("ref", "").replace("refs/heads/", "") or "main"
    background_tasks.add_task(_run_payloads_sync_and_train, repo_name, branch)
    return {
        "status": "queued_for_training",
        "repo": repo_name,
        "branch": branch,
        "author": author_name,
        "changed_files_count": len(set(changed_files)),
    }


@router.post("/datasets/poll")
async def poll_upstream_dataset(
    background_tasks: BackgroundTasks,
    repo: str | None = None,
) -> dict[str, Any]:
    """Poll an upstream GitHub dataset repo for new human-authored commits."""
    target_repo = repo or settings.payloads_repo
    result = await check_and_mark_repo_update(target_repo)
    if result["should_train"]:
        background_tasks.add_task(_run_payloads_sync_and_train, target_repo)
    return result
