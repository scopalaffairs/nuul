import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from main import app
from routes import uploads as uploads_module
from routes.bulk_import import bulk_manager
from routes.uploads import _read_tus_info

client = TestClient(app)


def _hook_body(upload_type, size_bytes):
    return {
        "Type": "pre-create",
        "Event": {
            "Upload": {
                "ID": "test-upload-id",
                "Size": size_bytes,
                "MetaData": {"upload_type": upload_type},
            }
        },
    }


def test_pre_create_rejects_unknown_upload_type():
    resp = client.post(
        "/api/uploads/tus-hook",
        headers={"Hook-Name": "pre-create"},
        content=json.dumps(_hook_body("not_a_real_type", 1000)),
    )
    assert resp.status_code == 200  # tusd expects 200 with a RejectUpload body
    body = resp.json()
    assert body["RejectUpload"] is True
    assert body["HTTPResponse"]["StatusCode"] == 400


def test_pre_create_rejects_oversized_media_upload():
    resp = client.post(
        "/api/uploads/tus-hook",
        headers={"Hook-Name": "pre-create"},
        content=json.dumps(_hook_body("media", 600 * 1024 * 1024)),  # > 512MB
    )
    body = resp.json()
    assert body["RejectUpload"] is True


def test_pre_create_accepts_valid_upload():
    resp = client.post(
        "/api/uploads/tus-hook",
        headers={"Hook-Name": "pre-create"},
        content=json.dumps(_hook_body("media", 1024)),
    )
    assert resp.status_code == 200
    assert resp.json() == {}


def test_post_finish_creates_job_and_dispatches(tmp_path):
    test_file = tmp_path / "test-upload-id"
    test_file.write_text('{"conversations": []}')

    body = {
        "Type": "post-finish",
        "Event": {
            "Upload": {
                "ID": "test-upload-id",
                "Size": test_file.stat().st_size,
                "MetaData": {"upload_type": "chatgpt_production"},
                "Storage": {"Path": str(test_file)},
            }
        },
    }

    with patch("routes.uploads._dispatch_by_type", new_callable=AsyncMock) as mock_dispatch:
        resp = client.post(
            "/api/uploads/tus-hook",
            headers={"Hook-Name": "post-finish"},
            content=json.dumps(body),
        )
        assert resp.status_code == 200
        mock_dispatch.assert_awaited_once()
        call_args = mock_dispatch.await_args
        assert call_args.kwargs["upload_type"] == "chatgpt_production"
        assert call_args.kwargs["upload_id"] == "test-upload-id"


def test_replay_endpoint_redispatches_existing_file(tmp_path):
    test_file = tmp_path / "replay-upload-id"
    test_file.write_text('{"conversations": []}')

    with patch("routes.uploads._read_tus_info", return_value={
        "upload_type": "media",
        "path": str(test_file),
        "metadata": {"upload_type": "media"},
    }), patch("routes.uploads._dispatch_by_type", new_callable=AsyncMock) as mock_dispatch:
        resp = client.post("/api/uploads/tus-hook/replay/replay-upload-id")
        assert resp.status_code == 200
        mock_dispatch.assert_awaited_once()


def _post_finish(upload):
    return client.post(
        "/api/uploads/tus-hook",
        content=json.dumps({"Type": "post-finish", "Event": {"Upload": upload}}),
    )


def test_post_finish_ignores_the_storage_path_in_the_request():
    """The hook is reachable by anything that can reach the API, so the file
    it imports (and then deletes) must come from the upload ID, never from a
    path the caller supplies."""
    with patch("routes.uploads._dispatch_by_type", new_callable=AsyncMock) as mock_dispatch:
        resp = _post_finish({
            "ID": "abc123",
            "MetaData": {"upload_type": "bulk_import"},
            "Storage": {"Path": "/app/.env"},
        })
        assert resp.status_code == 200
        assert mock_dispatch.await_args.kwargs["file_path"] == "/tus_uploads/abc123"


@pytest.mark.parametrize("bad_id", ["../app/.env", "/app/.env", "..", "", "a/b"])
def test_post_finish_rejects_an_upload_id_that_is_a_path(bad_id):
    with patch("routes.uploads._dispatch_by_type", new_callable=AsyncMock) as mock_dispatch:
        resp = _post_finish({
            "ID": bad_id,
            "MetaData": {"upload_type": "bulk_import"},
            "Storage": {"Path": "/tus_uploads/whatever"},
        })
        assert resp.status_code == 400
        mock_dispatch.assert_not_awaited()


def test_read_tus_info_rejects_an_upload_id_that_is_a_path():
    with pytest.raises(HTTPException) as exc:
        _read_tus_info("..")
    assert exc.value.status_code == 400


def test_read_tus_info_parses_real_info_file(tmp_path, monkeypatch):
    """Finding 2b: _read_tus_info does real file I/O + JSON parsing of
    tusd's .info sidecar. Point API_DATA_PREFIX at a tmp dir and write a
    real .info file matching tusd's actual shape, then call the function
    directly (unmocked) and assert on its real return value."""
    monkeypatch.setattr(uploads_module, "API_DATA_PREFIX", str(tmp_path))

    upload_id = "real-info-upload-id"
    info_path = tmp_path / f"{upload_id}.info"
    info_path.write_text(json.dumps({
        "ID": upload_id,
        "Size": 42,
        "MetaData": {"upload_type": "media", "filename": "clip.mp4"},
    }))

    result = _read_tus_info(upload_id)

    assert result["upload_type"] == "media"
    assert result["path"] == str(tmp_path / upload_id)
    assert result["metadata"] == {"upload_type": "media", "filename": "clip.mp4"}


def test_create_job_from_path_reaches_completed_status(tmp_path):
    """Finding 2c: exercise the real create_job_from_path/_process_streamed_file
    path (no mocking of _dispatch_by_type) so the actual BulkImportStatus
    construction and job-lifecycle mutation Task 3 added gets coverage.

    We call _process_streamed_file directly and await it rather than going
    through asyncio.create_task, so the assertion doesn't race the
    background task (this does not change production behavior — production
    still schedules via create_task in create_job_from_path).

    Task 7 wired upload_type == "media" to a real
    MediaService.ingest_file_from_path() call (previously this branch was
    a placeholder that always completed regardless of file content), so
    the metadata here now needs a mime_type MediaService actually allows —
    matching what routes/uploads.py's real tus metadata carries for a media
    upload — for the job to reach "completed" rather than "failed"."""
    job_id = "streamed-job-id"
    test_file = tmp_path / "streamed-upload"
    test_file.write_text("not really a pdf, just exercising the dispatch path")

    from routes.bulk_import import BulkImportStatus
    from datetime import datetime

    bulk_manager.jobs[job_id] = BulkImportStatus(
        job_id=job_id,
        status="processing",
        progress={"processed": 0, "total": 1, "errors": 0},
        results={},
        started_at=datetime.utcnow(),
        error_log=[],
    )

    asyncio.run(
        bulk_manager._process_streamed_file(
            job_id,
            "media",
            str(test_file),
            {
                "upload_type": "media",
                "mime_type": "application/pdf",
                "original_filename": "streamed-upload.pdf",
            },
        )
    )

    job = bulk_manager.jobs[job_id]
    assert job.status == "completed"
    assert job.progress["processed"] == 1
    assert job.completed_at is not None

    del bulk_manager.jobs[job_id]


def test_process_streamed_file_media_branch_persists_to_database(tmp_path):
    """Fix round 1: code review found the tus `media` branch called
    `MediaService.ingest_file_from_path` but discarded the returned
    ProcessingResult entirely — the file landed on disk with no
    MediaModel/MediaRendition row, so /api/media/render/{sha256} 404d, no
    OCR ever triggered, and a polling client had no media_id to retrieve.

    This asserts the real fix: a row exists in the database afterward
    (queried directly — this test file has no throwaway-DB fixture like
    test_media_upload.py, so it hits the same real DATABASE_URL the app
    itself uses, matching the file's other _process_streamed_file tests),
    and the job's `results` carry the media_id/url a polling client needs."""
    import hashlib
    from datetime import datetime

    from routes.bulk_import import BulkImportStatus
    from models import SessionLocal, Media as MediaModel

    job_id = "media-persist-job-id"
    content = b"%PDF-1.4 fake pdf bytes for the persistence-fix test"
    test_file = tmp_path / "media-upload"
    test_file.write_bytes(content)
    expected_sha = hashlib.sha256(content).hexdigest()

    def _delete_row():
        db = SessionLocal()
        try:
            db.query(MediaModel).filter(MediaModel.sha256 == expected_sha).delete()
            db.commit()
        finally:
            db.close()

    _delete_row()  # in case a previous failed run left a row behind

    bulk_manager.jobs[job_id] = BulkImportStatus(
        job_id=job_id,
        status="processing",
        progress={"processed": 0, "total": 1, "errors": 0},
        results={},
        started_at=datetime.utcnow(),
        error_log=[],
    )

    try:
        asyncio.run(
            bulk_manager._process_streamed_file(
                job_id,
                "media",
                str(test_file),
                {
                    "upload_type": "media",
                    "mime_type": "application/pdf",
                    "original_filename": "media-upload.pdf",
                },
            )
        )

        job = bulk_manager.jobs[job_id]
        assert job.status == "completed"
        assert job.results["media_id"] == expected_sha
        assert job.results["url"] == f"/api/media/render/{expected_sha}"

        db = SessionLocal()
        try:
            row = db.query(MediaModel).filter(MediaModel.sha256 == expected_sha).first()
            assert row is not None
            assert row.mime == "application/pdf"
            assert row.size_bytes == len(content)
        finally:
            db.close()
    finally:
        _delete_row()
        del bulk_manager.jobs[job_id]


def test_create_job_from_path_creates_job_with_expected_shape(tmp_path):
    """Real (unmocked) call to create_job_from_path itself, verifying the
    BulkImportStatus it constructs. asyncio.create_task() only runs once we
    yield control, so we assert the initial shape synchronously right after
    the call, then drain the scheduled background task (exercising
    Finding 1's retained-task set) so the loop closes cleanly."""
    job_id = "shape-job-id"
    test_file = tmp_path / "shape-upload"
    test_file.write_text('{"conversations": []}')

    async def _run():
        bulk_manager.create_job_from_path(
            job_id=job_id,
            upload_type="media",
            file_path=str(test_file),
            metadata={"upload_type": "media"},
        )

        job = bulk_manager.jobs[job_id]
        assert job.job_id == job_id
        assert job.status == "processing"
        assert job.progress == {"processed": 0, "total": 1, "errors": 0}

        pending = list(bulk_manager._background_tasks)
        if pending:
            await asyncio.gather(*pending)

    asyncio.run(_run())

    del bulk_manager.jobs[job_id]


def test_processed_upload_file_is_deleted(tmp_path):
    """_process_streamed_file must delete the tus-uploaded file from disk
    once it finishes (success or failure) — called directly and awaited,
    not via create_job_from_path's asyncio.create_task, for the same
    race-avoidance reason test_create_job_from_path_reaches_completed_status
    documents (production still schedules via create_task; this doesn't
    change that)."""
    test_file = tmp_path / "cleanup-test-id"
    test_file.write_text("dummy content")

    job_id = "cleanup-test-id"
    from routes.bulk_import import BulkImportStatus
    from datetime import datetime

    bulk_manager.jobs[job_id] = BulkImportStatus(
        job_id=job_id,
        status="processing",
        progress={"processed": 0, "total": 1, "errors": 0},
        results={},
        started_at=datetime.utcnow(),
        error_log=[],
    )

    # An unrecognized upload_type falls through to the `else` placeholder
    # branch (Task 2's pre-create hook makes this unreachable in real
    # traffic, but it's the simplest branch for exercising cleanup itself
    # without needing a real chatgpt/bulk_import/media adapter to succeed).
    asyncio.run(
        bulk_manager._process_streamed_file(
            job_id, "unrecognized_type_for_cleanup_test", str(test_file), {}
        )
    )

    assert not test_file.exists()
    del bulk_manager.jobs[job_id]


def test_processed_upload_file_is_deleted_even_on_failure(tmp_path):
    """Cleanup must run on the except path too, not just success — the
    plan's own interface spec says "completed or failed"."""
    test_file = tmp_path / "cleanup-test-id-2"
    test_file.write_text("dummy content")

    job_id = "cleanup-test-id-2"
    from routes.bulk_import import BulkImportStatus
    from datetime import datetime

    bulk_manager.jobs[job_id] = BulkImportStatus(
        job_id=job_id,
        status="processing",
        progress={"processed": 0, "total": 1, "errors": 0},
        results={},
        started_at=datetime.utcnow(),
        error_log=[],
    )

    # Force the chatgpt_production branch to raise, to exercise the
    # except-then-finally path specifically.
    with patch(
        "apps.chatgpt_parser.ProductionChatGPTParser",
        side_effect=RuntimeError("simulated failure for cleanup test"),
    ):
        asyncio.run(
            bulk_manager._process_streamed_file(
                job_id, "chatgpt_production", str(test_file), {}
            )
        )

    assert not test_file.exists()
    assert bulk_manager.jobs[job_id].status == "failed"
    del bulk_manager.jobs[job_id]
