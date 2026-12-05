#!/usr/bin/env python3
"""
Import TiddlyWiki media into the system, keyed by TIDDLER TITLE.

Why this exists
---------------
TiddlyWiki stores an imported image as a binary file PLUS a ``.meta`` sidecar,
e.g. ``IMG_3940.jpeg.jpg`` + ``IMG_3940.jpeg.jpg.meta`` whose ``title:`` is
``IMG_3940.jpeg``. Notes reference the **title** (``[img[IMG_3940.jpeg]]``),
not the on-disk filename. The original migration matched on the on-disk
filename and therefore missed every file whose title != filename — which is the
real reason most images never rendered.

This script walks the TiddlyWiki folder, reads each ``.meta`` to get the title
and MIME type, locates the binary, and makes the media resolvable by its title.

Two modes:
  --mode store   POST each file to /api/media/upload with filename = title
                 (proper: goes into the media store, gets renditions + OCR).
  --mode mount   Copy each binary into <root>/images/<title> so the read-only
                 external mount serves it (quick, no store/DB needed).

Run on the HOST (it needs the full TiddlyWiki tree). Dry-run unless --execute.

Examples
--------
    # See what would happen (no changes)
    python3 api/scripts/import_tiddlywiki_media.py "/path/to/wiki/tiddlers"

    # Import into the media store (API must be running on :8000)
    python3 api/scripts/import_tiddlywiki_media.py "/path/to/wiki/tiddlers" \
        --mode store --execute

    # Or just stage the binaries into the images mount folder
    python3 api/scripts/import_tiddlywiki_media.py "/path/to/wiki/tiddlers" \
        --mode mount --execute
"""

import argparse
import mimetypes
import os
import shutil
import sys

MEDIA_TYPES = ("image/", "audio/", "video/")
MEDIA_TYPES_EXACT = ("application/pdf",)


def read_meta(meta_path):
    """Return (title, mime) from a TiddlyWiki .meta sidecar."""
    title, mime = None, None
    try:
        with open(meta_path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip() == "":
                    break
                low = line.lower()
                if low.startswith("title:"):
                    title = line.split(":", 1)[1].strip()
                elif low.startswith("type:"):
                    mime = line.split(":", 1)[1].strip()
    except Exception:
        pass
    return title, mime


def is_media(mime, title):
    if mime and (mime.startswith(MEDIA_TYPES) or mime in MEDIA_TYPES_EXACT):
        return True
    guess, _ = mimetypes.guess_type(title or "")
    return bool(guess and (guess.startswith(MEDIA_TYPES) or guess in MEDIA_TYPES_EXACT))


def collect(root):
    """Yield (title, binary_path, mime) for every media tiddler with bytes."""
    for dirpath, _, files in os.walk(root):
        for fn in files:
            if not fn.endswith(".meta"):
                continue
            meta = os.path.join(dirpath, fn)
            binary = meta[:-5]  # strip ".meta"
            if not os.path.exists(binary):
                continue  # orphaned stub: bytes are gone
            title, mime = read_meta(meta)
            if not title:
                continue
            if not is_media(mime, title):
                continue
            if not mime:
                mime = mimetypes.guess_type(title)[0] or "application/octet-stream"
            yield title, binary, mime


def do_store(items, api_base, execute):
    import requests

    url = f"{api_base}/api/media/upload"
    uploaded = deduped = errors = 0
    for title, binary, mime in items:
        if not execute:
            print(f"  [dry] would upload {title}  <=  {os.path.basename(binary)}")
            continue
        try:
            with open(binary, "rb") as fh:
                resp = requests.post(
                    url,
                    files={"file": (title, fh, mime)},
                    data={"visibility": "private"},
                    timeout=120,
                )
            if resp.status_code in (200, 201):
                dd = resp.json().get("deduplicated", False)
                deduped += dd
                uploaded += (not dd)
                flag = "dedup" if dd else "ok"
                print(f"  [{flag}] {title}")
            else:
                errors += 1
                print(f"  [ERR {resp.status_code}] {title}: {resp.text[:80]}")
        except Exception as exc:
            errors += 1
            print(f"  [ERR] {title}: {exc}")
    print(f"\nstore: uploaded={uploaded} deduplicated={deduped} errors={errors}")
    if deduped:
        print("NOTE: deduplicated files already existed by content under another "
              "name. If they still don't resolve by title, set media.filename = "
              "title for those rows (same content hash).")


def do_mount(items, root, execute):
    target_dir = os.path.join(root, "images")
    os.makedirs(target_dir, exist_ok=True) if execute else None
    copied = skipped = 0
    for title, binary, _ in items:
        # by-name external resolver looks up the basename of the reference
        dest = os.path.join(target_dir, os.path.basename(title))
        if os.path.exists(dest):
            skipped += 1
            continue
        if not execute:
            print(f"  [dry] would copy {os.path.basename(binary)} -> images/{os.path.basename(title)}")
            continue
        try:
            shutil.copy2(binary, dest)
            copied += 1
            print(f"  [ok] images/{os.path.basename(title)}")
        except Exception as exc:
            print(f"  [ERR] {title}: {exc}")
    print(f"\nmount: copied={copied} skipped(existing)={skipped}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", help="Path to the TiddlyWiki tiddlers folder")
    ap.add_argument("--mode", choices=["store", "mount"], default="store")
    ap.add_argument("--api-base", default="http://localhost:8000")
    ap.add_argument("--execute", action="store_true", help="Apply changes (default: dry-run)")
    args = ap.parse_args()

    if not os.path.isdir(args.root):
        sys.exit(f"Not a directory: {args.root}")

    items = list(collect(args.root))
    print(f"Found {len(items)} media tiddlers with bytes "
          f"(mode={args.mode}, execute={args.execute})\n")
    if not items:
        return

    if args.mode == "store":
        do_store(items, args.api_base, args.execute)
    else:
        do_mount(items, args.root, args.execute)


if __name__ == "__main__":
    main()
