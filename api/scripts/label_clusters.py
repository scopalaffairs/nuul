#!/usr/bin/env python3
"""
Generate concise LLM topic labels for clusters and cache them.

Reads clustering_state.json and writes cluster_labels.json next to it. Run
after clustering:

    docker compose exec api python scripts/label_clusters.py
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from apps.cluster_labeling import build_labels_doc, generate_labels
from apps.cluster_lookup import load_clustering_state

OUTPUT_PATH = Path("/app/data/cluster_labels.json")


async def main():
    state = load_clustering_state()
    if not state:
        print("⚠️ No clustering cache found. Run clustering first.")
        return
    label_by_id = await generate_labels(state)
    doc = build_labels_doc(state, label_by_id)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(doc, f, indent=2)
    print(f"✅ Wrote {len(label_by_id)} labels to {OUTPUT_PATH}")


if __name__ == "__main__":
    asyncio.run(main())
