#!/usr/bin/env python3
"""
Batch classify ALL unclassified user messages (not limited to session prefix).

This script:
1. Finds all user messages without classification
2. Classifies them using GPT-4o-mini
3. Stores intent, confidence, summary, and tags
4. Provides progress tracking and cost estimation

Cost estimate for ~40,911 messages:
- Input: $0.15/1M tokens × ~8.2M tokens = $1.23
- Output: $0.60/1M tokens × ~4.1M tokens = $2.46
- TOTAL: ~$3.69 for complete classification
"""

import asyncio
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from models import engine
from apps.classifier import classify_text


async def get_unclassified_count():
    """Get count of unclassified user messages."""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT COUNT(*)
                FROM messages m
                LEFT JOIN classifications c ON c.message_id = m.id
                WHERE m.role = 'user'
                  AND c.id IS NULL
                  AND LENGTH(TRIM(m.content)) >= 20
            """)
        ).first()
        return result[0]


async def get_unclassified_batch(batch_size=100, offset=0):
    """Get batch of unclassified messages."""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT m.id, m.content
                FROM messages m
                LEFT JOIN classifications c ON c.message_id = m.id
                WHERE m.role = 'user'
                  AND c.id IS NULL
                  AND LENGTH(TRIM(m.content)) >= 20
                ORDER BY m.created_at DESC
                LIMIT :limit OFFSET :offset
            """),
            {"limit": batch_size, "offset": offset}
        )
        return [(row.id, row.content) for row in result]


async def classify_and_store(message_id, content, conn):
    """Classify a message and store results."""
    try:
        # Get AI classification
        classification_data = await classify_text(content)

        if classification_data.get("intent") == "api_error":
            return {"success": False, "error": "API error"}

        # Create classification record
        class_id = uuid4()
        conn.execute(
            text("""
                INSERT INTO classifications (id, message_id, intent, confidence, summary, created_at)
                VALUES (:id, :message_id, :intent, :confidence, :summary, NOW())
            """),
            {
                "id": class_id,
                "message_id": message_id,
                "intent": classification_data.get("intent", "unknown"),
                "confidence": classification_data.get("confidence", 0),
                "summary": classification_data.get("summary", ""),
            },
        )

        # Store tags
        tag_count = 0
        for tag in classification_data.get("tags", []):
            if tag and tag.strip() and tag not in ["error", "api_error", "parsing_error"]:
                conn.execute(
                    text("""
                        INSERT INTO classification_tags (id, classification_id, tag)
                        VALUES (:id, :classification_id, :tag)
                    """),
                    {
                        "id": uuid4(),
                        "classification_id": class_id,
                        "tag": tag.strip().lower(),
                    },
                )
                tag_count += 1

        conn.commit()

        return {
            "success": True,
            "intent": classification_data.get("intent"),
            "tags": tag_count,
        }

    except Exception as e:
        conn.rollback()
        return {"success": False, "error": str(e)}


async def main():
    """Main batch classification function."""
    print("=" * 80)
    print("🏷️  BATCH CLASSIFICATION - ALL UNCLASSIFIED MESSAGES")
    print("=" * 80)

    # Get total count
    total_count = await get_unclassified_count()
    print(f"\n📊 Total unclassified messages: {total_count:,}")

    if total_count == 0:
        print("✅ All user messages are already classified!")
        return

    # Estimate cost
    estimated_input_tokens = total_count * 200  # ~200 tokens per message
    estimated_output_tokens = total_count * 100  # ~100 tokens output (intent, summary, tags)
    estimated_cost_input = (estimated_input_tokens / 1_000_000) * 0.15
    estimated_cost_output = (estimated_output_tokens / 1_000_000) * 0.60
    estimated_cost_total = estimated_cost_input + estimated_cost_output

    print(f"\n💰 Cost Estimate (GPT-4o-mini):")
    print(f"   Input tokens:  {estimated_input_tokens:,} × $0.15/1M = ${estimated_cost_input:.2f}")
    print(f"   Output tokens: {estimated_output_tokens:,} × $0.60/1M = ${estimated_cost_output:.2f}")
    print(f"   TOTAL ESTIMATED COST: ${estimated_cost_total:.2f}")

    # Ask for confirmation
    print(f"\n⚠️  This will classify {total_count:,} messages.")
    print("   This improves clustering quality by giving tags to ALL messages.")
    response = input("Continue? (yes/no): ")
    if response.lower() not in ['yes', 'y']:
        print("❌ Cancelled")
        return

    # Process in batches
    batch_size = 100
    processed = 0
    succeeded = 0
    failed = 0
    total_tags = 0

    start_time = datetime.now()

    print(f"\n🚀 Processing in batches of {batch_size}...")
    print(f"Started at: {start_time.strftime('%H:%M:%S')}\n")

    while processed < total_count:
        # Get batch
        batch = await get_unclassified_batch(batch_size, processed)

        if not batch:
            break

        print(f"📦 Batch {processed // batch_size + 1}: Processing {len(batch)} messages...")

        # Process batch
        with engine.connect() as conn:
            for idx, (message_id, content) in enumerate(batch):
                result = await classify_and_store(message_id, content, conn)

                if result["success"]:
                    succeeded += 1
                    total_tags += result.get("tags", 0)
                    if (idx + 1) % 10 == 0:
                        elapsed = (datetime.now() - start_time).total_seconds()
                        rate = processed / elapsed if elapsed > 0 else 0
                        eta_seconds = (total_count - processed) / rate if rate > 0 else 0
                        eta_minutes = eta_seconds / 60

                        print(f"   Progress: {processed}/{total_count} ({processed/total_count*100:.1f}%) "
                              f"| Rate: {rate:.1f} msg/s | ETA: {eta_minutes:.1f} min | Tags: {total_tags}")
                else:
                    failed += 1
                    print(f"   ❌ Failed: {str(message_id)[:8]} - {result.get('error', 'Unknown')}")

                processed += 1

                # Rate limiting
                await asyncio.sleep(0.5)

    # Final stats
    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds()

    print("\n" + "=" * 80)
    print("✅ BATCH CLASSIFICATION COMPLETE")
    print("=" * 80)
    print(f"\n📊 Results:")
    print(f"   Total processed: {processed:,}")
    print(f"   ✅ Succeeded: {succeeded:,}")
    print(f"   ❌ Failed: {failed:,}")
    print(f"   🏷️  Total tags extracted: {total_tags:,}")
    print(f"\n⏱️  Performance:")
    print(f"   Duration: {duration/60:.1f} minutes")
    print(f"   Rate: {processed/duration:.2f} messages/second")

    print(f"\n🎯 Next Steps:")
    print(f"   1. Run clustering update: POST /api/analytics/cluster-update?force=true")
    print(f"   2. Check new clusters in UI")
    print(f"   3. Improved navigation via better tag-based grouping")


if __name__ == "__main__":
    asyncio.run(main())
