# Graph-centering experiments — removed 2026-08-11

> **ARCHIVED.** These modules are gone. This note exists so the *ideas* are not
> re-derived from scratch, and so nobody finds them in git history and assumes
> they were load-bearing. They never ran in production: neither module ever had
> an importer.

Two exploratory modules, labelled "North Star T5" and "T6", were written to
find cheap deterministic structure over messages — the raw material for
centering and organising the knowledge graph. Both were removed as dead
experimental code once it was confirmed they are not latent product features.

Recover either with `git log --diff-filter=D -- api/apps/`.

## T5 — `apps/centroid_classifier.py` (366 lines)

Classification without paying for an LLM call per message.

- A **fixed, curated 17-label taxonomy** (work, personal, learning, health,
  creative, technical, philosophical, emotional, business, social, travel,
  entertainment, planning, problem_solving, question, statement, other) rather
  than the open-ended tag extraction the live classifier does.
- One **centroid vector per label**, updated by exponential moving average
  (α = 0.15) whenever a classification is confirmed. Classification is then
  just cosine similarity against 17 vectors.
- **LLM zero-shot fallback only when the margin between the top two labels is
  below 0.25** — i.e. pay for a call only when the cheap path is genuinely
  unsure.
- Targets: >90% agreement with the LLM, P95 under 30ms without fallback.

The idea worth keeping is the shape: *a cheap deterministic classifier that
knows when it is uncertain, with the expensive path reserved for exactly those
cases.* The live system instead made classification opt-in per request
(`auto_classify=False`), which solved the same cost problem more bluntly and
without a taxonomy to maintain.

Note the tension with the current direction: a fixed taxonomy is the opposite
of what the Supermemory spec argues for (interpretation objects that evolve).
That is the main reason this was not wired up.

## T6 — `apps/insights_extractor.py` (248 lines)

Bounded, deterministic structure extraction per message: `key_points`,
`entities`, `actions`, `summary_100`.

- **Heuristics first, LLM as fallback**, capped at one call and ~4k tokens.
- **Cached by SHA256 of the content**, so re-extraction is free.
- Target: schema-valid JSON, average under 200 tokens.

The durable ideas are the content-hash cache (the same trick the embedding
cache uses, `infrastructure/cache/embedding_cache.py`) and the hard token
ceiling. Insight extraction in the live system happens in
`routes/messages.py::extract_insights_with_gpt` — unbounded, uncached, and
session-scoped rather than message-scoped. If insights are ever revisited,
those two constraints are the part worth bringing back.

## Why they were removed rather than wired

They were experiments in *how to structure the graph*, not features waiting for
a UI. Keeping them cost more than it saved: both appeared in the `apps/` module
table as though they were part of the system, and both imported the OpenAI
gateway, so they read as live AI surface area. The current implementation is
the product truth.
