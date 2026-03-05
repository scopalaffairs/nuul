#!/usr/bin/env python3
"""
Retroactively fix timestamps for already-imported ChatGPT conversations.

Matches DB conversations to their original JSON export by original_chatgpt_id
(stored in meta by import_chatgpt_folder.py), then updates created_at on both
conversations and messages from the original create_time values.

Usage:
    # Dry run (safe, shows what would change)
    python fix_chatgpt_timestamps_from_json.py

    # With explicit folder
    python fix_chatgpt_timestamps_from_json.py /path/to/export/folder

    # Apply changes
    python fix_chatgpt_timestamps_from_json.py --execute

    # Fix only conversations from a specific import folder name
    python fix_chatgpt_timestamps_from_json.py --folder-name ba42986f...

Run from host — connects to localhost:5432.
"""

import asyncio
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import asyncpg

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://agent:secret@localhost:5432/agentic"
)

IMPORTS_DIR = Path(__file__).parent.parent.parent / "imports"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def find_newest_import_folder() -> Optional[Path]:
    if not IMPORTS_DIR.exists():
        return None
    candidates = [d for d in IMPORTS_DIR.iterdir() if d.is_dir()]
    if not candidates:
        return None
    return max(candidates, key=lambda d: d.stat().st_mtime)


def load_all_conversations(folder: Path) -> Dict[str, Dict]:
    """Load all conversations from JSON files, keyed by original ChatGPT ID."""
    json_files = sorted(folder.glob("conversations-*.json"))
    conv_map: Dict[str, Dict] = {}

    for jf in json_files:
        with open(jf) as f:
            data = json.load(f)
        for conv in data:
            cid = conv.get("id") or conv.get("conversation_id")
            if cid:
                conv_map[cid] = conv

    return conv_map


def get_message_timestamps(conv_data: Dict) -> Dict[str, float]:
    """
    Build a map of (role, order_index) -> create_time from a conversation's mapping.
    Returns list of (role, create_time) sorted by create_time.
    """
    mapping = conv_data.get("mapping", {})
    msgs = []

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
        ct = msg.get("create_time") or 0
        # Only include messages with actual content
        content = msg.get("content", {})
        has_content = False
        if isinstance(content, dict):
            parts = content.get("parts", [])
            has_content = any(isinstance(p, str) and p.strip() for p in parts)
            if not has_content:
                has_content = bool(content.get("text") or content.get("code"))
        if has_content:
            msgs.append({"role": role, "create_time": ct})

    msgs.sort(key=lambda x: x["create_time"])
    return msgs


# ---------------------------------------------------------------------------
# Main fix logic
# ---------------------------------------------------------------------------

async def fix_timestamps(
    folder: Path,
    execute: bool,
    folder_name_filter: Optional[str],
):
    print(f"Source folder : {folder}")
    print(f"Mode          : {'EXECUTE' if execute else 'DRY RUN'}")
    if folder_name_filter:
        print(f"Filter        : import_folder = {folder_name_filter}")
    print()

    conv_map = load_all_conversations(folder)
    print(f"Loaded {len(conv_map)} conversations from JSON")

    pool = await asyncpg.create_pool(DB_URL, min_size=1, max_size=5)

    stats = {
        "conversations_checked": 0,
        "conversations_fixed": 0,
        "conversations_already_correct": 0,
        "conversations_not_found": 0,
        "messages_fixed": 0,
        "errors": 0,
    }

    try:
        async with pool.acquire() as conn:
            # Find all DB conversations that have original_chatgpt_id in meta
            query = """
                SELECT id, session_id, title, created_at,
                       meta->>'original_chatgpt_id' AS chatgpt_id,
                       meta->>'import_folder' AS import_folder
                FROM conversations
                WHERE meta->>'original_chatgpt_id' IS NOT NULL
            """
            if folder_name_filter:
                query += f" AND meta->>'import_folder' LIKE '%{folder_name_filter}%'"

            db_conversations = await conn.fetch(query)
            print(f"Found {len(db_conversations)} DB conversations with original_chatgpt_id\n")

            for db_conv in db_conversations:
                chatgpt_id = db_conv["chatgpt_id"]
                stats["conversations_checked"] += 1

                # Find matching JSON conversation
                json_conv = conv_map.get(chatgpt_id)
                if not json_conv:
                    stats["conversations_not_found"] += 1
                    continue

                conv_id = db_conv["id"]
                current_created_at = db_conv["created_at"]

                # Determine correct conversation timestamp
                json_create_time = json_conv.get("create_time") or 0
                if not json_create_time or json_create_time <= 0:
                    continue

                correct_conv_ts = datetime.fromtimestamp(json_create_time)

                # Get DB messages for this conversation
                db_messages = await conn.fetch(
                    """
                    SELECT id, created_at, role,
                           (meta->>'order')::int AS msg_order,
                           (meta->>'original_create_time')::float AS original_ts
                    FROM messages
                    WHERE conversation_id = $1
                    ORDER BY
                        COALESCE((meta->>'order')::int, 999999),
                        created_at
                    """,
                    conv_id,
                )

                if not db_messages:
                    continue

                # Build correct message timestamps from JSON
                json_messages = get_message_timestamps(json_conv)

                # Match DB messages to JSON timestamps by position
                # (they're sorted by order/created_at, JSON sorted by create_time)
                needs_fix = False

                # Check if conversation timestamp needs fixing
                if abs((current_created_at - correct_conv_ts).total_seconds()) > 60:
                    needs_fix = True

                # Check message timestamps
                updates = []
                for i, db_msg in enumerate(db_messages):
                    if i < len(json_messages):
                        jct = json_messages[i]["create_time"]
                        if jct and jct > 0:
                            correct_ts = datetime.fromtimestamp(jct)
                        else:
                            correct_ts = correct_conv_ts + timedelta(seconds=i)
                    else:
                        correct_ts = correct_conv_ts + timedelta(seconds=i)

                    diff = abs((db_msg["created_at"] - correct_ts).total_seconds())
                    if diff > 60:
                        needs_fix = True
                        updates.append((db_msg["id"], correct_ts))

                if not needs_fix:
                    stats["conversations_already_correct"] += 1
                    continue

                title = db_conv["title"][:50]
                ts_str = correct_conv_ts.strftime("%Y-%m-%d")
                print(
                    f"  [{ts_str}] {title} — "
                    f"{len(updates)}/{len(db_messages)} messages to fix"
                )

                if execute:
                    try:
                        async with conn.transaction():
                            # Fix conversation timestamp
                            await conn.execute(
                                """
                                UPDATE conversations
                                SET created_at = $1,
                                    meta = meta || '{"timestamp_fixed": true}'::jsonb
                                WHERE id = $2
                                """,
                                correct_conv_ts, conv_id,
                            )

                            # Fix message timestamps
                            for msg_id, correct_ts in updates:
                                await conn.execute(
                                    """
                                    UPDATE messages
                                    SET created_at = $1,
                                        meta = meta || '{"timestamp_fixed": true}'::jsonb
                                    WHERE id = $2
                                    """,
                                    correct_ts, msg_id,
                                )

                        stats["conversations_fixed"] += 1
                        stats["messages_fixed"] += len(updates)

                    except Exception as e:
                        stats["errors"] += 1
                        print(f"    ERROR: {e}")
                else:
                    stats["conversations_fixed"] += 1
                    stats["messages_fixed"] += len(updates)

    finally:
        await pool.close()

    print(f"\nSummary:")
    print(f"  Conversations checked         : {stats['conversations_checked']}")
    print(f"  Conversations {'fixed' if execute else 'would fix'}          : {stats['conversations_fixed']}")
    print(f"  Conversations already correct : {stats['conversations_already_correct']}")
    print(f"  Conversations not in JSON     : {stats['conversations_not_found']}")
    print(f"  Messages {'fixed' if execute else 'would fix'}               : {stats['messages_fixed']}")
    if stats["errors"]:
        print(f"  Errors                        : {stats['errors']}")

    if not execute:
        print(
            "\nRe-run with --execute to apply changes."
        )


def main():
    args = sys.argv[1:]
    execute = "--execute" in args

    folder_name_filter = None
    for i, arg in enumerate(args):
        if arg == "--folder-name" and i + 1 < len(args):
            folder_name_filter = args[i + 1]
            break

    positional = [
        a for a in args
        if not a.startswith("--") and a != folder_name_filter
    ]

    if positional:
        folder = Path(positional[0]).expanduser().resolve()
    else:
        folder = find_newest_import_folder()
        if not folder:
            print(f"No import folder found in {IMPORTS_DIR}")
            print("Usage: python fix_chatgpt_timestamps_from_json.py [folder] [--execute]")
            sys.exit(1)
        print(f"Auto-detected folder: {folder.name}")

    if not folder.exists():
        print(f"ERROR: Folder not found: {folder}")
        sys.exit(1)

    asyncio.run(fix_timestamps(folder, execute, folder_name_filter))


if __name__ == "__main__":
    main()
