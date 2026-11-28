from __future__ import annotations

import io
import re
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from backend.app.services.supabase_storage import (
    download_bytes,
    is_supabase_storage_configured,
    upload_bytes,
)

IAC_RULES: list[tuple[str, re.Pattern[str], str, str]] = [
    (
        "Security group open to entire internet (0.0.0.0/0)",
        re.compile(r'0\.0\.0\.0/0'),
        "high",
        "Restrict cidr_blocks to specific trusted IP ranges or internal VPC CIDRs.",
    ),
    (
        "Unencrypted storage / RDS instance",
        re.compile(r'resource\s+"aws_db_instance"'),
        "medium",
        "Ensure storage_encrypted = true is explicitly set on aws_db_instance.",
    ),
    (
        "Hardcoded secret or AWS key in Terraform",
        re.compile(r'(AKIA[0-9A-Z]{16}|password\s*=\s*"[^"]+")', re.I),
        "critical",
        "Use Terraform variables (var.db_password) or AWS Secrets Manager instead of hardcoded secrets.",
    ),
    (
        "Public S3 ACL",
        re.compile(r'acl\s*=\s*"public-read'),
        "critical",
        "Set acl = \"private\" and enable aws_s3_bucket_public_access_block.",
    ),
]


def train_and_upload_iac_model() -> dict[str, Any]:
    """Train ML model to detect Terraform/IaC misconfigurations and store in Supabase Cloud."""
    bad_samples = [
        'resource "aws_security_group" "sg" { ingress { cidr_blocks = ["0.0.0.0/0"] from_port = 22 } }',
        'resource "aws_security_group_rule" "rdp" { cidr_blocks = ["0.0.0.0/0"] from_port = 3389 }',
        'resource "aws_s3_bucket" "b" { acl = "public-read-write" }',
        'resource "aws_db_instance" "db" { password = "admin12345" publicly_accessible = true }',
        'provider "aws" { access_key = "AKIA1234567890ABCDEF" }',
        'resource "aws_instance" "web" { metadata_options { http_tokens = "optional" } }',
    ] * 30
    good_samples = [
        'resource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" tags = { managed_by = "chainstate" } }',
        'resource "aws_security_group" "sg" { ingress { cidr_blocks = ["10.0.0.0/16"] from_port = 443 } }',
        'resource "aws_s3_bucket_public_access_block" "b" { block_public_acls = true block_public_policy = true }',
        'resource "aws_db_instance" "db" { storage_encrypted = true publicly_accessible = false }',
        'resource "aws_instance" "web" { metadata_options { http_tokens = "required" } tags = { managed_by = "chainstate" } }',
        'data "aws_vpc" "existing" { id = "vpc-12345" }',
    ] * 30

    X = bad_samples + good_samples
    y = np.array([1] * len(bad_samples) + [0] * len(good_samples))
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    candidates = [
        ("Logistic Regression", Pipeline([("tfidf", TfidfVectorizer(ngram_range=(1, 2))), ("clf", LogisticRegression(max_iter=300))])),
        ("Random Forest", Pipeline([("tfidf", TfidfVectorizer(ngram_range=(1, 2))), ("clf", RandomForestClassifier(n_estimators=80, random_state=42))])),
    ]
    best_name, best_pipe, best_f1 = "", None, -1.0
    for name, pipe in candidates:
        pipe.fit(X_tr, y_tr)
        f1 = float(f1_score(y_te, pipe.predict(X_te)))
        if f1 > best_f1:
            best_name, best_pipe, best_f1 = name, pipe, f1

    if is_supabase_storage_configured():
        buf = io.BytesIO()
        joblib.dump(best_pipe, buf)
        upload_bytes("iac_scanner_model.joblib", buf.getvalue())

    return {"winner": best_name, "f1": round(best_f1, 4), "samples": len(X)}


def audit_terraform_code(hcl: str) -> dict[str, Any]:
    """Check Terraform HCL for syntax errors, misconfigurations, and ML risk score."""
    issues: list[dict[str, str]] = []

    if hcl.count("{") != hcl.count("}"):
        issues.append(
            {
                "issue": "Terraform syntax error: unbalanced braces '{' and '}'",
                "severity": "critical",
                "fix": "Ensure every resource/provider block has matching opening and closing braces.",
            }
        )

    for title, pattern, sev, fix in IAC_RULES:
        if pattern.search(hcl):
            if title.startswith("Unencrypted") and "storage_encrypted = true" in hcl:
                continue
            issues.append({"issue": title, "severity": sev, "fix": fix})

    ml_risk = 0.0
    ml_model = "Not Loaded"
    raw = download_bytes("iac_scanner_model.joblib")
    if raw:
        try:
            pipe = joblib.load(io.BytesIO(raw))
            ml_risk = round(float(pipe.predict_proba([hcl])[0, 1]), 4)
            ml_model = type(pipe.named_steps["clf"]).__name__
        except Exception:
            pass

    return {
        "valid_syntax": hcl.count("{") == hcl.count("}"),
        "issues_count": len(issues),
        "issues": issues,
        "ml_misconfig_probability": ml_risk,
        "ml_model_used": ml_model,
    }
