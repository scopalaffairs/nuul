import json

from apps.classifier import classify_text
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer


class AIClusteringPipeline:

    def tfidf_preclustering(self, tags_list, n_clusters=20):
        """
        Verbesserte Version mit Kontext-Anreicherung
        """
        if len(tags_list) < n_clusters:
            return {i: [tag] for i, tag in enumerate(tags_list)}

        print(f"🔄 Enhanced TF-IDF pre-clustering {len(tags_list)} tags")

        # Reichere Tags mit Kontext an
        enriched_contexts = self.enrich_tags_with_context(
            tags_list, max_context_per_tag=150
        )

        # TF-IDF mit besseren Parametern
        vectorizer = TfidfVectorizer(
            max_features=min(2000, len(tags_list) * 10),  # Adaptive Feature-Anzahl
            stop_words="english",
            ngram_range=(1, 3),  # Erweiterte N-Gramme
            min_df=1,
            max_df=0.7,
            lowercase=True,
            sublinear_tf=True,
            use_idf=True,
        )

        tfidf_matrix = vectorizer.fit_transform(enriched_contexts)

        # Intelligentere Cluster-Anzahl basierend auf Datenstruktur
        n_clusters = min(n_clusters, max(3, len(tags_list) // 5))

        kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=15)
        cluster_labels = kmeans.fit_predict(tfidf_matrix)

        # Clustere und sortiere nach Größe
        clusters = {}
        for tag, cluster_id in zip(tags_list, cluster_labels):
            if cluster_id not in clusters:
                clusters[cluster_id] = []
            clusters[cluster_id].append(tag)

        # Sortiere Cluster nach Größe (größte zuerst)
        sorted_clusters = dict(
            sorted(clusters.items(), key=lambda x: len(x[1]), reverse=True)
        )

        return sorted_clusters

    async def intelligent_clustering(self, tags_list):
        # 1. Quick TF-IDF Pre-Clustering
        rough_clusters = self.tfidf_preclustering(tags_list, n_clusters=20)

        # 2. AI-Refinement für jeden Cluster
        refined_clusters = {}
        for cluster_id, cluster_tags in rough_clusters.items():
            if len(cluster_tags) > 10:  # Nur große Cluster verfeinern
                ai_subclusters = await self.ai_refine_cluster(cluster_tags)
                refined_clusters.update(ai_subclusters)
            else:
                refined_clusters[f"small_{cluster_id}"] = cluster_tags

        return refined_clusters

    async def ai_refine_cluster(self, cluster_tags):
        prompt = f"""
        Diese {len(cluster_tags)} Tags wurden als ähnlich klassifiziert, aber sind zu divers.
        Teile sie in 2-4 semantisch kohärente Untergruppen.
        
        Antworte nur mit JSON:
        {{
            "group_1_name": ["tag1", "tag2", ...],
            "group_2_name": ["tag3", "tag4", ...]
        }}
        
        Tags: {cluster_tags}
        """

        response = await classify_text(prompt)  # Nutze bestehende Funktion
        return json.loads(response["summary"])  # Oder wo auch immer das JSON steht
