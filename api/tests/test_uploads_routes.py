import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from main import app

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
