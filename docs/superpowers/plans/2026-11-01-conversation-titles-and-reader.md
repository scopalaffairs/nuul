# Conversation Titles and Reader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the 245 synced conversations findable and readable: a real title and a message `kind` for each, tool steps hidden from note views, and a chronological reader (API plus a "Gespräche" workspace).

**Architecture:** A pure Pi-side module `enrich.py` derives `kind` and title from the raw archive events. `ingest` calls it on every sync, and a verified, reversible backfill in `maintenance.py` applies it to the stored rows. Note views share one SQL predicate. Three new reader routes build dialog and step items from a content-free projection. One lazy workspace and one shared pure renderer sit on top.

**Tech Stack:** Python 3 / FastAPI (fat routes + procedural `api/apps/*.py`) / SQLAlchemy sync + psycopg2 / Postgres 15 jsonb, tested with pytest in throwaway containers on `scopallab`. Frontend: vanilla ES modules, vite build, vitest (read from `frontend/package.json`, `docs/CLAUDE.md`).

**Spec:** `docs/superpowers/specs/2026-11-01-conversation-titles-and-reader-design.md` (approved 2026-11-01). Executors read both.

## Global Constraints

- `kind` ∈ `human | assistant | thinking | tool_call | tool_result | system | internal | subagent`, stored at `messages.meta['nuul_sync']['kind']`; `agent_id` is stored next to it for `subagent`. Messages without `kind` (web imports, notes) are always visible and are treated as dialogue.
- Title precedence: latest `custom-title` → `agent-name` → latest `ai-title` → first `human` turn (≤ 80 chars) → fallback `<project folder> · <date>`. Stored in `conversations.title`; provenance in `conversations.meta['nuul_title']`, outside `meta['nuul_sync']`. A manual title is never overwritten.
- No change to message `content`, `id`, `role`, `created_at`, `embedding` or the immutable archive. No re-import. No new column, no numbered SQL migration. `GET /api/conversations` and `GET /api/conversations/{id}` keep their response shapes.
- Pi-side only: the Mac client copy (`~/.local/share/nuul-sync`) is untouched and the `com.scopal.nuul-sync` timer stays off. Nothing is pushed to `origin`.
- Write-path tests run only against a throwaway database `agentic_test_<random>`; `--apply` runs only in a throwaway `docker run` container from `agentic-api` with a memory limit, never in the live `api` container.
- Repo rules: fat routes + procedural `api/apps/*.py`, no new layer; component CSS must be `<link>`ed in `index.html`; new frontend modules go into the module table of `frontend/CLAUDE.md` (guarded by `doc-truth.test.js`); registry descriptors stay pure data (`registry.test.js`, `workspace-contract.test.js`).
- Seed test data with SQL or `ingest()`, never `POST /api/messages` (its BackgroundTasks run the ML pipeline in-process and OOM-kill pytest).
- Every commit message ends with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Where work happens (decisions beyond the spec)

- The code exists only on the Pi, so Task 0 commits the Pi state and the work happens in a Mac worktree `../agentic-conversation-reader` created from it by a one-off `git fetch scopallab:/opt/knowledge/agentic …` (no remote is configured). Backend tests rsync `api/` to the Pi; frontend tests run on the Mac (the Pi has no Node).
- Deployment (Task 14) moves the branch into the Pi repo with `git push scopallab:/opt/knowledge/agentic feat/conversation-reader`. That is a local repo-to-repo transfer, not a publish, but it needs the user's confirmation at that point.
- `meta['nuul_title']` carries one key more than the spec: `{source, previous, recency}`. `recency` (epoch seconds of the newest message in the archive the title came from) makes "ties go to the newest archive" decidable when files are ingested out of order.
- Fallback title date format: `YYYY-MM-DD`, for example `house · 2026-10-12`.
- Test recipes used below: **[BE]** = `scripts/pi-pytest.sh <pytest args>` (scratch DB), **[BE-LIVE]** = `scripts/pi-pytest.sh --live <pytest args>` (live DB, read-only suites only), **[FE]** = `cd frontend && npm run build && npm test`, single file `cd frontend && npx vitest run <path>`. Paths are relative to the worktree root.

## Review Focus

Inputs the spec implies but its criteria do not exercise; each has a test in the named task.

1. A conversation with no messages, only subagent messages, or only tool steps must list under `all=true` with zero counts and read as `items: []` with HTTP 200 (T8, T9).
2. Title events that are empty, whitespace-only, multi-line or 5,000 characters long: cleaned to one line ≤ 80 chars or ignored; the stored title is never empty or NULL (T2).
3. Many messages sharing one `created_at` (batch imports): `/dialog` pages neither repeat nor skip an item at page boundaries (T9).
4. Message text containing `<script>` or `<img onerror>` renders escaped; one 500 KB turn still gives a page ≤ 1 MB with at least one item (T9, T10).
5. `q` containing `%` or `_`, an unknown id and a non-UUID id: literal match / 404, never 500 (T8, T9).

---

### Task 0: Safety net, worktree, test harness, baselines

**Files:**
- Create: `scripts/pi-pytest.sh`, `api/tests/nuul_sync/conftest.py`
- Copy in: `docs/superpowers/specs/2026-11-01-conversation-titles-and-reader-design.md`, this plan

**Interfaces:**
- Produces: `scripts/pi-pytest.sh [--live] <pytest args>`: rsyncs `api/` to `scopallab:/tmp/agentic-ci/api`, creates `agentic_test_<hex>` from `pg_dump -s agentic`, runs the pytest container (`agentic_agentic-network`, `--memory 2g`, `OPENAI_API_KEY=sk-dummy-for-tests`, recipe in `docs/CLAUDE.md`) with `DATABASE_URL` pointing at the scratch DB, drops it in a `trap` (`DROP DATABASE … WITH (FORCE)`), and passes pytest's exit code through. `--live` skips the scratch DB and uses `agentic`.
- Produces (fixtures in `api/tests/nuul_sync/conftest.py`): `db` (psycopg2 connection; fixture calls `pytest.fail` unless the database name starts with `agentic_test_`; truncates `conversations` and `messages` before each test), `archive_root` (a `tmp_path` directory), `make_envelope(provider: str, events: list[dict], source_id: str = "sess-1", workspace: str = "ws") -> dict` (calls `scripts.nuul_sync.normalize.normalize`, so envelopes have the real shape).

- [ ] **Step 1: Inspect the Pi before committing.** Run `ssh scopallab 'cd /opt/knowledge/agentic && git status --short && git diff docker-compose.yml | grep -inE "secret|password|token|key"; du -sh tools docs/audits; git check-ignore -v .env'`. Expected: only `api/routes/conversations.py`, `api/routes/messages.py`, `api/schemas.py`, `docker-compose.yml`, `api/scripts/nuul_sync/`, `tools/`, `docs/audits/`, `docker-compose.yml.bak-20260926`; no credential values in anything to be committed; `.env` ignored. Anything else: stop and ask the user.
- [ ] **Step 2: Commit the Pi state to `backup/pi-state-2026-11-01`.** On the Pi: `git checkout -b backup/pi-state-2026-11-01`, `git add -A -- . ':(exclude)*.bak-*' ':(exclude).env'`, confirm `git diff --cached --name-only | grep -E '\.env|\.bak-'` prints nothing, commit. The tree content does not change, so the running stack is unaffected. Then `git branch feat/conversation-reader` (no checkout; the Pi stays on the backup branch until Task 14).
- [ ] **Step 3: Create the Mac worktree.** In `/Users/mother/projects/apps/agentic`: `git fetch scopallab:/opt/knowledge/agentic feat/conversation-reader:refs/pi/feat-conversation-reader` then `git worktree add ../agentic-conversation-reader -b feat/conversation-reader refs/pi/feat-conversation-reader`. Expected: `git -C ../agentic-conversation-reader log -1 --format=%H` equals the Pi's backup commit, and `api/scripts/nuul_sync/ingest.py` exists there. All later work happens in this worktree. The Mac `main` checkout stays untouched.
- [ ] **Step 4: Copy the spec and this plan into the worktree, commit** (`docs: add conversation reader spec and plan`).
- [ ] **Step 5: Write `scripts/pi-pytest.sh` and `api/tests/nuul_sync/conftest.py`** as specified above. Verify: `scripts/pi-pytest.sh tests/test_router_registry.py -q` passes; afterwards `ssh scopallab "docker exec agentic-postgres psql -U agent -d postgres -Atc \"select datname from pg_database where datname like 'agentic_test_%'\""` prints nothing, also after a run that exits non-zero (`-k does_not_exist`).
- [ ] **Step 6: Record baselines** (they are the "no regression" bar for acceptance 8): `scripts/pi-pytest.sh --live tests/ -q` (docs/CLAUDE.md says 256 passed), `scripts/pi-pytest.sh tests/ -q`, and `cd frontend && npm ci && npm run build && npm test`. Note any test that differs between live and scratch DB and why.
- [ ] **Step 7: Commit** `scripts/pi-pytest.sh` and the fixtures (`test: add Pi scratch-DB pytest harness`).

---

### Task 1: `classify_kind`

**Files:**
- Create: `api/scripts/nuul_sync/enrich.py`
- Test: `api/tests/nuul_sync/test_enrich_kind.py`

**Interfaces:**
- Produces: `KINDS: tuple[str, ...]` (the eight values), `STEP_KINDS = ('thinking','tool_call','tool_result','system','internal','subagent')`, and `classify_kind(provider: str, raw: dict | None, role: str, internal: bool = False) -> tuple[str, str | None]` returning `(kind, agent_id)`; `agent_id` is set only for `subagent`. Never returns a kind outside `KINDS` and never raises on unexpected shapes (falls back to `'system'`).

- [ ] **Step 1: Sample real shapes first (read-only).** In a throwaway container, read two archive files < 3 MB per provider (`/media_storage/source_archive`, payload key `raw` = the event list) and confirm the shapes below before writing fixtures. Known from the 2026-11-01 sample: Claude Code/Cowork events have `type` ∈ `user|assistant|attachment|api-request-blob`, `message.content` as str or block list, sidechain events carry `isSidechain: true` and `agentId`; Codex `response_item` payloads have `type` ∈ `message|reasoning|function_call|function_call_output|custom_tool_call|custom_tool_call_output|additional_tools|agent_message|compaction`, and Codex `user` messages open with injected blocks such as `# AGENTS.md`, `<environment_context>`, `<external_co…`, `<send_user_m…`.
- [ ] **Step 2: Write failing tests** with hand-built raw dicts. Names and key assertions:

```python
def test_sidechain_beats_every_other_rule():
    raw = {"type": "user", "isSidechain": True, "agentId": "a1",
           "message": {"role": "user", "content": [{"type": "tool_result"}]}}
    assert classify_kind("claude_code", raw, "user") == ("subagent", "a1")

def test_api_request_blob_is_internal_even_without_flag():
    assert classify_kind("claude_code", {"type": "api-request-blob"}, "user")[0] == "internal"

def test_claude_code_user_rules():
    # tool_result block -> tool_result; text starting with <system-reminder>, <command-name>,
    # <command-message>, <local-command-, <user-prompt-submit-hook> -> system; other text -> human
def test_claude_code_assistant_rules():
    # non-empty text block -> assistant; tool_use only -> tool_call; thinking only -> thinking
def test_attachment_event_is_system(): ...
def test_codex_rules():
    # message/user plain -> human; injected (<environment_context>, # AGENTS.md) -> system;
    # developer -> system; assistant -> assistant; reasoning -> thinking;
    # function_call & custom_tool_call -> tool_call; *_output -> tool_result
def test_web_providers_map_by_role():
    assert classify_kind("chatgpt", {}, "user")[0] == "human"  # assistant -> assistant, other -> system
def test_unknown_shapes_never_return_none():
    for p in ("claude_code", "codex", "chatgpt"):
        assert classify_kind(p, None, "event")[0] in KINDS
```

- [ ] **Step 3: Run:** `scripts/pi-pytest.sh tests/nuul_sync/test_enrich_kind.py -q`. Expected: FAIL (module missing).
- [ ] **Step 4: Implement `classify_kind`** in `enrich.py` following spec §5.1, rules in that priority order; Cowork uses the Claude Code rules. For Codex payload types the spec leaves open (`additional_tools`, `compaction`, `agent_message`) choose `system`, and extend the injected-block marker list from the Step 1 sample; the backfill dry-run (Task 4) reports every Codex user text that was classified `human` so the list can be checked.
- [ ] **Step 5: Run the tests.** Expected: PASS.
- [ ] **Step 6: Commit** (`feat(nuul-sync): classify message kind from raw events`).

---

### Task 2: Title derivation

**Files:**
- Modify: `api/scripts/nuul_sync/enrich.py`
- Test: `api/tests/nuul_sync/test_enrich_title.py`

**Interfaces:**
- Consumes: `classify_kind` (Task 1); `scripts.nuul_sync.ingest.timestamp`.
- Produces: `TITLE_RANK = {'custom-title': 5, 'agent-name': 4, 'ai-title': 3, 'first-human': 2, 'fallback': 1}`; `clean_title(text: str, limit: int = 80) -> str`; `title_candidates(envelope: dict) -> list[dict]` with candidates `{'source': str, 'text': str, 'rank': int, 'recency': float}` from main-thread events only (never `subagent`), at most one per source (the last in file order), always including a `fallback` candidate; `best_candidate(candidates: list[dict]) -> dict | None` (max by `(rank, recency)`); `resolve_title(current_title: str | None, nuul_title: dict | None, legacy_title: str | None, candidate: dict | None) -> dict | None`, returning `{'title': str, 'nuul_title': {'source', 'previous', 'recency'}}` or `None` for "no change".
- `resolve_title` rules: no candidate → `None`. `nuul_title` absent and `current_title` not in `(None, '', legacy_title)` → manual title, `None`. `nuul_title` present or current is legacy → replace only if `candidate.rank > stored rank`, or equal rank with different text and `candidate.recency >= stored recency`. `previous` keeps the legacy title (first replacement stores it, later ones carry it forward).
- Title keys in events: `aiTitle`, `customTitle`, `agentName`. Project folder for the fallback = basename of `envelope['title']` (it holds the cwd), date from `created_at`.

- [ ] **Step 1: Write failing tests** (names and assertions):

```python
def test_precedence_custom_over_agent_over_ai():
    env = make_envelope("claude_code", [ai("A"), agent("B"), custom("C"), user_text("hi")])
    assert best_candidate(title_candidates(env))["text"] == "C"
def test_latest_ai_title_in_file_wins():            # [ai("A"), ai("B")] -> "B"
def test_first_human_turn_cleaned():
    assert clean_title('<pasted_content id="1">x</pasted_content> Bitte prüfe die Startseite. Und mehr.') == "Bitte prüfe die Startseite."
    assert clean_title("[Image: x.png] Was ist das?") == "Was ist das?"
    assert len(clean_title("a" * 200)) <= 80 and clean_title("a" * 200).endswith("…")
def test_degenerate_title_events():                 # Review Focus 2
    # empty, "   ", "line1\nline2", 5000 chars: ignored or single line <= 80; never ""/None
def test_subagent_events_never_supply_a_title():     # all-sidechain envelope -> only the fallback
def test_fallback_is_project_and_iso_date():         # title "/Users/m/projects/house", created 2026-10-12 -> "house · 2026-10-12"
def test_resolve_title_cases():
    # manual title kept; legacy replaced; lower rank never downgrades; equal rank + older recency ignored;
    # equal rank + newer recency replaces; previous carried forward
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `clean_title`, `title_candidates`, `best_candidate`, `resolve_title` in `enrich.py` (strip markup, `[Image: …]` and `<pasted_content>` wrappers; first sentence; collapse whitespace; truncate to `limit` with `…`).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** (`feat(nuul-sync): derive conversation titles from source events`).

---

### Task 3: Wire `ingest` (kind and title survive every sync)

**Files:**
- Modify: `api/scripts/nuul_sync/ingest.py` (`ingest()` around lines 36-113), `api/scripts/nuul_sync/enrich.py`
- Test: `api/tests/nuul_sync/test_ingest_enrich.py`

**Interfaces:**
- Consumes: Tasks 1-2; fixtures `db`, `archive_root`, `make_envelope`.
- Produces: `enrich_envelope(envelope: dict) -> dict` returning `{'kinds': {source_id: (kind, agent_id)}, 'candidates': list[dict]}`; it does not mutate the envelope (the archive bytes stay as received). `advisory_key(source_key: str) -> int` in `ingest.py`, the signed-64-bit lock key `ingest()` already computes inline, extracted so the backfill uses the same one. `ingest()` writes `kind`/`agent_id` into each message's `metadata` (insert and update path, since the update path replaces `meta['nuul_sync']` wholesale) and applies `resolve_title` on insert and update; web providers (`chatgpt`, `claude`) keep `e['title']`.

- [ ] **Step 1: Write failing tests** against the scratch DB (`ingest(conn, envelope, archive_root)`):

```python
def test_insert_writes_kind_title_and_provenance(db, archive_root, make_envelope):
    # events: user text, assistant tool_use, assistant text, ai-title "Audit der Startseite"
    # assert per-message meta->'nuul_sync'->>'kind' == human/tool_call/assistant,
    # conversations.title == "Audit der Startseite", meta->'nuul_title'->>'source' == 'ai-title'
def test_reingest_same_envelope_changes_nothing(...)       # acceptance 3: titles, kinds, counts unchanged
def test_subagent_envelope_does_not_downgrade_title(...)   # same sessionId, isSidechain events, no title events
def test_manual_title_survives_sync(...)                   # UPDATE conversations SET title='Mein Titel', re-ingest -> unchanged
def test_kind_survives_the_update_path(...)                # changed content for an existing message -> kind still set
def test_later_ai_title_improves_a_first_human_title(...)
def test_archive_bytes_are_not_enriched(...)               # archived JSON has no 'kind' keys
```

- [ ] **Step 2: Run:** `scripts/pi-pytest.sh tests/nuul_sync/test_ingest_enrich.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `ingest()` call `enrich_envelope(e)` after `archive()`; add `kind`/`agent_id` to `metadata`; extend the conversation `SELECT` to read `title`; on insert use the best candidate's title and write `meta['nuul_title']` (`previous` = `e['title']`); on update call `resolve_title(row.title, meta.get('nuul_title'), e['title'], best_candidate(candidates))` and write title and `meta['nuul_title']` only when it returns a value. Do not touch `main()`, `upgrade_internal` or `PAUSE` handling.
- [ ] **Step 4: Run these tests and `tests/nuul_sync -q`.** Expected: PASS.
- [ ] **Step 5: Commit** (`feat(nuul-sync): ingest writes kind and automatic titles`).

---

### Task 4: Backfill, dry-run and verification

**Files:**
- Modify: `api/scripts/nuul_sync/maintenance.py`
- Test: `api/tests/nuul_sync/test_backfill_dry_run.py`

**Interfaces:**
- Consumes: `enrich_envelope`, `best_candidate`, `resolve_title`, `advisory_key`, `content_hash`, `archive`, `digest`.
- Produces: `enrich_backfill(conn, archive_root, apply: bool = False, source_keys: list[str] | None = None) -> dict`. This task builds the read-only path (`apply=False`); Task 5 adds the write path. The report has the keys `conversations`, `messages_seen`, `by_kind: dict[str,int]`, `null_kind` (synced rows that would still have no kind), `kind_changes`, `title_changes: dict[source,int]`, `skipped_unverified`, `unchanged`, `codex_human_samples: list[str]` (up to 20 distinct opening lines of Codex messages classified `human`).
- Mirrors `reclassify_internal`: verify the archive file's SHA-256 against its filename, the envelope's `source_key` against the row's, and `content_hash` of the stored content against `meta.nuul_sync.content_hash`; rows failing any check count as `skipped_unverified` and are never changed. Read one archive file at a time. A conversation's title candidates come from every distinct `meta.nuul_sync.archive` of its messages, not only `conversations.meta.nuul_sync.archive`.

- [ ] **Step 1: Write failing tests** (scratch DB): seed two conversations through `ingest()` (one with a subagent file), then simulate legacy state (`UPDATE … SET meta = meta #- '{nuul_sync,kind}'`, title back to the cwd, `meta - 'nuul_title'`):

```python
def test_dry_run_reports_counts_and_changes_nothing(...)   # by_kind sums to messages_seen; DB snapshot equal before/after
def test_title_candidates_span_all_archive_files(...)      # ai-title only in the first of two files is used
def test_tampered_archive_is_skipped_not_changed(...)      # flip a byte in an archive file -> skipped_unverified > 0
def test_locally_edited_message_is_skipped(...)            # content != content_hash -> skipped_unverified
def test_null_kind_is_zero_for_clean_data(...)
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement the dry-run path** and add a CLI task selector: `python -m scripts.nuul_sync.maintenance [reclassify-internal | enrich] [--apply] [--source-key K ...]`. `reclassify-internal` stays the default so the existing invocation keeps working.
- [ ] **Step 4: Run.** Expected: PASS, and `tests/nuul_sync -q` stays green.
- [ ] **Step 5: Commit** (`feat(nuul-sync): enrichment backfill dry-run`).

---

### Task 5: Backfill, apply, rollback, restore

**Files:**
- Modify: `api/scripts/nuul_sync/maintenance.py`
- Test: `api/tests/nuul_sync/test_backfill_apply.py`

**Interfaces:**
- Consumes: `enrich_backfill` (Task 4).
- Produces: the `apply=True` branch of `enrich_backfill` and `restore_enrichment(conn, archive_root, rollback_relpath: str, apply: bool = False) -> dict`. With `apply=True` the report gains `rollback_archive` (`maintenance/<archive path>`), `applied_messages`, `applied_titles`.
- Apply rules (spec §5.3): refuse to start if `<archive_root>/PAUSE` already exists; otherwise create it and remove it in `finally`; take `pg_advisory_xact_lock(advisory_key(source_key))` per conversation; write the rollback archive before the first UPDATE (messages: `{id, previous_kind, previous_agent_id}`; conversations: `{id, previous_title, previous_nuul_title}`, so it stays small); one transaction per conversation; messages updated with a server-side jsonb merge of `kind`/`agent_id` into `meta->'nuul_sync'` (never read-modify-write of `meta`); `content`, `role`, `message_type`, `embedding`, revisions, `updated_at` and `conversations.updated_at` are never touched.

- [ ] **Step 1: Write failing tests:**

```python
def test_apply_twice_second_run_changes_nothing(...)       # acceptance 1
def test_apply_touches_only_meta_and_title(...)            # compare content/role/message_type/embedding/updated_at columns before/after
def test_pause_file_exists_during_apply_and_is_removed_after_success_and_failure(...)  # monkeypatch a failure mid-run
def test_existing_pause_file_aborts_and_is_kept(...)
def test_restore_returns_to_the_previous_state(...)        # acceptance 7: kinds absent again, titles back, nuul_title gone
def test_apply_skips_conversation_when_lock_unavailable_or_rolls_back_on_error(...)  # one bad conversation does not leave a half state
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the apply branch and `restore_enrichment` (restore also supports dry-run).
- [ ] **Step 4: Run** `scripts/pi-pytest.sh tests/nuul_sync -q`. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(nuul-sync): reversible enrichment backfill with PAUSE and restore`).

---

### Task 6: Note visibility predicate

**Files:**
- Create: `api/apps/note_visibility.py`
- Modify: `api/routes/messages.py` (`list_recent_messages`, `_timeline_filters`, `messages_date_histogram`, `list_messages_by_date`), `api/routes/analytics/analytics.py` (`semantic_search`, the enhanced SQL branch), `api/apps/hybrid_search.py` (`_build_filter_fragment`, `_lexical_search`, `_semantic_search`)
- Test: `api/tests/test_note_visibility.py`

**Interfaces:**
- Produces: `STEP_KIND_VALUES: tuple[str, ...]` (same six values as `STEP_KINDS` in `enrich.py`; the app must not import from `scripts`); `visible_as_note_sql(alias: str = "m") -> str`, a SQL fragment true when the message has no `kind` or `kind` ∈ `('human','assistant')`; `visible_as_note(meta_column=Message.meta)`, the same as a SQLAlchemy clause. Query parameter `include_steps: bool = Query(False)` on `/api/messages/recent`, `/date-histogram`, `/by-date` and `/api/analytics/search`; when true the predicate is not applied.

- [ ] **Step 1: Write failing tests** (scratch DB, TestClient, rows seeded with SQL; one unique token per kind, plus one note without `kind`):

```python
@pytest.mark.parametrize("kind", ["tool_call","tool_result","thinking","system","internal","subagent"])
def test_step_kinds_are_hidden_by_default_everywhere(kind, ...):
    # /api/messages/by-date, /date-histogram (counts), /recent, and /api/analytics/search for each
    # search_type in (hybrid with semantic=false, quick, lexical): 0 rows containing the token
def test_include_steps_true_returns_them(...)
def test_notes_without_kind_and_human_assistant_stay_visible(...)
```

- [ ] **Step 2: Run:** `scripts/pi-pytest.sh tests/test_note_visibility.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Enumerate every message-reading branch first with `grep -n "FROM messages" api/routes/analytics/analytics.py api/apps/hybrid_search.py api/routes/messages.py` and apply the predicate to each reachable branch: both hybrid sub-queries via `_build_filter_fragment`, the enhanced SQL branch (alongside its existing `role IN ('user','assistant')`), the timeline filters and `/recent`. The Qdrant branch needs no filter (sync rows have no embeddings); say so in a comment. Measure whether `meta->'nuul_sync'->>'kind'` needs an index with `EXPLAIN` on the live DB (read-only); add one only if the timeline query regresses, as a manual SQL note, not a migration.
- [ ] **Step 4: Run** the new tests, then [BE] `tests/ -q`. Expected: PASS, no regression against the Task 0 baseline.
- [ ] **Step 5: Commit** (`feat(api): hide tool steps from timeline, recent and search by default`).

---

### Task 7: Reader grouping (pure)

**Files:**
- Create: `api/apps/conversation_reader.py`
- Test: `api/tests/test_conversation_reader.py`

**Interfaces:**
- Produces: `row_kind(row: dict) -> str` (`meta.nuul_sync.kind`, else `human` for role `user`, `assistant` for role `assistant`, else `system`); `order_key(row: dict) -> tuple` = `(created_at, meta.nuul_sync.order or 2**63-1, str(id))`; `build_items(rows: Sequence[dict]) -> list[dict]` over content-free rows `{id, role, created_at, meta}`, returning chronological items `{'type': 'turn', 'row': row}` or `{'type': 'steps', 'agent_id': str | None, 'rows': list[dict]}`. Consecutive main-thread non-dialogue rows form one `steps` item; all rows of one subagent `agent_id` form one `steps` item placed at the position of that agent's first row and never interleave main-thread grouping; `steps_summary(rows, tool_names: dict[str, str]) -> dict` produces `{count, kinds, tools, first_message_id, last_message_id, agent_id}` (`tools` = top 5 tool names by count).

- [ ] **Step 1: Write failing tests:**

```python
def test_alternating_turns_and_tool_runs_collapse(...)        # h, a, tc, tr, tc, tr, a -> turn, turn, steps(4), turn
def test_subagents_group_per_agent_id_and_do_not_break_main_runs(...)  # 3 agents interleaved with main tool calls
def test_unsynced_rows_are_plain_turns(...)                   # role user/assistant, no kind
def test_equal_created_at_orders_by_source_order_then_id(...)
def test_empty_and_steps_only_inputs(...)                     # Review Focus 1: [] -> []; only steps -> one steps item
def test_steps_summary_counts_and_top_tools(...)
```

- [ ] **Step 2: Run:** `scripts/pi-pytest.sh tests/test_conversation_reader.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** in `conversation_reader.py` (pure functions, no DB, no FastAPI imports).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** (`feat(api): pure dialog grouping for the conversation reader`).

---

### Task 8: `GET /api/conversations/overview`

**Files:**
- Modify: `api/routes/conversations.py` (declare the route above `/{conversation_id}`), `api/schemas.py` (response models), `api/tests/characterization/api_surface.json`, `baseline_root.json` if it changes
- Test: `api/tests/test_conversations_overview.py`

**Interfaces:**
- Consumes: `row_kind` semantics (Task 7), `STEP_KIND_VALUES` (Task 6).
- Produces: `GET /api/conversations/overview?limit=50&offset=0&q=&provider=&all=false` → `{"items": [{"id", "title", "provider", "project", "started_at", "last_message_at", "counts": {"human", "assistant", "steps"}, "message_count"}], "total": int, "limit": int, "offset": int}`. `limit` ≤ 100. Sorted by last human/assistant turn desc (fallback: conversation `created_at`), not `updated_at`. Default lists only conversations with ≥ 1 human and ≥ 1 assistant turn (synced rows by `kind`, others by `role`); `all=true` lists everything. `provider` = `meta.nuul_sync.provider`, else `chatgpt_*` → `chatgpt`, `llm_import_claude_*` → `claude`, else `other`. `project` = basename of `meta.nuul_title.previous` when it is a path, else null. `q` is a case-insensitive title match with `%`, `_` and `\` escaped. One aggregate SQL, no per-row queries.

- [ ] **Step 1: Write failing tests** (scratch DB, SQL-seeded conversations: synced dialogue, synced subagent-only, ChatGPT-style, single-document note, empty shell):

```python
def test_default_list_has_only_real_dialogues(...)             # acceptance 9; all=true adds the other four
def test_sorted_by_last_real_turn_not_updated_at(...)
def test_counts_provider_and_project(...)
def test_q_matches_title_and_treats_wildcards_literally(...)   # Review Focus 5: q="100%" / "a_b"
def test_provider_filter_and_paging(...)
def test_empty_conversation_listed_with_zero_counts_under_all(...)  # Review Focus 1
def test_overview_is_not_captured_by_the_id_route(...)         # path "overview" must not 404 as a conversation id
```

- [ ] **Step 2: Run:** `scripts/pi-pytest.sh tests/test_conversations_overview.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the route (fat route, SQL via SQLAlchemy `text`/Core), then regenerate the snapshot: run `python tests/characterization/generate_surface.py` in the pytest container image against the scratch copy, copy `api_surface.json` (and `baseline_root.json` if changed) back, and review `git diff` (only the new path is expected).
- [ ] **Step 4: Run** the new tests and `tests/characterization -q`. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(api): conversation overview endpoint`).

---

### Task 9: `GET /api/conversations/{id}/dialog` and `/steps`

**Files:**
- Modify: `api/routes/conversations.py`, `api/schemas.py`, `api/tests/characterization/api_surface.json`
- Test: `api/tests/test_conversations_dialog.py`

**Interfaces:**
- Consumes: `build_items`, `steps_summary`, `order_key` (Task 7). `{id}` accepts a UUID or a `session_id`, like `get_conversation`.
- Produces: `GET /api/conversations/{id}/dialog?offset=0&limit=40` (`limit` ≤ 100) → `{"conversation_id", "title", "provider", "total_items", "offset", "limit", "next_offset": int | null, "items": [...]}` where items are `{"type": "turn", "message_id", "role", "kind", "created_at", "content"}` (full content) or `{"type": "steps", "count", "kinds", "tools", "agent_id", "label", "first_message_id", "last_message_id", "samples": [{"kind", "summary"}]}` (≤ 4 samples, summary ≤ 160 chars; for a subagent item `label` is the string `"subagent"` (else `null`) and its first sample is the task prompt). The page is cut when the accumulated turn content passes 800 KB (always ≥ 1 item) and `next_offset` says where to continue. `GET /api/conversations/{id}/steps?first=<message_id>&after=<message_id>&limit=50` → `{"items": [{"message_id", "kind", "role", "created_at", "preview", "truncated"}], "next_after": message_id | null}` for the group that contains `first`, `preview` truncated to 2,000 chars. Full content stays at `GET /api/messages/{id}`. Unknown id, non-UUID unknown session id and unknown `first` → 404.
- Implementation shape: select a content-free projection of all messages of the conversation (`id, role, created_at, meta`), run `build_items`, slice the page, then fetch content only for the turns on the page and `left(content, 300)` for `tool_call` rows and sample rows of the steps items on the page.

- [ ] **Step 1: Write failing tests** (scratch DB, SQL-seeded):

```python
def test_dialog_is_chronological_with_collapsed_steps(...)
def test_subagent_files_read_as_collapsed_items(...)           # acceptance 10: 5 agent_ids -> 5 steps items, no turns from them
def test_paging_neither_repeats_nor_skips_with_equal_timestamps(...)   # Review Focus 3: 120 rows, one created_at, pages of 40
def test_oversized_turn_still_fits_one_mb_page(...)            # Review Focus 4: one 500 KB turn -> >= 1 item, body < 1 MB, next_offset set
def test_html_in_content_is_returned_verbatim(...)             # escaping is the client's job; assert no server-side mangling
def test_steps_route_pages_one_group_with_truncation(...)
def test_unknown_ids_are_404_not_500(...)                      # Review Focus 5
def test_empty_conversation_returns_empty_items(...)           # Review Focus 1
def test_unsynced_conversation_reads_as_plain_turns(...)
```

- [ ] **Step 2: Run:** `scripts/pi-pytest.sh tests/test_conversations_dialog.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** both routes; regenerate and review the characterization snapshot as in Task 8.
- [ ] **Step 4: Run** the new tests, then [BE] `tests/ -q`. Expected: PASS, no regression.
- [ ] **Step 5: Commit** (`feat(api): conversation dialog and steps endpoints`).

---

### Task 10: Shared renderer `conversation-render.js`

**Files:**
- Create: `frontend/src/components/conversation-render.js`
- Test: `frontend/src/components/conversation-render.test.js`
- Modify: `frontend/CLAUDE.md` (module table row)

**Interfaces:**
- Consumes: the item shapes of Task 9.
- Produces: pure functions, no DOM: `escapeHtml(s: string) -> string`; `formatMessageContent(text: string) -> string` (escape first, then the minimal markdown `ContextPanel.formatMessageContent` applies today; move that logic here, leave a delegating method behind); `stepsLabel(item) -> string`, for example `"12 Tool-Schritte (Bash ×5, Read ×7)"`, `"Subagent · <first sample>"` for subagent items and `"3 Schritte"` when no tools are known; `renderTurn(item) -> string`; `renderSteps(item) -> string` (a `<button class="conv-steps" data-first="…" data-agent="…">`); `renderDialog(items: object[]) -> string`.

- [ ] **Step 1: Write failing tests:**

```js
it("escapes before formatting", () => {
  expect(renderTurn({ type: "turn", role: "user", kind: "human", content: "<img src=x onerror=alert(1)>", created_at: "2026-10-12T09:14:00Z" }))
    .not.toMatch(/<img/);
});
it("labels a tool run with counts", () => {
  expect(stepsLabel({ count: 12, kinds: { tool_call: 6 }, tools: { Bash: 5, Read: 7 } })).toBe("12 Tool-Schritte (Read ×7, Bash ×5)");
});
it("labels subagent runs", () => { /* agent_id set -> starts with "Subagent" */ });
it("renders human and assistant turns with distinguishable classes", () => { /* conv-turn--human / conv-turn--assistant */ });
```

- [ ] **Step 2: Run:** `cd frontend && npx vitest run src/components/conversation-render.test.js`. Expected: FAIL.
- [ ] **Step 3: Implement** the module (tools sorted by count descending) and add its row to the module table in `frontend/CLAUDE.md`.
- [ ] **Step 4: Run** the test file and `src/styles/doc-truth.test.js`. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(frontend): shared conversation renderer`).

---

### Task 11: "Gespräche" workspace

**Files:**
- Create: `frontend/src/components/conversations-view.js`, `frontend/src/components/conversations-view.test.js`, `frontend/src/styles/conversations.css`
- Modify: `frontend/src/workspaces/registry.js`, `frontend/src/workspaces/registry.test.js` (expected id list), `frontend/index.html` (`<link rel="stylesheet" href="./src/styles/conversations.css">`), `frontend/CLAUDE.md` (module table rows for the view and the stylesheet)

**Interfaces:**
- Consumes: `renderDialog`, `renderSteps`, `escapeHtml` (Task 10); the three endpoints; constructor arguments exactly as `main-focus.js` passes them to the existing workspaces (read `TimelineView`'s constructor and the contract test first).
- Produces: `class ConversationsView` with `mount(host)`, `show(noteId)`, `hide()`; registry entry `{ id: "conversations", label: "Gespräche", icon: "💬", load: () => import("../components/conversations-view.js").then((m) => m.ConversationsView) }` (use an icon in the style of the existing ones if one of them is plain-text glyphs, and keep to the four fields). Layout per spec §5.6: list on the left (title search with debounce, provider select, "Alle" toggle for `all=true`, "Mehr laden"), reader on the right; on narrow screens the list and the reader are two screens with a back button. Dialog loads 40 items per page via "Mehr laden" (variable-height turns do not fit `VirtualList`; the DOM grows only on user action). Clicking a steps row fetches `/steps` lazily and expands it in place; each step links to `GET /api/messages/{id}` for full content. Only the dialog loaded so far is in the DOM.

- [ ] **Step 1: Write failing tests** (jsdom, `fetch` stubbed; see `timeline-view.test.js`):

```js
it("lists dialogues and opens one chronologically", async () => { /* overview stub -> click row -> /dialog fetched once, turns in order */ });
it("expands a steps row lazily and only once", async () => { /* /steps fetched on first click, not on second */ });
it("passes the title search and provider filter to /overview", async () => {});
it("renders nothing from message content as HTML", async () => {});
it("renders at most one page (40 items) on open and grows only on 'Mehr laden'", async () => { /* acceptance 5: bounded DOM */ });
it("show() activates synchronously and hide() releases listeners", () => {});
```

Update `registry.test.js` so the id list reads `["editor", "graph", "timeline", "canvas", "conversations"]` and the lazy-load check includes `conversations`.
- [ ] **Step 2: Run:** `cd frontend && npx vitest run src/components/conversations-view.test.js src/workspaces`. Expected: FAIL.
- [ ] **Step 3: Implement** the view, stylesheet (tokens from `tokens.css`, no new colours) and registry entry; the shell, palette and nav pick it up from the registry (`workspace-contract.test.js` must stay green with no shell edits).
- [ ] **Step 4: Run [FE].** Expected: PASS, the test count rises over the Task 0 baseline, `doc-truth.test.js` green.
- [ ] **Step 5: Commit** (`feat(frontend): Gespräche workspace`).

---

### Task 12: The modal uses `/dialog`

**Files:**
- Modify: `frontend/src/components/context-panel.js` (`showFullConversation`, `renderConversationModal`, `renderConversationToc`, `renderConversationMessage`, `formatMessageContent`), `frontend/src/components/conversation-toc.js` if the TOC input shape changes
- Test: `frontend/src/components/context-panel.test.js`

**Interfaces:**
- Consumes: `renderDialog`, `escapeHtml` (Task 10); `GET /api/conversations/{id}/dialog` and `/api/conversations/overview` data for the title.
- Produces: the modal loads one page of `/dialog` instead of `GET /api/conversations/{id}`, shows the conversation title instead of `Session: nuul_sync_<hash>`, keeps the TOC (turn entries only) and the highlight of the opened note, and loads more with "Mehr laden".

- [ ] **Step 1: Write failing tests:** the modal fetches `/dialog` and never `GET /api/conversations/<id>` without a suffix; the header shows the title; a steps item renders as one row; the highlighted message is still marked when it is a turn on the first page.
- [ ] **Step 2: Run:** `cd frontend && npx vitest run src/components/context-panel.test.js`. Expected: FAIL.
- [ ] **Step 3: Implement.** If the highlighted message is not on the first page, request pages until it appears or the conversation ends (cap at 10 pages, then show a notice instead of looping).
- [ ] **Step 4: Run [FE].** Expected: PASS.
- [ ] **Step 5: Commit** (`feat(frontend): conversation modal reads the paged dialog`).

---

### Task 13: Live dry-run and review gate (stops for the user)

**Files:** none changed (a report only).

**Interfaces:**
- Consumes: the finished backfill (Tasks 4-5). The archive root on the Pi host is `/opt/knowledge/agentic/volumes/media/source_archive`, which the `api` container sees as `/media_storage/source_archive`.

- [ ] **Step 1: Confirm the sync timer state** on the Mac (`launchctl list | grep nuul-sync` prints nothing) and that no `PAUSE` file exists.
- [ ] **Step 2: Run the dry-run** in a throwaway container: rsync the worktree's `api/` to `scopallab:/tmp/agentic-ci/api`, then `ssh scopallab 'docker run --rm --memory 1g --network agentic_agentic-network -e DATABASE_URL=postgresql://agent:secret@postgres:5432/agentic -v /tmp/agentic-ci/api:/app -v /opt/knowledge/agentic/volumes/media:/media_storage:ro -w /app agentic-api nice python -m scripts.nuul_sync.maintenance enrich'`. Keep the JSON report.
- [ ] **Step 3: Check the report against the spec:** `null_kind` = 0; `skipped_unverified` = 0 or each explained; `by_kind.human` clearly below 3,025 (subagent task prompts moved to `subagent`, ~750 estimated); `title_changes` covers every conversation; read `codex_human_samples` and fix the Codex marker list (Task 1) if injected context shows up as `human`; spot-check 10 conversations' new titles in the DB.
- [ ] **Step 4: Show the user the report and the ten sample titles, and wait for an explicit "apply".** Do not run `--apply` before that.

---

### Task 14: Apply, deploy, accept (needs the user's confirmation at each outward step)

**Files:** none changed; deploy and verification.

- [ ] **Step 1 (confirm first): Take a fresh dump** (`docker exec agentic-pg-backup /backup.sh`, or the daily dump if it is newer than the dry-run), then run the same container command as Task 13 with `-v …/media:/media_storage` (read-write) and `--apply` appended. Expected: a report with `rollback_archive`, `skipped_unverified` as reviewed, and `PAUSE` gone afterwards.
- [ ] **Step 2: Run it again.** Expected: 0 changes (acceptance 1). Then run acceptance 2 as SQL: no synced conversation title starts with `/` except documented fallbacks; every conversation whose archive has a title event carries it.
- [ ] **Step 3 (confirm first): Deploy.** `git push scopallab:/opt/knowledge/agentic feat/conversation-reader` from the worktree, then on the Pi `git checkout feat/conversation-reader`, `docker compose restart api` (bind-mounted, no `--reload`), `docker compose build frontend && docker compose up -d frontend`. Expected: `curl -s localhost:8000/health` ok on the Pi; the PWA update is prompted on the next open.
- [ ] **Step 4: Verify acceptance 4-6 and 9-10 against the live system:** timeline, recent and search return 0 step kinds by default and return them with `include_steps=true`; `/api/conversations/overview` returns in < 1.5 s (if not, stop and report: a stored-stats cache is a design change the user decides); `/dialog` first page of the 7,305-message session in < 2 s and < 1 MB; both Gödel conversations ("Kabbalistische Quersummen Erklärung", "Schlafrhythmus und Systemanalyse") appear in "Gespräche" and read in order; the 54-subagent session reads as one dialogue plus collapsed subagent rows. Check the UI in the browser with the `run` skill or Chrome and take a screenshot.
- [ ] **Step 5: Run [BE] `tests/ -q` and [FE]** one last time against the branch; compare with the Task 0 baselines. Then hand over to `superpowers:finishing-a-development-branch` and tell the user that `main` on the Mac (`d308933`) and the Pi lineage have diverged and must be reconciled there; do not merge or push without their decision.
