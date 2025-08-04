# CPU-optimierte Version - speichere als: api/apps/cpu_analyzer.py

import os

import torch

# Force CPU usage
torch.set_num_threads(1)
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

from apps.knowledge_analyzer import AgenticKnowledgeGraphAnalyzer
from sentence_transformers import SentenceTransformer


class CpuOptimizedAnalyzer(AgenticKnowledgeGraphAnalyzer):
    """
    CPU-optimierte Version des Knowledge Analyzers
    """

    def __init__(self, **kwargs):
        # Kleineres, CPU-freundlicheres Modell
        kwargs.setdefault("embedding_model", "all-MiniLM-L6-v2")
        super().__init__(**kwargs)

        # Torch auf CPU forcieren
        if torch.cuda.is_available():
            print("CUDA available but forcing CPU usage for stability")

        # Sentence Transformer mit CPU-Optimierungen
        self.embedding_model = SentenceTransformer(
            kwargs.get("embedding_model", "all-MiniLM-L6-v2"), device="cpu"  # Force CPU
        )

    def create_embeddings_and_store(self):
        """
        CPU-optimierte Embedding-Erstellung mit kleineren Batches
        """
        print("Creating embeddings (CPU-optimized)...")

        # 1. Message embeddings - kleinere Batches
        message_texts = self.messages_df["content"].tolist()

        # Batch processing für große Datasets
        batch_size = 8  # Kleiner batch size für CPU
        message_embeddings = []

        for i in range(0, len(message_texts), batch_size):
            batch = message_texts[i : i + batch_size]
            print(
                f"Processing batch {i//batch_size + 1}/{(len(message_texts)-1)//batch_size + 1}"
            )

            batch_embeddings = self.embedding_model.encode(
                batch,
                show_progress_bar=False,
                batch_size=batch_size,
                convert_to_numpy=True,
            )
            message_embeddings.extend(batch_embeddings)

        # Store in Qdrant (same as parent class)
        points = []
        for i, (_, message) in enumerate(self.messages_df.iterrows()):
            # Get tags for this message
            message_tags = self.tags_df[self.tags_df["message_id"] == message["id"]][
                "tag"
            ].tolist()

            # Get classification for this message
            classification = self.classifications_df[
                self.classifications_df["message_id"] == message["id"]
            ]

            intent = (
                classification["intent"].iloc[0] if len(classification) > 0 else None
            )
            summary = (
                classification["summary"].iloc[0] if len(classification) > 0 else None
            )

            from qdrant_client.http.models import PointStruct

            point = PointStruct(
                id=str(message["id"]),
                vector=message_embeddings[i].tolist(),
                payload={
                    "content": message["content"],
                    "conversation_id": str(message["conversation_id"]),
                    "role": message["role"],
                    "message_type": message["message_type"],
                    "created_at": message["created_at"].isoformat(),
                    "tags": message_tags,
                    "intent": intent,
                    "summary": summary,
                    "type": "message",
                },
            )
            points.append(point)

        # Batch upload to Qdrant
        if points:
            # Upload in smaller batches
            upload_batch_size = 50
            for i in range(0, len(points), upload_batch_size):
                batch_points = points[i : i + upload_batch_size]
                self.qdrant_client.upsert(
                    collection_name=self.collection_name, points=batch_points
                )
                print(f"Uploaded batch {i//upload_batch_size + 1}")

            print(f"Stored {len(points)} message embeddings in Qdrant")

        # 2. Tag embeddings - auch in Batches
        unique_tags = self.tags_df["tag"].unique().tolist()
        if unique_tags:
            print("Processing tag embeddings...")
            tag_embeddings = self.embedding_model.encode(
                unique_tags,
                batch_size=batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
            )

            tag_points = []
            for i, tag in enumerate(unique_tags):
                tag_usage = len(self.tags_df[self.tags_df["tag"] == tag])
                tag_conversations = (
                    self.tags_df[self.tags_df["tag"] == tag]["conversation_id"]
                    .unique()
                    .tolist()
                )

                from qdrant_client.http.models import PointStruct

                point = PointStruct(
                    id=f"tag_{tag}",
                    vector=tag_embeddings[i].tolist(),
                    payload={
                        "tag": tag,
                        "usage_count": tag_usage,
                        "conversations": [str(c) for c in tag_conversations],
                        "type": "tag",
                    },
                )
                tag_points.append(point)

            self.qdrant_client.upsert(
                collection_name=self.collection_name, points=tag_points
            )
            print(f"Stored {len(tag_points)} tag embeddings in Qdrant")


# Usage:
async def run_cpu_optimized():
    analyzer = CpuOptimizedAnalyzer(
        db_url="postgresql://agent:secret@postgres:5432/agentic",
        qdrant_url="http://qdrant:6333",
    )
    return await analyzer.run_full_analysis()


# Test: asyncio.run(run_cpu_optimized())
