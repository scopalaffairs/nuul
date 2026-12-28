#!/usr/bin/env python3
"""
Knowledge Graph Performance Test

Tests performance targets:
- Batch processing: <3min for 1000 messages
- API endpoints: <80ms for cached items
"""

import asyncio
import time
from statistics import mean, median
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from apps.kb_edge_builder import build_edges_batch
from models import get_db, Message
import httpx


async def test_batch_performance():
    """Test batch edge building performance"""
    print("=" * 60)
    print("📊 BATCH PROCESSING PERFORMANCE TEST")
    print("=" * 60)

    db = next(get_db())

    # Get count of messages with embeddings
    embedded_count = db.query(Message).filter(Message.embedding.isnot(None)).count()
    print(f"\n📝 Messages with embeddings: {embedded_count}")

    if embedded_count == 0:
        print("⚠️  No messages with embeddings to test")
        return

    # Test incremental build
    print("\n🔄 Running incremental batch build...")
    start = time.time()
    stats = await build_edges_batch(force=False, k=12)
    elapsed_ms = int((time.time() - start) * 1000)

    print(f"\n✅ Batch Build Complete:")
    print(f"   Messages Processed: {stats['messages_processed']}")
    print(f"   Edges Created: {stats['edges_created']}")
    print(f"   Edges Updated: {stats['edges_updated']}")
    print(f"   Total Time: {stats['total_time_ms']}ms ({elapsed_ms}ms actual)")
    print(f"   Avg per Message: {stats['avg_time_per_message_ms']}ms")

    # Calculate estimated time for 1000 messages
    if stats['messages_processed'] > 0:
        est_1000_ms = (stats['total_time_ms'] / stats['messages_processed']) * 1000
        est_1000_sec = est_1000_ms / 1000

        print(f"\n📈 Estimated Time for 1000 Messages:")
        print(f"   Time: {est_1000_sec:.1f} seconds ({est_1000_sec/60:.1f} minutes)")

        if est_1000_sec < 180:
            print(f"   ✅ PASS: Under 3-minute target")
        else:
            print(f"   ❌ FAIL: Over 3-minute target")
    else:
        print("\n⚠️  No new messages to process, can't estimate 1000-message time")

    db.close()


async def test_api_performance():
    """Test API endpoint performance"""
    print("\n" + "=" * 60)
    print("⚡ API ENDPOINT PERFORMANCE TEST")
    print("=" * 60)

    db = next(get_db())

    # Get a message with edges
    from models import KBEdge
    edge = db.query(KBEdge).first()

    if not edge:
        print("\n⚠️  No edges found, can't test API performance")
        db.close()
        return

    message_id = str(edge.source_id)
    print(f"\n📝 Testing with message: {message_id}")

    base_url = "http://localhost:8000/api"

    async with httpx.AsyncClient(timeout=10.0) as client:
        # Test related items endpoint
        print("\n🔗 Testing /kb/{id}/related endpoint...")
        times = []

        for i in range(10):
            start = time.time()
            response = await client.get(f"{base_url}/kb/{message_id}/related?k=12")
            elapsed_ms = int((time.time() - start) * 1000)
            times.append(elapsed_ms)

            if response.status_code == 200:
                data = response.json()
                print(f"   Request {i+1}: {elapsed_ms}ms (API reported: {data['response_time_ms']}ms)")
            else:
                print(f"   Request {i+1}: ERROR {response.status_code}")

        if times:
            avg_time = mean(times)
            median_time = median(times)
            min_time = min(times)
            max_time = max(times)

            print(f"\n📊 Related Items Performance:")
            print(f"   Average: {avg_time:.1f}ms")
            print(f"   Median: {median_time:.1f}ms")
            print(f"   Min: {min_time}ms")
            print(f"   Max: {max_time}ms")

            if avg_time < 80:
                print(f"   ✅ PASS: Under 80ms target")
            else:
                print(f"   ❌ FAIL: Over 80ms target")

        # Test ego graph endpoint
        print("\n🌐 Testing /kb/{id}/ego-graph endpoint...")
        times = []

        for i in range(10):
            start = time.time()
            response = await client.get(f"{base_url}/kb/{message_id}/ego-graph?depth=1")
            elapsed_ms = int((time.time() - start) * 1000)
            times.append(elapsed_ms)

            if response.status_code == 200:
                data = response.json()
                print(f"   Request {i+1}: {elapsed_ms}ms (API reported: {data['response_time_ms']}ms, {data['node_count']} nodes)")
            else:
                print(f"   Request {i+1}: ERROR {response.status_code}")

        if times:
            avg_time = mean(times)
            median_time = median(times)
            min_time = min(times)
            max_time = max(times)

            print(f"\n📊 Ego Graph Performance:")
            print(f"   Average: {avg_time:.1f}ms")
            print(f"   Median: {median_time:.1f}ms")
            print(f"   Min: {min_time}ms")
            print(f"   Max: {max_time}ms")

            if avg_time < 80:
                print(f"   ✅ PASS: Under 80ms target")
            else:
                print(f"   ❌ FAIL: Over 80ms target")

    db.close()


async def test_kb_stats():
    """Test KB stats endpoint"""
    print("\n" + "=" * 60)
    print("📈 KNOWLEDGE GRAPH STATISTICS")
    print("=" * 60)

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get("http://localhost:8000/api/kb/stats")

        if response.status_code == 200:
            stats = response.json()
            print(f"\n📊 Knowledge Graph Stats:")
            print(f"   Total Edges: {stats['total_edges']}")
            print(f"   Messages with Edges: {stats['messages_with_edges']}")
            print(f"   Total Embedded Messages: {stats['total_embedded_messages']}")
            print(f"   Coverage: {stats['coverage_percentage']}%")
            print(f"   Avg Edges per Message: {stats['avg_edges_per_message']:.2f}")
        else:
            print(f"❌ Failed to fetch stats: {response.status_code}")


async def main():
    """Run all performance tests"""
    print("\n🚀 Knowledge Graph Performance Test Suite")
    print(f"{'=' * 60}\n")

    # Test stats first
    await test_kb_stats()

    # Test batch performance
    await test_batch_performance()

    # Test API performance
    await test_api_performance()

    print("\n" + "=" * 60)
    print("✅ Performance testing complete!")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
