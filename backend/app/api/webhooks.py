from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from backend.app.core.config import settings
from backend.app.services.dataset_sync import (
    check_and_mark_repo_update,
    is_human_author,
    verify_github_signature,
)
from ml.datasets.payloads_loader import build_waf_dataset

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


def _run_payloads_sync_and_train() -> None:
    """Sync PayloadsAllTheThings and rebuild the WAF dataset."""
    raw_dir = settings.data_dir / "raw" / "PayloadsAllTheThings"
    out_csv = settings.data_dir / "processed" / "waf_dataset.csv"
    build_waf_dataset(raw_dir, out_csv, clone_if_missing=True)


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

    background_tasks.add_task(_run_payloads_sync_and_train)
    return {
        "status": "queued",
        "repo": payload.get("repository", {}).get("full_name"),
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
        background_tasks.add_task(_run_payloads_sync_and_train)
    return result
