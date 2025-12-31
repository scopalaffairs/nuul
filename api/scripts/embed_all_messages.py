#!/usr/bin/env python3
"""
Batch embed all unembedded messages (user + assistant) with progress tracking and edge building.

This script processes all messages (user + assistant) that don't have embeddings yet,
using the existing MessageIntelligenceService with caching and edge building.

Cost estimate for 17,828 messages:
- ~3.5M tokens (assuming 200 tokens per message)
- $0.02 per 1M tokens = ~$0.07 total
- With 40-60% cache savings = ~$0.03-$0.04 final cost
"""

import asyncio
import sys
from datetime import datetime
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from models import engine, SessionLocal, Message
from apps.message_intelligence import MessageIntelligenceService
from apps.kb_edge_builder import KBEdgeBuilder


async def get_unembedded_count():
    """Get count of messages without embeddings."""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT COUNT(*)
                FROM messages
                WHERE role IN ('user', 'assistant')
                  AND embedding IS NULL
                  AND LENGTH(TRIM(content)) >= 10
            """)
        ).first()
        return result[0]


async def get_unembedded_batch(batch_size=100, offset=0):
    """Get batch of unembedded messages."""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT id, content
                FROM messages
                WHERE role IN ('user', 'assistant')
                  AND embedding IS NULL
                  AND LENGTH(TRIM(content)) >= 10
                ORDER BY created_at DESC
                LIMIT :limit OFFSET :offset
            """),
            {"limit": batch_size, "offset": offset}
        )
        return [(row.id, row.content) for row in result]


async def embed_with_edge_building(message_id, message_content, service, builder, db):
    """Embed a message and build edges."""
    try:
        # Generate embedding
        embed_result = await service.embed_message(message_id, force_reembed=False)

        if "error" in embed_result:
            return {"success": False, "error": embed_result["error"]}

        if embed_result.get("status") == "already_embedded":
            return {"success": True, "status": "skipped", "reason": "already_embedded"}

        # Build edges
        message = db.query(Message).filter(Message.id == message_id).first()
        if message and message.embedding is not None:
            edges_created, edges_updated = await builder._compute_edges_for_message(db, message)
            return {
                "success": True,
                "status": "embedded",
                "edges_created": edges_created,
                "edges_updated": edges_updated
            }

        return {"success": True, "status": "embedded", "edges_created": 0, "edges_updated": 0}

    except Exception as e:
        return {"success": False, "error": str(e)}


async def main():
    """Main batch embedding function."""
    print("=" * 80)
    print("🧠 BATCH EMBEDDING ALL MESSAGES (USER + ASSISTANT)")
    print("=" * 80)

    # Get total count
    total_count = await get_unembedded_count()
    print(f"\n📊 Total unembedded messages: {total_count:,}")

    if total_count == 0:
        print("✅ All messages are already embedded!")
        return

    # Estimate cost
    estimated_tokens = total_count * 200
    estimated_cost_full = (estimated_tokens / 1_000_000) * 0.02
    estimated_cost_cached = estimated_cost_full * 0.4  # 60% cache savings

    print(f"\n💰 Cost Estimate:")
    print(f"   Estimated tokens: {estimated_tokens:,}")
    print(f"   Without cache: ${estimated_cost_full:.4f}")
    print(f"   With cache (40-60% savings): ${estimated_cost_cached:.4f}")

    # Auto-confirm for batch processing
    print(f"\n✅ Auto-confirming: will embed {total_count:,} messages and build edges.")
    # response = input("Continue? (yes/no): ")
    # if response.lower() not in ['yes', 'y']:
    #     print("❌ Cancelled")
    #     return

    # Initialize services
    service = MessageIntelligenceService()
    builder = KBEdgeBuilder(k=12, min_weight=0.1)

    # Process in batches
    batch_size = 100
    processed = 0
    succeeded = 0
    failed = 0
    skipped = 0
    total_edges_created = 0
    total_edges_updated = 0

    start_time = datetime.now()

    print(f"\n🚀 Processing in batches of {batch_size}...")
    print(f"Started at: {start_time.strftime('%H:%M:%S')}\n")

    while processed < total_count:
        # Get batch
        batch = await get_unembedded_batch(batch_size, processed)

        if not batch:
            break

        print(f"📦 Batch {processed // batch_size + 1}: Processing {len(batch)} messages...")

        # Process batch
        db = SessionLocal()
        try:
            for idx, (message_id, content) in enumerate(batch):
                result = await embed_with_edge_building(
                    message_id, content, service, builder, db
                )

                if result["success"]:
                    if result["status"] == "skipped":
                        skipped += 1
                    else:
                        succeeded += 1
                        total_edges_created += result.get("edges_created", 0)
                        total_edges_updated += result.get("edges_updated", 0)
                else:
                    failed += 1
                    print(f"   ❌ Failed: {message_id} - {result.get('error', 'Unknown error')}")

                processed += 1

                # Progress indicator
                if (idx + 1) % 10 == 0:
                    elapsed = (datetime.now() - start_time).total_seconds()
                    rate = processed / elapsed if elapsed > 0 else 0
                    eta_seconds = (total_count - processed) / rate if rate > 0 else 0
                    eta_minutes = eta_seconds / 60

                    print(f"   Progress: {processed}/{total_count} ({processed/total_count*100:.1f}%) "
                          f"| Rate: {rate:.1f} msg/s | ETA: {eta_minutes:.1f} min")

            db.commit()

        except Exception as e:
            print(f"   ❌ Batch error: {e}")
            db.rollback()
        finally:
            db.close()

        # Small delay to avoid overwhelming the API
        await asyncio.sleep(0.5)

    # Final stats
    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds()

    print("\n" + "=" * 80)
    print("✅ BATCH EMBEDDING COMPLETE")
    print("=" * 80)
    print(f"\n📊 Results:")
    print(f"   Total processed: {processed:,}")
    print(f"   ✅ Succeeded: {succeeded:,}")
    print(f"   ⏭️  Skipped: {skipped:,}")
    print(f"   ❌ Failed: {failed:,}")
    print(f"\n🔗 Edge Building:")
    print(f"   Edges created: {total_edges_created:,}")
    print(f"   Edges updated: {total_edges_updated:,}")
    print(f"\n⏱️  Performance:")
    print(f"   Duration: {duration/60:.1f} minutes")
    print(f"   Rate: {processed/duration:.1f} messages/second")
    print(f"\n💾 Results saved to: /tmp/batch_embedding_result.txt")

    # Save results
    with open("/tmp/batch_embedding_result.txt", "w") as f:
        f.write(f"Batch Embedding Results - {end_time.isoformat()}\n")
        f.write(f"Total: {processed}, Succeeded: {succeeded}, Failed: {failed}, Skipped: {skipped}\n")
        f.write(f"Edges: {total_edges_created} created, {total_edges_updated} updated\n")
        f.write(f"Duration: {duration/60:.1f} minutes, Rate: {processed/duration:.1f} msg/s\n")


if __name__ == "__main__":
    asyncio.run(main())
