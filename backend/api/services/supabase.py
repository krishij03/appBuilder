"""
Supabase service for storage operations.
"""

from __future__ import annotations

import os
import logging
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from supabase import Client, create_client
except Exception:
    create_client = None
    Client = object


_client: Optional[Client] = None


def get_client() -> Optional[Client]:
    """Get or create Supabase client."""
    from django.conf import settings
    
    url = getattr(settings, 'SUPABASE_URL', '').strip()
    key = getattr(settings, 'SUPABASE_SERVICE_ROLE_KEY', '').strip()
    global _client
    
    if _client is not None:
        return _client
    
    if not url or not key or create_client is None:
        return None
    
    try:
        _client = create_client(url, key)
        return _client
    except Exception:
        return None


async def upload_bytes(
    bucket: str, path: str, data: bytes, content_type: str = "application/octet-stream"
) -> str:
    """Upload bytes to storage (Supabase or local fallback)."""
    from django.conf import settings
    
    logger.info(f"upload_bytes called: bucket={bucket}, path={path}, data len={len(data) if isinstance(data, bytes) else 'N/A'}")
    
    client = get_client()
    if client is None:
        logger.info("Supabase client not configured, using local storage")
        
        workspace_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        base = os.path.join(workspace_root, ".storage", bucket)
        full_path = os.path.join(base, path)
        
        dir_path = os.path.dirname(full_path)
        os.makedirs(dir_path, exist_ok=True)
        
        logger.debug(f"Writing {len(data)} bytes to {full_path}")
        with open(full_path, "wb") as f:
            f.write(data)
        
        result = f"local://{bucket}/{path}"
        logger.info(f"Local upload successful. Key: {result}")
        return result
    
    logger.info("Using Supabase storage")
    try:
        file_opts = {
            "content-type": content_type,
            "upsert": "true"
        }
        client.storage.from_(bucket).upload(path, data, file_options=file_opts)
        result = f"{bucket}/{path}"
        logger.info(f"Supabase upload successful. Key: {result}")
        return result
    except Exception as e:
        logger.exception(f"Supabase upload failed: {e}")
        raise


async def create_signed_url(bucket: str, path: str, expires_seconds: int = 3600) -> str:
    """Create a signed URL for downloading a file."""
    client = get_client()
    if client is None:
        workspace_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        base = os.path.join(workspace_root, ".storage", bucket)
        local_path = os.path.join(base, path)
        return f"file://{local_path}"
    
    res = client.storage.from_(bucket).create_signed_url(path, expires_seconds)
    return res.get("signedURL") or res.get("signed_url") or ""
