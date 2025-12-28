#!/usr/bin/env python3
"""
Build edges in batches to avoid memory issues.
Processes 100 messages at a time until all are done.
"""

import asyncio
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import func, and_
from models import SessionLocal, Message, KBEdgeUpdateLog
from apps.kb_edge_builder import KBEdgeBuilder


async def build_all_edges_in_batches(batch_size=100, force=False):
    """Build edges for all unprocessed messages in batches."""

    print("=" * 80)
    print("🔗 BATCH EDGE BUILDING")
    print("=" * 80)

    builder = KBEdgeBuilder(k=12, min_weight=0.1)

    total_stats = {
        "messages_processed": 0,
        "edges_created": 0,
        "edges_updated": 0,
        "batches": 0
    }

    while True:
        db = SessionLocal()
        try:
            # Get batch of unprocessed messages
            if force:
                messages = db.query(Message).filter(
                    Message.embedding.isnot(None)
                ).limit(batch_size).all()
            else:
                messages = db.query(Message).outerjoin(
                    KBEdgeUpdateLog,
                    Message.id == KBEdgeUpdateLog.message_id
                ).filter(
                    and_(
                        Message.embedding.isnot(None),
                        KBEdgeUpdateLog.message_id.is_(None)
                    )
                ).limit(batch_size).all()

            if not messages:
                print("\n✅ No more messages to process!")
                break

            total_stats["batches"] += 1
            message_ids = [m.id for m in messages]

            print(f"\n📦 Batch {total_stats['batches']}: Processing {len(messages)} messages...")

            # Process this batch
            stats = await builder.build_edges_incremental(db, message_ids=message_ids)

            total_stats["messages_processed"] += stats["messages_processed"]
            total_stats["edges_created"] += stats["edges_created"]
            total_stats["edges_updated"] += stats["edges_updated"]

            print(f"   ✅ Batch complete: {stats['messages_processed']} messages, "
                  f"{stats['edges_updated']} edges in {stats['total_time_ms']}ms")

        except Exception as e:
            print(f"   ❌ Batch error: {e}")
            db.rollback()
        finally:
            db.close()

        # Small delay to avoid overloading
        await asyncio.sleep(0.1)

    # Final stats
    print("\n" + "=" * 80)
    print("✅ BATCH EDGE BUILDING COMPLETE")
    print("=" * 80)
    print(f"\n📊 Total Results:")
    print(f"   Batches: {total_stats['batches']}")
    print(f"   Messages: {total_stats['messages_processed']:,}")
    print(f"   Edges Updated: {total_stats['edges_updated']:,}")
    print(f"   (Note: Using UPSERT, so all operations counted as updates)")


if __name__ == "__main__":
    force = "--force" in sys.argv

    if force:
        print("⚠️  Force mode: Will rebuild ALL edges (slow!)")
        response = input("Continue? (yes/no): ")
        if response.lower() not in ['yes', 'y']:
            print("❌ Cancelled")
            sys.exit(0)

    asyncio.run(build_all_edges_in_batches(batch_size=100, force=force))
