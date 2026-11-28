from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from backend.app.core.config import settings

BOT_AUTHOR_MARKERS = ("[bot]", "dependabot", "github-actions", "renovate")


@dataclass
class CommitInfo:
    sha: str
    author_name: str
    author_email: str
    message: str
    is_human: bool


def verify_github_signature(payload_body: bytes, signature_header: str | None, secret: str) -> bool:
    """Verify GitHub X-Hub-Signature-256 HMAC header."""
    if not secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), payload_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def is_human_author(author_name: str, author_email: str = "") -> bool:
    """Return True if the commit author appears to be a real human rather than a bot."""
    combined = f"{author_name} {author_email}".lower()
    return not any(marker in combined for marker in BOT_AUTHOR_MARKERS)


def load_sync_state(state_file: Path) -> dict[str, Any]:
    if not state_file.exists():
        return {}
    try:
        return json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_sync_state(state_file: Path, state: dict[str, Any]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")


def normalize_repo_name(raw: str) -> str:
    """Normalize a GitHub URL or owner/repo string into 'owner/repo'."""
    cleaned = raw.strip().rstrip("/")
    if "github.com/" in cleaned:
        cleaned = cleaned.split("github.com/", 1)[1]
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    parts = [p for p in cleaned.split("/") if p]
    return "/".join(parts[:2]) if len(parts) >= 2 else cleaned


async def fetch_latest_commit(repo_full_name: str, github_token: str = "") -> CommitInfo:
    """Fetch the latest commit metadata from GitHub REST API."""
    repo_full_name = normalize_repo_name(repo_full_name)
    url = f"https://api.github.com/repos/{repo_full_name}/commits"
    headers = {"Accept": "application/vnd.github+json"}
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(url, params={"per_page": 1}, headers=headers)
        resp.raise_for_status()
        commits = resp.json()

    if not commits:
        raise ValueError(f"No commits found for {repo_full_name}")

    top = commits[0]
    commit_author = top.get("commit", {}).get("author", {})
    author_name = commit_author.get("name", "")
    author_email = commit_author.get("email", "")
    return CommitInfo(
        sha=top["sha"],
        author_name=author_name,
        author_email=author_email,
        message=top.get("commit", {}).get("message", "").splitlines()[0],
        is_human=is_human_author(author_name, author_email),
    )


async def check_and_mark_repo_update(
    repo_full_name: str,
    state_file: Path | None = None,
) -> dict[str, Any]:
    """Check if an upstream GitHub dataset repo has a new human-authored commit."""
    repo_full_name = normalize_repo_name(repo_full_name)
    state_path = state_file or (settings.data_dir / "sync_state.json")
    state = load_sync_state(state_path)
    commit = await fetch_latest_commit(repo_full_name, settings.github_token)

    prev_sha = state.get(repo_full_name, {}).get("last_sha")
    has_new_commit = commit.sha != prev_sha
    should_train = has_new_commit and commit.is_human

    if should_train:
        state[repo_full_name] = {
            "last_sha": commit.sha,
            "author": commit.author_name,
            "message": commit.message,
            "synced_at": datetime.now(timezone.utc).isoformat(),
        }
        save_sync_state(state_path, state)

    return {
        "repo": repo_full_name,
        "sha": commit.sha,
        "author": commit.author_name,
        "is_human": commit.is_human,
        "has_new_commit": has_new_commit,
        "should_train": should_train,
    }
