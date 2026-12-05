"""
Media upload over HTTP, end to end against a real Postgres and real storage.

This is the only HTTP-level coverage of the media feature; `test_media.py`
covers the domain entities and adapters underneath it.

Rewritten 2026-08-11. The previous version of this file never ran once: every
test asked for an `async_client` fixture that existed nowhere, posted to
`/api/media` when the route is `/api/media/upload`, and expected 201 where the
endpoint returns 200. It produced 15 collection errors on every backend run.

What the contract actually is, verified against `routes/media.py` and the two
frontend callers (`focus-writer.js` drag-and-drop, five call sites):

    POST /api/media/upload
      multipart body: file=<binary>            (required)
                      visibility=private|org|public   (optional, default private)
      200 -> {media_id: <sha256>, filename, mime, size_bytes, width, height,
              url: "/api/media/render/<sha256>", renditions: [...],
              processing_time_ms, deduplicated?: true}
      400 -> caller's fault: unsupported MIME, oversized, bad visibility
      422 -> no file part at all (FastAPI validates the form)

The frontend depends on exactly two of those fields — `media_id` and a 200 —
and builds `/api/media/render/{media_id}` itself rather than using `url`.
`test_the_frontends_assumptions_hold` pins that, because it is the assumption
that actually breaks users if the response shape drifts.

Storage is redirected to a tmp directory per module, so these tests write real
bytes to a real filesystem without touching the media volume.
"""
import io
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

pytestmark = [pytest.mark.integration, pytest.mark.api]

ADMIN_URL = os.getenv("DATABASE_URL", "postgresql://agent:secret@postgres:5432/agentic")


def _admin_engine():
    # AUTOCOMMIT: CREATE/DROP DATABASE cannot run inside a transaction.
    return create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")


# --------------------------------------------------------------- file makers

def png_bytes(size=(64, 48), color="blue"):
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="PNG")
    return buf.getvalue()


def jpeg_bytes(size=(64, 48), color="red"):
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="JPEG")
    return buf.getvalue()


def jpeg_with_gps(size=(32, 32), color="green"):
    """A JPEG carrying GPSInfo, for the STRIP_EXIF contract.

    Only the ASCII GPS ref tags are set. Pillow's rational writer is fussy
    about coordinate tuples, and the property under test is whether the
    GPSInfo block survives at all — not what is inside it.
    """
    img = Image.new("RGB", size, color=color)
    exif = img.getexif()
    exif[0x010F] = "TestCam"          # Make — a non-GPS tag that must survive
    exif[0x8825] = {1: "N", 3: "E"}   # GPSInfo — the tag that must be stripped
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


# ------------------------------------------------------------------ fixtures

@pytest.fixture(scope="module")
def media_app(tmp_path_factory):
    try:
        admin = _admin_engine()
        with admin.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as err:                       # pragma: no cover - env dependent
        pytest.skip(f"no database reachable: {err}")

    dbname = f"media_test_{uuid.uuid4().hex[:12]}"
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))

    test_url = ADMIN_URL.rsplit("/", 1)[0] + f"/{dbname}"
    engine = create_engine(test_url)
    try:
        with engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.commit()

        import models
        from fastapi import FastAPI
        from routes import media as media_routes
        from infrastructure.services.media_service import MediaService
        from infrastructure.services.storage_adapters import LocalStorageAdapter

        models.Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine, autoflush=False)

        # Real storage, in a throwaway directory. Swapping the module-level
        # singletons is deliberate: the route holds them directly, so this is
        # the seam that exists rather than one invented for the test.
        storage_root = tmp_path_factory.mktemp("media_storage")
        adapter = LocalStorageAdapter(base_path=str(storage_root))
        original_service = media_routes.media_service
        original_adapter = media_routes.storage_adapter
        media_routes.storage_adapter = adapter
        media_routes.media_service = MediaService(
            storage_adapter=adapter,
            default_bucket="kb-media",
            max_file_size_mb=200,
            strip_exif=True,
            enable_virus_scan=False,
        )

        # Uploading an image queues OCR as a BackgroundTask, and TestClient
        # runs those in-process — so without this every image upload would
        # make a real OpenAI Vision call. Neutered rather than mocked: OCR is
        # a separate feature with its own module, not part of this contract.
        original_ocr = media_routes._run_ocr_background

        async def _no_ocr(*_args, **_kwargs):
            return None

        media_routes._run_ocr_background = _no_ocr

        def override_get_db():
            db = Session()
            try:
                yield db
            finally:
                db.close()

        app = FastAPI()
        app.include_router(media_routes.router, prefix="/api/media")
        app.dependency_overrides[models.get_db] = override_get_db

        try:
            with TestClient(app) as client:
                yield client, Session, models, storage_root, adapter
        finally:
            media_routes.media_service = original_service
            media_routes.storage_adapter = original_adapter
            media_routes._run_ocr_background = original_ocr
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :d"
            ), {"d": dbname})
            conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}"'))


def upload(client, data, filename="test.png", mime="image/png", **form):
    return client.post(
        "/api/media/upload",
        files={"file": (filename, data, mime)},
        data=form or None,
    )


# ------------------------------------------------------------ happy path

def test_uploading_a_png_returns_the_documented_shape(media_app):
    client, *_ = media_app
    res = upload(client, png_bytes(), "photo.png", "image/png")

    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["media_id"]) == 64          # sha256 hex
    assert body["filename"] == "photo.png"
    assert body["mime"] == "image/png"
    assert body["size_bytes"] > 0
    assert body["width"] == 64 and body["height"] == 48
    assert body["url"] == f"/api/media/render/{body['media_id']}"


def test_the_media_id_is_the_content_hash(media_app):
    """Content-addressed storage is the whole design: the same bytes under a
    different name must be the same media."""
    import hashlib
    client, *_ = media_app
    data = png_bytes(color="purple")
    body = upload(client, data, "one.png").json()
    assert body["media_id"] == hashlib.sha256(data).hexdigest()


def test_a_jpeg_uploads_and_records_its_dimensions(media_app):
    client, *_ = media_app
    body = upload(client, jpeg_bytes(size=(120, 90)), "shot.jpg", "image/jpeg").json()
    assert body["mime"] == "image/jpeg"
    assert (body["width"], body["height"]) == (120, 90)


def test_a_pdf_uploads_without_dimensions(media_app):
    """PDFs are supported but are not images — no width/height, no renditions."""
    client, *_ = media_app
    pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
    res = upload(client, pdf, "doc.pdf", "application/pdf")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["mime"] == "application/pdf"
    assert body["width"] is None and body["height"] is None
    assert body["renditions"] == []


def test_visibility_defaults_to_private_and_can_be_set(media_app):
    client, Session, models, *_ = media_app
    default_id = upload(client, png_bytes(color="olive"), "d.png").json()["media_id"]
    public_id = upload(client, png_bytes(color="teal"), "p.png",
                       visibility="public").json()["media_id"]

    db = Session()
    try:
        by_id = {m.sha256: m for m in db.query(models.Media).filter(
            models.Media.sha256.in_([default_id, public_id])).all()}
        assert by_id[default_id].visibility == "private"
        assert by_id[public_id].visibility == "public"
    finally:
        db.close()


# ------------------------------------------------------------ deduplication

def test_uploading_the_same_bytes_twice_deduplicates(media_app):
    client, Session, models, *_ = media_app
    data = png_bytes(color="maroon")

    first = upload(client, data, "first.png").json()
    second = upload(client, data, "second.png").json()

    assert second["media_id"] == first["media_id"]
    assert second.get("deduplicated") is True
    assert "deduplicated" not in first

    db = Session()
    try:
        rows = db.query(models.Media).filter(
            models.Media.sha256 == first["media_id"]).count()
        assert rows == 1, "dedup must not insert a second row for identical bytes"
    finally:
        db.close()


# ------------------------------------------------------------ rejections

def test_an_unsupported_mime_is_refused_with_400_not_500(media_app):
    """Rejecting a file the caller chose is the caller's error. This used to be
    a 500 because the route wrapped everything in one blanket handler."""
    client, *_ = media_app
    res = upload(client, b"MZ\x90\x00binary", "virus.exe", "application/x-msdownload")
    assert res.status_code == 400, res.text
    assert "not allowed" in res.json()["detail"]


def test_an_unsupported_mime_stores_nothing(media_app):
    client, Session, models, storage_root, _ = media_app
    before = db_count(Session, models)
    upload(client, b"\x00\x01\x02", "x.bin", "application/octet-stream")
    assert db_count(Session, models) == before


def test_an_oversized_file_is_refused_with_400(media_app):
    client, Session, models, storage_root, adapter = media_app
    from infrastructure.services.media_service import MediaService
    from routes import media as media_routes

    # A 200MB payload would be absurd to build in a test; shrink the limit
    # instead. The boundary being tested is _validate_file's, not Python's.
    original = media_routes.media_service
    media_routes.media_service = MediaService(
        storage_adapter=adapter, default_bucket="kb-media",
        max_file_size_mb=1, strip_exif=True, enable_virus_scan=False,
    )
    try:
        big = png_bytes(size=(1200, 1200), color="navy") + b"\x00" * (2 * 1024 * 1024)
        res = upload(client, big, "huge.png", "image/png")
        assert res.status_code == 400, res.text
        assert "exceeds maximum" in res.json()["detail"]
    finally:
        media_routes.media_service = original


def test_an_invalid_visibility_is_refused_with_400(media_app):
    client, *_ = media_app
    res = upload(client, png_bytes(color="pink"), "v.png", visibility="everyone")
    assert res.status_code == 400, res.text
    assert "visibility" in res.json()["detail"].lower()


def test_a_request_with_no_file_part_is_422(media_app):
    """FastAPI validates the required form field before the handler runs."""
    client, *_ = media_app
    assert client.post("/api/media/upload").status_code == 422


def test_a_malformed_request_body_is_422(media_app):
    client, *_ = media_app
    res = client.post("/api/media/upload", data={"visibility": "private"})
    assert res.status_code == 422


# ------------------------------------------------------------ EXIF / metadata

def test_gps_is_stripped_from_recorded_exif_by_default(media_app):
    """STRIP_EXIF's actual contract: GPSInfo is dropped from the metadata we
    record. Other EXIF tags survive, and the stored file is untouched."""
    client, Session, models, *_ = media_app
    body = upload(client, jpeg_with_gps(), "gps.jpg", "image/jpeg").json()

    db = Session()
    try:
        row = db.query(models.Media).filter(
            models.Media.sha256 == body["media_id"]).one()
        exif = row.exif or {}
        assert "GPSInfo" not in exif, "GPS survived with strip_exif=True"
        assert exif.get("Make") == "TestCam", "non-GPS EXIF should be preserved"
    finally:
        db.close()


def test_strip_exif_false_keeps_gps(media_app):
    """The switch has to actually switch, or it is decoration."""
    client, Session, models, storage_root, adapter = media_app
    from infrastructure.services.media_service import MediaService
    from routes import media as media_routes

    original = media_routes.media_service
    media_routes.media_service = MediaService(
        storage_adapter=adapter, default_bucket="kb-media",
        max_file_size_mb=200, strip_exif=False, enable_virus_scan=False,
    )
    try:
        # Different pixels -> different sha256, so this is not the dedup path.
        data = jpeg_with_gps(size=(33, 33), color="darkgreen")
        body = upload(client, data, "keep.jpg", "image/jpeg").json()
        db = Session()
        try:
            row = db.query(models.Media).filter(
                models.Media.sha256 == body["media_id"]).one()
            assert "GPSInfo" in (row.exif or {}), \
                "strip_exif=False must retain GPSInfo, otherwise the flag is fake"
        finally:
            db.close()
    finally:
        media_routes.media_service = original


@pytest.mark.parametrize("raw,expected", [
    (None, True),        # unset -> privacy-safe default
    ("true", True), ("TRUE", True), ("1", True), ("yes", True), ("on", True),
    ("false", False), ("FALSE", False), ("0", False), ("no", False), ("", False),
])
def test_strip_exif_is_parsed_from_the_environment(monkeypatch, raw, expected):
    """docker-compose used to publish STRIP_EXIF=false while the code
    hard-coded True — the config said the opposite of what happened. The flag
    now comes from the environment, so its parsing is worth pinning.

    Deliberately tests the parser rather than reloading routes.media: that
    module builds a storage adapter and a MediaService at import time, and
    reloading it mid-suite would clobber the ones this file patched.
    """
    from routes.media import _env_flag
    if raw is None:
        monkeypatch.delenv("STRIP_EXIF", raising=False)
    else:
        monkeypatch.setenv("STRIP_EXIF", raw)
    assert _env_flag("STRIP_EXIF", True) is expected


def test_the_configured_flag_actually_reaches_the_service():
    """A parsed flag nobody passes on is still decoration."""
    from routes import media as media_routes
    import inspect
    src = inspect.getsource(media_routes)
    assert "strip_exif=STRIP_EXIF" in src, \
        "media_service must be constructed with the env-derived flag"


def test_the_original_filename_is_recorded_for_lookup(media_app):
    """by-name/resolve/find-by-filename all depend on this column."""
    client, Session, models, *_ = media_app
    body = upload(client, png_bytes(color="silver"), "Ferien 2019.png").json()
    db = Session()
    try:
        row = db.query(models.Media).filter(
            models.Media.sha256 == body["media_id"]).one()
        assert row.filename == "Ferien 2019.png"
    finally:
        db.close()


# ------------------------------------------------------- persistence boundary

def test_the_bytes_reach_storage_and_come_back_identical(media_app):
    client, Session, models, storage_root, adapter = media_app
    data = png_bytes(color="orange")
    body = upload(client, data, "stored.png").json()

    db = Session()
    try:
        row = db.query(models.Media).filter(
            models.Media.sha256 == body["media_id"]).one()
    finally:
        db.close()

    stored = (storage_root / row.storage_bucket / row.storage_key_original)
    assert stored.exists(), f"nothing written at {stored}"
    assert stored.read_bytes() == data, "stored bytes differ from what was uploaded"


def test_an_image_gets_renditions_recorded_against_it(media_app):
    client, Session, models, storage_root, _ = media_app
    body = upload(client, png_bytes(size=(1600, 1200), color="gold"), "big.png").json()

    assert body["renditions"], "a large image should produce at least one rendition"
    for r in body["renditions"]:
        assert r["url"] == f"/api/media/render/{body['media_id']}/{r['kind']}"

    db = Session()
    try:
        rows = db.query(models.MediaRendition).filter(
            models.MediaRendition.media_sha256 == body["media_id"]).all()
        assert len(rows) == len(body["renditions"])
        for row in rows:
            path = storage_root / row.storage_bucket / row.storage_key
            assert path.exists(), f"rendition {row.kind} not written to {path}"
    finally:
        db.close()


# --------------------------------------------------------- retrieval round-trip

def test_render_serves_the_uploaded_image_back(media_app):
    client, *_ = media_app
    data = png_bytes(color="crimson")
    media_id = upload(client, data, "round.png").json()["media_id"]

    res = client.get(f"/api/media/render/{media_id}")
    assert res.status_code == 200, res.text
    assert res.content == data
    assert res.headers["content-type"].startswith("image/png")


def test_info_reports_what_was_stored(media_app):
    client, *_ = media_app
    media_id = upload(client, jpeg_bytes(size=(80, 60)), "info.jpg", "image/jpeg").json()["media_id"]
    body = client.get(f"/api/media/info/{media_id}").json()
    assert body["sha256"] == media_id
    assert body["mime"] == "image/jpeg"
    assert (body["width"], body["height"]) == (80, 60)


def test_render_of_an_unknown_hash_is_404(media_app):
    client, *_ = media_app
    assert client.get("/api/media/render/" + "0" * 64).status_code == 404


# ------------------------------------------------------------ frontend pact

def test_the_frontends_assumptions_hold(media_app):
    """focus-writer.js posts a bare `file` part, checks response.ok, reads
    `media_id`, and builds the render URL itself. If any of that stops being
    true, drag-and-drop into the editor breaks with no error at this layer."""
    client, *_ = media_app
    res = client.post(
        "/api/media/upload",
        files={"file": ("dropped.png", png_bytes(color="indigo"), "image/png")},
    )
    assert res.status_code == 200, res.text   # what `response.ok` means in the browser
    body = res.json()
    assert "media_id" in body
    assert client.get(f"/api/media/render/{body['media_id']}").status_code == 200


# ----------------------------------------------------------------- helper

def db_count(Session, models):
    db = Session()
    try:
        return db.query(models.Media).count()
    finally:
        db.close()
