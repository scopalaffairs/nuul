#!/usr/bin/env python3
"""
Database Cleanup Script
Safely removes empty/unused tables with user confirmation
"""

import os
import sys
from pathlib import Path
from sqlalchemy import create_engine, text
from decouple import config

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))


def get_table_counts(engine):
    """Get row counts for tables to be dropped"""
    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT
                (SELECT COUNT(*) FROM media_access_log) as media_access_log,
                (SELECT COUNT(*) FROM media_embeddings) as media_embeddings,
                (SELECT COUNT(*) FROM media_processing_queue) as media_processing_queue,
                (SELECT COUNT(*) FROM insights) as insights
        """))
        return result.fetchone()


def run_cleanup(engine, force=False):
    """Execute database cleanup"""

    # Get current table counts
    print("\n📊 Checking table row counts...")
    counts = get_table_counts(engine)

    tables_to_drop = {
        'media_access_log': counts.media_access_log,
        'media_embeddings': counts.media_embeddings,
        'media_processing_queue': counts.media_processing_queue,
        'insights': counts.insights
    }

    print("\nTables to be dropped:")
    for table, count in tables_to_drop.items():
        print(f"  - {table}: {count} rows")

    # Check if any tables have data
    has_data = any(count > 0 for count in tables_to_drop.values())

    if has_data:
        print("\n⚠️  WARNING: Some tables have data!")
        non_empty = [name for name, count in tables_to_drop.items() if count > 0]
        print(f"   Tables with data: {', '.join(non_empty)}")

        if not force:
            print("\n❌ Aborting cleanup. Use --force to proceed anyway.")
            return False

    # Ask for confirmation
    if not force:
        print("\n⚠️  This will permanently delete these tables!")
        response = input("Continue? (yes/no): ").strip().lower()

        if response not in ['yes', 'y']:
            print("\n❌ Cleanup cancelled.")
            return False

    # Execute cleanup
    print("\n🗑️  Executing cleanup...")

    script_path = Path(__file__).parent / "cleanup_database.sql"

    with open(script_path, 'r') as f:
        sql_script = f.read()

    # Split script into individual statements
    statements = [stmt.strip() for stmt in sql_script.split(';') if stmt.strip() and not stmt.strip().startswith('--')]

    with engine.begin() as conn:
        for statement in statements:
            # Skip comments
            if statement.startswith('--'):
                continue

            try:
                result = conn.execute(text(statement))

                # Print results for SELECT statements
                if statement.upper().startswith('SELECT'):
                    for row in result:
                        print(f"\n✅ {row[0]}")

            except Exception as e:
                print(f"⚠️  Error executing statement: {e}")
                continue

    print("\n✅ Database cleanup completed!")

    # Verify tables are gone
    print("\n🔍 Verifying cleanup...")
    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name IN ('media_access_log', 'media_embeddings', 'media_processing_queue', 'insights')
            ORDER BY table_name
        """))
        remaining = result.fetchall()

        if remaining:
            print(f"⚠️  Some tables still exist: {[r[0] for r in remaining]}")
        else:
            print("✅ All targeted tables successfully removed")

    return True


def show_tables(engine):
    """Show all tables in database"""
    print("\n📋 Current database tables:")

    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT table_name,
                   pg_size_pretty(pg_total_relation_size(quote_ident(table_name)::regclass)) as size
            FROM information_schema.tables
            WHERE table_schema = 'public'
            ORDER BY table_name
        """))

        for row in result:
            print(f"  - {row.table_name} ({row.size})")


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description='Database cleanup utility')
    parser.add_argument('--force', action='store_true', help='Skip confirmation prompts')
    parser.add_argument('--list', action='store_true', help='List all tables')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be deleted without deleting')

    args = parser.parse_args()

    # Get database URL
    try:
        database_url = config('DATABASE_URL')
    except Exception:
        database_url = 'postgresql://agent:agenticpw@localhost:5432/agentic'

    print("🔧 Database Cleanup Utility")
    print("=" * 50)

    # Create engine
    engine = create_engine(database_url)

    # Test connection
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("✅ Database connection successful")
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        return 1

    # List tables mode
    if args.list:
        show_tables(engine)
        return 0

    # Dry run mode
    if args.dry_run:
        print("\n🧪 DRY RUN MODE - No changes will be made")
        counts = get_table_counts(engine)
        print("\nTables that would be dropped:")
        print(f"  - media_access_log: {counts.media_access_log} rows")
        print(f"  - media_embeddings: {counts.media_embeddings} rows")
        print(f"  - media_processing_queue: {counts.media_processing_queue} rows")
        print(f"  - insights: {counts.insights} rows")
        return 0

    # Run cleanup
    success = run_cleanup(engine, force=args.force)

    return 0 if success else 1


if __name__ == '__main__':
    sys.exit(main())
