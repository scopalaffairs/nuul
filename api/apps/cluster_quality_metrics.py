# Cluster Quality Metrics - Advanced evaluation for semantic clustering

import numpy as np
from typing import Dict, List, Tuple, Optional
from collections import Counter, defaultdict
from datetime import datetime
import pandas as pd
from sklearn.metrics import silhouette_score, calinski_harabasz_score, davies_bouldin_score
from sklearn.metrics.pairwise import cosine_similarity


class ClusterQualityEvaluator:
    """
    Comprehensive cluster quality evaluation with conversation-specific metrics
    """

    def __init__(self):
        self.metrics_history = []

    def evaluate_cluster_quality(
        self,
        clusters: Dict[int, Dict],
        embeddings: np.ndarray,
        conversations_df: pd.DataFrame
    ) -> Dict:
        """
        Comprehensive quality evaluation for conversation clusters
        """
        print("📊 Evaluating cluster quality...")
        
        if not clusters or len(clusters) < 2:
            return {"overall_score": 0, "status": "insufficient_clusters"}
        
        # Convert to labels for sklearn metrics
        labels = self._clusters_to_labels(clusters, conversations_df)
        
        if len(set(labels)) < 2:
            return {"overall_score": 0, "status": "single_cluster"}
        
        # Calculate multiple quality metrics
        metrics = {}
        
        # 1. Traditional clustering metrics
        try:
            metrics['silhouette_score'] = silhouette_score(embeddings, labels)
            metrics['calinski_harabasz_score'] = calinski_harabasz_score(embeddings, labels)
            metrics['davies_bouldin_score'] = davies_bouldin_score(embeddings, labels)
        except Exception as e:
            print(f"⚠️ Traditional metrics failed: {e}")
            metrics.update({
                'silhouette_score': 0,
                'calinski_harabasz_score': 0,
                'davies_bouldin_score': float('inf')
            })
        
        # 2. Conversation-specific metrics
        conv_metrics = self._evaluate_conversation_coherence(clusters, conversations_df)
        metrics.update(conv_metrics)
        
        # 3. Semantic coherence metrics
        semantic_metrics = self._evaluate_semantic_coherence(clusters, conversations_df)
        metrics.update(semantic_metrics)
        
        # 4. Navigation quality metrics
        nav_metrics = self._evaluate_navigation_quality(clusters)
        metrics.update(nav_metrics)
        
        # 5. Calculate overall quality score
        overall_score = self._calculate_overall_score(metrics)
        metrics['overall_score'] = overall_score
        metrics['quality_grade'] = self._get_quality_grade(overall_score)
        metrics['evaluation_timestamp'] = datetime.utcnow().isoformat()
        
        # Store in history
        self.metrics_history.append(metrics)
        
        # Print summary
        self._print_quality_summary(metrics)
        
        return metrics

    def _clusters_to_labels(self, clusters: Dict[int, Dict], conversations_df: pd.DataFrame) -> List[int]:
        """Convert cluster format to labels for sklearn metrics"""
        conv_to_idx = {
            str(conversations_df.iloc[i]['conversation_id']): i 
            for i in range(len(conversations_df))
        }
        
        labels = [-1] * len(conversations_df)
        
        for cluster_id, cluster_info in clusters.items():
            for conv_id in cluster_info['conversation_ids']:
                if conv_id in conv_to_idx:
                    labels[conv_to_idx[conv_id]] = cluster_id
        
        return labels

    def _evaluate_conversation_coherence(self, clusters: Dict[int, Dict], conversations_df: pd.DataFrame) -> Dict:
        """
        Evaluate how well conversations within clusters relate to each other
        """
        coherence_scores = []
        tag_coherence_scores = []
        activity_coherence_scores = []
        
        for cluster_id, cluster_info in clusters.items():
            conv_ids = cluster_info['conversation_ids']
            
            if len(conv_ids) < 2:
                continue
                
            # Get conversations in cluster
            cluster_conversations = conversations_df[
                conversations_df['conversation_id'].astype(str).isin(conv_ids)
            ]
            
            # 1. Tag coherence within cluster
            all_tags = []
            for _, conv in cluster_conversations.iterrows():
                if conv['tags']:
                    all_tags.extend(conv['tags'])
            
            if all_tags:
                tag_counts = Counter(all_tags)
                total_tags = len(all_tags)
                unique_tags = len(tag_counts)
                
                # Higher score for more tag overlap
                tag_coherence = 1.0 - (unique_tags / total_tags) if total_tags > 0 else 0
                tag_coherence_scores.append(max(0, tag_coherence))
            
            # 2. Activity coherence (temporal clustering)
            if 'last_activity' in cluster_conversations.columns:
                activities = pd.to_datetime(cluster_conversations['last_activity'])
                if len(activities) > 1:
                    # Measure temporal clustering
                    time_span = (activities.max() - activities.min()).total_seconds()
                    avg_gap = time_span / len(activities)
                    # Normalize to 0-1 (lower is better for coherence)
                    activity_coherence = max(0, 1.0 - (avg_gap / (30 * 24 * 3600)))  # 30 days baseline
                    activity_coherence_scores.append(activity_coherence)
            
            # 3. Message density coherence
            message_counts = cluster_conversations['message_count'].values
            if len(message_counts) > 1:
                density_variance = np.var(message_counts) / (np.mean(message_counts) + 1)
                density_coherence = max(0, 1.0 - (density_variance / 10))  # Normalize
                coherence_scores.append(density_coherence)
        
        return {
            'conversation_coherence': np.mean(coherence_scores) if coherence_scores else 0,
            'tag_coherence': np.mean(tag_coherence_scores) if tag_coherence_scores else 0,
            'temporal_coherence': np.mean(activity_coherence_scores) if activity_coherence_scores else 0
        }

    def _evaluate_semantic_coherence(self, clusters: Dict[int, Dict], conversations_df: pd.DataFrame) -> Dict:
        """
        Evaluate semantic coherence of topics within clusters
        """
        semantic_scores = []
        topic_diversity_scores = []
        
        for cluster_id, cluster_info in clusters.items():
            conv_ids = cluster_info['conversation_ids']
            
            if len(conv_ids) < 2:
                continue
            
            # Get cluster conversations
            cluster_conversations = conversations_df[
                conversations_df['conversation_id'].astype(str).isin(conv_ids)
            ]
            
            # 1. Topic keyword coherence
            all_words = []
            for _, conv in cluster_conversations.iterrows():
                text = conv['full_text'].lower() if 'full_text' in conv else ""
                words = text.split()[:50]  # First 50 words for efficiency
                all_words.extend(words)
            
            if all_words:
                word_counts = Counter(all_words)
                # Remove very common words
                filtered_words = {word: count for word, count in word_counts.items() 
                                if count > 1 and len(word) > 3}
                
                if filtered_words:
                    # Calculate semantic coherence based on word overlap
                    total_unique_words = len(word_counts)
                    shared_concept_words = len(filtered_words)
                    semantic_coherence = shared_concept_words / total_unique_words if total_unique_words > 0 else 0
                    semantic_scores.append(min(1.0, semantic_coherence * 5))  # Boost score
            
            # 2. Topic diversity within cluster
            tags = cluster_info.get('all_tags', [])
            if tags:
                unique_topics = len(set(tags))
                total_tag_instances = len(tags)
                # Moderate diversity is good (not too focused, not too scattered)
                diversity = unique_topics / total_tag_instances if total_tag_instances > 0 else 0
                optimal_diversity = 0.3  # Target: 30% unique tags
                diversity_score = 1.0 - abs(diversity - optimal_diversity)
                topic_diversity_scores.append(max(0, diversity_score))
        
        return {
            'semantic_coherence': np.mean(semantic_scores) if semantic_scores else 0,
            'topic_diversity': np.mean(topic_diversity_scores) if topic_diversity_scores else 0
        }

    def _evaluate_navigation_quality(self, clusters: Dict[int, Dict]) -> Dict:
        """
        Evaluate how well the clustering supports user navigation
        """
        cluster_sizes = [cluster['conversation_count'] for cluster in clusters.values()]
        
        # 1. Size distribution quality
        mean_size = np.mean(cluster_sizes)
        size_variance = np.var(cluster_sizes)
        
        # Penalize extreme imbalance
        balance_score = max(0, 1.0 - (size_variance / (mean_size ** 2 + 1)))
        
        # 2. Optimal cluster count (for UI navigation)
        n_clusters = len(clusters)
        total_conversations = sum(cluster_sizes)
        
        # Target 5-12 clusters for optimal navigation
        if 5 <= n_clusters <= 12:
            count_score = 1.0
        elif 3 <= n_clusters <= 15:
            count_score = 0.8
        else:
            count_score = max(0, 0.5 - abs(n_clusters - 8) * 0.05)
        
        # 3. Cluster naming quality (based on tag coherence)
        naming_scores = []
        for cluster in clusters.values():
            top_tags = cluster.get('top_tags', [])
            if len(top_tags) >= 2:
                naming_scores.append(1.0)
            elif len(top_tags) == 1:
                naming_scores.append(0.7)
            else:
                naming_scores.append(0.3)
        
        naming_quality = np.mean(naming_scores) if naming_scores else 0
        
        # 4. Coverage quality (no conversations left out)
        coverage_score = 1.0 if all(cluster['conversation_count'] > 0 for cluster in clusters.values()) else 0.8
        
        return {
            'size_balance': balance_score,
            'cluster_count_optimality': count_score,
            'naming_quality': naming_quality,
            'coverage': coverage_score,
            'navigation_score': np.mean([balance_score, count_score, naming_quality, coverage_score])
        }

    def _calculate_overall_score(self, metrics: Dict) -> float:
        """
        Calculate weighted overall quality score
        """
        weights = {
            'silhouette_score': 0.15,
            'conversation_coherence': 0.20,
            'semantic_coherence': 0.25,
            'navigation_score': 0.25,
            'tag_coherence': 0.15
        }
        
        weighted_sum = 0
        total_weight = 0
        
        for metric, weight in weights.items():
            if metric in metrics and metrics[metric] is not None:
                # Normalize scores to 0-1 range
                score = metrics[metric]
                if metric == 'silhouette_score':
                    score = (score + 1) / 2  # Convert -1,1 to 0,1
                elif metric == 'davies_bouldin_score':
                    score = max(0, 1.0 - metrics[metric] / 10)  # Lower is better
                
                weighted_sum += score * weight
                total_weight += weight
        
        return weighted_sum / total_weight if total_weight > 0 else 0

    def _get_quality_grade(self, score: float) -> str:
        """Convert numeric score to letter grade"""
        if score >= 0.9:
            return "A+"
        elif score >= 0.8:
            return "A"
        elif score >= 0.7:
            return "B+"
        elif score >= 0.6:
            return "B"
        elif score >= 0.5:
            return "C+"
        elif score >= 0.4:
            return "C"
        else:
            return "D"

    def _print_quality_summary(self, metrics: Dict):
        """Print comprehensive quality summary"""
        print(f"\n🏆 CLUSTER QUALITY EVALUATION")
        print("=" * 50)
        print(f"Overall Score: {metrics['overall_score']:.3f} ({metrics['quality_grade']})")
        print(f"Evaluation Time: {metrics['evaluation_timestamp']}")
        
        print(f"\n📊 DETAILED METRICS:")
        
        # Core metrics
        print(f"  🎯 Silhouette Score: {metrics.get('silhouette_score', 0):.3f}")
        print(f"  🗣️  Conversation Coherence: {metrics.get('conversation_coherence', 0):.3f}")
        print(f"  🧠 Semantic Coherence: {metrics.get('semantic_coherence', 0):.3f}")
        print(f"  🧭 Navigation Quality: {metrics.get('navigation_score', 0):.3f}")
        
        # Detailed breakdowns
        print(f"\n🔍 COHERENCE BREAKDOWN:")
        print(f"  📋 Tag Coherence: {metrics.get('tag_coherence', 0):.3f}")
        print(f"  ⏰ Temporal Coherence: {metrics.get('temporal_coherence', 0):.3f}")
        print(f"  🎨 Topic Diversity: {metrics.get('topic_diversity', 0):.3f}")
        
        print(f"\n🧭 NAVIGATION BREAKDOWN:")
        print(f"  ⚖️  Size Balance: {metrics.get('size_balance', 0):.3f}")
        print(f"  📊 Cluster Count: {metrics.get('cluster_count_optimality', 0):.3f}")
        print(f"  🏷️  Naming Quality: {metrics.get('naming_quality', 0):.3f}")
        print(f"  📈 Coverage: {metrics.get('coverage', 0):.3f}")
        
        # Recommendations
        self._print_recommendations(metrics)

    def _print_recommendations(self, metrics: Dict):
        """Print actionable recommendations based on quality metrics"""
        print(f"\n💡 RECOMMENDATIONS:")
        
        if metrics['overall_score'] < 0.5:
            print("  🚨 Poor clustering quality detected!")
            
        if metrics.get('silhouette_score', 0) < 0.3:
            print("  • Consider increasing number of clusters or improving feature representation")
            
        if metrics.get('navigation_score', 0) < 0.6:
            print("  • Cluster sizes are unbalanced - consider manual rebalancing")
            
        if metrics.get('semantic_coherence', 0) < 0.4:
            print("  • Low semantic coherence - topics within clusters are too diverse")
            
        if metrics.get('tag_coherence', 0) < 0.5:
            print("  • Poor tag coherence - conversations don't share enough common themes")
            
        if metrics.get('cluster_count_optimality', 0) < 0.7:
            print("  • Suboptimal cluster count for navigation - aim for 5-12 clusters")
            
        if metrics['overall_score'] >= 0.8:
            print("  ✅ Excellent clustering quality! No major improvements needed.")
        elif metrics['overall_score'] >= 0.6:
            print("  ✅ Good clustering quality with minor improvements possible.")

    def compare_clustering_methods(
        self, 
        method_results: Dict[str, Tuple[Dict, np.ndarray, pd.DataFrame]]
    ) -> Dict:
        """
        Compare multiple clustering methods and recommend the best one
        """
        print(f"\n🆚 COMPARING {len(method_results)} CLUSTERING METHODS")
        print("=" * 60)
        
        comparison = {}
        
        for method_name, (clusters, embeddings, conversations_df) in method_results.items():
            print(f"\n📊 Evaluating {method_name}...")
            metrics = self.evaluate_cluster_quality(clusters, embeddings, conversations_df)
            comparison[method_name] = metrics
        
        # Find best method
        best_method = max(comparison.keys(), key=lambda x: comparison[x]['overall_score'])
        
        print(f"\n🏆 COMPARISON SUMMARY:")
        print("=" * 30)
        for method, metrics in sorted(comparison.items(), 
                                    key=lambda x: x[1]['overall_score'], reverse=True):
            score = metrics['overall_score']
            grade = metrics['quality_grade']
            marker = "👑" if method == best_method else "  "
            print(f"{marker} {method}: {score:.3f} ({grade})")
        
        print(f"\n🎯 RECOMMENDED METHOD: {best_method}")
        
        return {
            'comparison': comparison,
            'recommended_method': best_method,
            'best_score': comparison[best_method]['overall_score']
        }