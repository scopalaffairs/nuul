#!/usr/bin/env python3
"""
K-Value and Min-Weight Optimization for pgvector Clustering

Tests different combinations of K (top neighbors) and min_weight (threshold)
to find optimal parameters for cluster quality.

Analysis metrics:
- Cluster count and size distribution
- Average cluster cohesion (intra-cluster similarity)
- Cluster separation (inter-cluster distance)
- Edge quality distribution
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from models import engine
import pandas as pd


def analyze_edge_quality(k, min_weight):
    """Analyze edge quality for given parameters."""
    with engine.connect() as conn:
        # Get edge statistics
        result = conn.execute(text(f"""
            WITH edge_stats AS (
                SELECT
                    source_id,
                    COUNT(*) as edge_count,
                    AVG(weight) as avg_weight,
                    MAX(weight) as max_weight,
                    MIN(weight) as min_weight
                FROM kb_edge
                WHERE weight >= :min_weight
                GROUP BY source_id
                HAVING COUNT(*) <= :k
            )
            SELECT
                COUNT(*) as messages_connected,
                ROUND(AVG(edge_count)::numeric, 2) as avg_edges,
                ROUND(AVG(avg_weight)::numeric, 3) as avg_edge_quality,
                ROUND(MIN(avg_weight)::numeric, 3) as min_avg_quality,
                ROUND(MAX(avg_weight)::numeric, 3) as max_avg_quality
            FROM edge_stats
        """), {"k": k, "min_weight": min_weight})

        row = result.first()
        return {
            "k": k,
            "min_weight": min_weight,
            "messages_connected": row[0] or 0,
            "avg_edges": float(row[1] or 0),
            "avg_edge_quality": float(row[2] or 0),
            "min_avg_quality": float(row[3] or 0),
            "max_avg_quality": float(row[4] or 0)
        }


def main():
    """Test different K and min_weight combinations."""

    print("=" * 80)
    print("🔬 K-VALUE & MIN-WEIGHT OPTIMIZATION")
    print("=" * 80)

    # Test parameters
    k_values = [8, 10, 12, 15, 20]
    min_weights = [0.1, 0.2, 0.3, 0.4, 0.5]

    results = []

    print("\n📊 Testing parameter combinations...\n")

    for k in k_values:
        for min_weight in min_weights:
            stats = analyze_edge_quality(k, min_weight)
            results.append(stats)

            print(f"K={k:2d} min_weight={min_weight:.1f} → "
                  f"{stats['messages_connected']:5d} messages, "
                  f"avg_edges={stats['avg_edges']:4.1f}, "
                  f"quality={stats['avg_edge_quality']:.3f}")

    # Convert to DataFrame for analysis
    df = pd.DataFrame(results)

    print("\n" + "=" * 80)
    print("📈 ANALYSIS RESULTS")
    print("=" * 80)

    # Find optimal parameters
    print("\n🎯 Top 5 configurations by edge quality:")
    top_quality = df.nlargest(5, 'avg_edge_quality')
    print(top_quality.to_string(index=False))

    print("\n🎯 Top 5 configurations by coverage (messages connected):")
    top_coverage = df.nlargest(5, 'messages_connected')
    print(top_coverage.to_string(index=False))

    print("\n🎯 Balanced configurations (quality > 0.45, coverage > 10k):")
    balanced = df[(df['avg_edge_quality'] > 0.45) & (df['messages_connected'] > 10000)]
    if len(balanced) > 0:
        print(balanced.to_string(index=False))
    else:
        print("No configurations meet balanced criteria")

    # Recommendations
    print("\n" + "=" * 80)
    print("💡 RECOMMENDATIONS")
    print("=" * 80)

    # Current configuration
    current = df[(df['k'] == 12) & (df['min_weight'] == 0.1)].iloc[0]
    print(f"\n📌 Current: K=12, min_weight=0.1")
    print(f"   Coverage: {current['messages_connected']:,} messages")
    print(f"   Quality:  {current['avg_edge_quality']:.3f} avg edge weight")

    # Best quality
    best_quality = df.loc[df['avg_edge_quality'].idxmax()]
    print(f"\n⭐ Best Quality: K={int(best_quality['k'])}, min_weight={best_quality['min_weight']:.1f}")
    print(f"   Coverage: {int(best_quality['messages_connected']):,} messages")
    print(f"   Quality:  {best_quality['avg_edge_quality']:.3f} avg edge weight")
    print(f"   Improvement: {((best_quality['avg_edge_quality'] / current['avg_edge_quality']) - 1) * 100:.1f}%")

    # Best balanced (quality > 0.45, max coverage)
    balanced_candidates = df[df['avg_edge_quality'] > 0.45]
    if len(balanced_candidates) > 0:
        best_balanced = balanced_candidates.loc[balanced_candidates['messages_connected'].idxmax()]
        print(f"\n⚖️  Best Balanced: K={int(best_balanced['k'])}, min_weight={best_balanced['min_weight']:.1f}")
        print(f"   Coverage: {int(best_balanced['messages_connected']):,} messages")
        print(f"   Quality:  {best_balanced['avg_edge_quality']:.3f} avg edge weight")

    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()
