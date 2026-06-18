"""
LLM topic-labeling for clusters. Pure helpers + an async generator that calls
the project's resilient OpenAI gateway. Invoked offline by
scripts/label_clusters.py — never from a request path.
"""
import json

from apps.cluster_lookup import signature_of
from config import OPENAI_MODEL
from infrastructure.external_apis.openai_gateway import resilient_chat


def build_label_prompt(content_samples) -> str:
    samples = "\n".join(f"- {s}" for s in (content_samples or [])[:8])
    return (
        "Below are sample notes from one cluster of a personal knowledge base. "
        "Give a concise topic label of 2-4 words capturing their common theme. "
        'Return JSON: {"label": "..."}.\n\n'
        f"Samples:\n{samples}"
    )


def parse_label_response(content: str) -> str:
    """Extract and clean the label from the LLM JSON response."""
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(data, dict):
        return ""
    label = (data.get("label") or "").strip().strip('"').strip()
    return " ".join(label.split()[:5])


def build_labels_doc(state, label_by_id) -> dict:
    return {"signature": signature_of(state), "labels": dict(label_by_id)}


async def _label_one(cluster) -> str:
    resp = await resilient_chat(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": "You label clusters of notes with short topic names."},
            {"role": "user", "content": build_label_prompt(cluster.get("content_samples"))},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
    )
    return parse_label_response(resp.choices[0].message.content)


async def generate_labels(state) -> dict:
    """Return {cluster_id(str): label} for every cluster that labels successfully."""
    label_by_id = {}
    for cid, cluster in (state.get("clusters") or {}).items():
        try:
            cid_key = str(int(cid))
            label = await _label_one(cluster)
        except Exception as e:  # noqa: BLE001 - keep labeling resilient
            print(f"⚠️ Cluster {cid} labeling failed: {e}")
            continue
        if label:
            label_by_id[cid_key] = label
            print(f"🔹 Cluster {cid}: {label}")
    return label_by_id
