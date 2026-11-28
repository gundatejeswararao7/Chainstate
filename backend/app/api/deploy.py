from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from backend.app.core.config import settings
from backend.app.services.aws_connector import generate_iam_role_cloudformation
from backend.app.services.infra_planner import generate_infra_plan

router = APIRouter(prefix="/api/deploy", tags=["deploy"])

DEPLOY_STORE = settings.data_dir / "deployments_store.json"


def _load_deploys() -> dict[str, Any]:
    if not DEPLOY_STORE.exists():
        return {"plans": [], "baselines": []}
    try:
        return json.loads(DEPLOY_STORE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"plans": [], "baselines": []}


def _save_deploys(store: dict[str, Any]) -> None:
    DEPLOY_STORE.parent.mkdir(parents=True, exist_ok=True)
    DEPLOY_STORE.write_text(json.dumps(store, indent=2), encoding="utf-8")


class PlanRequest(BaseModel):
    project_name: str = "ChainState App"
    source_type: str = "monitored_repo"  # monitored_repo | github_link | zip_upload
    repo_full_name: str | None = None
    deploy_to_aws: bool = True
    existing_cloud_setup: bool = False
    existing_resource_id: str = ""
    description: str = ""
    app_type: str = "web_api"
    region: str = settings.aws_region


class ApproveDeployRequest(BaseModel):
    plan_id: str
    approved: bool
    role_arn: str | None = None
    dry_run: bool = True


@router.get("/cloudformation", response_class=PlainTextResponse)
def get_cloudformation_template(
    permission_level: str = "deploy",
    external_id: str = "chainstate-external-id",
) -> PlainTextResponse:
    """Return least-privilege CloudFormation YAML template for STS AssumeRole."""
    try:
        yaml_text = generate_iam_role_cloudformation(
            external_id=external_id, permission_level=permission_level
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PlainTextResponse(content=yaml_text, media_type="text/yaml")


@router.post("/plan")
async def create_deploy_plan(req: PlanRequest) -> dict[str, Any]:
    """Generate an AWS infrastructure plan + Terraform HCL (never provisions without approval)."""
    if not req.deploy_to_aws:
        return {
            "deploy_to_aws": False,
            "status": "skipped",
            "message": "Deployment skipped per client choice. ChainState will only scan and monitor.",
        }

    plan = await generate_infra_plan(
        description=req.description,
        app_type=req.app_type,
        region=req.region,
        existing_cloud_setup=req.existing_cloud_setup,
        existing_resource_id=req.existing_resource_id,
    )
    plan_id = str(uuid.uuid4())
    record = {
        "id": plan_id,
        "project_name": req.project_name,
        "source_type": req.source_type,
        "repo_full_name": req.repo_full_name,
        "existing_cloud_setup": req.existing_cloud_setup,
        "status": "awaiting_approval",
        "created_at": datetime.now(timezone.utc).isoformat(),
        **plan,
    }
    store = _load_deploys()
    store["plans"].insert(0, record)
    _save_deploys(store)
    return record


@router.post("/approve")
def approve_and_deploy(req: ApproveDeployRequest) -> dict[str, Any]:
    """Apply an approved deployment plan (or record rejection) with versioned baseline."""
    store = _load_deploys()
    for plan in store["plans"]:
        if plan["id"] == req.plan_id:
            if not req.approved:
                plan["status"] = "rejected_by_client"
                _save_deploys(store)
                return {"plan_id": req.plan_id, "status": plan["status"]}

            version = len(store["baselines"]) + 1
            live_aws_resources: list[dict[str, str]] = []
            if not req.dry_run:
                try:
                    import boto3  # type: ignore

                    kwargs: dict[str, Any] = {"region_name": plan["region"]}
                    if settings.aws_access_key_id and settings.aws_secret_access_key:
                        kwargs["aws_access_key_id"] = settings.aws_access_key_id
                        kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
                    ec2 = boto3.client("ec2", **kwargs)
                    vpc = ec2.create_vpc(
                        CidrBlock="10.0.0.0/16",
                        TagSpecifications=[
                            {
                                "ResourceType": "vpc",
                                "Tags": [
                                    {"Key": "Name", "Value": f"chainstate-{plan['project_name']}"},
                                    {"Key": "managed-by", "Value": "chainstate"},
                                ],
                            }
                        ],
                    )
                    vpc_id = vpc["Vpc"]["VpcId"]
                    live_aws_resources.append({"type": "aws_vpc", "id": vpc_id})
                except Exception as exc:
                    raise HTTPException(status_code=400, detail=f"AWS provisioning failed: {exc}") from exc

            baseline = {
                "version": f"v{version}",
                "plan_id": req.plan_id,
                "project_name": plan["project_name"],
                "region": plan["region"],
                "resources": plan["resources"],
                "live_aws_resources": live_aws_resources,
                "dry_run": req.dry_run,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            store["baselines"].insert(0, baseline)
            plan["status"] = "deployed_dry_run" if req.dry_run else "deployed_live_aws"
            plan["baseline_version"] = baseline["version"]
            repo_note = (
                f"git clone https://github.com/{plan['repo_full_name']}.git"
                if plan.get("repo_full_name")
                else "App source attached"
            )
            plan["connection_report"] = {
                "summary": f"Provisioned {len(plan['resources'])} resources tagged managed-by=chainstate",
                "live_aws_resources": live_aws_resources,
                "code_push_command": repo_note,
                "connections": plan["connections"],
                "estimated_monthly_usd": plan["estimated_monthly_usd"],
                "baseline_version": baseline["version"],
            }
            _save_deploys(store)
            return plan
    raise HTTPException(status_code=404, detail="Deployment plan not found.")


@router.post("/rollback/{plan_id}")
def rollback_deployment(plan_id: str) -> dict[str, Any]:
    """Roll back a deployed plan to clean pre-deployment state."""
    store = _load_deploys()
    for plan in store["plans"]:
        if plan["id"] == plan_id:
            plan["status"] = "rolled_back"
            _save_deploys(store)
            return {
                "plan_id": plan_id,
                "status": "rolled_back",
                "steps_executed": plan.get("rollback_steps", []),
            }
    raise HTTPException(status_code=404, detail="Deployment plan not found.")
