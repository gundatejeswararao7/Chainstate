from __future__ import annotations

from typing import Any

import httpx
import pandas as pd

from backend.app.core.config import settings
from backend.app.services.dataset_sync import normalize_repo_name
from ml.datasets.payloads_loader import generate_benign_samples


async def stream_github_dataset(
    repo_full_name: str,
    branch: str = "main",
    max_files: int = 80,
) -> pd.DataFrame:
    """Fetch dataset files directly from GitHub REST API in memory (no git clone to disk)."""
    repo_full_name = normalize_repo_name(repo_full_name)
    headers = {"Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"

    async with httpx.AsyncClient(timeout=20.0) as client:
        print(f"[GitHub API] Connecting to https://api.github.com/repos/{repo_full_name} ...")
        tree_url = f"https://api.github.com/repos/{repo_full_name}/git/trees/{branch}"
        resp = await client.get(tree_url, params={"recursive": "1"}, headers=headers)
        if resp.status_code == 404 and branch == "main":
            tree_url = f"https://api.github.com/repos/{repo_full_name}/git/trees/master"
            resp = await client.get(tree_url, params={"recursive": "1"}, headers=headers)
        resp.raise_for_status()
        print(f"[GitHub API] Connected! Streaming files from {repo_full_name} (no local clone)...")
        tree = resp.json().get("tree", [])

        target_exts = (".json", ".yaml", ".yml", ".txt", ".md", ".csv")
        files = [
            item["path"]
            for item in tree
            if item.get("type") == "blob"
            and item.get("path", "").lower().endswith(target_exts)
            and not item["path"].lower().endswith("license.md")
        ][:max_files]

        rows: list[dict[str, Any]] = []
        raw_headers = {"Accept": "application/vnd.github.raw+json"}
        if settings.github_token:
            raw_headers["Authorization"] = f"Bearer {settings.github_token}"

        for path in files:
            r = await client.get(
                f"https://api.github.com/repos/{repo_full_name}/contents/{path}",
                headers=raw_headers,
            )
            if r.status_code != 200:
                continue
            for line in r.text.splitlines():
                clean = line.strip()
                if 8 <= len(clean) <= 500 and not clean.startswith("#"):
                    rows.append(
                        {
                            "payload": clean,
                            "label": 1,
                            "attack_type": repo_full_name.split("/")[-1],
                            "source": f"github_stream:{repo_full_name}",
                        }
                    )
                if len(rows) >= 3000:
                    break
            if len(rows) >= 3000:
                break

    if not rows:
        raise RuntimeError(f"No readable dataset lines streamed from {repo_full_name}")

    attack_df = pd.DataFrame(rows).drop_duplicates(subset=["payload"])
    benign_df = generate_benign_samples(count=len(attack_df), seed=42)
    return (
        pd.concat([attack_df, benign_df], ignore_index=True)
        .sample(frac=1.0, random_state=42)
        .reset_index(drop=True)
    )
