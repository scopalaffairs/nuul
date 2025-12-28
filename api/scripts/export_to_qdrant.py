#!/usr/bin/env python3
"""
Manual Qdrant Export Script

Curates and exports high-signal content from pgvector to Qdrant.

Usage:
    # Export recent high-signal messages (last 7 days)
    python scripts/export_to_qdrant.py --type messages --days 7

    # Export all high-signal messages (full refresh)
    python scripts/export_to_qdrant.py --type messages --all

    # Export assistant reflections
    python scripts/export_to_qdrant.py --type reflections --limit 500

    # Full refresh of all collections
    python scripts/export_to_qdrant.py --full-refresh

    # Check export status
    python scripts/export_to_qdrant.py --status

Architecture:
    pgvector → Qdrant (one-way)
    No automatic mirroring, manual/scheduled exports only
"""

import asyncio
import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Add api directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from models import SessionLocal
from infrastructure.external_apis.qdrant_client import QdrantClientWrapper
from infrastructure.export_services.qdrant_export_service import (
    QdrantExportService,
    export_latest_high_signal_messages,
    refresh_all_curated_exports
)
from config import get_settings


def print_stats(stats, label: str):
    """Pretty print export statistics."""
    print(f"\n{'='*60}")
    print(f"📊 {label}")
    print(f"{'='*60}")
    print(f"Collection:      {stats.collection}")
    print(f"✅ Exported:     {stats.exported_count}")
    print(f"⏭️  Skipped:      {stats.skipped_count}")
    print(f"❌ Errors:       {stats.error_count}")
    print(f"⏱️  Duration:     {stats.duration_seconds:.2f}s")
    print(f"🕐 Timestamp:    {stats.timestamp.isoformat()}")
    print(f"{'='*60}\n")


async def export_messages(days: int = None, limit: int = None, all_messages: bool = False):
    """Export high-signal messages."""
    import os
    qdrant_url = os.getenv("QDRANT_URL", "http://qdrant:6333")
    qdrant = QdrantClientWrapper(url=qdrant_url)

    db = SessionLocal()
    try:
        service = QdrantExportService(qdrant, db)

        if all_messages:
            print("🚀 Exporting ALL high-signal messages (full refresh)...")
            stats = await service.export_high_signal_messages(
                collection="agentic_dynamic_knowledge",
                limit=None
            )
        elif days:
            print(f"🚀 Exporting high-signal messages from last {days} days...")
            since = datetime.now() - timedelta(days=days)
            stats = await service.export_high_signal_messages(
                collection="agentic_dynamic_knowledge",
                limit=limit,
                since=since
            )
        else:
            print(f"🚀 Exporting up to {limit or 1000} high-signal messages...")
            stats = await service.export_high_signal_messages(
                collection="agentic_dynamic_knowledge",
                limit=limit or 1000
            )

        print_stats(stats, "High-Signal Messages Export")
    finally:
        db.close()


async def export_reflections(limit: int = 500):
    """Export assistant reflections."""
    import os
    qdrant_url = os.getenv("QDRANT_URL", "http://qdrant:6333")
    qdrant = QdrantClientWrapper(url=qdrant_url)

    db = SessionLocal()
    try:
        service = QdrantExportService(qdrant, db)

        print(f"💭 Exporting up to {limit} assistant reflections...")
        stats = await service.export_assistant_reflections(
            collection="conversation_memory",
            limit=limit
        )

        print_stats(stats, "Assistant Reflections Export")
    finally:
        db.close()


async def full_refresh():
    """Full refresh of all curated Qdrant collections."""
    print("\n" + "="*60)
    print("🔄 FULL REFRESH - All Curated Qdrant Collections")
    print("="*60)
    print("\nThis will export:")
    print("  • High-signal messages (up to 5000)")
    print("  • Assistant reflections (up to 500)")
    print("\nArchitecture: pgvector → Qdrant (one-way curated export)")
    print("="*60 + "\n")

    import os
    qdrant_url = os.getenv("QDRANT_URL", "http://qdrant:6333")
    qdrant = QdrantClientWrapper(url=qdrant_url)

    db = SessionLocal()
    try:
        results = await refresh_all_curated_exports(qdrant, db)

        for export_type, stats in results.items():
            print_stats(stats, f"{export_type.upper()} Export")

        print("\n✅ Full refresh complete!\n")
    finally:
        db.close()


async def check_status():
    """Check status of all Qdrant collections."""
    import os
    qdrant_url = os.getenv("QDRANT_URL", "http://qdrant:6333")
    qdrant = QdrantClientWrapper(url=qdrant_url)

    db = SessionLocal()
    try:
        service = QdrantExportService(qdrant, db)
        status = await service.get_export_status()

        print("\n" + "="*60)
        print("📊 Qdrant Collections Status")
        print("="*60)
        print(f"\nArchitecture: {status['architecture']}")
        print(f"Timestamp: {status['timestamp']}\n")

        for collection, info in status['collections'].items():
            print(f"\n🗂️  {collection}")
            print(f"   Exists: {'✅' if info.get('exists') else '❌'}")
            if info.get('exists'):
                print(f"   Points: {info.get('points_count', 0):,}")
                print(f"   Status: {info.get('status', 'unknown')}")
            if 'error' in info:
                print(f"   Error: {info['error']}")

        print("\n" + "="*60 + "\n")
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Export curated content from pgvector to Qdrant",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Export recent messages (last 7 days, default limit 1000)
  python scripts/export_to_qdrant.py --type messages --days 7

  # Export all high-signal messages
  python scripts/export_to_qdrant.py --type messages --all

  # Export 500 assistant reflections
  python scripts/export_to_qdrant.py --type reflections --limit 500

  # Full refresh of all collections
  python scripts/export_to_qdrant.py --full-refresh

  # Check collection status
  python scripts/export_to_qdrant.py --status

Architecture:
  pgvector (Postgres) = Source of truth, all data
  Qdrant = Curated semantic space, UI search
  Flow: pgvector → Qdrant (one-way, no reverse deps)
        """
    )

    parser.add_argument(
        "--type",
        choices=["messages", "reflections"],
        help="Type of content to export"
    )
    parser.add_argument(
        "--days",
        type=int,
        help="Export messages from last N days"
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of items to export"
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Export all qualifying content (full refresh for that type)"
    )
    parser.add_argument(
        "--full-refresh",
        action="store_true",
        help="Full refresh of all Qdrant collections"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Check status of Qdrant collections"
    )

    args = parser.parse_args()

    # Validate arguments
    if not any([args.type, args.full_refresh, args.status]):
        parser.print_help()
        sys.exit(1)

    # Execute requested operation
    if args.status:
        asyncio.run(check_status())
    elif args.full_refresh:
        asyncio.run(full_refresh())
    elif args.type == "messages":
        asyncio.run(export_messages(
            days=args.days,
            limit=args.limit,
            all_messages=args.all
        ))
    elif args.type == "reflections":
        asyncio.run(export_reflections(limit=args.limit or 500))


if __name__ == "__main__":
    main()
