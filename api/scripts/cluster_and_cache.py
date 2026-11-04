#!/usr/bin/env python3
"""
Run clustering and cache results for fast API access

This script runs pgvector K-means clustering on all messages and saves
the results to a JSON cache file for instant API access.

Usage:
    python scripts/cluster_and_cache.py

Output:
    /app/data/clustering_state.json (persistent across restarts)
"""

import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from apps.simple_fast_clustering import SimpleFastClustering

# Persistent cache location (mounted volume)
CACHE_PATH = Path("/app/data/clustering_state.json")


def write_cache(data: dict, path: Path = CACHE_PATH) -> None:
    """Replace the cache so a reader never sees half a file: temp file, then atomic rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2, default=str)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


async def main():
    print("=" * 80)
    print("🎨 CLUSTERING WITH CACHE")
    print("=" * 80)
    print()

    print("📊 Initializing clustering...")
    clustering = SimpleFastClustering(max_clusters=10)

    print("🔄 Running pgvector K-means clustering...")
    print("   (This may take 2-5 minutes for ~18k messages)")
    print()

    result = await clustering.cluster_messages()

    if not result["success"]:
        print(f"❌ Clustering failed: {result.get('error')}")
        return 1

    print("✅ Clustering complete!")
    print()

    # Prepare cache data with additional metadata
    cache_data = {
        "clusters": result["clusters"],
        "cluster_count": result["cluster_count"],
        "message_count": result["message_count"],
        "timestamp": datetime.utcnow().isoformat(),
        "status": "available",
        "method": result.get("method", "pgvector_kmeans"),
        "quality_metrics": result.get("quality_metrics", {}),
        "last_update": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    }

    print(f"💾 Saving to cache: {CACHE_PATH}")
    write_cache(cache_data)

    print()
    print("=" * 80)
    print("✅ CACHE UPDATED SUCCESSFULLY")
    print("=" * 80)
    print()
    print(f"📊 Statistics:")
    print(f"   Clusters:     {cache_data['cluster_count']}")
    print(f"   Messages:     {cache_data['message_count']:,}")
    print(f"   Timestamp:    {cache_data['last_update']}")
    print(f"   Cache file:   {CACHE_PATH}")
    print(f"   File size:    {CACHE_PATH.stat().st_size:,} bytes")
    print()
    print("🎯 API endpoint /api/analytics/clusters will now return this data instantly!")
    print()

    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
