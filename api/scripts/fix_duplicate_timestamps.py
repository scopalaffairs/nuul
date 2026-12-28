#!/usr/bin/env python3
"""
Fix duplicate timestamps in ChatGPT conversations by spreading them out chronologically
"""

import asyncio
import asyncpg
from datetime import datetime, timedelta


async def fix_duplicate_timestamps(dry_run: bool = True):
    """
    Fix conversations where all messages have the same timestamp
    """
    
    db_url = "postgresql://agent:secret@postgres:5432/agentic"
    
    print(f"🔧 Starting duplicate timestamp fix")
    print(f"🔍 Dry run mode: {'ON' if dry_run else 'OFF'}")
    
    pool = await asyncpg.create_pool(db_url, min_size=1, max_size=5)
    
    try:
        async with pool.acquire() as conn:
            
            # Find conversations with duplicate timestamps
            problematic_conversations = await conn.fetch("""
                SELECT 
                    c.id as conversation_id,
                    c.session_id,
                    c.title,
                    COUNT(*) as message_count,
                    COUNT(DISTINCT DATE_TRUNC('second', m.created_at)) as unique_timestamps,
                    MIN(m.created_at) as base_timestamp
                FROM conversations c
                JOIN messages m ON c.id = m.conversation_id
                WHERE (c.meta->>'source') = 'chatgpt_production'
                GROUP BY c.id, c.session_id, c.title
                HAVING COUNT(DISTINCT DATE_TRUNC('second', m.created_at)) = 1
                AND COUNT(*) > 1
                ORDER BY COUNT(*) DESC
            """)
            
            print(f"📊 Found {len(problematic_conversations)} conversations with duplicate timestamps")
            
            total_messages_to_fix = 0
            
            for conv in problematic_conversations:
                conversation_id = conv['conversation_id']
                session_id = conv['session_id']
                message_count = conv['message_count'] 
                base_timestamp = conv['base_timestamp']
                
                print(f"\n📋 {session_id[:50]}... ({message_count} messages)")
                
                # Get all messages for this conversation in current order
                messages = await conn.fetch("""
                    SELECT id, created_at, (meta->>'order')::int as message_order
                    FROM messages 
                    WHERE conversation_id = $1
                    ORDER BY 
                        CASE WHEN (meta->>'order')::int IS NOT NULL 
                             THEN (meta->>'order')::int 
                             ELSE 999999 
                        END,
                        created_at, 
                        id
                """, conversation_id)
                
                if not messages:
                    continue
                
                # Calculate new timestamps - spread messages over time
                # Use 1 second intervals to maintain order
                updates = []
                
                for i, msg in enumerate(messages):
                    # New timestamp = base + i seconds
                    new_timestamp = base_timestamp + timedelta(seconds=i)
                    
                    updates.append({
                        'message_id': msg['id'],
                        'old_timestamp': msg['created_at'],
                        'new_timestamp': new_timestamp,
                        'order_index': i
                    })
                
                total_messages_to_fix += len(updates)
                
                # Show sample
                print(f"   Sample: {updates[0]['old_timestamp']} → {updates[0]['new_timestamp']}")
                if len(updates) > 1:
                    print(f"           {updates[-1]['old_timestamp']} → {updates[-1]['new_timestamp']}")
                
                # Apply updates
                if not dry_run:
                    for update in updates:
                        await conn.execute("""
                            UPDATE messages 
                            SET created_at = $1,
                                meta = COALESCE(meta, '{}'::jsonb) || '{"timestamp_fixed": true, "fix_date": "2025-09-09"}'::jsonb
                            WHERE id = $2
                        """, update['new_timestamp'], update['message_id'])
                    
                    print(f"   ✅ Fixed {len(updates)} messages")
            
            print(f"\n📋 SUMMARY:")
            print(f"   Conversations with duplicates: {len(problematic_conversations)}")
            print(f"   Total messages to fix: {total_messages_to_fix}")
            
            if not dry_run:
                print(f"   ✅ All timestamps fixed!")
            else:
                print(f"   🔍 DRY RUN - Run with --execute to apply fixes")
    
    finally:
        await pool.close()


if __name__ == "__main__":
    import sys
    
    execute = "--execute" in sys.argv
    
    asyncio.run(fix_duplicate_timestamps(dry_run=not execute))