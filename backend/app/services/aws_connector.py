from __future__ import annotations

from typing import Any


def generate_iam_role_cloudformation(
    chainstate_aws_account_id: str = "123456789012",
    external_id: str = "chainstate-external-id",
    permission_level: str = "deploy",
) -> str:
    """Generate a least-privilege CloudFormation template for ChainState STS AssumeRole."""
    if permission_level not in {"read_only", "deploy"}:
        raise ValueError("permission_level must be 'read_only' or 'deploy'")

    managed_policy = (
        "arn:aws:iam::aws:policy/ReadOnlyAccess"
        if permission_level == "read_only"
        else "arn:aws:iam::aws:policy/PowerUserAccess"
    )

    return f"""AWSTemplateFormatVersion: '2010-09-09'
Description: ChainState Least-Privilege Cross-Account Role ({permission_level})
Parameters:
  ExternalId:
    Type: String
    Default: "{external_id}"
Resources:
  ChainStateRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: ChainState-{permission_level}-Role
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              AWS: arn:aws:iam::{chainstate_aws_account_id}:root
            Action: sts:AssumeRole
            Condition:
              StringEquals:
                sts:ExternalId: !Ref ExternalId
      ManagedPolicyArns:
        - {managed_policy}
Outputs:
  RoleArn:
    Value: !GetAtt ChainStateRole.Arn
"""


def assume_client_role(role_arn: str, external_id: str, region: str = "us-east-1") -> dict[str, Any]:
    """Assume a client IAM role via AWS STS with ExternalId (short-lived credentials)."""
    if ":root" in role_arn:
        raise ValueError("Root credentials/roles are rejected for security.")
    try:
        import boto3  # type: ignore
    except ImportError as exc:
        raise RuntimeError("boto3 is not installed. Install boto3 to call AWS STS.") from exc

    sts = boto3.client("sts", region_name=region)
    resp = sts.assume_role(
        RoleArn=role_arn,
        RoleSessionName="chainstate-session",
        ExternalId=external_id,
        DurationSeconds=3600,
    )
    return resp["Credentials"]
