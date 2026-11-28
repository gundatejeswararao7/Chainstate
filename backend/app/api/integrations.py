from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend.app.services.integrations import get_all_integrations_status

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


@router.get("/status")
async def integrations_status() -> dict[str, Any]:
    """Check live configuration & connectivity for GitHub, Supabase, Gemini, AWS, and WAF."""
    return await get_all_integrations_status()
