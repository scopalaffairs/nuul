import asyncio
import json
from typing import Dict, List

import numpy as np
from apps.classifier import classify_text
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score


class AIClusteringPipeline:
    """
    Advanced AI-powered clustering pipeline that solves the massive cluster problem
    """

    def __init__(self):
        self.vectorizer = None

    def enrich_tags_with_context(
        self, tags_list: List[str], max_context_per_tag: int = 150
    ) -> List[str]:
        """
        Enrich tags with synthetic context to improve clustering
        """
        enriched_contexts = []

        for tag in tags_list:
            # Create synthetic context based on tag patterns and semantics
            context_parts = [tag]  # Start with the tag itself

            # Add semantic expansions
            if any(
                word in tag.lower()
                for word in ["restaurant", "essen", "food", "kitchen"]
            ):
                context_parts.extend(
                    ["dining", "cuisine", "meal", "cooking", "restaurant"]
                )
            elif any(
                word in tag.lower()
                for word in ["software", "code", "programming", "tech"]
            ):
                context_parts.extend(
                    ["technology", "development", "programming", "software", "coding"]
                )
            elif any(
                word in tag.lower()
                for word in ["gedanken", "thoughts", "thinking", "mind"]
            ):
                context_parts.extend(
                    ["reflection", "contemplation", "mental", "cognitive", "thinking"]
                )
            elif any(
                word in tag.lower() for word in ["work", "job", "career", "business"]
            ):
                context_parts.extend(
                    ["professional", "workplace", "career", "business", "employment"]
                )
            elif any(
                word in tag.lower()
                for word in ["health", "medical", "doctor", "treatment"]
            ):
                context_parts.extend(
                    ["healthcare", "medical", "wellness", "treatment", "health"]
                )
            elif any(
                word in tag.lower()
                for word in ["travel", "trip", "vacation", "journey"]
            ):
                context_parts.extend(
                    ["tourism", "journey", "exploration", "adventure", "travel"]
                )

            # Add morphological variations
            tag_words = tag.lower().split()
            for word in tag_words:
                if len(word) > 3:
                    # Add word stems and variations
                    context_parts.extend([word + "ing", word + "ed", word + "s"])

            # Join and truncate to max_context_per_tag
            enriched_context = " ".join(context_parts)[:max_context_per_tag]
            enriched_contexts.append(enriched_context)

        return enriched_contexts

    def tfidf_preclustering(
        self, tags_list: List[str], n_clusters: int = 20
    ) -> Dict[int, List[str]]:
        """
        Improved TF-IDF pre-clustering with better parameters to avoid mega-clusters
        """
        if len(tags_list) < n_clusters:
            return {i: [tag] for i, tag in enumerate(tags_list)}

        print(
            f"🔄 Enhanced TF-IDF pre-clustering {len(tags_list)} tags into {n_clusters} clusters"
        )

        # Enrich tags with context
        enriched_contexts = self.enrich_tags_with_context(
            tags_list, max_context_per_tag=150
        )

        # TF-IDF with parameters optimized to prevent mega-clusters
        self.vectorizer = TfidfVectorizer(
            max_features=min(2000, len(tags_list) * 10),
            stop_words="english",
            ngram_range=(1, 3),  # Extended N-grams for better differentiation
            min_df=1,
            max_df=0.6,  # Lower max_df to reduce common term dominance
            lowercase=True,
            sublinear_tf=True,
            use_idf=True,
            norm="l2",  # L2 normalization for better clustering
        )

        tfidf_matrix = self.vectorizer.fit_transform(enriched_contexts)

        # Dynamic cluster count based on data characteristics
        optimal_clusters = self.calculate_optimal_clusters(
            tfidf_matrix, tags_list, max_clusters=n_clusters
        )

        # Use multiple clustering attempts with different initializations
        best_clustering = self.find_best_clustering(
            tfidf_matrix, tags_list, optimal_clusters
        )

        return best_clustering

    def calculate_optimal_clusters(
        self, tfidf_matrix, tags_list: List[str], max_clusters: int = 20
    ) -> int:
        """
        Calculate optimal number of clusters to prevent mega-clusters
        """
        n_tags = len(tags_list)

        # Conservative approach - more clusters for better distribution
        if n_tags <= 50:
            optimal = min(max_clusters, max(3, n_tags // 3))
        elif n_tags <= 200:
            optimal = min(max_clusters, max(8, n_tags // 4))
        elif n_tags <= 1000:
            optimal = min(max_clusters, max(15, n_tags // 5))
        else:
            optimal = min(max_clusters, max(20, n_tags // 6))

        # Ensure we don't exceed reasonable limits
        optimal = min(optimal, n_tags // 2, max_clusters)
        optimal = max(optimal, 2)

        print(f"📊 Calculated optimal clusters: {optimal} for {n_tags} tags")
        return optimal

    def find_best_clustering(
        self, tfidf_matrix, tags_list: List[str], n_clusters: int
    ) -> Dict[int, List[str]]:
        """
        Find best clustering by trying multiple approaches and preventing mega-clusters
        """
        best_clusters = None
        best_score = -1
        best_max_cluster_size = float("inf")

        # Try multiple clustering configurations
        configurations = [
            {"n_init": 20, "max_iter": 300, "random_state": 42},
            {"n_init": 15, "max_iter": 500, "random_state": 123},
            {"n_init": 10, "max_iter": 200, "random_state": 456},
        ]

        for config in configurations:
            try:
                kmeans = KMeans(n_clusters=n_clusters, **config)
                cluster_labels = kmeans.fit_predict(tfidf_matrix)

                # Create cluster dictionary
                clusters = {}
                for tag, cluster_id in zip(tags_list, cluster_labels):
                    cluster_id = int(cluster_id)
                    if cluster_id not in clusters:
                        clusters[cluster_id] = []
                    clusters[cluster_id].append(tag)

                # Check cluster size distribution
                cluster_sizes = [len(tags) for tags in clusters.values()]
                max_cluster_size = max(cluster_sizes)
                avg_cluster_size = np.mean(cluster_sizes)

                # Score clustering quality (penalize mega-clusters heavily)
                if len(set(cluster_labels)) > 1:
                    silhouette = silhouette_score(tfidf_matrix, cluster_labels)
                else:
                    silhouette = -1

                # Penalty for imbalanced clusters
                size_penalty = (
                    max_cluster_size / avg_cluster_size
                    if avg_cluster_size > 0
                    else float("inf")
                )

                # Combined score (higher is better, but penalize mega-clusters)
                combined_score = silhouette - (size_penalty * 0.1)

                print(
                    f"   Config {config['random_state']}: Silhouette={silhouette:.3f}, "
                    f"Max cluster size={max_cluster_size}, Score={combined_score:.3f}"
                )

                # Select best clustering (prefer balanced clusters)
                if (combined_score > best_score) or (
                    max_cluster_size < best_max_cluster_size
                    and combined_score > best_score * 0.9
                ):
                    best_clusters = clusters
                    best_score = combined_score
                    best_max_cluster_size = max_cluster_size

            except Exception as e:
                print(f"   Clustering config failed: {e}")
                continue

        if best_clusters is None:
            # Fallback: simple clustering
            print("⚠️ All clustering attempts failed, using simple fallback")
            return self.simple_fallback_clustering(tags_list, n_clusters)

        # Post-process to break up mega-clusters
        best_clusters = self.break_up_mega_clusters(
            best_clusters, tfidf_matrix, tags_list
        )

        print(
            f"✅ Best clustering: max cluster size = {max(len(tags) for tags in best_clusters.values())}"
        )
        return best_clusters

    def break_up_mega_clusters(
        self,
        clusters: Dict[int, List[str]],
        tfidf_matrix,
        tags_list: List[str],
        max_cluster_size: int = 100,
    ) -> Dict[int, List[str]]:
        """
        Break up mega-clusters into smaller, more manageable clusters
        """
        new_clusters = {}
        next_cluster_id = max(clusters.keys()) + 1 if clusters else 0

        for cluster_id, cluster_tags in clusters.items():
            if len(cluster_tags) <= max_cluster_size:
                # Keep small clusters as-is
                new_clusters[cluster_id] = cluster_tags
            else:
                # Break up mega-cluster
                print(
                    f"🔨 Breaking up mega-cluster {cluster_id} with {len(cluster_tags)} tags"
                )

                # Get vectors for this cluster's tags
                tag_indices = [
                    i for i, tag in enumerate(tags_list) if tag in cluster_tags
                ]
                cluster_vectors = tfidf_matrix[tag_indices]

                # Sub-cluster the mega-cluster
                n_subclusters = max(
                    2, min(8, len(cluster_tags) // 15)
                )  # Conservative sub-clustering

                try:
                    sub_kmeans = KMeans(
                        n_clusters=n_subclusters, random_state=42, n_init=10
                    )
                    sub_labels = sub_kmeans.fit_predict(cluster_vectors)

                    # Create sub-clusters
                    for sub_label in set(sub_labels):
                        sub_cluster_tags = [
                            cluster_tags[i]
                            for i, label in enumerate(sub_labels)
                            if label == sub_label
                        ]
                        new_clusters[next_cluster_id] = sub_cluster_tags
                        next_cluster_id += 1

                    print(f"   → Split into {n_subclusters} sub-clusters")

                except Exception as e:
                    print(f"   ⚠️ Sub-clustering failed: {e}, keeping original")
                    new_clusters[cluster_id] = cluster_tags

        return new_clusters

    def simple_fallback_clustering(
        self, tags_list: List[str], n_clusters: int
    ) -> Dict[int, List[str]]:
        """
        Simple fallback clustering when advanced methods fail
        """
        print("🔄 Using simple fallback clustering")

        # Simple round-robin distribution
        clusters = {i: [] for i in range(n_clusters)}

        for i, tag in enumerate(tags_list):
            cluster_id = i % n_clusters
            clusters[cluster_id].append(tag)

        return clusters

    async def intelligent_clustering(
        self, tags_list: List[str]
    ) -> Dict[int, List[str]]:
        """
        Main intelligent clustering method with AI refinement
        """
        print(f"🧠 Starting intelligent clustering for {len(tags_list)} tags")

        # 1. Enhanced TF-IDF Pre-Clustering (prevents mega-clusters)
        rough_clusters = self.tfidf_preclustering(
            tags_list, n_clusters=min(25, len(tags_list) // 4)
        )

        # 2. AI-Refinement for large clusters only
        refined_clusters = {}
        cluster_counter = 0

        for cluster_id, cluster_tags in rough_clusters.items():
            if len(cluster_tags) > 15:  # Only refine larger clusters
                print(
                    f"🤖 AI-refining cluster {cluster_id} with {len(cluster_tags)} tags"
                )
                try:
                    ai_subclusters = await self.ai_refine_cluster(cluster_tags)
                    # Add AI-refined subclusters
                    for subcluster_name, subcluster_tags in ai_subclusters.items():
                        if subcluster_tags:  # Only add non-empty clusters
                            refined_clusters[cluster_counter] = subcluster_tags
                            cluster_counter += 1
                except Exception as e:
                    print(f"   ⚠️ AI refinement failed: {e}, keeping original")
                    refined_clusters[cluster_counter] = cluster_tags
                    cluster_counter += 1
            else:
                # Keep small clusters as-is
                refined_clusters[cluster_counter] = cluster_tags
                cluster_counter += 1

        print(f"✅ Final clustering: {len(refined_clusters)} clusters")

        # Final validation - ensure no mega-clusters remain
        validated_clusters = self.validate_final_clustering(refined_clusters)

        return validated_clusters

    def validate_final_clustering(
        self, clusters: Dict[int, List[str]], max_size: int = 50
    ) -> Dict[int, List[str]]:
        """
        Final validation to ensure no mega-clusters remain
        """
        validated = {}
        next_id = 0

        for cluster_id, tags in clusters.items():
            if len(tags) <= max_size:
                validated[next_id] = tags
                next_id += 1
            else:
                # Force split mega-clusters by simple division
                print(f"🚨 Force-splitting mega-cluster with {len(tags)} tags")
                chunk_size = max_size
                for i in range(0, len(tags), chunk_size):
                    chunk = tags[i : i + chunk_size]
                    validated[next_id] = chunk
                    next_id += 1

        return validated

    async def ai_refine_cluster(self, cluster_tags: List[str]) -> Dict[str, List[str]]:
        """
        AI refinement of clusters with better error handling
        """
        # Limit the number of tags sent to AI to avoid token limits
        sample_tags = cluster_tags[:30] if len(cluster_tags) > 30 else cluster_tags

        prompt = f"""
        These {len(sample_tags)} tags were grouped together but need better organization.
        Split them into 2-4 semantically coherent subgroups.
        
        Respond ONLY with valid JSON in this exact format:
        {{
            "group1": ["tag1", "tag2"],
            "group2": ["tag3", "tag4"],
            "group3": ["tag5", "tag6"]
        }}
        
        Tags to organize: {sample_tags}
        """

        try:
            response = await classify_text(prompt)

            # Try to extract JSON from response
            if isinstance(response, dict) and "summary" in response:
                result_text = response["summary"]
            elif isinstance(response, str):
                result_text = response
            else:
                result_text = str(response)

            # Parse JSON
            ai_clusters = json.loads(result_text)

            # If we had more tags than we sent to AI, distribute the remaining ones
            if len(cluster_tags) > len(sample_tags):
                remaining_tags = cluster_tags[30:]
                # Simple distribution of remaining tags
                cluster_keys = list(ai_clusters.keys())
                for i, tag in enumerate(remaining_tags):
                    key = cluster_keys[i % len(cluster_keys)]
                    ai_clusters[key].append(tag)

            return ai_clusters

        except Exception as e:
            print(f"   AI refinement error: {e}")
            # Fallback: simple split
            mid = len(cluster_tags) // 2
            return {"group1": cluster_tags[:mid], "group2": cluster_tags[mid:]}
