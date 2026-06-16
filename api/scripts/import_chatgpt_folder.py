#!/usr/bin/env python3
"""
Import a ChatGPT export folder into the knowledge base.

Handles:
- Multiple conversations-*.json files
- Image asset mapping (multimodal messages)
- Audio file references (voice inputs)
- Deduplication by original ChatGPT conversation ID
- Proper timestamps from create_time

Usage:
    python import_chatgpt_folder.py                     # auto-detect newest folder in imports/
    python import_chatgpt_folder.py /path/to/folder     # explicit folder
    python import_chatgpt_folder.py --dry-run           # preview without writing
    python import_chatgpt_folder.py --force             # re-import even if already imported

Run from host (not inside Docker) — connects to localhost:5432.
"""

import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import asyncpg

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://agent:secret@localhost:5432/agentic"
)

API_BASE = os.getenv("API_BASE", "http://localhost:8000")

# Repo root → imports/
IMPORTS_DIR = Path(__file__).parent.parent.parent / "imports"


# ---------------------------------------------------------------------------
# Asset mapping
# ---------------------------------------------------------------------------

def build_asset_map(folder: Path) -> Dict[str, Path]:
    """
    Map asset_pointer keys to local file paths.

    Handles two pointer schemes used by OpenAI exports:
      file-service://file-ABC123  ->  file-ABC123-Description.jpg
      sediment://file_HEXHASH    ->  *#file_HEXHASH#*.jpg
    """
    asset_map: Dict[str, Path] = {}

    for f in folder.iterdir():
        if not f.is_file() or f.name.startswith("."):
            continue
        name = f.name

        # file-service scheme: filename starts with "file-<id>-"
        if name.startswith("file-"):
            parts = name.split("-", 2)
            if len(parts) >= 2:
                file_id = f"file-{parts[1]}"
                asset_map[f"file-service://{file_id}"] = f

        # sediment scheme: filename contains "#file_HEXHASH#"
        if "#file_" in name:
            try:
                start = name.index("#file_") + 1  # start of "file_HEX"
                end = name.index("#", start)
                file_key = name[start:end]         # "file_HEXHASH"
                asset_map[f"sediment://{file_key}"] = f
            except ValueError:
                pass

    return asset_map


# ---------------------------------------------------------------------------
# Media upload
# ---------------------------------------------------------------------------

# Cache: local_file_path → media_id (avoid re-uploading the same file)
_upload_cache: Dict[str, str] = {}


async def upload_image(file_path: Path) -> Optional[str]:
    """
    Upload an image file to the media API and return its media_id.
    Returns None if the upload fails (API not reachable, etc.).
    Caches results to avoid duplicate uploads within one import run.
    """
    key = str(file_path)
    if key in _upload_cache:
        return _upload_cache[key]

    try:
        import urllib.request

        boundary = uuid.uuid4().hex
        mime_type = _guess_mime(file_path)

        with open(file_path, "rb") as f:
            file_data = f.read()

        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="visibility"\r\n\r\nprivate\r\n'
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{file_path.name}"\r\n'
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode() + file_data + f"\r\n--{boundary}--\r\n".encode()

        req = urllib.request.Request(
            f"{API_BASE}/api/media/upload",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )

        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read())

        media_id = result.get("media_id")
        if media_id:
            _upload_cache[key] = media_id
            return media_id

    except Exception as e:
        print(f"    [upload failed: {file_path.name}: {e}]")

    return None


def _guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    return {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png", ".gif": "image/gif",
        ".webp": "image/webp",
    }.get(ext, "application/octet-stream")


def build_audio_map(folder: Path) -> Dict[str, List[Path]]:
    """
    Map conversation UUIDs to their audio files.

    Each conversation UUID subdirectory may contain an audio/ subdir with .wav files.
    """
    audio_map: Dict[str, List[Path]] = {}

    for entry in folder.iterdir():
        if not entry.is_dir():
            continue
        # Check if name looks like a UUID
        name = entry.name
        if len(name) == 36 and name.count("-") == 4:
            audio_dir = entry / "audio"
            if audio_dir.exists():
                wav_files = list(audio_dir.glob("*.wav"))
                if wav_files:
                    audio_map[name] = sorted(wav_files)

    return audio_map


# ---------------------------------------------------------------------------
# Content extraction
# ---------------------------------------------------------------------------

async def extract_content(msg: Dict, asset_map: Dict[str, Path]) -> Tuple[str, List[Dict]]:
    """
    Extract text content from a message, handling multimodal parts.

    Images are uploaded to the media API and embedded as [img[media_id]] tokens
    so the UI renders them inline. Falls back to [Bild: filename] if the API
    is not reachable or the file is missing from the export.

    Returns (text_content, image_refs).
    """
    content = msg.get("content", {})
    if not isinstance(content, dict):
        return "", []

    content_type = content.get("content_type", "text")
    image_refs: List[Dict] = []
    text_parts: List[str] = []

    # text / multimodal_text: iterate parts
    parts = content.get("parts", [])
    for part in parts:
        if isinstance(part, str):
            if part.strip():
                text_parts.append(part.strip())
        elif isinstance(part, dict):
            ct = part.get("content_type", "")
            if ct == "image_asset_pointer":
                pointer = part.get("asset_pointer", "")
                local_file = asset_map.get(pointer)

                media_id = None
                if local_file and local_file.exists():
                    media_id = await upload_image(local_file)

                if media_id:
                    # Embed as UI-renderable token
                    text_parts.append(f"[img[{media_id}]]")
                else:
                    # Fallback: plain text reference
                    filename = local_file.name if local_file else pointer.split("//")[-1]
                    text_parts.append(f"[Bild: {filename}]")

                image_refs.append({
                    "pointer": pointer,
                    "local_file": str(local_file) if local_file else None,
                    "media_id": media_id,
                    "width": part.get("width"),
                    "height": part.get("height"),
                    "size_bytes": part.get("size_bytes"),
                })

    # code blocks: use the text field
    if content_type == "code":
        code_text = content.get("text", "").strip()
        if code_text:
            text_parts.append(code_text)

    return " ".join(text_parts).strip(), image_refs


async def extract_messages(conv_data: Dict, asset_map: Dict[str, Path]) -> List[Dict]:
    """Extract all user/assistant messages from a conversation's mapping tree."""
    mapping = conv_data.get("mapping", {})
    if not mapping:
        return []

    messages = []
    for node in mapping.values():
        if not isinstance(node, dict):
            continue
        msg = node.get("message")
        if not msg:
            continue

        author = msg.get("author", {})
        role = author.get("role", "").lower() if isinstance(author, dict) else ""
        if role not in ("user", "assistant"):
            continue

        text, image_refs = await extract_content(msg, asset_map)
        if not text or len(text) < 5:
            continue

        messages.append({
            "role": role,
            "content": text,
            "timestamp": msg.get("create_time") or 0,
            "image_refs": image_refs,
        })

    messages.sort(key=lambda x: x["timestamp"])
    for i, m in enumerate(messages):
        m["order"] = i

    return messages


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

async def already_imported(conn: asyncpg.Connection, chatgpt_id: str) -> bool:
    """Check if a conversation with this original ChatGPT ID already exists in DB."""
    row = await conn.fetchrow(
        "SELECT id FROM conversations WHERE meta->>'original_chatgpt_id' = $1 LIMIT 1",
        chatgpt_id,
    )
    return row is not None


async def store_conversation(
    conn: asyncpg.Connection,
    conv_data: Dict,
    messages: List[Dict],
    audio_files: List[Path],
    index: int,
    import_folder_name: str,
) -> str:
    """Insert one conversation and its messages. Returns the new conversation UUID."""

    chatgpt_id = conv_data.get("id") or conv_data.get("conversation_id") or ""
    title = conv_data.get("title") or f"Conversation {index + 1}"
    # Strip non-printable characters from title
    title = "".join(c for c in title if c.isprintable())[:200]

    conv_create_time = conv_data.get("create_time") or 0
    now = datetime.now()
    conv_created_at = (
        datetime.fromtimestamp(conv_create_time)
        if conv_create_time and conv_create_time > 0
        else now
    )

    conv_id = str(uuid.uuid4())
    # session_id encodes the source for later lookups
    session_id = f"chatgpt_{import_folder_name[:40]}_{index}"

    conv_meta = {
        "source": "chatgpt_production",
        "original_chatgpt_id": chatgpt_id,
        "import_folder": import_folder_name,
        "import_timestamp": now.isoformat(),
        "original_create_time": conv_create_time,
    }
    if audio_files:
        conv_meta["audio_files"] = [str(p) for p in audio_files]

    async with conn.transaction():
        await conn.execute(
            """
            INSERT INTO conversations (id, session_id, title, created_at, updated_at, meta)
            VALUES ($1, $2, $3, $4, $5, $6)
            """,
            conv_id, session_id, title,
            conv_created_at, now,
            json.dumps(conv_meta),
        )

        if messages:
            msg_records = []
            for m in messages:
                msg_ts = (
                    datetime.fromtimestamp(m["timestamp"])
                    if m["timestamp"] and m["timestamp"] > 0
                    else conv_created_at + timedelta(seconds=m["order"])
                )
                meta = {
                    "order": m["order"],
                    "source": "chatgpt_production",
                    "original_create_time": m["timestamp"],
                }
                if m["image_refs"]:
                    meta["image_refs"] = m["image_refs"]

                msg_records.append((
                    str(uuid.uuid4()),
                    conv_id,
                    m["role"],
                    m["content"],
                    "chatgpt_production",
                    msg_ts,
                    json.dumps(meta),
                ))

            await conn.executemany(
                """
                INSERT INTO messages
                    (id, conversation_id, role, content, message_type, created_at, meta)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                msg_records,
            )

    return conv_id


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def find_newest_import_folder() -> Optional[Path]:
    """Return the newest (by mtime) folder in imports/ that has no IMPORTED.json marker."""
    if not IMPORTS_DIR.exists():
        return None
    candidates = [
        d for d in IMPORTS_DIR.iterdir()
        if d.is_dir() and not (d / "IMPORTED.json").exists()
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda d: d.stat().st_mtime)


async def run(folder: Path, dry_run: bool, force: bool, skip_classify: bool):
    print(f"Import folder : {folder}")
    print(f"Mode          : {'DRY RUN' if dry_run else 'LIVE'}")
    print(f"Force reimport: {force}")
    print()

    # --- Asset maps ---
    asset_map = build_asset_map(folder)
    audio_map = build_audio_map(folder)
    print(f"Image/media files found : {len(asset_map)}")
    print(f"Conversations with audio: {len(audio_map)}")

    # --- Load JSON files ---
    json_files = sorted(folder.glob("conversations-*.json"))
    if not json_files:
        print("ERROR: No conversations-*.json files found.")
        sys.exit(1)

    all_conversations = []
    for jf in json_files:
        with open(jf) as f:
            data = json.load(f)
        all_conversations.extend(data)
        print(f"  {jf.name}: {len(data)} conversations")

    print(f"\nTotal conversations: {len(all_conversations)}")

    if dry_run:
        # Preview first few
        print("\nSample (first 3 conversations):")
        for conv in all_conversations[:3]:
            chatgpt_id = conv.get("id", "?")
            title = conv.get("title", "Untitled")
            msg_count = len([
                n for n in conv.get("mapping", {}).values()
                if n.get("message") and
                   n["message"].get("author", {}).get("role") in ("user", "assistant")
            ])
            ct = conv.get("create_time", 0)
            ts = datetime.fromtimestamp(ct).strftime("%Y-%m-%d") if ct else "?"
            audio = len(audio_map.get(chatgpt_id, []))
            print(f"  [{ts}] {title[:60]} ({msg_count} msgs, {audio} audio)")
        print("\nDRY RUN complete — no data written.")
        return

    # --- Connect and import ---
    pool = await asyncpg.create_pool(DB_URL, min_size=2, max_size=8)

    stats = {
        "imported": 0,
        "skipped_existing": 0,
        "skipped_empty": 0,
        "errors": 0,
        "messages": 0,
        "images_referenced": 0,
        "audio_referenced": 0,
    }
    imported_conv_ids = []
    import_folder_name = folder.name

    try:
        for i, conv_data in enumerate(all_conversations):
            chatgpt_id = conv_data.get("id") or conv_data.get("conversation_id") or ""

            async with pool.acquire() as conn:
                # Deduplication check
                if not force and chatgpt_id:
                    if await already_imported(conn, chatgpt_id):
                        stats["skipped_existing"] += 1
                        continue

                messages = await extract_messages(conv_data, asset_map)
                if not messages:
                    stats["skipped_empty"] += 1
                    continue

                audio_files = audio_map.get(chatgpt_id, [])
                image_count = sum(len(m["image_refs"]) for m in messages)

                try:
                    conv_id = await store_conversation(
                        conn, conv_data, messages, audio_files, i, import_folder_name
                    )
                    imported_conv_ids.append(conv_id)
                    stats["imported"] += 1
                    stats["messages"] += len(messages)
                    stats["images_referenced"] += image_count
                    stats["audio_referenced"] += len(audio_files)

                except Exception as e:
                    stats["errors"] += 1
                    title = conv_data.get("title", "?")[:50]
                    print(f"  ERROR [{i}] {title}: {e}")

            if (i + 1) % 100 == 0 or (i + 1) == len(all_conversations):
                pct = (i + 1) / len(all_conversations) * 100
                print(
                    f"  {i+1}/{len(all_conversations)} ({pct:.0f}%) — "
                    f"{stats['imported']} imported, "
                    f"{stats['skipped_existing']} skipped, "
                    f"{stats['errors']} errors"
                )

    finally:
        await pool.close()

    print(f"\nImport complete:")
    print(f"  Conversations imported : {stats['imported']}")
    print(f"  Messages imported      : {stats['messages']}")
    print(f"  Skipped (exists)       : {stats['skipped_existing']}")
    print(f"  Skipped (empty)        : {stats['skipped_empty']}")
    print(f"  Errors                 : {stats['errors']}")
    print(f"  Images referenced      : {stats['images_referenced']}")
    print(f"  Audio files referenced : {stats['audio_referenced']}")

    if not skip_classify:
        print(
            f"\nNext step: classify imported conversations via:\n"
            f"  curl -X POST 'http://localhost:8000/api/bulk-import/classify-bulk/chatgpt_{import_folder_name[:40]}'"
        )

    # Write marker
    marker = folder / "IMPORTED.json"
    marker.write_text(json.dumps({
        "imported_at": datetime.now().isoformat(),
        "stats": stats,
        "conversation_ids_sample": imported_conv_ids[:10],
    }, indent=2))
    print(f"\nMarker written: {marker}")


def main():
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    force = "--force" in args
    skip_classify = "--no-classify" in args

    # Remove flags, remaining positional arg is folder path
    positional = [a for a in args if not a.startswith("--")]

    if positional:
        folder = Path(positional[0]).expanduser().resolve()
    else:
        folder = find_newest_import_folder()
        if not folder:
            print(f"No unimported folder found in {IMPORTS_DIR}")
            print("Usage: python import_chatgpt_folder.py [folder_path] [--dry-run] [--force]")
            sys.exit(1)
        print(f"Auto-detected folder: {folder.name}")

    if not folder.exists():
        print(f"ERROR: Folder not found: {folder}")
        sys.exit(1)

    asyncio.run(run(folder, dry_run, force, skip_classify))


if __name__ == "__main__":
    main()
