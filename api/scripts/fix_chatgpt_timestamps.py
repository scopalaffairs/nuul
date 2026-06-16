#!/usr/bin/env python3
"""
Script to fix ChatGPT conversation timestamps without triggering AI operations
"""

import json
import asyncio
from datetime import datetime
from typing import Dict, List
import asyncpg
from pathlib import Path


async def fix_chatgpt_timestamps(json_file_path: str, dry_run: bool = True):
    """
    Fix timestamps for existing ChatGPT conversations without triggering AI operations
    """
    
    # Database connection
    db_url = "postgresql://agent:secret@postgres:5432/agentic"
    
    print(f"🔧 Starting timestamp fix for {json_file_path}")
    print(f"🔍 Dry run mode: {'ON' if dry_run else 'OFF'}")
    
    # Load and parse JSON
    with open(json_file_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    conversations = extract_conversations_fast(data)
    print(f"📊 Found {len(conversations)} conversations in JSON")
    
    # Connect to database
    pool = await asyncpg.create_pool(db_url, min_size=1, max_size=5)
    
    try:
        async with pool.acquire() as conn:
            
            # Find existing ChatGPT conversations
            existing_conversations = await conn.fetch("""
                SELECT id, session_id, title, created_at, 
                       (meta->>'source_index')::int as source_index
                FROM conversations 
                WHERE (meta->>'source') = 'chatgpt_production'
                ORDER BY created_at
            """)
            
            print(f"📁 Found {len(existing_conversations)} existing ChatGPT conversations in DB")
            
            updates_planned = 0
            messages_to_update = []
            convs_to_update = []

            for i, conv_data in enumerate(conversations):
                # Try to match with existing conversation by index
                matching_conv = None
                for existing in existing_conversations:
                    if existing['source_index'] == i:
                        matching_conv = existing
                        break

                if not matching_conv:
                    print(f"⚠️  No matching conversation found for index {i}")
                    continue

                # --- Conversation timestamp ---
                conv_create_time = conv_data.get("create_time", 0)
                if conv_create_time and conv_create_time > 0:
                    new_conv_ts = datetime.fromtimestamp(conv_create_time)
                    if abs((new_conv_ts - matching_conv['created_at']).total_seconds()) > 60:
                        convs_to_update.append({
                            'conv_id': matching_conv['id'],
                            'old_timestamp': matching_conv['created_at'],
                            'new_timestamp': new_conv_ts,
                            'conv_index': i,
                        })

                # --- Message timestamps ---
                messages = extract_messages_optimized(conv_data)

                if not messages:
                    continue

                # Get existing messages for this conversation
                existing_messages = await conn.fetch("""
                    SELECT id, created_at, (meta->>'order')::int as message_order
                    FROM messages
                    WHERE conversation_id = $1
                    ORDER BY created_at, id
                """, matching_conv['id'])

                print(f"💬 Conversation {i}: {len(messages)} original messages, {len(existing_messages)} in DB")

                # Match messages by order and update timestamps
                for j, original_msg in enumerate(messages):
                    if j < len(existing_messages):
                        existing_msg = existing_messages[j]

                        # Calculate new timestamp from original
                        if original_msg.get("timestamp") and original_msg["timestamp"] > 0:
                            new_timestamp = datetime.fromtimestamp(original_msg["timestamp"])

                            # Check if update is needed
                            if abs((new_timestamp - existing_msg['created_at']).total_seconds()) > 60:
                                messages_to_update.append({
                                    'message_id': existing_msg['id'],
                                    'old_timestamp': existing_msg['created_at'],
                                    'new_timestamp': new_timestamp,
                                    'conv_index': i,
                                    'msg_index': j
                                })
                                updates_planned += 1

            print(f"\n📋 UPDATE SUMMARY:")
            print(f"   Conversations to update: {len(convs_to_update)}")
            print(f"   Messages to update: {updates_planned}")

            if convs_to_update:
                print(f"\n📝 Sample conversation updates:")
                for update in convs_to_update[:5]:
                    print(f"   Conv {update['conv_index']}: "
                          f"{update['old_timestamp']} → {update['new_timestamp']}")

            if updates_planned > 0:
                print(f"\n📝 Sample message updates:")
                for update in messages_to_update[:5]:
                    print(f"   Conv {update['conv_index']}, Msg {update['msg_index']}: "
                          f"{update['old_timestamp']} → {update['new_timestamp']}")

            if not dry_run:
                if convs_to_update:
                    print(f"\n🔄 Updating {len(convs_to_update)} conversation timestamps...")
                    for update in convs_to_update:
                        await conn.execute("""
                            UPDATE conversations
                            SET created_at = $1,
                                meta = meta || '{"conv_timestamp_corrected": true}'::jsonb
                            WHERE id = $2
                        """, update['new_timestamp'], update['conv_id'])
                    print(f"✅ Updated {len(convs_to_update)} conversation timestamps")

                if updates_planned > 0:
                    print(f"\n🔄 Executing {updates_planned} message timestamp updates...")
                    for update in messages_to_update:
                        await conn.execute("""
                            UPDATE messages
                            SET created_at = $1,
                                meta = meta || '{"timestamp_corrected": true}'::jsonb
                            WHERE id = $2
                        """, update['new_timestamp'], update['message_id'])
                    print(f"✅ Successfully updated {updates_planned} message timestamps")

                if not convs_to_update and not updates_planned:
                    print("✅ All timestamps are already correct!")
            else:
                total = len(convs_to_update) + updates_planned
                if total > 0:
                    print(f"\n🔍 DRY RUN - {total} changes pending. Run with --execute to apply.")
                else:
                    print("✅ All timestamps are already correct!")
    
    finally:
        await pool.close()


def extract_conversations_fast(data) -> List[Dict]:
    """Extract conversations from ChatGPT JSON"""
    if isinstance(data, list):
        return data
    elif isinstance(data, dict):
        if "conversations" in data:
            return data["conversations"]
        elif "mapping" in data:
            return [data]
    return []


def extract_messages_optimized(conv_data: Dict) -> List[Dict]:
    """Extract messages with original timestamps"""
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

        # Fast role extraction
        author = msg.get("author", {})
        role = author.get("role", "").lower() if isinstance(author, dict) else ""

        if role not in ["user", "assistant"]:
            continue

        # Fast content extraction
        content = extract_content_optimized(msg)
        if content and len(content) > 10:
            messages.append({
                "role": role,
                "content": content,
                "timestamp": msg.get("create_time", 0),
                "order": len(messages),
            })

    # Sort by timestamp
    messages.sort(key=lambda x: x["timestamp"])

    # Re-assign order after sort
    for i, msg in enumerate(messages):
        msg["order"] = i

    return messages


def extract_content_optimized(msg: Dict) -> str:
    """Extract message content"""
    content = msg.get("content")
    if isinstance(content, dict):
        parts = content.get("parts", [])
        if parts and isinstance(parts, list):
            text_parts = [p for p in parts if isinstance(p, str) and p.strip()]
            if text_parts:
                return " ".join(text_parts).strip()

    for field in ["text", "message"]:
        value = msg.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()

    return ""


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python fix_chatgpt_timestamps.py <path_to_conversations.json> [--execute]")
        sys.exit(1)
    
    json_file = sys.argv[1]
    execute = "--execute" in sys.argv
    
    asyncio.run(fix_chatgpt_timestamps(json_file, dry_run=not execute))