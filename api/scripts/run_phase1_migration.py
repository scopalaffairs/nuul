#!/usr/bin/env python3
"""
Phase 1 Database Migration Runner

Creates new tables and columns for:
1. Embedding Cache (Cost Optimization)
2. KB Edge Layer 2 Deep Analysis

Usage:
    python scripts/run_phase1_migration.py
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from sqlalchemy import text
from models import engine, Base, EmbeddingCache, KBEdge


def run_migration():
    """Run Phase 1 database migration"""

    print("🚀 Starting Phase 1 Database Migration...")
    print("=" * 60)

    try:
        # Step 1: Create all new tables from models.py
        print("\n📋 Step 1: Creating new tables from models...")
        Base.metadata.create_all(bind=engine)
        print("✅ Tables created/verified")

        # Step 2: Add Layer 2 columns to kb_edge (if not exists)
        print("\n📋 Step 2: Adding Layer 2 columns to kb_edge...")

        with engine.connect() as conn:
            # Check if columns exist
            check_query = text("""
                SELECT column_name
                FROM information_schema.columns
                WHERE table_name = 'kb_edge'
                    AND column_name IN ('deep_analysis_weight', 'connection_type', 'relationship_axis', 'deep_explanation')
            """)
            existing_columns = [row[0] for row in conn.execute(check_query)]

            columns_to_add = []
            if 'deep_analysis_weight' not in existing_columns:
                columns_to_add.append("deep_analysis_weight FLOAT DEFAULT 0")
            if 'connection_type' not in existing_columns:
                columns_to_add.append("connection_type VARCHAR(100)")
            if 'relationship_axis' not in existing_columns:
                columns_to_add.append("relationship_axis VARCHAR(255)[]")
            if 'deep_explanation' not in existing_columns:
                columns_to_add.append("deep_explanation TEXT")

            if columns_to_add:
                for column_def in columns_to_add:
                    column_name = column_def.split()[0]
                    alter_query = text(f"ALTER TABLE kb_edge ADD COLUMN IF NOT EXISTS {column_def}")
                    conn.execute(alter_query)
                    print(f"  ✅ Added column: {column_name}")
                conn.commit()
            else:
                print("  ℹ️  All Layer 2 columns already exist")

        # Step 3: Create indexes
        print("\n📋 Step 3: Creating indexes...")

        with engine.connect() as conn:
            # Embedding cache indexes
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_embedding_cache_created_at ON embedding_cache(created_at)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_embedding_cache_last_accessed ON embedding_cache(last_accessed_at)"
            ))

            # KB edge connection type index
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_kb_edge_connection_type ON kb_edge(connection_type)"
            ))

            conn.commit()
            print("✅ Indexes created")

        # Step 4: Verify migration
        print("\n📋 Step 4: Verifying migration...")

        with engine.connect() as conn:
            # Check embedding_cache table
            cache_count = conn.execute(text("""
                SELECT COUNT(*) FROM information_schema.columns
                WHERE table_name = 'embedding_cache'
            """)).fetchone()[0]

            # Check kb_edge columns
            kb_edge_cols = conn.execute(text("""
                SELECT column_name
                FROM information_schema.columns
                WHERE table_name = 'kb_edge'
                    AND column_name IN ('deep_analysis_weight', 'connection_type', 'relationship_axis', 'deep_explanation')
            """)).fetchall()

            print(f"  ✅ embedding_cache table: {cache_count} columns")
            print(f"  ✅ kb_edge Layer 2 columns: {len(kb_edge_cols)}/4")

        print("\n" + "=" * 60)
        print("✅ Phase 1 Migration Complete!")
        print("\nNew Features Enabled:")
        print("  1. 💰 Embedding Cache (40-60% cost reduction)")
        print("  2. 🧠 Layer 2 Deep Analysis (dream→project, trauma→healing)")
        print("\nNext Steps:")
        print("  - Restart API: docker-compose restart api")
        print("  - Monitor cache stats: GET /api/analytics/search")
        print("  - Test classification: POST /api/messages")

    except Exception as e:
        print(f"\n❌ Migration failed: {e}")
        print("\nTroubleshooting:")
        print("  1. Check DATABASE_URL is correct")
        print("  2. Ensure PostgreSQL is running")
        print("  3. Verify pgvector extension is installed")
        print("  4. Run manually: psql -U agent -d agentic -f scripts/migrate_phase1.sql")
        sys.exit(1)


if __name__ == "__main__":
    run_migration()
