# external_apis/ — outbound service gateways

Three real client modules. Keep this doc short and factual; do not document
planned/aspirational clients.

- `openai_gateway.py` — the **central** OpenAI access point (phase-0 refactor).
  New code should call OpenAI through this gateway. Adoption is incremental:
  ~8 modules use it today (mostly `apps/*`).
- `openai_client.py` — the older, direct OpenAI client. Still in wide live use
  (~10 importers across `main.py`, `core/container.py`, several `apps/*`, and
  `routes/analytics/analytics.py`). NOT dead and NOT scheduled for removal —
  migration to the gateway is incremental and incomplete, and several modules
  currently use both. Prefer `openai_gateway.py` for new callers.
- `qdrant_client.py` — Qdrant vector-DB client for semantic search/export
  (used by `core/container.py`, the export services, and analytics routes).

No other external-API clients are live here.
