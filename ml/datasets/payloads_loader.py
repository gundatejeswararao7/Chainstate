from __future__ import annotations

import random
import re
import subprocess
from pathlib import Path
from typing import Iterable

import pandas as pd

CATEGORY_MAP: dict[str, str] = {
    "SQL Injection": "sqli",
    "XSS Injection": "xss",
    "Command Injection": "rce",
    "Directory Traversal": "path_traversal",
    "Server Side Request Forgery": "ssrf",
    "XXE Injection": "xxe",
    "Server Side Template Injection": "ssti",
    "NoSQL Injection": "nosqli",
    "Open Redirect": "open_redirect",
}

CODE_BLOCK_RE = re.compile(r"```(?:[a-zA-Z0-9_-]*)\n(.*?)```", re.DOTALL)


def sync_payloads_repo(
    target_dir: Path,
    repo_url: str = "https://github.com/swisskyrepo/PayloadsAllTheThings.git",
) -> Path:
    """Clone PayloadsAllTheThings (shallow) or pull latest commits if already cloned."""
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    if (target_dir / ".git").exists():
        subprocess.run(
            ["git", "-C", str(target_dir), "pull", "--ff-only"],
            check=True,
            capture_output=True,
            text=True,
        )
    else:
        subprocess.run(
            ["git", "clone", "--depth", "1", repo_url, str(target_dir)],
            check=True,
            capture_output=True,
            text=True,
        )
    return target_dir


def _extract_intruder_lines(category_dir: Path) -> Iterable[str]:
    intruder_dir = category_dir / "Intruder"
    if not intruder_dir.exists():
        return []
    lines: list[str] = []
    for txt_file in intruder_dir.rglob("*.txt"):
        try:
            content = txt_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if line and not line.startswith("#") and 2 <= len(line) <= 1024:
                lines.append(line)
    return lines


def _extract_markdown_payloads(category_dir: Path) -> Iterable[str]:
    lines: list[str] = []
    for md_file in category_dir.rglob("*.md"):
        try:
            content = md_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for block in CODE_BLOCK_RE.findall(content):
            for raw_line in block.splitlines():
                line = raw_line.strip()
                if line and not line.startswith("#") and 3 <= len(line) <= 512:
                    lines.append(line)
    return lines


def extract_payloads_from_repo(
    repo_dir: Path,
    max_per_category: int = 1500,
    seed: int = 42,
) -> pd.DataFrame:
    """Parse attack payloads from PayloadsAllTheThings into a labeled DataFrame."""
    rng = random.Random(seed)
    rows: list[dict[str, object]] = []

    for folder_name, attack_type in CATEGORY_MAP.items():
        cat_dir = repo_dir / folder_name
        if not cat_dir.exists():
            continue

        candidates = list(dict.fromkeys(_extract_intruder_lines(cat_dir)))
        if len(candidates) < 100:
            md_candidates = list(dict.fromkeys(_extract_markdown_payloads(cat_dir)))
            candidates = list(dict.fromkeys(candidates + md_candidates))

        if len(candidates) > max_per_category:
            candidates = rng.sample(candidates, max_per_category)

        for payload in candidates:
            rows.append(
                {
                    "payload": payload,
                    "label": 1,
                    "attack_type": attack_type,
                    "source": "PayloadsAllTheThings",
                }
            )

    return pd.DataFrame(rows)


def generate_benign_samples(count: int = 4000, seed: int = 42) -> pd.DataFrame:
    """Generate realistic normal HTTP request paths, query strings, and JSON bodies."""
    rng = random.Random(seed)
    paths = [
        "/api/v1/users",
        "/api/v1/projects",
        "/api/v1/scans/latest",
        "/dashboard/overview",
        "/auth/login",
        "/products/search",
        "/orders/history",
        "/settings/profile",
        "/docs/getting-started",
        "/health",
    ]
    words = [
        "alice", "bob", "charlie", "chainstate", "security", "cloud", "aws",
        "deployment", "analytics", "report", "invoice", "dashboard", "python",
        "fastapi", "react", "supabase", "status", "active", "pending", "v2",
        "us-east-1", "production", "staging", "2026-11-28", "page", "limit",
    ]
    templates = [
        lambda: f"GET {rng.choice(paths)}?page={rng.randint(1, 50)}&limit={rng.choice([10, 20, 50])}",
        lambda: f"GET {rng.choice(paths)}?q={rng.choice(words)}+{rng.choice(words)}&sort=asc",
        lambda: f"POST {rng.choice(paths)} {{\"username\": \"{rng.choice(words)}{rng.randint(1,999)}\", \"role\": \"developer\"}}",
        lambda: f"GET /users/{rng.randint(1000, 99999)}/profile?tab=activity",
        lambda: f"PUT /api/v1/projects/{rng.randint(1, 500)} {{\"name\": \"{rng.choice(words)}-app\", \"region\": \"us-east-1\"}}",
        lambda: f"GET /search?category={rng.choice(words)}&year=2026&format=json",
        lambda: f"email={rng.choice(words)}.{rng.randint(1,99)}@example.com&plan=pro",
        lambda: f"Authorization=Bearer+eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9&project={rng.choice(words)}",
    ]

    samples: list[dict[str, object]] = []
    seen: set[str] = set()
    attempts = 0
    while len(samples) < count and attempts < count * 5:
        attempts += 1
        text = rng.choice(templates)()
        if text not in seen:
            seen.add(text)
            samples.append(
                {
                    "payload": text,
                    "label": 0,
                    "attack_type": "benign",
                    "source": "synthetic_benign",
                }
            )

    return pd.DataFrame(samples)


def build_waf_dataset(
    raw_repo_dir: Path,
    output_csv: Path,
    clone_if_missing: bool = True,
    max_per_category: int = 1500,
    seed: int = 42,
) -> pd.DataFrame:
    """Build combined attack + benign dataset CSV for WAF AutoML training."""
    if clone_if_missing or not (raw_repo_dir / ".git").exists():
        sync_payloads_repo(raw_repo_dir)

    attack_df = extract_payloads_from_repo(
        raw_repo_dir, max_per_category=max_per_category, seed=seed
    )
    if attack_df.empty:
        raise RuntimeError(f"No payloads extracted from {raw_repo_dir}")

    benign_df = generate_benign_samples(count=len(attack_df), seed=seed)
    combined = (
        pd.concat([attack_df, benign_df], ignore_index=True)
        .sample(frac=1.0, random_state=seed)
        .reset_index(drop=True)
    )
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(output_csv, index=False)
    return combined
