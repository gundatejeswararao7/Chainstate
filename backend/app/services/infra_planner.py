from __future__ import annotations

import io
import json
from typing import Any

import httpx
import joblib
import numpy as np

from backend.app.core.config import settings
from backend.app.services.supabase_storage import download_bytes
from ml.automl.iac_model import audit_terraform_code


def _heuristic_plan(
    description: str,
    app_type: str = "web_api",
    region: str = "us-east-1",
) -> dict[str, Any]:
    text = description.lower()
    ec2_count = 2 if ("2 ec2" in text or "auto scaling" in text or "load balancer" in text) else 1
    use_rds = any(k in text for k in ("postgres", "mysql", "rds", "database", "db")) or app_type == "web_api"
    use_alb = any(k in text for k in ("alb", "load balancer", "auto scaling", "https")) or ec2_count > 1
    use_redis = "redis" in text or "cache" in text

    resources: list[dict[str, Any]] = [
        {"type": "aws_vpc", "name": "chainstate-vpc", "cidr": "10.0.0.0/16", "monthly_usd": 0},
        {"type": "aws_security_group", "name": "chainstate-app-sg", "ports": [443, 80], "monthly_usd": 0},
        {"type": "aws_wafv2_web_acl", "name": "chainstate-waf", "mode": "ML-WAF + AWS WAF", "monthly_usd": 10},
        {"type": "aws_instance", "name": "chainstate-app", "count": ec2_count, "instance_type": "t3.small", "monthly_usd": 15 * ec2_count},
    ]
    if use_alb:
        resources.append({"type": "aws_lb", "name": "chainstate-alb", "scheme": "internet-facing", "monthly_usd": 18})
    if use_rds:
        resources.append({"type": "aws_db_instance", "name": "chainstate-postgres", "engine": "postgres", "instance_class": "db.t3.micro", "monthly_usd": 15})
    if use_redis:
        resources.append({"type": "aws_elasticache_cluster", "name": "chainstate-redis", "engine": "redis", "monthly_usd": 13})

    for r in resources:
        r["tags"] = {"managed-by": "chainstate"}

    total_cost = sum(r["monthly_usd"] for r in resources)
    return {
        "region": region,
        "mode": "described" if description.strip() else "ai_designed",
        "resources": resources,
        "estimated_monthly_usd": total_cost,
        "connections": [
            "Internet -> AWS WAF -> ALB -> EC2 App Instances (Private/App SG)",
            "EC2 App Instances -> RDS PostgreSQL (Port 5432, SG-restricted)" if use_rds else "EC2 App Instances (Stateless)",
        ],
        "rollback_steps": [
            "Delete ALB/EC2/RDS resources tagged managed-by=chainstate in reverse dependency order.",
            "Restore previous baseline snapshot if modifying an existing stack.",
        ],
    }


async def generate_infra_plan(
    description: str,
    app_type: str = "web_api",
    region: str = "us-east-1",
    existing_cloud_setup: bool = False,
    existing_resource_id: str = "",
) -> dict[str, Any]:
    """Design new AWS infra OR generate an incremental update plan for existing cloud setup."""
    plan = _heuristic_plan(description, app_type=app_type, region=region)
    if existing_cloud_setup:
        plan["mode"] = "update_existing_cloud"
        # Do not recreate VPC if the user's app is already set up in AWS
        plan["resources"] = [r for r in plan["resources"] if r["type"] != "aws_vpc"]
        plan["existing_resource_id"] = existing_resource_id or "existing-vpc"
        plan["connections"].insert(
            0,
            f"Updating existing cloud setup ({plan['existing_resource_id']}) — no new VPC created.",
        )

    if settings.gemini_api_key and description.strip():
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
            prompt = (
                "Summarize in 2 concise sentences the AWS security & networking best practices "
                f"for this deployment request in {region}: {description}"
            )
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    url,
                    params={"key": settings.gemini_api_key},
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                )
            if resp.status_code == 200:
                candidates = resp.json().get("candidates", [])
                if candidates:
                    plan["ai_architect_notes"] = (
                        candidates[0]["content"]["parts"][0]["text"].strip()
                    )
        except Exception:
            pass

    plan["terraform_hcl"] = export_plan_to_terraform(plan)
    plan["terraform_audit"] = audit_terraform_code(plan["terraform_hcl"])
    # Query AutoML Infra Recommender from Supabase Storage
    raw_model = download_bytes("infra_recommender.joblib")
    if raw_model:
        try:
            model = joblib.load(io.BytesIO(raw_model))
            traffic_lvl = 3 if len(plan["resources"]) >= 5 else 2
            has_db = int(any(r["type"] == "aws_db_instance" for r in plan["resources"]))
            needs_ha = int(any(r["type"] == "aws_lb" for r in plan["resources"]))
            tier = int(model.predict(np.array([[traffic_lvl, has_db, needs_ha, 2]]))[0])
            tier_names = {0: "Single EC2", 1: "EC2 + RDS", 2: "ALB + AutoScale + RDS + WAF"}
            plan["ml_recommended_tier"] = tier_names.get(tier, "Custom")
            plan["ml_model_used"] = type(model).__name__
        except Exception:
            pass
    plan["aws_console_steps"] = [
        f"1. Open AWS Console -> VPC (Region: {region}) -> Create VPC (CIDR 10.0.0.0/16) with tag managed-by=chainstate.",
        "2. Open EC2 -> Security Groups -> Create 'chainstate-app-sg' allowing HTTPS (443) and HTTP (80).",
        "3. Open EC2 -> Instances -> Launch Instance (t3.small) in the VPC, attach 'chainstate-app-sg', and clone your GitHub repo in User Data.",
        "4. Open RDS -> Create PostgreSQL (db.t3.micro) in private subnets, allowing port 5432 only from 'chainstate-app-sg'." if any(r["type"] == "aws_db_instance" for r in plan["resources"]) else "4. (Optional) Configure S3/CloudWatch logs for stateless app.",
        "5. Open AWS WAF & Shield -> Create Web ACL ('chainstate-waf') and associate it with your ALB/API.",
    ]
    return plan


def export_plan_to_terraform(plan: dict[str, Any]) -> str:
    """Export an approved ChainState infrastructure plan as Terraform HCL."""
    region = plan.get("region", "us-east-1")
    is_update = plan.get("mode") == "update_existing_cloud"
    existing_id = plan.get("existing_resource_id", "vpc-existing")
    lines = [f'provider "aws" {{\n  region = "{region}"\n}}\n']
    if is_update:
        lines.append(
            f'data "aws_vpc" "existing_vpc" {{\n  id = "{existing_id}"\n}}\n'
        )
    else:
        lines.append(
            'resource "aws_vpc" "chainstate_vpc" {\n  cidr_block = "10.0.0.0/16"\n  tags = { managed_by = "chainstate" }\n}\n'
        )
    for r in plan.get("resources", []):
        if r["type"] == "aws_instance":
            lines.append(
                f'resource "aws_instance" "chainstate_app" {{\n'
                f'  count         = {r.get("count", 1)}\n'
                f'  ami           = "ami-0c02fb55956c7d316"\n'
                f'  instance_type = "{r.get("instance_type", "t3.small")}"\n'
                f'  tags          = {{ managed_by = "chainstate" }}\n'
                f'}}\n'
            )
        elif r["type"] == "aws_db_instance":
            lines.append(
                'resource "aws_db_instance" "chainstate_db" {\n'
                '  allocated_storage   = 20\n'
                '  engine              = "postgres"\n'
                '  instance_class      = "db.t3.micro"\n'
                '  storage_encrypted   = true\n'
                '  skip_final_snapshot = true\n'
                '  tags                = { managed_by = "chainstate" }\n'
                '}\n'
            )
    return "\n".join(lines)
