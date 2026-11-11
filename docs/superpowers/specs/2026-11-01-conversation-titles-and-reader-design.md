# Conversation Titles and Reader Design

**Date:** 2026-11-01  
**Status:** Draft — awaiting approval  
**Scope:** a project (data backfill + sync change + three API routes + one workspace). Not a small change.

## 1. Intent

Old conversations in nuul must be findable and readable again. After the 2026-10-30/31 `nuul_sync` transfer the user could not find two ChatGPT conversations that were in fact present, because:

1. **Titles are useless.** The 245 synced Claude Code / Codex / Cowork sessions are titled with their working directory (`/Users/mother/projects/apps/house`, repeated many times).
2. **Note views are polluted.** Graph, Timeline and Canvas derive a note title from the first content line (`deriveTitle` / `firstLine`). 13,530 internal "request context" events and ~93,000 tool calls/results/harness attachments are ordinary `messages` rows with no visibility rule, so Timeline, Recent and Search show titles such as `[Internal request context; not an additional chat turn]` or `json`.
3. **There is no way to read a conversation.** The only reader is the "Full Conversation" modal behind a single note. It loads *every* message (up to 16 MB / 7,305 messages for one session, 98 % tool JSON), renders them all without virtualization, and titles itself with `nuul_sync_<hash>`.

The `conversation → message` relation itself is intact (0 orphan messages, FK present, order preserved in `meta.nuul_sync.order`). The defect is classification, titling and presentation — not storage.

## 2. Evidence this design rests on

| Fact | Source |
|---|---|
| 145,624 synced messages, 228 MB content, 245 conversations | `messages WHERE message_type LIKE 'nuul_sync%'` |
| By content shape: assistant text 31,809; assistant tool_use JSON 29,150; assistant other JSON 3,835; user tool_result JSON 29,148; user human text 2,715; user harness-injected 310; role `tool` (attachments) 34,707; role `event` 13,530; role `developer` 420 | SQL heuristics 2026-11-01 |
| Only 1.9 % of synced rows are text written by the human | same |
| Raw archive holds real titles: Claude Code `ai-title` (6,600 events), `custom-title` (1,991), `agent-name`; Cowork `ai-title` (301); Codex has none | `/media_storage/source_archive` (immutable, content-addressed JSON) |
| `normalize.py` sets `title` = first `cwd`; `ingest.py` writes it only on INSERT | `api/scripts/nuul_sync/` |
| `ingest.py` **rewrites `meta['nuul_sync']` on every message update** | `ingest.py` lines 95-113 |
| `ingest.py` honours `<archive_root>/PAUSE` (exit 75) | `ingest.py` `main()` |
| A verified, reversible backfill already exists as a pattern | `maintenance.reclassify_internal` (checksum check, content-hash check, rollback archive, `--apply`) |
| Timeline's two endpoints share `_timeline_filters`; `/recent` and `/api/analytics/search` have no visibility rule; search branches filter `role IN ('user','assistant')`, which lets tool results through because they are stored as `role='user'` | `routes/messages.py`, `routes/analytics/analytics.py` |
| Sync messages have no embeddings or `kb_edge` rows (sync makes no model calls), so Graph is not affected today | `tools/nuul-browser-sync/README.md` |
| 47 of 245 conversations (88,235 messages) span more than one archive file. Claude Code **subagent transcripts** (`isSidechain: true`, `agentId` set) are separate files carrying the parent's `sessionId`; `order` restarts at 0 per file; each starts with a `user` message that is a task prompt relayed by the parent agent, not the human | DB + archive inspection 2026-11-01 |
| `ingest.main()` already runs `upgrade_internal` on the Pi over an envelope that includes `raw` per message; the Mac client copy (`~/.local/share/nuul-sync`, outside any repo) only transports. The `com.scopal.nuul-sync` LaunchAgent is currently not loaded (no automatic sync since 2026-10-31) | builder check |
| `messages` has no UPDATE triggers: a meta-only UPDATE does not bump `updated_at`, so `/recent` ordering is undisturbed | builder check; matches `\d messages` |
| Of 7,930 conversations, 2,671 are single-document notes (`bulk_import_individual_*`); the rest include `session_*`/`focus_*`/`hermes_*` shells titled "New Conversation", canvas boards and test rows | builder check |

## 3. Goals, non-goals, anti-goals

**Goals**
- G1. Every synced conversation gets a human-readable title from its own source data. No model calls.
- G2. Every synced message carries a `kind`, written by the sync itself so it survives re-sync.
- G3. Timeline, Recent and Search show only dialogue by default.
- G4. A **Gespräche** workspace lists conversations and reads one chronologically: human and assistant turns in full, tool steps collapsed but reachable.
- G5. The existing modal stops loading everything: it uses the same dialog API and renderer.

**Non-goals**
- No change to message `content`, `id`, `role`, `created_at`, or to the immutable archive.
- No re-import of any session (message IDs, edges, local edits stay).
- No fix of the ChatGPT parser's dropping of voice chats, code blocks and short replies (30 voice conversations / ~4,900 messages missing). Separate task; once re-imported they appear in the reader unchanged.
- No Graph filtering (nothing to filter yet). No change to `GET /api/conversations` or `GET /api/conversations/{id}` response shapes (`pull_corpus` and the modal's current caller depend on them).
- No new database column, no numbered SQL migration.

**Anti-goals** (a failure even if it "works")
- Hiding tool steps with no path back to them.
- A backfill that the next 15-minute sync silently undoes.
- A backfill that races a running sync.
- Rendering thousands of DOM rows for one conversation.
- Overwriting a title a person set by hand.

## 4. Approaches

The user delegated the choice ("egal"). **Approach A is my call**, not something the user agreed to.

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Correct stored data and fix the sync: titles into `conversations.title`, `kind` into `meta.nuul_sync.kind`, written by `ingest` and by a verified one-off backfill; views filter on `kind`; new reader. | Touches `meta` of ~145k rows (content and IDs unchanged). Rollback archive per run plus the nightly pg dump. One source of truth, fast queries. |
| B | Derive title and kind at request time, no data change. | The real titles live only in the archive, not the DB, so the UI would fall back to "first question". Per-request work over 145k rows. |
| C | Re-ingest the 245 sessions through a fixed normalizer. | Cleanest data, but new message IDs: edges, Canvas references and local edits would break or conflict. Rejected. |

## 5. Design

### 5.1 Message kind

`kind` ∈ `human | assistant | thinking | tool_call | tool_result | system | internal | subagent`.

- **Stored at `messages.meta['nuul_sync']['kind']`.** Messages from other sources (ChatGPT/Claude web imports, notes) have no `kind` and are always treated as dialogue/visible.
- **Derived from the raw source event, not from text heuristics**, by one pure function `classify_kind(provider, raw, role, internal)` in a new Pi-side module `api/scripts/nuul_sync/enrich.py`, called from `ingest` (after `upgrade_internal`) and from the backfill. The Mac client copy is not touched. Rules, in priority order:
  - Claude Code: any event with `isSidechain: true` (a subagent transcript; `agentId` set) → `subagent`, with `agent_id` stored next to `kind`. Subagent files open with a task prompt relayed by the parent agent, so these are never `human`.
  - Claude Code / Cowork: `api-request-blob` → `internal`; `attachment` events → `system`; user message containing a `tool_result` block → `tool_result`; user message whose text starts with a harness marker (`<system-reminder>`, `<command-name>`, `<command-message>`, `<local-command-`, `<user-prompt-submit-hook>`) → `system`, otherwise `human`; assistant message with non-empty `text` block → `assistant`, else with `tool_use` → `tool_call`, else `thinking`.
  - Codex: `message`/user → `human` unless it is an injected context block (environment/instructions/permissions) → `system`; `message`/developer → `system`; `message`/assistant → `assistant`; `reasoning` → `thinking`; `*_call` → `tool_call`; `*_output` → `tool_result`.
  - Web providers (future `chatgpt`/`claude` sync): `user` → `human`, `assistant` → `assistant`, other → `system`.
- **`ingest` must write `kind` for inserts and for the update path** (it currently replaces `meta['nuul_sync']` wholesale, so a field added only by a backfill would vanish on the next sync).
- Dry-run of the backfill must report counts per kind and the `NULL` count. Expected: `NULL` = 0 for synced rows; `human` clearly below the 3,025 user-text rows, because subagent task prompts (estimated ~750, to be confirmed by the dry-run) move to `subagent`. Review the report before `--apply`.

### 5.2 Conversation titles

- **Precedence:** latest `custom-title` → `agent-name` → latest `ai-title` → first `human` turn (markup, `[Image: …]` and `<pasted_content>` wrappers stripped, first sentence, ≤ 80 chars) → fallback `<project folder> · <date>`.
- **Stored in `conversations.title`**, with provenance in `conversations.meta['nuul_title'] = {source, previous}` (outside `meta['nuul_sync']`, which `ingest` rewrites).
- **Never overwrite a manual title.** `ingest` and the backfill replace the title only if `meta['nuul_title']` is absent *and* the current title equals the legacy path/`source_id` title, or `meta['nuul_title'].source` is one of the automatic sources.
- **Source of the title:** main-thread events of *all* archive files of the conversation, never `subagent` files. `conversations.meta.nuul_sync.archive` points at whichever file synced last and is not a reliable source. Title events carry no timestamp: "latest" means last in file order within a file; across files the highest-precedence candidate wins, ties go to the archive with the newest message.
- **Precedence-aware updates:** a candidate may replace an automatic title only if it has equal or higher precedence, so a sync of a subagent-only file can never downgrade a good title. Computed Pi-side in `enrich.py`, during `ingest` and in the backfill (not in `normalize.normalize()` on the Mac); titles improve when a session later gets an `ai-title`.

### 5.3 Backfill

New function in `api/scripts/nuul_sync/maintenance.py`, modelled on `reclassify_internal`:

- Dry-run by default; `--apply` writes. Reads each message's `meta.nuul_sync.archive`, verifies the archive file's SHA-256 against its name, verifies `content_hash` against the stored content, and skips (counts as `skipped_unverified`) anything that does not verify.
- Writes a rollback archive (previous `meta` and `title` for every changed row) before the first UPDATE, like the existing pattern.
- **Creates `<archive_root>/PAUSE` for the duration of `--apply`** (removed in a `finally`), so the 15-minute Mac sync cannot interleave; takes the same per-session advisory lock `ingest` uses.
- Updates `meta` only (`jsonb`), never `content`, `role`, `message_type`, `embedding`, or revisions. Batches per archive file, one transaction per conversation.
- **Idempotent:** a second run reports 0 changes.

### 5.4 Visibility in note views

- One shared SQL predicate, `visible_as_note()`, in a small module under `api/apps/` (procedural, no new layer): *no `kind`, or `kind` ∈ {human, assistant}*.
- Applied in `_timeline_filters` (covers `/api/messages/date-histogram` and `/by-date`), `/api/messages/recent`, and every branch of `/api/analytics/search`.
- Opt-in parameter `include_steps=true` on those endpoints for debugging; default off.
- Existing routes keep their shapes. Notes from other sources are unaffected.

### 5.5 Reader API (new routes; existing ones untouched)

- `GET /api/conversations/overview?limit&offset&q&provider` — lean list: `id, title, provider, project, started_at, last_message_at, counts{human, assistant, steps}, message_count`. Sorted by last real message (not `updated_at`, which `ingest` bumps on every sync). `q` matches the title. Avoids the N+1 queries of `GET /api/conversations`. **By default only dialogues are listed:** a conversation with at least one human and one assistant turn (by `kind` for synced rows, by `role` otherwise). Single-document notes (`bulk_import_individual_*`), canvas boards, empty shells and test rows drop out; `all=true` lists everything. `provider` comes from `meta.nuul_sync.provider`, else from the session-id family (`chatgpt_*` → chatgpt, `llm_import_claude_*` → claude, rest → other).
- `GET /api/conversations/{id}/dialog?offset&limit` — chronological `items`, each either `{type:"turn", message_id, role, kind, created_at, content}` (full content) or `{type:"steps", count, kinds{}, first_message_id, last_message_id, samples[≤4 × {kind, summary ≤160 chars}]}`. Consecutive non-dialogue messages collapse into one `steps` item. Subagent messages collapse per `agentId` into their own `steps` item, labelled as a subagent with its task prompt as a sample, so up to ~50 concurrent subagents never interleave as dialogue. Ordering is the existing `(created_at, meta.nuul_sync.order, id)`. Built from a content-free projection of the whole conversation, with content fetched only for the turns on the page.
- `GET /api/conversations/{id}/steps?after&limit` — previews of one collapsed group (content truncated to 2,000 chars with `truncated: true`); full content stays at the existing `GET /api/messages/{id}`.
- Non-synced conversations (ChatGPT, Claude.ai, notes) have no steps, so they come back as plain turns.

### 5.6 Frontend

- **Workspace `conversations`** ("Gespräche") registered in `workspaces/registry.js` as pure data with a lazy `load`, implementing `mount` / `show` / `hide`. List on the left (title search, provider filter, paged), reader on the right; on a phone, list → reader as two screens.
- **Shared pure renderer** (`components/conversation-render.js`) used by the workspace *and* by the existing `showFullConversation` modal in `context-panel.js`, which switches to `/dialog` and shows the title instead of `Session: nuul_sync_<hash>`.
- Tool steps render as one row: `▸ 12 Tool-Schritte (Bash ×5, Read ×7)`; expanding fetches `/steps` lazily; each step can open its full message.
- Long conversations load in pages (infinite scroll or "Mehr laden", reusing the Timeline's virtualization helpers where they fit).
- Existing text formatting (`escapeHtml`-first, minimal markdown) is kept; no raw HTML from message content.

```
┌ Gespräche ────────────────┬ Audit der Startseite ·············· Claude Code ┐
│ [Titel durchsuchen…]      │ house · 12.–17.10.2026 · 3.400 Fragen · 5.877 Antw.│
│ Quelle ▾                  │ ─────────────────────────────────────────────────  │
│ ▸ Audit der Startseite    │ Du · 12.10. 09:14                                  │
│   Claude Code · house     │   …Frage…                                          │
│ ▸ Kabbalistische Quer…    │ Assistant · 09:14                                  │
│   ChatGPT · 09.11.2025    │   …Antwort…                                        │
│ ▸ Harte Kontaktlinsen…    │ ▸ 12 Tool-Schritte (Bash ×5, Read ×7)              │
│   ChatGPT · 17.12.2025    │ Assistant · 09:16 …                                │
└───────────────────────────┴────────────────────────────────────────────────────┘
```

## 6. Constraints and process

- **The code lives only on the Pi.** `/opt/knowledge/agentic` is 8 commits ahead of `origin/main` and carries uncommitted API changes plus untracked `api/scripts/nuul_sync/`, `tools/`, `docs/audits/`. The Mac checkout has none of it. **Step 0 (needs approval):** on the Pi, commit that state to a local branch `backup/pi-state-2026-11-01` (excluding `.env` and `*.bak-*`), then branch `feat/conversation-reader` from it. **Nothing is pushed** without a separate approval.
- Follow the repo's standing rules: fat routes + procedural `api/apps/*.py` services, no new layering (`docs/CLAUDE.md`); no numbered migration; component CSS must be `<link>`ed in `index.html`; a new frontend module must be added to the module table in `frontend/CLAUDE.md` (guarded by `doc-truth.test.js`); registry descriptors stay pure data (`registry.test.js`, `workspace-contract.test.js`).
- Tests: backend in a throwaway container against a synced scratch copy (recipe in `docs/CLAUDE.md`); frontend `npm run build && npm test`. New routes require regenerating `tests/characterization` snapshots (`generate_surface.py`) and reviewing the diff.
- Deploy: `api` bind-mounts `./api` and runs without `--reload` (restart needed); the frontend image must be rebuilt; the PWA update is prompted.
- Run the backfill dry-run first and review its report with the user before `--apply`.
- **Pi-side only.** `ingest.main()` already runs `upgrade_internal` on the Pi over an envelope that includes `raw`; kind and title are derived there (`enrich.py`) and in the backfill. The Mac client copy (`~/.local/share/nuul-sync`, outside any repo) is not touched, so there is no client/server skew. The `com.scopal.nuul-sync` LaunchAgent is currently not loaded (no automatic sync since 2026-10-31); re-enabling it is out of scope and the user's decision. `PAUSE` stays necessary for when it is.
- **Test databases.** Write-path tests (ingest update path, backfill apply, rollback) run against a throwaway database `agentic_test_<random>` that the fixture creates and drops on the Pi's Postgres — never against the live `agentic` database. The recipe in `docs/CLAUDE.md` points at live `agentic` and is fine for read-only tests only.
- **Where `--apply` runs.** In a throwaway `docker run` container from the `agentic-api` image with an explicit memory limit, not inside the live `api` container (4 GiB cap, shared with the running API). Archive files reach ~198 MB of JSON, so read one at a time and never hold several in memory.

## 7. Acceptance criteria

1. Dry-run report shows counts per kind, 0 `NULL` kinds, 0 unverified rows (or each explained). `--apply` run twice → second run changes 0 rows.
2. No synced conversation keeps a path as its title unless it is the documented fallback; every synced session whose archive holds a title event uses it.
3. Re-ingesting a stored archive envelope on the Pi (simulating a later sync, deterministic, no Mac involved) leaves titles and kinds unchanged, including when the envelope is a subagent file.
4. Timeline, Recent and Search return **0** rows with `kind` ∈ {tool_call, tool_result, thinking, system, internal} by default and return them with `include_steps=true`.
5. The largest synced session (7,305 messages, 16 MB) opens in the reader with first content in < 2 s and a bounded DOM; `/dialog` page payload ≤ 1 MB.
6. Both known ChatGPT conversations ("Kabbalistische Quersummen Erklärung", "Schlafrhythmus und Systemanalyse") appear in the list and read chronologically with human/assistant roles.
7. Rollback archive restores previous titles and `meta` for a sampled set.
8. `pytest` (Pi container) and `npm run build && npm test` pass; no regression of the existing tests.
9. The default list contains no single-document notes, canvas boards, empty shells or test rows; `all=true` shows them.
10. Subagent messages never appear as `human`/`assistant` turns; a session with 54 subagent files reads as one main dialogue plus collapsed subagent items.

## 8. Risks

| Risk | Mitigation |
|---|---|
| Backfill races the Mac sync timer | `PAUSE` file + advisory lock; verify the timer state before `--apply` |
| ~145k `meta` UPDATEs on a Pi | per-conversation transactions, `nice`d run, dry-run first, nightly pg dump as second rollback |
| Misclassifying Codex events | rules derived from raw payload types; dry-run counts reviewed before apply |
| "Last activity" ordering is expensive | compute `max(created_at)` per conversation; if too slow, store it in `meta` via the same backfill |
| Pi-only code lost before backup | Step 0 first |

## 9. Left to the builder

Exact Codex payload-type mapping; title cleaning details; page sizes and whether to index `meta->'nuul_sync'->>'kind'`; whether `provider`/`project` come from `meta.nuul_sync` or the session-id family for non-synced rows; phone navigation details; nav/palette wiring for the new workspace (follow `frontend/CLAUDE.md` → "Workspaces and panels").

## 10. Calls I made (not agreed with the user)

Approach A over B/C; `kind` in `meta` rather than a column; title precedence order; hiding tool steps from note views by default; new endpoints instead of changing existing response models; a workspace plus a shared renderer rather than only improving the modal; English document language to match existing specs; the `PAUSE` mechanism for the backfill; no push. Added after the builder check: subagent transcripts are collapsed steps, not dialogue; only dialogues are listed by default (structural rule, `all=true` as escape hatch); everything derived Pi-side with the Mac client untouched and the sync timer left off; a throwaway test database and a throwaway container for `--apply`.
