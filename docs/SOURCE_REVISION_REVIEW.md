# Source correction, review and evidenced answers

- **Date:** 2026-11-10
- **Status:** Implemented on branch `feat/source-revision-review`. Migration
  `api/migrations/008_interpretations.sql` is **not** applied to the live `agentic`
  database. Apply it before this branch is deployed (see "Migration").
- **Relation to Supermemory:** a small cut of the interpretation stratum in
  `docs/superpowers/specs/2026-07-28-supermemory-architecture-design.md` (§2, §3.2, §5). It
  adds the one thing that spec's `memory_evidence` does not have, a reference to the note
  *version*, and none of its consolidation machinery.

## The question this answers

How can the knowledge base use a statement with a stated basis, and correct itself when the
basis changes, without mixing up user decisions, assistant proposals, interpretations and
historical states?

Notes stay editable. A corrected note makes a conclusion *due for review*. It does not make
the conclusion false, because a second, independent note may still carry it.

## What was wrong before

Note versions already existed (`message_revisions`, migration 006), and derived rows already
carried version columns. The columns did not mean what they appeared to mean.

Each finding below was reproduced by a test against commit `9029a7d` before any code changed.
The tests are `api/tests/test_source_correction.py` and `api/tests/test_interpretations.py`.
Of the 26 tests that existed then, 24 failed and 2 passed. More tests were added during review and after an adversarial review, so the files hold
39 today.

| Finding at `9029a7d` | Evidence |
|---|---|
| The `kb_edge` version columns meant "current version when the row was last written". The trigger `bind_kb_edge_revisions` ran on every UPDATE, so dismissing a suggestion after an edit re-pointed the edge to the new version. | `test_a_user_action_on_an_edge_does_not_repoint_its_versions` |
| No read path named a version. Search returned text without a revision id. Kontext returned edges without any marker that a note had changed since. | `test_search_names_the_version_behind_each_hit`, `test_related_items_say_when_an_edge_was_built_on_an_older_version` |
| A deep analysis that finished after an edit marked the *new* version as analysed, with an explanation written for the old text. | `test_deep_analysis_that_finishes_after_an_edit_does_not_count_as_current` |
| An edge build that started before an edit wrote its edges anyway. | `test_an_edge_build_that_started_before_an_edit_writes_nothing` |
| A reclassification kept the old version id beside the new summary. A late first classification was stamped with a newer version than it had read. | `test_a_reclassification_names_the_version_it_classified`, `test_a_late_classification_is_not_recorded_for_a_newer_version` |
| The suggestion cache key used the first 500 characters of a note. An edit after character 500 returned the old suggestions. | `test_a_cached_suggestion_is_not_reused_for_a_changed_note` |
| A new assistant suggestion replaced the stored metadata and brought a dismissed suggestion back. | `test_a_new_assistant_suggestion_does_not_undo_a_user_dismissal` |
| Nothing could hold a conclusion with several sources, a statement type, a decision that replaces another, a copy relation between notes, or a state as of an earlier time. | all 14 tests in `test_interpretations.py` failed: 12 on a 404 because the routes did not exist, one because search returned no `interpretations`, one because `meta.copy_of` was not checked |

Two things were already right and stayed as they were: a late embedding job for an old version
writes nothing, and a later user confirmation replaces an earlier dismissal.

## What changed, and why it is enough

**An interpretation is a row that names note versions.** Two tables hold it.
`interpretations` stores a statement, its type (`claim`, `interpretation`, `decision`,
`proposal`), its author (`user`, `assistant`), an optional `replaces_id`, and where it was
promoted from. `interpretation_evidence` stores one row per cited note: the note id, the
`message_revisions.id` the statement was built on, and a stance (`supports`, `contradicts`).

Three properties do the work.

1. **A version reference is never rewritten.** The only change to an evidence row is to
   retire it. Confirming a changed source retires the old row and appends a new one. So the
   earlier basis stays readable. The database enforces this: a trigger on
   `interpretation_evidence` refuses any UPDATE that changes the note, the version or the
   stance a row names.
2. **Review state is computed when someone reads, not stored.** A cited version is `current`
   when its content hash equals the hash of the note's current version. Otherwise it is
   `changed_since`, or `source_deleted` when the note is gone. The statement's `status`
   follows from its live evidence. Because nothing is stored, an edit needs no follow-up job,
   and a late background job has no status to overwrite.
3. **Every reader uses one rule.** `changed_revisions()` in `api/apps/interpretations.py`
   answers "does this version differ from its note's current version" for evidence, graph
   edges, deep analysis, suggestions and classifications alike.

The existing derived data keeps its tables. Its writers now name the version they read, and
its readers say when that version is no longer current. That is the whole change to
`kb_edge`, classifications and suggestions.

This is enough for the flow "correct a source, review what depends on it, answer with stated
versions" because each step now has exactly one place it happens: the edit route appends a
version (unchanged), the read computes what that invalidates, the review route records the
user's verdict, and search returns hits and statements with their versions.

## How each rule is handled

### Correcting a source

`PUT /api/messages/{id}` is unchanged. After it, every statement that cites the note reports
`needs_review`, with the cited version, its text, the current version and its text side by
side. The statement is neither deleted nor marked false.

### Re-evaluation

`POST /api/interpretations/{id}/evidence/{evidence_id}/review` takes the user's verdict.

- `no_longer_supports` retires the evidence row. The statement is then judged on what is left.
- `still_supports` retires the row and appends one at the note's current version. The call
  must name the `revision_id` that was reviewed. If the note has moved on since, the call
  returns 409 with `code: revision_moved`, so a verdict never covers text nobody read.

Sending the same verdict twice changes nothing. A different verdict on a row that is already
retired returns 409 with `code: already_reviewed`. `still_supports` for a deleted note returns
409 with `code: source_deleted`.

`support` counts only supporting evidence that is `current`. While a review is pending, the
statement's `status` is `needs_review`, and `support` already shows what would remain.

No model re-evaluates anything. A person gives the verdict.

### Statement, decision and proposal

`kind` and `author` are stored with the statement and never inferred. A `decision` must have
`author = user`; the database refuses anything else. Only a decision may replace a decision.
So an assistant proposal cannot displace a user decision, and a later user decision that names
the earlier one does. The replaced decision stays readable with `replaced_by_id` set. A
decision is replaced once: a second attempt returns 409 with `code: already_replaced` and the
id to replace instead, so the chain never forks.

A `claim` records that the cited notes say something. `supported` means "the cited versions
are still current and none speaks against it". It never means "true".

### Time

`as_of` on `GET /api/interpretations/{id}` and on search returns the state the knowledge base
held at that moment: the evidence rows that were live then, each judged against the note
version that was current then. Without `as_of` the answer is today's.

`as_of` is recorded time. It is not the time a statement claims to be about. "Seit 2019" in a
note is never parsed.

Each cited note carries `stated_at` and `stated_at_basis`. Notes written in the app use their
creation time (`authored`). Imports use `meta.original_create_time` when it exists. Anything
else is `null` with basis `unknown`.

### Dependent sources

A note that is a copy of another says so in `messages.meta.copy_of`, set when the note is
created and stored in canonical UUID form whatever spelling the caller used.
`support.independent` counts groups of notes that share one origin, so three copies and
their origin count once, however long the chain of copies is. Two notes with similar text and no `copy_of` count twice.
Nothing detects copies automatically.

### Canvas

A drawn Canvas connection is unchanged. It lives in the board document and appears nowhere
else. `POST /api/canvas/{canvas_id}/connections/{connection_id}/promote` records it as a
general statement that cites both notes at their current versions and remembers the board and
the connection it came from. Promotion never writes a `kb_edge` row and never changes the board.

### Missing or contradictory basis

`status` is one of four values.

| `status` | Meaning |
|---|---|
| `no_evidence` | no live evidence row |
| `needs_review` | at least one cited version is not current, or its note was deleted |
| `contradictory` | all cited versions are current and at least one speaks against the statement |
| `supported` | all cited versions are current and none speaks against it |

Both sides of a contradiction are returned with their text. No field picks a winner.

### Indexes, caches and late jobs

| Mechanism | Rule now |
|---|---|
| Lexical index | reads live `messages.content`; always current (unchanged) |
| Embedding and vector index | the edit clears the embedding; a late job for an old version writes nothing (unchanged) |
| Edge build | locks the note row first, writes nothing if the note has moved on since the build was started, and stamps the versions it read |
| Deep analysis | reads the versions of the note and of every target before the model runs and stamps them in `kb_edge.deep_*_revision_id`; sets `deep_analyzed_at` only if the note has not moved; never replaces a current explanation with one for an older version |
| Suggestion cache | key built from version ids, so an old entry cannot match a changed note |
| Suggestions | a new suggestion keeps the user's dismissal or confirmation; each suggestion records the versions of both notes; a suggestion from before versions were recorded reports `needs_review: null` |
| Classification | the save path records the version it classified and skips the write if the note has moved; the hourly batch and the ChatGPT import record the version they read |
| Trigger `bind_kb_edge_revisions` | fills a missing version on INSERT only; never runs on UPDATE |

Every writer that must not race an edit takes the note's row lock through
`lock_current_revisions()` in `api/apps/interpretations.py`, and takes it before any row that
depends on the note. That is the order `DELETE /api/messages/{id}` uses, so the two cannot
deadlock. The lock is `FOR NO KEY UPDATE`: it blocks edits and deletes but not the key-share
lock that an edge insert takes on its neighbour, so two notes that are each other's
neighbours can build edges at the same time. The helper uses raw SQL on purpose. SQLAlchemy
2.0.23 caches `with_for_update(key_share=True)` under the same key as `with_for_update()`,
so the ORM form runs whichever lock strength was compiled first (measured in this repo).

Background jobs are still in-process `BackgroundTasks` and are lost on restart. A lost job
leaves older output in place, and readers mark it. Nothing retries.

## What is certain and what is estimated

| Relation | Source |
|---|---|
| cited version, stance, retirement, replacement, promotion, `copy_of`, `kind`, `author` | stated by a person or an explicit API call; stored |
| `state`, `status`, `support`, `current_decision`, `needs_review`, `tags_need_review` | computed from stored rows on every read |
| `kb_edge` weights | arithmetic over model embeddings |
| deep explanations, connection types, suggestions, classification summaries and tags | model output; never used as evidence |

## Where the answer shows up

- **Search** (`GET /api/analytics/search`): each hit has `revision_id`, `role` and
  `tags_need_review`. The response has `interpretations`, the statements that cite any hit.
- **Kontext** (`/api/kb/{id}/related`, `/ego-graph`, `/api/deep-analysis/connections/{id}`,
  `/pending-suggestions`): each derived item has `needs_review`.
- **Visible marker:** `/ego-graph` appends the display reason `ältere Fassung` to the `reasons`
  of an edge whose weights or deep explanation were built on an older version. The Kontext
  panel already renders `reasons` as badges, so the marker needs no frontend code. That
  matters because the entry bundle measured 699.97 KiB against a hard 700 KiB budget
  (`frontend/src/styles/bundle-budget.test.js`), and the Kontext panel is in that bundle. The
  stored `reasons` are not changed. `/ego-graph` also returns `needs_review` and
  `deep_needs_review` for a client that wants to render its own badge.

## Migration

`api/migrations/008_interpretations.sql` creates the two tables, adds two nullable columns to
`kb_edge`, and replaces the trigger function. It is idempotent.

Existing rows:

- Nothing is converted. The new tables start empty.
- `kb_edge.deep_*_revision_id` start NULL. Readers report `needs_review: null` for them,
  meaning unknown.
- Existing `kb_edge.source_revision_id` and `target_revision_id` keep their values. Some name
  a newer version than the text they were computed from, because the old trigger re-pointed
  them. They are not repaired, since nothing recorded the true basis. They become exact the
  next time the edge builder writes the row.

Apply it by hand before deploying, like 007, after a dry run on a throwaway database:

```bash
ssh scopallab "docker exec -i agentic-postgres psql -U agent -d agentic -v ON_ERROR_STOP=1" \
	< api/migrations/008_interpretations.sql
```

The tests need the migration in the database they run against, and they write rows. Run
them against a throwaway database with the migration applied, not against `agentic`:

```bash
DB=agentic_test_$(openssl rand -hex 4)
PSQL='docker exec -i agentic-postgres psql -U agent -q -v ON_ERROR_STOP=1'
ssh scopallab "$PSQL -d postgres -c 'CREATE DATABASE $DB'"
ssh scopallab "docker exec agentic-postgres pg_dump -U agent -s agentic | $PSQL -d $DB"
ssh scopallab "$PSQL -d $DB" < api/migrations/008_interpretations.sql
ssh scopallab "$PSQL -d $DB" < api/migrations/008_interpretations.sql   # second run proves it is idempotent
# rsync api/ and run pytest as in docs/CLAUDE.md, with DATABASE_URL pointing at $DB
ssh scopallab "$PSQL -d postgres -c 'DROP DATABASE $DB WITH (FORCE)'"
```

## Limits

| Limit | Consequence |
|---|---|
| No UI creates or reviews statements. | They arrive through the API only. A user sees markers in Kontext, not statements. |
| A statement appears in search only through the notes it cites. | A statement without evidence is reachable by id only. |
| `as_of` search matches on today's text and then shows the version from then. | A word that only the old version contained does not find the note. |
| Every autosave version of a cited note sets its statements to `needs_review`. | Statements flip while the user is still typing, and each needs a verdict. |
| Deleting a cited note keeps the evidence row with an empty reference. | The statement reports `source_deleted`; the text is gone with the note. This also holds for `as_of` before the deletion, because the past state cannot be rebuilt without the text. |
| Bulk-import classification (`routes/bulk_import.py`) still takes its version from the insert trigger. | A note edited while its import is being classified gets tags stamped with the newer version. |
| A Canvas connection has no version until it is promoted. | An edit to a card's note leaves the board's connection unmarked. |
| Old `kb_edge` version values are left as they are. | Some older edges are not flagged although their notes changed. |
| Conversation summaries, `lookup_cache` and Work nodes carry no version. | Their text can describe an older note without saying so. |
| Evidence cannot be added to an existing statement. | Record a new statement that replaces it. Replacement exists for decisions only. |
| Lost background jobs are not retried. | Output for an older version stays, marked, until the next save or hourly loop. |
| An edge build that finds its note changed still writes a `kb_edge_update_log` row with zero edges. | `build_edges_incremental` skips that note until its next save rebuilds the edges. |
| The Kontext marker is a text badge in `reasons`, and only on `/ego-graph`. | The plain related list and the suggestion list return `needs_review` but show no badge. |

## Next steps

1. **A review surface in Kontext.** List the statements that cite the open note, offer the
   two verdicts, and replace the text badge with a real one. The entry bundle has no room, so
   this belongs in a lazily loaded module.
2. **Pin only deliberate versions.** Compare against the last `checkpoint` version instead of
   every autosave, so statements stop flipping during typing. This needs a decision on what
   counts as "the user finished".
3. **Give Canvas connections a version at creation.** The server would stamp it, because the
   board document round-trips through the browser.
