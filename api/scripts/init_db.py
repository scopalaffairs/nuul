#!/usr/bin/env python3
"""
Database initialization script
Run this after docker-compose up to ensure everything is set up correctly
"""

import asyncio
import os
import sys
from pathlib import Path

# Add the parent directory to the path so we can import from the API
sys.path.insert(0, str(Path(__file__).parent.parent / "api"))

from models import Base, engine
from sqlalchemy import create_engine, text


async def init_database():
    """Initialize database with tables and basic data"""
    print("🔧 Initializing Agentic Knowledge Database...")

    try:
        # Create all tables
        print("📋 Creating database tables...")
        Base.metadata.create_all(bind=engine)
        print("✅ Database tables created successfully")

        # Check if we can connect and query
        with engine.connect() as conn:
            # Test basic connection
            result = conn.execute(text("SELECT version()"))
            pg_version = result.scalar()
            print(f"📊 Connected to PostgreSQL: {pg_version}")

            # Check if pgvector extension is available
            try:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                print("✅ pgvector extension enabled")
            except Exception as e:
                print(f"⚠️  pgvector extension not available: {e}")

            # Get table counts
            tables = [
                "conversations",
                "messages",
                "classifications",
                "classification_tags",
            ]
            for table in tables:
                try:
                    count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
                    print(f"📈 {table}: {count} records")
                except Exception as e:
                    print(f"❌ Error checking {table}: {e}")

        # Test Qdrant connection
        print("\n🔍 Testing Qdrant connection...")
        try:
            from qdrant_client import QdrantClient

            qdrant_url = os.getenv("QDRANT_URL", "http://localhost:6333")
            client = QdrantClient(url=qdrant_url)

            # Test connection
            collections = client.get_collections()
            print(f"✅ Qdrant connected: {len(collections.collections)} collections")

        except Exception as e:
            print(f"⚠️  Qdrant connection failed: {e}")
            print("   Make sure Qdrant container is running")

        print("\n🎉 Database initialization completed!")
        print("\nNext steps:")
        print("1. Start sending messages through the UI at http://localhost:5173")
        print("2. Check API docs at http://localhost:8000/docs")
        print(
            "3. Run analytics: curl -X POST http://localhost:8000/api/analytics/run-analysis"
        )

    except Exception as e:
        print(f"❌ Database initialization failed: {e}")
        sys.exit(1)


async def health_check():
    """Comprehensive health check of all services"""
    print("🏥 Running system health check...")

    services = {
        "PostgreSQL": "postgresql://agent:secret@localhost:5432/agentic",
        "API": "http://localhost:8000/health",
        "Frontend": "http://localhost:5173",
        "Qdrant": "http://localhost:6333/health",
    }

    for service, url in services.items():
        try:
            if service == "PostgreSQL":
                # Test database connection
                engine = create_engine(url)
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                print(f"✅ {service}: Connected")
            else:
                # Test HTTP endpoints
                import httpx

                async with httpx.AsyncClient() as client:
                    response = await client.get(url, timeout=5.0)
                    if response.status_code == 200:
                        print(f"✅ {service}: Running")
                    else:
                        print(f"⚠️  {service}: Status {response.status_code}")
        except Exception as e:
            print(f"❌ {service}: {str(e)}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Database management script")
    parser.add_argument("command", choices=["init", "health"], help="Command to run")
    args = parser.parse_args()

    if args.command == "init":
        asyncio.run(init_database())
    elif args.command == "health":
        asyncio.run(health_check())
