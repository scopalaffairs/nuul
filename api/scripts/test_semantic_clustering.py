#!/usr/bin/env python3
"""
Test script for the new semantic clustering system
Run this to test the improvements vs traditional clustering
"""

import asyncio
import json
import sys
import os
from datetime import datetime

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from apps.semantic_clustering import SemanticConversationClustering, run_semantic_conversation_clustering
from apps.dynamic_clustering import DynamicClusteringSystem
from apps.cluster_quality_metrics import ClusterQualityEvaluator


async def test_semantic_vs_traditional():
    """
    Compare semantic clustering vs traditional clustering
    """
    print("🧪 TESTING SEMANTIC VS TRADITIONAL CLUSTERING")
    print("=" * 60)
    
    results = {}
    
    try:
        # 1. Run semantic clustering
        print("\n🧠 Running Semantic Conversation Clustering...")
        semantic_system = SemanticConversationClustering()
        semantic_clusters = await semantic_system.run_semantic_clustering()
        
        if semantic_clusters:
            results["semantic"] = {
                "success": True,
                "cluster_count": len(semantic_clusters),
                "clusters": semantic_clusters,
                "system": semantic_system
            }
            print(f"✅ Semantic clustering: {len(semantic_clusters)} clusters created")
        else:
            results["semantic"] = {"success": False, "error": "No clusters created"}
            print("❌ Semantic clustering failed")
            
    except Exception as e:
        print(f"❌ Semantic clustering error: {e}")
        results["semantic"] = {"success": False, "error": str(e)}
    
    try:
        # 2. Run traditional clustering
        print("\n📊 Running Traditional Tag Clustering...")
        traditional_system = DynamicClusteringSystem()
        traditional_result = await traditional_system.auto_update_system()
        
        if traditional_result.get("updated") and traditional_result.get("clusters"):
            results["traditional"] = {
                "success": True,
                "cluster_count": len(traditional_result["clusters"]),
                "clusters": traditional_result["clusters"],
                "system": traditional_system
            }
            print(f"✅ Traditional clustering: {len(traditional_result['clusters'])} clusters created")
        else:
            results["traditional"] = {"success": False, "error": "No clusters created"}
            print("❌ Traditional clustering failed")
            
    except Exception as e:
        print(f"❌ Traditional clustering error: {e}")
        results["traditional"] = {"success": False, "error": str(e)}
    
    # 3. Compare results if both succeeded
    if results.get("semantic", {}).get("success") and results.get("traditional", {}).get("success"):
        print("\n🆚 COMPARING CLUSTERING METHODS")
        print("=" * 40)
        
        semantic_clusters = results["semantic"]["clusters"]
        traditional_clusters = results["traditional"]["clusters"]
        
        print(f"Semantic clusters: {len(semantic_clusters)}")
        print(f"Traditional clusters: {len(traditional_clusters)}")
        
        # Show sample clusters for comparison
        print("\n📊 SEMANTIC CLUSTERS SAMPLE:")
        for i, (cluster_id, cluster_info) in enumerate(list(semantic_clusters.items())[:3]):
            print(f"  {i+1}. {cluster_info.get('name', f'Cluster {cluster_id}')} "
                  f"({cluster_info.get('conversation_count', 0)} conversations)")
            
        print("\n📊 TRADITIONAL CLUSTERS SAMPLE:")  
        for i, (cluster_id, tags) in enumerate(list(traditional_clusters.items())[:3]):
            print(f"  {i+1}. Cluster {cluster_id}: {len(tags)} tags "
                  f"({', '.join(tags[:3])}{'...' if len(tags) > 3 else ''})")
        
        # Quality evaluation would go here if we had the data
        try:
            evaluator = ClusterQualityEvaluator()
            semantic_system = results["semantic"]["system"]
            
            if hasattr(semantic_system, 'conversations_df') and hasattr(semantic_system, 'conversation_embeddings'):
                if semantic_system.conversations_df is not None and semantic_system.conversation_embeddings is not None:
                    print("\n📋 EVALUATING SEMANTIC CLUSTERING QUALITY...")
                    semantic_metrics = evaluator.evaluate_cluster_quality(
                        semantic_clusters, 
                        semantic_system.conversation_embeddings, 
                        semantic_system.conversations_df
                    )
                    results["semantic"]["quality_metrics"] = semantic_metrics
                    
        except Exception as e:
            print(f"⚠️ Quality evaluation failed: {e}")
    
    # 4. Test search capabilities
    print("\n🔍 TESTING SEARCH CAPABILITIES")
    print("=" * 30)
    
    test_queries = ["software development", "restaurant", "health", "travel"]
    
    for query in test_queries:
        print(f"\nSearching for: '{query}'")
        
        if results.get("semantic", {}).get("success"):
            try:
                semantic_system = results["semantic"]["system"]
                semantic_results = await semantic_system.semantic_search_conversations(query, limit=3)
                print(f"  Semantic search: {len(semantic_results)} results")
                
                for i, result in enumerate(semantic_results[:2]):
                    print(f"    {i+1}. {result.get('title', 'N/A')[:50]}... "
                          f"(score: {result.get('similarity_score', 0):.3f})")
                          
            except Exception as e:
                print(f"  Semantic search error: {e}")
        
        # Traditional search would be more complex to implement here
        # as it uses different data structures
    
    # 5. Save test results
    test_results = {
        "timestamp": datetime.utcnow().isoformat(),
        "semantic_success": results.get("semantic", {}).get("success", False),
        "traditional_success": results.get("traditional", {}).get("success", False),
        "semantic_cluster_count": results.get("semantic", {}).get("cluster_count", 0),
        "traditional_cluster_count": results.get("traditional", {}).get("cluster_count", 0),
        "test_completed": True
    }
    
    with open("/tmp/clustering_comparison_test.json", "w") as f:
        json.dump(test_results, f, indent=2, default=str)
    
    print(f"\n✅ TEST COMPLETED - Results saved to /tmp/clustering_comparison_test.json")
    return test_results


async def quick_semantic_test():
    """Quick test of just the semantic clustering"""
    print("⚡ QUICK SEMANTIC CLUSTERING TEST")
    print("=" * 40)
    
    try:
        semantic_system = SemanticConversationClustering()
        
        # Load data
        print("📊 Loading conversation data...")
        success = await semantic_system.load_conversation_data()
        
        if not success:
            print("❌ No conversation data available")
            return
            
        print(f"✅ Loaded {len(semantic_system.conversations_df)} conversations")
        
        # Create embeddings
        print("🧠 Creating semantic embeddings...")
        embeddings = semantic_system.create_conversation_embeddings()
        print(f"✅ Created embeddings: {embeddings.shape}")
        
        # Run clustering
        print("🎯 Running semantic clustering...")
        clusters = await semantic_system.run_semantic_clustering()
        
        if clusters:
            print(f"✅ Created {len(clusters)} semantic clusters")
            
            # Show cluster summary
            for cluster_id, cluster_info in list(clusters.items())[:5]:
                print(f"  📁 {cluster_info.get('name', f'Cluster {cluster_id}')}: "
                      f"{cluster_info.get('conversation_count', 0)} conversations, "
                      f"{cluster_info.get('total_messages', 0)} messages")
        else:
            print("❌ No clusters created")
            
        return clusters
        
    except Exception as e:
        print(f"❌ Quick test failed: {e}")
        import traceback
        traceback.print_exc()
        return None


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Test semantic clustering system")
    parser.add_argument("--quick", action="store_true", help="Run quick test only")
    parser.add_argument("--compare", action="store_true", help="Compare semantic vs traditional")
    
    args = parser.parse_args()
    
    if args.quick:
        result = asyncio.run(quick_semantic_test())
    elif args.compare:
        result = asyncio.run(test_semantic_vs_traditional())
    else:
        # Default: run quick test
        print("Running quick test (use --compare for full comparison)")
        result = asyncio.run(quick_semantic_test())
    
    if result:
        print(f"\n🎯 Test completed successfully!")
    else:
        print(f"\n❌ Test failed or returned no results")
        sys.exit(1)