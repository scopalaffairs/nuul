# Open findings

Genuinely unfinished work, verified to still be open as of **2026-08-11**.

Everything here was previously recorded only in `.superpowers/sdd/`, which is
git-ignored — one `rm -rf` from being lost — or discovered during the 2026-08-11
repository truth pass. This file is the tracked home for "we know about this and
chose not to fix it yet".

Each entry says what exists, why it is still open, and what decision remains.
Items are **not** ordered by priority.

---

## 1. The backend test suite is not green, and has not been for a while

**Status: open. Two independent problems.**

Baseline on 2026-08-11: **169 pass, 2 fail, 15 error.**

### 1a. The OpenAPI characterization baseline is stale

`api/tests/characterization/test_contract.py` pins the whole OpenAPI schema to
`baseline_openapi.json`, captured 2026-06-28. Two of its four tests
(`test_openapi_schema_byte_identical_to_baseline`,
`test_openapi_path_and_method_set_unchanged`) **cannot pass**: the baseline still
contains the nine endpoints removed with the Cluster View on 2026-07-28, and
lacks every route added since — `/api/canvas`, `/api/canvas/{canvas_id}`,
`/api/lookup`, `/api/lookup/mark-saved`, `/api/kb/galaxy`,
`/api/messages/date-histogram`, `/api/messages/by-date`.

A permanently-red guard is not a guard. The other two tests in the file
(`test_root_endpoint_unchanged`, `test_health_contract_shape_unchanged`) still
pin something real and pass.

**Decision required:** the file's stated purpose was to hold the API still across
Phase 0, which is long over. Either
(a) delete the two OpenAPI tests and keep the two that still work, or
(b) re-capture the baseline and re-scope the docstring, so the *next* intentional
route change is a deliberate baseline bump rather than a mystery failure.

This was deliberately **not** decided during the truth pass: regenerating the
baseline silently blesses whatever the API looks like today, and that is a call
for whoever owns the API contract.

### 1b. `test_media_upload.py` has never run

All 18 tests request an `async_client` fixture that **does not exist anywhere in
the repo**. They also POST to `/api/media` while the real route is
`POST /api/media/upload`, and expect `201` where the route returns `200`. Their
`FIXTURES_DIR` (`api/tests/fixtures/media`) does not exist either.

This is the only HTTP-level media coverage, so deleting it leaves a real gap —
but 15 permanently-erroring tests train everyone to ignore a red suite.

**Decision required:** rewrite ~6 of these against `TestClient` and the real
paths, or delete the file and accept that media has domain-level coverage only
(`api/tests/test_media.py`).

---

## 2. `?diversify=true` is advertised and does nothing

`GET /api/analytics/search?diversify=true` is a public query parameter documented
as *"Apply MMR diversity to results"* (`api/routes/analytics/analytics.py:118`).
It reaches `HybridSearchEngine._apply_mmr`, whose entire body is:

```python
return results[:top_k]
```

A plain truncation. Callers get undiversified results and no error.

**Why it is still open:** real MMR needs a second embedding fetch for roughly
`limit * 3` candidates plus a pairwise-similarity pass, against a search path
with a documented P95 latency target. That is a performance trade-off, not a
patch.

**Decision required:** implement MMR, or remove the parameter. Silently accepting
a flag that does nothing is the worst of the three options.

---

## 3. `PANELS` looks pluggable and is not

`frontend/src/workspaces/registry.js` exports `PANELS` alongside `WORKSPACES`, and
the shell renders both generically — which reads as "adding a second panel is a
descriptor plus a class", exactly like a workspace.

It is not. `app-shell.js:133` hardcodes `'[data-panel="context"]'` when updating
the nav badge. A second panel would get a nav entry and a palette entry that both
open Kontext.

**Why it is still open:** there is only one panel, so the abstraction has never
been tested by a second case. Fixing it speculatively risks designing the wrong
seam.

**Decision required:** either generalise the badge lookup when a second panel
actually arrives, or narrow `PANELS` back to a single documented special case so
the shell stops implying a pluggability it does not have.

---

## 4. Two mechanisms carry "which note is current"

The workspace contract passes `show(noteId)`, and separately `main-focus.js`
dispatches `agentic:note-current` / `agentic:note-saved` with no detail. Every
workspace has to reconcile both.

This is fine for Write/Graph/Timeline, which take a note id or ignore it. It is
leaky for Canvas — and would be worse for a future PDF or Kanban workspace —
because those are anchored to a *document*, not to the note being edited.

**Decision required:** whether the contract should carry a document identity
distinct from "the note in the editor". Non-trivial: it changes the one interface
every workspace implements.

---

## 5. Canvas: copy-vs-reference membership is deliberately undecided

**This is by design and is documented, not a defect.** Recorded here so it is not
rediscovered as a surprise.

A card either *references* the user's note (edit anywhere, changes everywhere) or
owns an independent *snapshot*. `ReferenceMembership` is active;
`CopyMembership` is registered but disabled and refuses at the HTTP boundary with
a 400. Every stored board records the rule that wrote it, so both can coexist.

The constraint that makes this awkward: `messages.conversation_id` is a single
scalar column with no link table, so a message belongs to exactly one
conversation. Copy semantics are what the schema expresses natively; reference
semantics cannot be expressed by that FK at all.

Two things must be settled before Copy can be enabled, both in
`api/apps/canvas_membership.py`'s docstring: `create_message`'s idempotency guard
would merge two snapshots of equally-empty notes, and snapshots become normal
messages that get embedded, classified and surfaced in search.

Related: connection endpoints are `message_id`s, which works only because the
board enforces one card per note. Duplicate cards or copy membership would need a
migration to a synthetic card id.

---

## 6. Dead code that is kept on purpose, pending a decision

Verified importer-by-importer (see `docs/CLAUDE.md` → "Known dead code" for the
full table). Two of them are decisions rather than cleanup:

- **`api/apps/centroid_classifier.py`** and **`api/apps/insights_extractor.py`** —
  complete, coherent features with zero importers. Either wire them up or delete
  them; leaving them looks like they are part of the system.
- **`api/infrastructure/database/models.py`** — redeclares the `media` tables on
  the same `Base` as root `models.py`. **Importing it raises
  `InvalidRequestError`.** It is safe only because nothing imports it. This is a
  landmine, not merely dead weight.

The rest (`media_security.py`, `background_service.py`, `openai_client.py`,
`infrastructure/ml/*`, the S3 storage path) are unambiguous removals whenever
someone wants the diff.

---

## 7. Media handling has security-shaped stubs in live code

Not urgent for a single-user system on a private network, but they are real and
should not be discovered by accident:

- `routes/media.py` sets a **fresh random `owner_id` per upload**, so ownership is
  meaningless and `DEFAULT_OWNER_ID` is ignored.
- `domain/entities/media.py`'s `can_access` grants org-visible access to anyone
  presenting any org id. It currently has **zero callers**, so it is inert — but
  it encodes a wrong rule waiting to be wired up.
- Virus scanning is a stub returning "clean"; `routes/media.py` hard-disables it.
- Alias resolution assumes `id_or_alias` is a SHA256 hash.

All four are blocked on the same missing thing: there is no auth or org model.

---

## 8. Thirteen environment variables are read by nothing

`docker-compose.yml` passes `STORAGE_BACKEND`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`,
`S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `CDN_BASE_URL`, `PRESIGN_TTL_S`,
`IMAGE_QUALITY`, `MAX_UPLOAD_MB`, `ALLOWED_MIMES`, `VIRUS_SCANNING_ENABLED`,
`STRIP_EXIF` and `DEFAULT_OWNER_ID`. **No Python code reads any of them** —
`config.py` uses `env_prefix = "AGENTIC_"`, so unprefixed names cannot bind, and
the behaviours they name are hard-coded in `routes/media.py`.

`STRIP_EXIF` is the sharp one: compose sets it to `false` while the code
hard-codes `strip_exif=True`. Anyone reading the config concludes the opposite of
what happens.

`CLUSTERING_TEMP_DIR` has the same prefix mismatch — `config.py` expects
`AGENTIC_CLUSTERING_TEMP_DIR`.

They were left in place because removing them from `docker-compose.yml` is a
deployment change, and the Pi is the live host.

`.env.example` (added 2026-08-11) deliberately omits all of them.

---

## 9. Smaller items, deliberately not fixed

| Item | Why left |
|---|---|
| `docker-compose.yml:14` mounts a hardcoded **Mac** path (`/Users/mother/projects/wiki/...`) into the api container, but the stack runs on the Pi | Its only consumer is a one-shot TiddlyWiki migration script. Removing it is a deployment change. |
| `apps/simple_fast_clustering.py::search_similar_messages` returns `[]` after printing "not implemented" | No callers. Overlaps `hybrid_search`; which one survives is a design call. |
| `routes/analytics/message_intelligence.py:383` serves a hardcoded "deprecate Qdrant" migration plan as API data | Advice frozen at authoring time; both stores are still live. |
| `middleware/error_handlers.py` is never wired up | `api/CLAUDE.md` no longer claims it is. Wiring it would change every error response shape. |
| Tablet (640–1023px) toolbar targets may still be under 44px | `touch-contract.test.js` exempts ≥640px. Needs a real device check, per the mobile QA report. |
| `frontend/src/wellness-dashboard.js` is unreachable on purpose | Kept for possible revival; carries a Chart.js CDN reference that must be dealt with first. |

---

## Closed during the 2026-08-11 truth pass

Recorded so they are not re-reported:

- **`lookup_cache` migration 004 "never applied"** — stale finding. The table
  exists in the live database, as does `kb_edge.origin` (migration 005).
- **`POST /api/canvas` with `membership: "copy"` returned 500** — fixed; the
  disabled rule is now refused at the boundary with 400, with a test.
- **`routes/messages.py` imported `classify_text` without using it**, and a test
  patched that unused symbol — both removed.
- **Two source comments pointed at `POST /api/analytics/cluster-trigger`** (never
  shipped) and `cluster-update` (removed) — corrected to
  `POST /api/analytics/clusters/refresh`.
