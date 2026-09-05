"""
Regenerate `api_surface.json` — the curated record of the HTTP surface.

This is NOT run by the test suite. It is the deliberate, manual step you take
when you have intentionally added, removed or renamed a route:

    python -m pytest tests/characterization   # fails, telling you what moved
    python tests/characterization/generate_surface.py
    git diff tests/characterization/api_surface.json   # <- review this

Reviewing that diff is the point. A route appearing in it that you did not mean
to add is the bug the guard exists to catch.

`MAINTENANCE` below is the one editorial judgement in the file: endpoints that
exist for operators and one-off jobs rather than for clients. They are recorded
so that "is this path known?" stays answerable, but they are not held to the
stability promise the supported tier carries. Move a path between tiers by
editing this list, not the JSON.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

# Operator / maintenance / one-off surface. Not a client contract.
MAINTENANCE = {
    # One-off migration off Qdrant, and manual (re-)embedding jobs.
    "/api/analytics/messages/migrate-from-qdrant",
    "/api/analytics/messages/batch-embed",
    "/api/analytics/messages/embed/{message_id}",
    "/api/analytics/messages/compare-with-tags",
    # Vector-store export tooling.
    "/api/analytics/qdrant-export/trigger",
    "/api/analytics/qdrant-export/status",
    "/api/analytics/qdrant-export/collections/{collection_name}",
    # Backfill helpers for imported material.
    "/api/bulk-import/classify-bulk/{session_prefix}",
    "/api/bulk-import/classify-status/{session_prefix}",
    "/api/bulk-import/unclassified-stats",
    # Manual OCR re-run for a single asset.
    "/api/media/ocr/{sha256}",
    # Read-only passthrough for the TiddlyWiki image mount (migration legacy).
    "/api/media/external/{filename}",
    # Manual recovery: re-dispatch a finished tus upload that never reached
    # _dispatch_by_type (e.g. api restarted mid-post-finish). Operator tool,
    # not part of the normal upload flow.
    "/api/uploads/tus-hook/replay/{upload_id}",
}


def build():
    import main

    paths = main.app.openapi()["paths"]
    supported, maintenance = {}, {}
    for path, ops in sorted(paths.items()):
        methods = sorted(m.upper() for m in ops if m.lower() in
                         {"get", "post", "put", "patch", "delete", "head", "options"})
        (maintenance if path in MAINTENANCE else supported)[path] = methods

    unknown = MAINTENANCE - set(paths)
    if unknown:
        raise SystemExit(
            "MAINTENANCE lists paths that no longer exist; remove them:\n  "
            + "\n  ".join(sorted(unknown))
        )

    return {
        "_comment": (
            "Curated HTTP surface. Regenerate with "
            "tests/characterization/generate_surface.py and REVIEW THE DIFF. "
            "'supported' is a stability promise; 'maintenance' is operator "
            "surface that is recorded but not promised."
        ),
        "supported": supported,
        "maintenance": maintenance,
    }


if __name__ == "__main__":
    out = Path(__file__).parent / "api_surface.json"
    out.write_text(json.dumps(build(), indent=2, sort_keys=False) + "\n")
    data = json.loads(out.read_text())
    print(f"wrote {out}")
    print(f"  supported:   {len(data['supported'])} paths")
    print(f"  maintenance: {len(data['maintenance'])} paths")
