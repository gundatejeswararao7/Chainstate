from __future__ import annotations

from typing import Any

import httpx

from backend.app.core.config import settings
from backend.app.services.supabase_storage import download_bytes, is_supabase_storage_configured


async def check_github_status() -> dict[str, Any]:
    if not settings.github_token:
        return {"configured": False, "connected": False, "detail": "GITHUB_TOKEN not set"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.github.com/user",
                headers={
                    "Authorization": f"Bearer {settings.github_token}",
                    "Accept": "application/vnd.github+json",
                },
            )
        if resp.status_code == 200:
            return {"configured": True, "connected": True, "user": resp.json().get("login")}
        return {"configured": True, "connected": False, "detail": f"HTTP {resp.status_code}"}
    except httpx.HTTPError as exc:
        return {"configured": True, "connected": False, "detail": str(exc)}


async def check_supabase_status() -> dict[str, Any]:
    if not settings.supabase_url or not settings.supabase_anon_key:
        return {"configured": False, "connected": False, "detail": "SUPABASE_URL or key not set"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{settings.supabase_url.rstrip('/')}/rest/v1/",
                headers={"apikey": settings.supabase_anon_key},
            )
        return {
            "configured": True,
            "connected": resp.status_code < 500,
            "status_code": resp.status_code,
        }
    except httpx.HTTPError as exc:
        return {"configured": True, "connected": False, "detail": str(exc)}


async def check_gemini_status() -> dict[str, Any]:
    if not settings.gemini_api_key:
        return {"configured": False, "connected": False, "detail": "GEMINI_API_KEY not set"}
    try:
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, params={"key": settings.gemini_api_key})
        return {
            "configured": True,
            "connected": resp.status_code == 200,
            "status_code": resp.status_code,
        }
    except httpx.HTTPError as exc:
        return {"configured": True, "connected": False, "detail": str(exc)}


def check_aws_status() -> dict[str, Any]:
    try:
        import boto3  # type: ignore
    except ImportError:
        return {
            "configured": bool(settings.aws_external_id),
            "connected": False,
            "detail": "boto3 not installed yet (Phase 4)",
        }
    try:
        kwargs: dict[str, Any] = {"region_name": settings.aws_region}
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            kwargs["aws_access_key_id"] = settings.aws_access_key_id
            kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
        sts = boto3.client("sts", **kwargs)
        ident = sts.get_caller_identity()
        return {
            "configured": True,
            "connected": True,
            "account": ident.get("Account"),
            "region": settings.aws_region,
        }
    except Exception as exc:
        return {"configured": False, "connected": False, "detail": str(exc)}


async def get_all_integrations_status() -> dict[str, Any]:
    local_ready = (settings.models_dir / "waf_model_bundle.joblib").exists()
    cloud_ready = is_supabase_storage_configured() and download_bytes("waf_automl_summary.json") is not None
    return {
        "github": await check_github_status(),
        "supabase": await check_supabase_status(),
        "gemini": await check_gemini_status(),
        "aws": check_aws_status(),
        "waf_model_ready": local_ready or cloud_ready,
    }
