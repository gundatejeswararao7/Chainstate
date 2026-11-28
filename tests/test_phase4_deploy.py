from __future__ import annotations

import asyncio

import pytest

from backend.app.api.deploy import (
    ApproveDeployRequest,
    PlanRequest,
    approve_and_deploy,
    create_deploy_plan,
    rollback_deployment,
)
from backend.app.services.aws_connector import assume_client_role, generate_iam_role_cloudformation


def test_cloudformation_and_root_rejection() -> None:
    cfn = generate_iam_role_cloudformation(external_id="ext-123", permission_level="read_only")
    assert "AWS::IAM::Role" in cfn
    assert "ReadOnlyAccess" in cfn

    with pytest.raises(ValueError):
        assume_client_role("arn:aws:iam::123456789012:root", "ext-123")


def test_deploy_plan_approval_and_rollback() -> None:
    skipped = asyncio.run(create_deploy_plan(PlanRequest(deploy_to_aws=False)))
    assert skipped["status"] == "skipped"

    plan = asyncio.run(
        create_deploy_plan(
            PlanRequest(
                project_name="DemoApp",
                deploy_to_aws=True,
                description="2 EC2 instances, PostgreSQL RDS, load balancer",
            )
        )
    )
    assert plan["status"] == "awaiting_approval"
    assert "terraform_hcl" in plan
    assert plan["estimated_monthly_usd"] > 0

    approved = approve_and_deploy(
        ApproveDeployRequest(plan_id=plan["id"], approved=True, dry_run=True)
    )
    assert approved["status"] == "deployed_dry_run"
    assert approved["connection_report"]["baseline_version"].startswith("v")

    rolled_back = rollback_deployment(plan["id"])
    assert rolled_back["status"] == "rolled_back"
