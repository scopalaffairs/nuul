import json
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
