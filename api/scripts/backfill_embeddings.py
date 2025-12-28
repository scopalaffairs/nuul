#!/usr/bin/env python3
"""
Backfill pgvector Embeddings for All Messages

Fills missing embeddings for ALL messages (user + assistant) in pgvector.

Architecture:
    pgvector = Source of truth, needs 100% embedding coverage
    This script: Background job, no changes to search paths

Features:
    - Batch processing (configurable chunk size)
    - Rate limiting (respects OpenAI API limits)
    - Retry logic with exponential backoff
    - Progress logging with ETA
    - Metadata tracking (model, dim, timestamp)

Usage:
    # Dry run (check how many need backfilling)
    python scripts/backfill_embeddings.py --dry-run

    # Backfill all missing embeddings
    python scripts/backfill_embeddings.py --batch-size 1000

    # Backfill specific role only
    python scripts/backfill_embeddings.py --role user --batch-size 500

    # Backfill with smaller chunks (safer for rate limits)
    python scripts/backfill_embeddings.py --batch-size 200 --delay 2.0
"""

import asyncio
import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any
from dataclasses import dataclass

# Add api directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import openai
from openai import AsyncOpenAI, RateLimitError, APIError
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from models import get_db, Message, engine
from config import get_settings


@dataclass
class BackfillStats:
    """Statistics for backfill operation."""
    total_messages: int = 0
    already_embedded: int = 0
    needs_embedding: int = 0
    successfully_embedded: int = 0
    failed: int = 0
    skipped: int = 0
    start_time: datetime = None
    end_time: datetime = None

    @property
    def duration_seconds(self) -> float:
        if not self.start_time or not self.end_time:
            return 0.0
        return (self.end_time - self.start_time).total_seconds()

    @property
    def embeddings_per_second(self) -> float:
        if self.duration_seconds == 0:
            return 0.0
        return self.successfully_embedded / self.duration_seconds

    def print_summary(self):
        """Print comprehensive summary."""
        print("\n" + "="*70)
        print("📊 BACKFILL SUMMARY")
        print("="*70)
        print(f"Total Messages:          {self.total_messages:,}")
        print(f"Already Embedded:        {self.already_embedded:,} ({self._percentage(self.already_embedded, self.total_messages)})")
        print(f"Needed Embedding:        {self.needs_embedding:,}")
        print(f"✅ Successfully Embedded: {self.successfully_embedded:,}")
        print(f"❌ Failed:               {self.failed:,}")
        print(f"⏭️  Skipped:              {self.skipped:,}")
        print(f"\n⏱️  Duration:             {self.duration_seconds:.2f}s")
        print(f"⚡ Rate:                 {self.embeddings_per_second:.2f} embeddings/sec")

        if self.total_messages > 0:
            final_coverage = ((self.already_embedded + self.successfully_embedded) / self.total_messages) * 100
            print(f"\n📈 Final Coverage:       {final_coverage:.2f}%")

        print("="*70 + "\n")

    def _percentage(self, part: int, total: int) -> str:
        if total == 0:
            return "0.00%"
        return f"{(part/total)*100:.2f}%"


class EmbeddingBackfiller:
    """
    Backfills missing embeddings for all messages.

    Rate-limited, retry-safe, with progress tracking.
    """

    def __init__(
        self,
        openai_client: AsyncOpenAI,
        batch_size: int = 1000,
        delay_between_batches: float = 1.0,
        max_retries: int = 3
    ):
        self.client = openai_client
        self.batch_size = batch_size
        self.delay = delay_between_batches
        self.max_retries = max_retries
        self.stats = BackfillStats()

        # Embedding configuration
        self.model = "text-embedding-ada-002"
        self.embedding_dim = 1536

        # Rate limiting (OpenAI limits: ~3000 RPM, 1M TPM)
        self.requests_per_minute = 0
        self.tokens_per_minute = 0
        self.minute_start = time.time()

    async def check_status(self, role: Optional[str] = None) -> Dict[str, int]:
        """
        Check how many messages need embeddings.

        Returns:
            Dict with total, with_embeddings, without_embeddings counts
        """
        with get_db() as db:
            # Total messages
            query = "SELECT COUNT(*) FROM messages"
            if role:
                query += f" WHERE role = '{role}'"
            total = db.execute(text(query)).scalar()

            # Messages with embeddings
            query = "SELECT COUNT(*) FROM messages WHERE embedding IS NOT NULL"
            if role:
                query += f" AND role = '{role}'"
            with_embeddings = db.execute(text(query)).scalar()

            without_embeddings = total - with_embeddings

            return {
                "total": total,
                "with_embeddings": with_embeddings,
                "without_embeddings": without_embeddings,
                "coverage_percent": (with_embeddings / total * 100) if total > 0 else 0
            }

    async def backfill_all(
        self,
        role: Optional[str] = None,
        limit: Optional[int] = None,
        dry_run: bool = False
    ) -> BackfillStats:
        """
        Backfill all missing embeddings.

        Args:
            role: Filter by message role (user/assistant) or None for all
            limit: Max messages to process (for testing)
            dry_run: If True, only check status without processing
        """
        self.stats = BackfillStats()
        self.stats.start_time = datetime.now()

        print("\n" + "="*70)
        print("🚀 pgvector Embedding Backfill")
        print("="*70)
        print(f"Model: {self.model}")
        print(f"Dimension: {self.embedding_dim}")
        print(f"Batch Size: {self.batch_size}")
        print(f"Role Filter: {role or 'ALL'}")
        print(f"Limit: {limit or 'NONE'}")
        print(f"Dry Run: {'YES' if dry_run else 'NO'}")
        print("="*70 + "\n")

        # Check initial status
        status = await self.check_status(role)
        self.stats.total_messages = status["total"]
        self.stats.already_embedded = status["with_embeddings"]
        self.stats.needs_embedding = status["without_embeddings"]

        print(f"📊 Initial Status:")
        print(f"   Total Messages: {status['total']:,}")
        print(f"   With Embeddings: {status['with_embeddings']:,} ({status['coverage_percent']:.2f}%)")
        print(f"   Missing Embeddings: {status['without_embeddings']:,}")
        print()

        if dry_run:
            print("✅ Dry run complete - no embeddings generated")
            self.stats.end_time = datetime.now()
            return self.stats

        if status["without_embeddings"] == 0:
            print("✅ All messages already have embeddings!")
            self.stats.end_time = datetime.now()
            return self.stats

        # Process in batches
        print(f"🔄 Starting backfill in batches of {self.batch_size}...")
        print()

        offset = 0
        batch_num = 0
        total_to_process = min(limit, status["without_embeddings"]) if limit else status["without_embeddings"]

        while True:
            # Get batch of messages without embeddings
            messages = await self._get_messages_without_embeddings(
                role=role,
                limit=self.batch_size,
                offset=0  # Always 0 because we're filling in place
            )

            if not messages:
                break

            batch_num += 1
            batch_size = len(messages)

            print(f"📦 Batch {batch_num}: Processing {batch_size} messages...")

            # Process batch
            batch_stats = await self._process_batch(messages)

            # Update global stats
            self.stats.successfully_embedded += batch_stats["success"]
            self.stats.failed += batch_stats["failed"]
            self.stats.skipped += batch_stats["skipped"]

            # Progress update
            total_processed = self.stats.successfully_embedded + self.stats.failed + self.stats.skipped
            progress_pct = (total_processed / total_to_process) * 100

            print(f"   ✅ Success: {batch_stats['success']}, ❌ Failed: {batch_stats['failed']}, ⏭️  Skipped: {batch_stats['skipped']}")
            print(f"   Progress: {total_processed:,}/{total_to_process:,} ({progress_pct:.1f}%)")

            # ETA calculation
            if self.stats.successfully_embedded > 0:
                elapsed = (datetime.now() - self.stats.start_time).total_seconds()
                rate = self.stats.successfully_embedded / elapsed
                remaining = total_to_process - total_processed
                eta_seconds = remaining / rate if rate > 0 else 0
                print(f"   ⏱️  Rate: {rate:.2f}/s, ETA: {eta_seconds/60:.1f}m")

            print()

            # Check if we've hit the limit
            if limit and total_processed >= limit:
                print(f"⚠️  Reached limit of {limit} messages")
                break

            # Delay between batches to respect rate limits
            if batch_stats["success"] > 0:
                await asyncio.sleep(self.delay)

        self.stats.end_time = datetime.now()

        # Final status check
        final_status = await self.check_status(role)
        print(f"\n📊 Final Status:")
        print(f"   Total Messages: {final_status['total']:,}")
        print(f"   With Embeddings: {final_status['with_embeddings']:,} ({final_status['coverage_percent']:.2f}%)")
        print(f"   Missing Embeddings: {final_status['without_embeddings']:,}")

        self.stats.print_summary()

        return self.stats

    async def _get_messages_without_embeddings(
        self,
        role: Optional[str] = None,
        limit: int = 1000,
        offset: int = 0
    ) -> List[Message]:
        """Get batch of messages without embeddings."""
        with get_db() as db:
            query = db.query(Message).filter(Message.embedding.is_(None))

            if role:
                query = query.filter(Message.role == role)

            query = query.order_by(Message.created_at.asc())
            query = query.limit(limit).offset(offset)

            return query.all()

    async def _process_batch(self, messages: List[Message]) -> Dict[str, int]:
        """
        Process a batch of messages.

        Returns:
            Dict with success, failed, skipped counts
        """
        stats = {"success": 0, "failed": 0, "skipped": 0}

        # Prepare texts for embedding
        texts = []
        valid_messages = []

        for msg in messages:
            if not msg.content or len(msg.content.strip()) == 0:
                stats["skipped"] += 1
                continue

            texts.append(msg.content)
            valid_messages.append(msg)

        if not texts:
            return stats

        # Generate embeddings with retry
        embeddings = await self._generate_embeddings_with_retry(texts)

        if not embeddings:
            stats["failed"] = len(valid_messages)
            return stats

        # Update database
        success_count = await self._update_embeddings(valid_messages, embeddings)
        stats["success"] = success_count
        stats["failed"] = len(valid_messages) - success_count

        return stats

    async def _generate_embeddings_with_retry(
        self,
        texts: List[str],
        retry_count: int = 0
    ) -> Optional[List[List[float]]]:
        """
        Generate embeddings with exponential backoff retry.
        """
        try:
            # Rate limiting check
            await self._check_rate_limits()

            # Generate embeddings
            response = await self.client.embeddings.create(
                model=self.model,
                input=texts
            )

            # Update rate limit counters
            self.requests_per_minute += 1
            # Rough token estimate: ~0.75 tokens per character
            total_chars = sum(len(text) for text in texts)
            estimated_tokens = int(total_chars * 0.75)
            self.tokens_per_minute += estimated_tokens

            # Extract embeddings
            embeddings = [item.embedding for item in response.data]
            return embeddings

        except RateLimitError as e:
            if retry_count >= self.max_retries:
                print(f"   ❌ Rate limit exceeded after {retry_count} retries")
                return None

            # Exponential backoff
            wait_time = (2 ** retry_count) * 2  # 2s, 4s, 8s
            print(f"   ⏳ Rate limited, waiting {wait_time}s... (retry {retry_count + 1}/{self.max_retries})")
            await asyncio.sleep(wait_time)

            return await self._generate_embeddings_with_retry(texts, retry_count + 1)

        except APIError as e:
            if retry_count >= self.max_retries:
                print(f"   ❌ API error after {retry_count} retries: {e}")
                return None

            wait_time = (2 ** retry_count)
            print(f"   ⚠️  API error, retrying in {wait_time}s... ({e})")
            await asyncio.sleep(wait_time)

            return await self._generate_embeddings_with_retry(texts, retry_count + 1)

        except Exception as e:
            print(f"   ❌ Unexpected error generating embeddings: {e}")
            return None

    async def _check_rate_limits(self):
        """Check and enforce rate limits."""
        current_time = time.time()
        elapsed = current_time - self.minute_start

        # Reset counters every minute
        if elapsed >= 60:
            self.requests_per_minute = 0
            self.tokens_per_minute = 0
            self.minute_start = current_time
            return

        # Conservative limits (leave headroom)
        MAX_RPM = 2500  # OpenAI allows 3000, be conservative
        MAX_TPM = 900000  # OpenAI allows 1M, be conservative

        # Check if we're approaching limits
        if self.requests_per_minute >= MAX_RPM:
            wait_time = 60 - elapsed
            print(f"   ⏳ Rate limit: {self.requests_per_minute} RPM, waiting {wait_time:.1f}s...")
            await asyncio.sleep(wait_time)
            self.requests_per_minute = 0
            self.tokens_per_minute = 0
            self.minute_start = time.time()

        if self.tokens_per_minute >= MAX_TPM:
            wait_time = 60 - elapsed
            print(f"   ⏳ Token limit: {self.tokens_per_minute} TPM, waiting {wait_time:.1f}s...")
            await asyncio.sleep(wait_time)
            self.requests_per_minute = 0
            self.tokens_per_minute = 0
            self.minute_start = time.time()

    async def _update_embeddings(
        self,
        messages: List[Message],
        embeddings: List[List[float]]
    ) -> int:
        """
        Update messages with embeddings in database.

        Stores embedding + metadata in messages.meta JSONB field.
        """
        if len(messages) != len(embeddings):
            print(f"   ⚠️  Mismatch: {len(messages)} messages, {len(embeddings)} embeddings")
            return 0

        success_count = 0

        with get_db() as db:
            for msg, embedding in zip(messages, embeddings):
                try:
                    # Prepare metadata
                    meta = msg.meta or {}
                    meta["embedding_model"] = self.model
                    meta["embedding_dim"] = self.embedding_dim
                    meta["embedding_source"] = "backfill_script"
                    meta["backfill_timestamp"] = datetime.now().isoformat()

                    # Update message
                    stmt = (
                        update(Message)
                        .where(Message.id == msg.id)
                        .values(
                            embedding=embedding,
                            embedded_at=datetime.now(),
                            meta=meta
                        )
                    )

                    db.execute(stmt)
                    success_count += 1

                except Exception as e:
                    print(f"   ❌ Failed to update message {msg.id}: {e}")

            db.commit()

        return success_count


async def main():
    parser = argparse.ArgumentParser(
        description="Backfill missing pgvector embeddings for all messages",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Check status (dry run)
  python scripts/backfill_embeddings.py --dry-run

  # Backfill all missing embeddings
  python scripts/backfill_embeddings.py --batch-size 1000

  # Backfill only user messages
  python scripts/backfill_embeddings.py --role user --batch-size 500

  # Backfill only assistant messages
  python scripts/backfill_embeddings.py --role assistant --batch-size 500

  # Test with small limit
  python scripts/backfill_embeddings.py --limit 100 --batch-size 50

  # Slower rate (safer for rate limits)
  python scripts/backfill_embeddings.py --batch-size 200 --delay 2.0

Note: Stores embedding metadata in messages.meta JSONB field:
  - embedding_model: "text-embedding-ada-002"
  - embedding_dim: 1536
  - embedding_source: "backfill_script"
  - backfill_timestamp: ISO timestamp
        """
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Messages per batch (default: 1000, recommended: 200-2000)"
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Delay between batches in seconds (default: 1.0)"
    )
    parser.add_argument(
        "--role",
        choices=["user", "assistant"],
        help="Only backfill specific role (default: all)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Max messages to process (for testing)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check status without processing"
    )

    args = parser.parse_args()

    # Get OpenAI client
    settings = get_settings()
    if not settings.openai_api_key:
        print("❌ OPENAI_API_KEY not configured")
        sys.exit(1)

    openai_client = AsyncOpenAI(api_key=settings.openai_api_key)

    # Create backfiller
    backfiller = EmbeddingBackfiller(
        openai_client=openai_client,
        batch_size=args.batch_size,
        delay_between_batches=args.delay
    )

    # Run backfill
    stats = await backfiller.backfill_all(
        role=args.role,
        limit=args.limit,
        dry_run=args.dry_run
    )

    # Exit code based on success
    if stats.failed > 0:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main())
