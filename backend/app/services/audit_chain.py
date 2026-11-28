from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_record_hash(record: dict[str, Any], prev_hash: str) -> str:
    payload = {
        "timestamp": record["timestamp"],
        "user": record["user"],
        "role": record["role"],
        "action": record["action"],
        "project": record["project"],
        "result": record["result"],
        "details": record.get("details", {}),
        "prev_hash": prev_hash,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return _sha256(canonical)


def compute_merkle_root(hashes: list[str]) -> str:
    """Compute binary SHA-256 Merkle root from a list of hex hashes."""
    if not hashes:
        return GENESIS_HASH
    level = list(hashes)
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        next_level: list[str] = []
        for i in range(0, len(level), 2):
            next_level.append(_sha256(level[i] + level[i + 1]))
        level = next_level
    return level[0]


def load_audit_store(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"logs": [], "anchors": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"logs": [], "anchors": []}


def save_audit_store(path: Path, store: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, indent=2), encoding="utf-8")


def append_audit_log(
    path: Path,
    user: str,
    role: str,
    action: str,
    project: str,
    result: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    store = load_audit_store(path)
    logs = store["logs"]
    prev_hash = logs[-1]["record_hash"] if logs else GENESIS_HASH

    record: dict[str, Any] = {
        "index": len(logs),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "user": user,
        "role": role,
        "action": action,
        "project": project,
        "result": result,
        "details": details or {},
        "prev_hash": prev_hash,
    }
    record["record_hash"] = compute_record_hash(record, prev_hash)
    logs.append(record)
    save_audit_store(path, store)
    return record


def anchor_merkle_batch(path: Path, network: str = "sepolia-testnet") -> dict[str, Any]:
    store = load_audit_store(path)
    hashes = [r["record_hash"] for r in store["logs"]]
    root = compute_merkle_root(hashes)
    anchor = {
        "merkle_root": root,
        "record_count": len(hashes),
        "network": network,
        "anchored_at": datetime.now(timezone.utc).isoformat(),
    }
    store["anchors"].append(anchor)
    save_audit_store(path, store)
    return anchor


def verify_audit_chain(path: Path) -> dict[str, Any]:
    """Recompute all SHA-256 hash links and Merkle root to detect any tampering."""
    store = load_audit_store(path)
    logs = store["logs"]
    tampered_indices: list[int] = []
    expected_prev = GENESIS_HASH

    for idx, rec in enumerate(logs):
        if rec.get("prev_hash") != expected_prev:
            tampered_indices.append(idx)
        recomputed = compute_record_hash(rec, rec.get("prev_hash", ""))
        if rec.get("record_hash") != recomputed:
            if idx not in tampered_indices:
                tampered_indices.append(idx)
        expected_prev = rec.get("record_hash", "")

    current_root = compute_merkle_root([r.get("record_hash", "") for r in logs])
    latest_anchor = store["anchors"][-1] if store["anchors"] else None
    anchor_matches = (
        True
        if not latest_anchor
        else (latest_anchor["merkle_root"] == current_root and latest_anchor["record_count"] == len(logs))
    )

    return {
        "valid": len(tampered_indices) == 0 and anchor_matches,
        "total_records": len(logs),
        "tampered_indices": tampered_indices,
        "current_merkle_root": current_root,
        "latest_anchor": latest_anchor,
        "anchor_matches": anchor_matches,
    }
