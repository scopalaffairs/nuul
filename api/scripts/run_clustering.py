#!/usr/bin/env python3
"""
Run pgvector-based clustering and visualize results.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from apps.simple_fast_clustering import SimpleFastClustering


async def main():
    print("=" * 80)
    print("🎨 PGVECTOR CLUSTERING VISUALIZATION")
    print("=" * 80)

    # Initialize clustering
    clusterer = SimpleFastClustering(max_clusters=10)

    # Run clustering
    result = await clusterer.cluster_messages()

    if not result["success"]:
        print(f"\n❌ Clustering failed: {result.get('error')}")
        return

    print(f"\n✅ Clustering complete!")
    print(f"   Messages: {result['message_count']}")
    print(f"   Clusters: {result['cluster_count']}")
    print(f"   Method: {result['method']}")

    # Display cluster details
    print("\n" + "=" * 80)
    print("📊 CLUSTER DETAILS")
    print("=" * 80)

    for cluster_id, cluster_data in result['clusters'].items():
        print(f"\n🔹 Cluster {cluster_id}:")
        print(f"   Messages: {cluster_data['message_count']}")
        print(f"   Quality:  {cluster_data['quality_score']:.3f}")
        print(f"   Samples:")
        for i, sample in enumerate(cluster_data['content_samples'][:3], 1):
            print(f"     {i}. {sample}")

    # Display quality metrics
    if 'quality_metrics' in result:
        qm = result['quality_metrics']
        print("\n" + "=" * 80)
        print("📈 QUALITY METRICS")
        print("=" * 80)
        print(f"   Silhouette Score:    {qm.get('silhouette_score', 'N/A')}")
        print(f"   Avg Intra-Cluster:   {qm.get('avg_intra_cluster_distance', 'N/A')}")
        print(f"   Avg Inter-Cluster:   {qm.get('avg_inter_cluster_distance', 'N/A')}")


if __name__ == "__main__":
    asyncio.run(main())
