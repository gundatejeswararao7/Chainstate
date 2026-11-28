from __future__ import annotations

import httpx

from backend.app.core.config import settings

DEFAULT_BUCKET = "chainstate-models"


def _headers() -> dict[str, str]:
    key = settings.supabase_service_role_key or settings.supabase_anon_key
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
    }


def is_supabase_storage_configured() -> bool:
    return bool(settings.supabase_url and (settings.supabase_service_role_key or settings.supabase_anon_key))


def ensure_bucket(bucket: str = DEFAULT_BUCKET) -> None:
    if not is_supabase_storage_configured():
        return
    base = f"{settings.supabase_url.rstrip('/')}/storage/v1/bucket"
    with httpx.Client(timeout=15.0) as client:
        check = client.get(f"{base}/{bucket}", headers=_headers())
        if check.status_code == 200:
            return
        resp = client.post(
            base,
            headers={**_headers(), "Content-Type": "application/json"},
            json={"id": bucket, "name": bucket, "public": False},
        )
        if resp.status_code not in (200, 201, 409) and "already exists" not in resp.text.lower():
            resp.raise_for_status()


def upload_bytes(object_name: str, data: bytes, content_type: str = "application/octet-stream", bucket: str = DEFAULT_BUCKET) -> str:
    ensure_bucket(bucket)
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{bucket}/{object_name}"
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(
            url,
            headers={
                **_headers(),
                "Content-Type": content_type,
                "x-upsert": "true",
            },
            content=data,
        )
        resp.raise_for_status()
    return f"supabase://{bucket}/{object_name}"


def download_bytes(object_name: str, bucket: str = DEFAULT_BUCKET) -> bytes | None:
    if not is_supabase_storage_configured():
        return None
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{bucket}/{object_name}"
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(url, headers=_headers())
        if resp.status_code == 200:
            return resp.content
    return None
