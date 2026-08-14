# external_apis/ — outbound service gateways

Keep this doc short and factual; do not document planned/aspirational clients.

- `openai_gateway.py` — **the** OpenAI access point. All live OpenAI traffic goes
  through it: 9 importers across `apps/*` and `routes/lookup.py`. Use it.
- `openai_client.py` — **dead.** Zero import statements anywhere in the tree.
  Its only reference is the *string* `"infrastructure.external_apis.openai_client.OpenAIClient"`
  in `core/container.py`, a lazy `dependency_injector` provider that is never
  resolved. Kept only because deleting it is a separate decision.
- `qdrant_client.py` — Qdrant vector-DB client for semantic search/export. Live,
  via `core/container.py` (the one container provider that *is* resolved), the
  export services and analytics routes.

No other external-API clients are live here.

---

**Correction, 2026-08-11.** This file previously claimed `openai_client.py` was
"still in wide live use (~10 importers)" and "NOT dead". That was wrong, and
wrong in the direction that matters: it told readers to keep a dead module
alive. The "~10 importers" were false positives on the *attribute and keyword
name* `openai_client` — e.g. `main.py`, `apps/deep_connection_analyzer.py`,
`routes/analytics/analytics.py` — each of which holds an `AsyncOpenAI` handle
obtained from `openai_gateway.get_async_openai()`.

Gateway adoption is therefore **complete for every live caller**, not
"incremental and incomplete". If you are grepping for module usage, match on
`from … import` / `import …`, not the bare name.
