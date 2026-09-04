"""tus protocol hooks for resumable uploads.

tusd (the separate transport container, see docker-compose.yml) never touches
the database — it only writes files and calls this endpoint. See
docs/superpowers/specs/2026-09-04-upload-streaming-design.md.
"""
import logging
from typing import Any, Dict

from fastapi import APIRouter, Header, Request

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/uploads", tags=["uploads"])

# Same ceilings the pre-hook-era endpoints enforced after the fact
# (bulk_import.py, media.py) — enforced here BEFORE any byte is accepted.
UPLOAD_TYPE_LIMITS: Dict[str, int] = {
    "bulk_import": 100 * 1024 * 1024,
    "chatgpt_production": 100 * 1024 * 1024,
    "media": 512 * 1024 * 1024,
}
ALLOWED_UPLOAD_TYPES = set(UPLOAD_TYPE_LIMITS.keys())


def _reject(status_code: int, message: str) -> Dict[str, Any]:
    return {
        "RejectUpload": True,
        "HTTPResponse": {"StatusCode": status_code, "Body": message},
    }


async def _handle_pre_create(event: Dict[str, Any]) -> Dict[str, Any]:
    upload = event["Upload"]
    upload_type = upload.get("MetaData", {}).get("upload_type")
    size = upload.get("Size", 0)

    if upload_type not in ALLOWED_UPLOAD_TYPES:
        return _reject(400, f"unknown upload_type: {upload_type!r}")

    limit = UPLOAD_TYPE_LIMITS[upload_type]
    if size and size > limit:
        return _reject(
            400, f"upload exceeds {limit} byte limit for upload_type={upload_type}"
        )

    return {}


@router.post("/tus-hook")
async def tus_hook(request: Request, hook_name: str = Header(..., alias="Hook-Name")):
    payload = await request.json()
    event = payload.get("Event", {})

    if hook_name == "pre-create":
        return await _handle_pre_create(event)

    if hook_name == "post-finish":
        # Task 3 fills this in.
        logger.info("post-finish hook received, dispatch not yet implemented")
        return {}

    return {}
