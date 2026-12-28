# Open findings

Genuinely open work, as of **2026-08-11**. Verified, not inherited.

This file holds three kinds of thing and nothing else: future product work,
unresolved product decisions, and architectural debt someone consciously chose
to carry. Defects, dead code, fake configuration and stale tests do not belong
here — those get fixed, and the previous version of this file was mostly those.

---

## 1. Media has no authentication, and the ownership model is a placeholder

**Deferred consciously. Blocked on a decision that has not been made: whether
this system ever gets auth at all.**

Media upload works and is tested. Ownership does not:

- `routes/media.py` assigns a **fresh random `owner_id` per upload**, so no two
  uploads share an owner and ownership answers no question.
- `visibility` is stored and honoured as a value, but nothing enforces it —
  there is no caller identity to enforce it against.
- `domain/entities/media.py::can_access` grants org-visible access to anyone
  presenting any org id. It currently has **zero callers**, so it is inert, but
  it encodes a wrong rule that would go live the moment it is wired up.
- Alias resolution in `media_service.py` assumes `id_or_alias` is a SHA256 hash.

For a single-user KB on a private Tailscale network this is coherent. It stops
being coherent the moment the system is shared with anyone, and at that point
all four items land at once.

**Decision required before any of it can be fixed:** does this system get
users, or does it stay single-tenant and drop the ownership/visibility fields
entirely? Both are defensible; implementing either without deciding is not.

## 2. Virus scanning is a stub

`media_service.scan_for_viruses` returns `status="skipped"`, and
`routes/media.py` constructs the service with `enable_virus_scan=False`. The
`MediaSecurityScanner` that once backed this was deleted 2026-08-11 as dead
code — it was never reachable.

**Why it stays open:** enabling scanning means picking and hosting a scanner
(a ClamAV sidecar, or an external API with the privacy cost that implies) on a
Raspberry Pi. That is an infrastructure decision with a real resource budget,
not a code change.

The honest current position: files are stored unscanned, which is acceptable
for a single user uploading their own material and would not be acceptable for
anything else. Ties into §1.

## 3. Chat and the memory prelude are slated for replacement, and still live

The approved Supermemory direction
(`specs/2026-07-28-supermemory-architecture-design.md`) replaces the current
chat/agent surface with event-driven interpretation objects. Nothing has been
built, and everything it would replace is still serving traffic:
`POST /api/messages/chat`, `apps/conversational_agent.py`,
`apps/memory_prelude.py`, and the 15 endpoints under `routes/memory.py`.

**This is product sequencing, not debt.** It is listed so that nobody
"tidies up" the chat path in the meantime, and so the tests that cover it
(`test_routes_integration.py::test_chat_with_ai`,
`test_routes_unit.py::test_chat_endpoint`) are understood as protecting
something scheduled for removal rather than something permanent.

`apps/conversational_agent.py:468` also carries five hardcoded German/English
concept pairs driving "insight extraction". Whether that survives is the same
decision.

## 4. Two mechanisms carry "which note is current"

The workspace contract passes `show(noteId)`; separately `main-focus.js`
dispatches `agentic:note-current` / `agentic:note-saved` with no detail. Every
workspace reconciles both.

Fine for Write/Graph/Timeline, which take a note id or ignore it. Leaky for
Canvas — and worse for a future PDF or Kanban workspace — because those are
anchored to a *document*, not to the note open in the editor.

**Consciously deferred:** fixing it changes the one interface every workspace
implements, and the right shape is not obvious until a second document-anchored
workspace exists. Canvas currently works around it.

## 5. Canvas: copy-vs-reference membership is deliberately undecided

**By design, and documented — recorded here so it is not rediscovered as a
surprise.**

A card either *references* the user's note (edit anywhere, changes everywhere)
or owns an independent *snapshot*. `ReferenceMembership` is active;
`CopyMembership` is registered but disabled and refused at the HTTP boundary
with a 400. Every stored board records the rule that wrote it, so both can
coexist if the decision is ever made.

The constraint that makes it awkward: `messages.conversation_id` is a single
scalar column with no link table, so a message belongs to exactly one
conversation. Copy semantics are what the schema expresses natively; reference
semantics cannot be expressed by that FK at all.

Two things must be settled before Copy can be enabled, both in
`apps/canvas_membership.py`'s docstring: `create_message`'s idempotency guard
would merge two snapshots of equally-empty notes, and snapshots become normal
messages that get embedded, classified and surfaced in search.

Related: connection endpoints are `message_id`s, which works only because the
board enforces one card per note. Duplicate cards or copy membership would need
a migration to a synthetic card id.

## 6. The mobile device matrix was never run

`qa/2026-07-30-mobile-qa-report.md` §3 lists 14 workflows that were never
exercised on real hardware; the automated suite and build metrics were. §7's
deliberate trade-offs (no katex or syntax highlighting on phone, shell-only
offline, no day separators above 150 timeline rows) remain accurate and
intentional.

One item there needs a real device to settle: tablet-width (640–1023px) toolbar
targets may still be under 44px. Header controls now derive from `--touch-min`,
but `touch-contract.test.js` exempts ≥640px, so the guard cannot answer it.

## 7. Suggestion discovery: an unused cache, and two product gaps

Verified 2026-11-13, when "Verwandtes vorschlagen" was rebuilt to search by
embedding.

- **Unused cache.** Nothing writes `kb_suggestion_cache` any more. Only the
  cache block of `GET /api/kb/suggestions/stats` still reads it. The SQL
  function `can_suggest_for_message()` has no caller. A later migration can
  drop the table, its model and the function, but it must remove the stats
  block in the same change.
- **One direction.** The edge builder can still write its own auto edge in the
  reverse direction for a dismissed pair, so a dismissal blocks one direction
  only. Product decision: should a dismissal block both directions?
- **No way back.** A confirmed suggestion becomes a manual link that the user
  cannot remove: there is no unlink route, and a save no longer deletes it.
  Product decision: does the user get an unlink action?

---

## Deliberately not listed

For the record, so they are not re-raised as findings:

- **`infrastructure/services/storage_adapters.py`'s S3 path is unreachable.**
  `routes/media.py` constructs `LocalStorageAdapter` directly. Kept because the
  adapter interface is what makes storage swappable at all; the
  `STORAGE_BACKEND` variable that implied it was already switchable is gone.
- **`alembic/` is near-vestigial** — one revision from 2025-10, while the
  applied migrations live in `api/migrations/*.sql`. It still holds `Base` for
  `alembic/env.py`. Untangling it is a real task but nothing depends on it
  happening.
- **`api/scripts/` contains one-off scripts of varying freshness.** They are
  operator tools, not product surface, and are not held to the same standard.

## Closed on 2026-08-11

Everything below was on this list and is now fixed, with tests. Listed so the
same findings are not re-reported.

| Was | Outcome |
|---|---|
| `test_media_upload.py` — 15 tests that had never run | Rewritten against the real contract. 33 executing tests. |
| Media validation errors returned **500** | Now 400. Unsupported MIME, oversized, bad visibility. |
| **EXIF was never recorded for any upload** | `exif_transpose()` returns a copy without `_getexif`, so the extraction branch was permanently false. Fixed; GPS handling is now real and tested. |
| `STRIP_EXIF` published in compose, hard-coded in code, and *set to the opposite value* | Now genuinely configures behaviour, defaults to on (privacy-safe), 11 tests. |
| `?diversify=true` advertised MMR and truncated | Parameter and dead `_apply_mmr` removed. Real MMR needs a second embedding fetch against a latency target; nobody called it. |
| Two OpenAPI characterization tests permanently red | Re-scoped from a byte-identical schema snapshot to a curated two-tier surface (`api_surface.json`). Green, and catches drift in both directions. |
| `centroid_classifier.py`, `insights_extractor.py` | Deleted as experiments. Reasoning is in git history (`docs/archive/2026-08-11-graph-centering-experiments.md`). |
| 8 dead backend modules incl. the `InvalidRequestError` landmine | Deleted, with the five never-resolved container providers that made them look alive. |
| 13 docker-compose env vars nothing read | Removed. Only `STRIP_EXIF` was real enough to keep, and it now works. |
| `PANELS` looked pluggable, `app-shell.js` hardcoded `"context"` | Made explicitly single-panel, selector derived from the descriptor, enforced by `registry.test.js`. |
| **File import posted to `localhost:8000` from every host** | `AppConfig.api.baseUrl` was a constant while every other module resolved it at runtime — so file import silently went nowhere on the Pi. Fixed and tested. |
| `lookup_cache` migration "never applied" | Stale finding: the table exists in the live database, as does `kb_edge.origin`. |
