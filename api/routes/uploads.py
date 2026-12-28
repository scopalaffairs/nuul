"""tus protocol hooks for resumable uploads.

tusd (the separate transport container, see docker-compose.yml) never touches
the database — it only writes files and calls this endpoint. See
docs/superpowers/specs/2026-09-04-upload-streaming-design.md.
"""
import json as _json
import logging
import re
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from routes.bulk_import import bulk_manager  # existing module-level singleton

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/uploads", tags=["uploads"])

# tusd writes to /data inside its own container; api sees the same volume at
# /tus_uploads (docker-compose.yml). The file is found from the upload ID under
# this prefix — never from a path in the hook body, which any caller can forge
# (and the file is deleted after import).
API_DATA_PREFIX = "/tus_uploads"

_UPLOAD_ID = re.compile(r"[A-Za-z0-9_-]+")


def _safe_upload_id(upload_id: Any) -> str:
    if not isinstance(upload_id, str) or not _UPLOAD_ID.fullmatch(upload_id):
        raise HTTPException(status_code=400, detail="invalid upload id")
    return upload_id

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


async def _dispatch_by_type(
    *, upload_type: str, file_path: str, upload_id: str, metadata: Dict[str, Any]
) -> str:
    """Hands a finished file off to the pipeline for its upload_type.

    Tasks 5-7 replace each branch's body with a real streaming adapter; this
    task only wires the job_id/status plumbing so Task 2's tests and the
    frontend polling contract have something real to hit.
    """
    job_id = upload_id
    bulk_manager.create_job_from_path(
        job_id=job_id,
        upload_type=upload_type,
        file_path=file_path,
        metadata=metadata,
    )
    return job_id


def _read_tus_info(upload_id: str) -> Dict[str, Any]:
    info_path = Path(API_DATA_PREFIX) / f"{_safe_upload_id(upload_id)}.info"
    with open(info_path) as f:
        info = _json.load(f)
    return {
        "upload_type": info["MetaData"]["upload_type"],
        "path": str(Path(API_DATA_PREFIX) / upload_id),
        "metadata": info["MetaData"],
    }


async def _handle_post_finish(event: Dict[str, Any]) -> Dict[str, Any]:
    upload = event["Upload"]
    upload_id = _safe_upload_id(upload.get("ID"))
    metadata = upload.get("MetaData", {})
    upload_type = metadata.get("upload_type")
    file_path = str(Path(API_DATA_PREFIX) / upload_id)

    await _dispatch_by_type(
        upload_type=upload_type,
        file_path=file_path,
        upload_id=upload_id,
        metadata=metadata,
    )
    return {}


@router.post("/tus-hook")
async def tus_hook(request: Request):
    # tusd's HTTP hook protocol names the event purely in the JSON body's
    # "Type" field — confirmed live against tusd v2.4.0's actual request
    # (no "Hook-Name" or any other header identifies it; verified by
    # inspecting a real hook call with a throwaway echo server). Reading it
    # from a "Hook-Name" header was never correct: every tusd request would
    # 422 here with "Field required" on that header, which tusd then turns
    # into a full 500 back to the uploading client, so no upload could ever
    # get past pre-create until this was fixed.
    payload = await request.json()
    hook_name = payload.get("Type")
    event = payload.get("Event", {})

    if hook_name == "pre-create":
        return await _handle_pre_create(event)

    if hook_name == "post-finish":
        return await _handle_post_finish(event)

    return {}


@router.post("/tus-hook/replay/{upload_id}")
async def replay_hook(upload_id: str):
    info = _read_tus_info(upload_id)
    job_id = await _dispatch_by_type(
        upload_type=info["upload_type"],
        file_path=info["path"],
        upload_id=upload_id,
        metadata=info["metadata"],
    )
    return {"job_id": str(job_id), "replayed": True}
