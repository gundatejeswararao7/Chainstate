from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from backend.app.core.config import settings
from backend.app.services.audit_chain import (
    anchor_merkle_batch,
    append_audit_log,
    load_audit_store,
    verify_audit_chain,
)
from backend.app.services.monitoring import detect_cloud_drift

router = APIRouter(prefix="/api", tags=["monitoring-audit"])

AUDIT_PATH = settings.data_dir / "audit_logs.json"


class DriftCheckRequest(BaseModel):
    project_name: str = "ChainState App"
    baseline_resources: list[dict[str, Any]]
    current_resources: list[dict[str, Any]]


class DriftDecisionRequest(BaseModel):
    project_name: str
    resource: str
    decision: str  # "yes_accept" | "no_revert" | "not_sure"
    user: str = "owner"


class AuditEventRequest(BaseModel):
    user: str = "system"
    role: str = "owner"
    action: str
    project: str
    result: str = "success"
    details: dict[str, Any] = {}


@router.post("/monitoring/check-drift")
def check_drift(req: DriftCheckRequest) -> dict[str, Any]:
    """Compare current cloud config against approved baseline and log to audit chain."""
    drifts = detect_cloud_drift(req.baseline_resources, req.current_resources)
    append_audit_log(
        AUDIT_PATH,
        user="chainstate-monitor",
        role="system",
        action="cloud_drift_scan",
        project=req.project_name,
        result=f"{len(drifts)}_drifts_found",
        details={"drifts": drifts},
    )
    return {"project": req.project_name, "drift_count": len(drifts), "drifts": drifts}


@router.post("/monitoring/drift-decision")
def record_drift_decision(req: DriftDecisionRequest) -> dict[str, Any]:
    """Record client response to 'Was this change made by you?' in the audit chain."""
    record = append_audit_log(
        AUDIT_PATH,
        user=req.user,
        role="owner",
        action="drift_decision",
        project=req.project_name,
        result=req.decision,
        details={"resource": req.resource},
    )
    return {"status": "recorded", "audit_record": record}


@router.post("/audit/log")
def create_audit_event(req: AuditEventRequest) -> dict[str, Any]:
    """Append an immutable SHA-256 hash-chained audit record."""
    return append_audit_log(
        AUDIT_PATH,
        user=req.user,
        role=req.role,
        action=req.action,
        project=req.project,
        result=req.result,
        details=req.details,
    )


@router.get("/audit/logs")
def get_audit_logs() -> dict[str, Any]:
    """Return all audit records and Merkle anchors."""
    return load_audit_store(AUDIT_PATH)


@router.post("/audit/anchor-merkle")
def anchor_audit_merkle(network: str = "sepolia-testnet") -> dict[str, Any]:
    """Batch current audit log hashes into a Merkle root and anchor it."""
    return anchor_merkle_batch(AUDIT_PATH, network=network)


@router.get("/audit/verify")
def verify_integrity() -> dict[str, Any]:
    """Recompute SHA-256 hash chain and Merkle root to verify log integrity."""
    return verify_audit_chain(AUDIT_PATH)
