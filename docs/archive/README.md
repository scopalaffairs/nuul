# Archived documentation

> **Nothing in this directory is a current instruction.**
>
> These files are kept as a historical record of decisions, session logs and
> plans. They describe the system as it was at the time of writing. Many of them
> tell you to import frontend modules that were deleted on 2026-08-03, to call
> endpoints removed with the Cluster View on 2026-07-28, or to build inside a
> Clean Architecture that was deliberately reverted.
>
> **If you are trying to understand how the system works today, do not read
> these.** Read, in order:
>
> - `README.md` (repo root) — what the app is
> - `docs/CLAUDE.md` — project-level guide and the Phase numbering
> - `frontend/CLAUDE.md` — the frontend, guarded by `doc-truth.test.js`
> - `api/CLAUDE.md` + `api/routes/CLAUDE.md` — the backend

Archived on 2026-08-11 during a repository-wide truth pass.

## Why each file is here

| File | Superseded because |
|---|---|
| `ARCHITECTURE.md`, `ARCHITECTURE_DIAGRAM.txt` | Describe the Clean Architecture layering (`application/use_cases/`, `presentation/controllers/`, `domain/repos/`) that was built, judged over-engineered and removed. The directories do not exist. `ARCHITECTURE.md` still contained a live "Adding a New CRUD Feature" recipe pointing into them. |
| `STATUS.md` | Claimed to be the continuously-updated current state; last updated 2026-02-25, i.e. before the workspace shell, the mobile-first rewrite and Canvas. Advised migrating *toward* Clean Architecture. |
| `Roadmap.md`, `ROADMAP_STATUS.md` | The knowledge-graph plan; it shipped, but as hand-rolled vanilla d3 SVG. `Roadmap.md` prescribes React, zustand, framer-motion and `react-force-graph-2d` into a deliberately framework-free codebase. |
| `INTEGRATION_GUIDE.md`, `UI_INTEGRATION_SUMMARY.md` | Document the "One Thread — Many Lenses" architecture (`lens-router.js`, `session-context.js`, `app.js`, `styles.css`), removed wholesale on 2026-08-03. |
| `KNOWLEDGE_GRAPH_QUICK_START.md`, `KB_SUGGESTIONS_QUICK_START.md` | Every code block imports from `knowledge-graph.js` / `kb-suggestions.js`, both deleted. The surviving API reference is duplicated in the two `*_IMPLEMENTATION.md` files, which are still live. |
| `IMPLEMENTATION_SUMMARY.md` | A ✅-checklist asserting completion of a GitHub Actions pipeline (`.github/workflows/ci.yml`), a `.token-hash` drift file and a visual canary page. None of them exist; there is no `.github/` directory. |
| `EMBEDDING_BACKFILL.md` | An operator runbook for `api/scripts/backfill_embeddings.py`, which does not exist and never did. The real tool is `api/scripts/embed_all_messages.py`, which takes none of the documented flags. |
| `MEDIA_CSS_STABILITY.md`, `TEST_PLAN_MEDIA_CSS.md` | Prescribe a CSS-stability regime built around `design-tokens.css` and a CI workflow. The codebase solved this differently and better — see the guard suite in `frontend/src/styles/*.test.js`. |
| `CLUSTER_VISUALIZATION.md`, `CLUSTER_VIZ_FIX.md`, `INTEGRATION_COMPLETE.md` | The Cluster View, removed 2026-07-28. Cluster *colouring* survived; the *view* did not. |
| `SESSION_CONTINUATION_2025-12-28.md`, `SESSION_SUMMARY_2025-12-28.md` | Dated session logs for the removed Cluster View. |
| `VECTOR_STORAGE_ANALYSIS.md` | Argues for a Qdrant/pgvector dual-write that was settled the other way (pgvector primary, Qdrant secondary). Cites `text-embedding-ada-002`; the system uses `text-embedding-3-small`. See `QDRANT_EXPORT_STRATEGY.md` for the decision that held. |
| `COST_ANALYSIS.md`, `OPTIMIZATION_PLAN.md` | Point-in-time cost models assuming always-on classification, which `COST_OPTIMIZATION_CHANGES.md` turned off. |
| `FEATURE_SUMMARY.md` | 2025-12 feature log; the backend claims still hold but every frontend path (`agentic-ui/src/...`) is wrong — that directory never existed under that name. |
