#!/usr/bin/env python3
"""
Backfill images for ChatGPT-import messages that fell back to a text placeholder.

Background
----------
`import_chatgpt_folder.py` embeds generated/attached images as
`[img[<media_id>]]` so the UI renders them inline. When the image file wasn't
found in the export folder at import time (or the upload failed), it falls
back to a plain-text placeholder instead: `[Bild: <name>]`. The original
asset pointer (`file-service://file-XXX` or `sediment://file_HEXHASH`),
together with width/height/size_bytes, is preserved either way in
`messages.meta->'image_refs'` — with `media_id: null` for the ones that
never resolved.

This script re-scans a (now-located) ChatGPT export folder for those
pointers, uploads any matches it finds through the same `/api/media/upload`
endpoint the original importer used, and patches the affected messages:
  - replaces the exact `[Bild: <name>]` placeholder with `[img[<media_id>]]`
  - fills in `media_id` / `local_file` on the corresponding image_refs entry

It does NOT touch:
  - `[img[<title>]]` tokens from TiddlyWiki/scopalnotes markdown imports —
    those key on tiddler *title*, not a ChatGPT file pointer, and are handled
    by `import_tiddlywiki_media.py` instead.
  - `{{transclusion}}` tokens.

Idempotent: only considers image_refs entries where media_id is still null,
so it's safe to run again against another export folder (e.g. if your
ChatGPT takeout is split across several archives) — anything already
resolved is skipped.

Run from the HOST (needs asyncpg -> localhost:5432 and the API on :8000),
same as import_chatgpt_folder.py.

Usage:
    # 1. Dry run — reports how many of the currently-missing images this
    #    folder can resolve, uploads nothing, writes nothing to the DB.
    python backfill_chatgpt_images.py /path/to/chatgpt_export

    # 2. Once the match rate looks right, apply for real:
    python backfill_chatgpt_images.py /path/to/chatgpt_export --apply

    # Limit to the first N pending messages (useful to sanity-check on a
    # handful before running against everything):
    python backfill_chatgpt_images.py /path/to/chatgpt_export --apply --limit 5
"""

import asyncio
import json
import os
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

import asyncpg

sys.path.insert(0, str(Path(__file__).parent))
from import_chatgpt_folder import API_BASE, build_asset_map, upload_image  # noqa: E402

DB_URL = os.getenv("DATABASE_URL", "postgresql://agent:secret@localhost:5432/agentic")

MISSING_REPORT_DEFAULT = Path(__file__).parent / "chatgpt_image_backfill_missing.txt"


def placeholder_for(pointer: str) -> str:
    """Reconstruct the exact fallback text import_chatgpt_folder.py wrote for
    this pointer (it always used pointer.split("//")[-1] because local_file
    was None at the time — that's *why* it fell back)."""
    return f"[Bild: {pointer.split('//')[-1]}]"


def put_content(message_id, content: str) -> bool:
    req = urllib.request.Request(
        f"{API_BASE}/api/messages/{message_id}",
        data=json.dumps({"content": content, "save_kind": "checkpoint"}).encode(),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"    [PUT failed: {e}]")
        return False


async def fetch_pending(conn: asyncpg.Connection, limit: int = None) -> List[Dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT id, content, meta
        FROM messages
        WHERE meta ? 'image_refs'
          AND EXISTS (
            SELECT 1 FROM jsonb_array_elements(meta->'image_refs') ref
            WHERE ref->'media_id' = 'null'::jsonb
          )
        ORDER BY created_at
        """
    )
    out = []
    for r in rows:
        meta = json.loads(r["meta"]) if isinstance(r["meta"], str) else dict(r["meta"])
        out.append({"id": r["id"], "content": r["content"], "meta": meta})
    if limit:
        out = out[:limit]
    return out


async def run(folder: Path, apply: bool, limit: int, missing_report: Path):
    print(f"Export folder : {folder}")
    print(f"Mode          : {'APPLY' if apply else 'DRY RUN'}")
    print()

    asset_map = build_asset_map(folder)
    print(f"Assets found in folder: {len(asset_map)}")
    if not asset_map:
        print("WARNING: no matching assets found in this folder — wrong folder, "
              "or images live in a subfolder this script doesn't scan "
              "(build_asset_map only looks at direct children).")

    conn = await asyncpg.connect(DB_URL)
    try:
        pending = await fetch_pending(conn, limit)
        total_refs = sum(
            1 for m in pending for ref in m["meta"]["image_refs"] if ref.get("media_id") is None
        )
        print(f"Messages with unresolved images: {len(pending)}")
        print(f"Unresolved image_refs total    : {total_refs}")
        print()

        resolved = 0
        still_missing = []
        messages_updated = 0

        for msg in pending:
            content = msg["content"]
            meta = msg["meta"]
            refs = meta["image_refs"]
            changed = False

            for ref in refs:
                if ref.get("media_id") is not None:
                    continue

                pointer = ref["pointer"]
                local_file = asset_map.get(pointer)

                if not local_file or not local_file.exists():
                    still_missing.append(pointer)
                    continue

                if not apply:
                    resolved += 1
                    continue

                media_id = await upload_image(local_file)
                if not media_id:
                    still_missing.append(pointer)
                    continue

                old_text = placeholder_for(pointer)
                new_content = content.replace(old_text, f"[img[{media_id}]]", 1)
                if new_content == content:
                    print(f"  WARNING: placeholder {old_text!r} not found verbatim "
                          f"in message {msg['id']} content — leaving content "
                          f"unchanged, but marking media_id resolved in meta.")
                else:
                    content = new_content

                ref["media_id"] = media_id
                ref["local_file"] = str(local_file)
                resolved += 1
                changed = True

            if changed and apply:
                # Content goes through the API so the note gets a new revision;
                # a raw UPDATE would leave messages.content and its current
                # revision disagreeing.
                if content != msg["content"] and not put_content(msg["id"], content):
                    print(f"  WARNING: content update failed for {msg['id']} — meta left unresolved, rerun to retry.")
                    continue
                await conn.execute(
                    "UPDATE messages SET meta = $1 WHERE id = $2",
                    json.dumps(meta), msg["id"],
                )
                messages_updated += 1

        print(f"{'Resolvable' if not apply else 'Resolved'} this run: {resolved}")
        print(f"Still missing after this run   : {len(still_missing)}")
        if apply:
            print(f"Messages updated in DB         : {messages_updated}")

        if still_missing:
            missing_report.write_text("\n".join(sorted(set(still_missing))) + "\n")
            print(f"\nRemaining missing pointers written to: {missing_report}")

        if not apply and resolved:
            print(f"\nLooks good — re-run with --apply to write these {resolved} images.")

    finally:
        await conn.close()


def main():
    args = sys.argv[1:]
    apply = "--apply" in args
    positional = [a for a in args if not a.startswith("--")]

    limit = None
    if "--limit" in args:
        limit = int(args[args.index("--limit") + 1])
        positional = [p for p in positional if p != args[args.index("--limit") + 1]]

    if not positional:
        print("Usage: python backfill_chatgpt_images.py /path/to/chatgpt_export [--apply] [--limit N]")
        sys.exit(1)

    folder = Path(positional[0]).expanduser().resolve()
    if not folder.is_dir():
        sys.exit(f"ERROR: not a directory: {folder}")

    asyncio.run(run(folder, apply, limit, MISSING_REPORT_DEFAULT))


if __name__ == "__main__":
    main()
