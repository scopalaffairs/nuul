# Pipelines and scheduled jobs

What actually runs, on what schedule, and why — every automated or periodic
process that feeds this system or keeps it healthy. Written for anyone
auditing the project from the outside: nothing here is inferred, each item
points at the code that implements it.

## 1. In-process, inside the `api` container

No external scheduler is involved — these are `asyncio` tasks started once
by FastAPI's startup event and documented in-line.

| Job | Interval | What it does | Code |
|---|---|---|---|
| Deep connection analysis | hourly | Picks up messages that haven't been through Layer-2 analysis yet, asks an LLM to find non-obvious links between them (e.g. a dream note and a project note), and writes the result into the `kb_edge` graph table. Skips a message after 3 consecutive failures so one bad row can't loop forever. | `api/main.py::batch_deep_analyze_messages`, started in `startup_event` |
| Edge queue | hourly | Builds `kb_edge` neighbors for embedded user notes that have no `kb_edge_update_log` row yet (imports and backfilled embeddings never went through the live embed→edges path), up to 100 per run. Skips a note after 3 consecutive failures. Deep analysis only picks notes that already have edges, so this also feeds it. | `api/main.py::batch_build_pending_edges` → `apps/kb_edge_builder.py::build_pending_edges` |

A second task (5-minute batch classification) exists in the same file but is
**intentionally disabled** — left in place, commented out, with the cost
reasoning next to it, rather than deleted. That's deliberate: re-enabling
automatic classification of a large backlog is a real cost decision, not a
one-line toggle.

Embedding generation is not a scheduled job at all — it's a debounced FastAPI
background task fired on write (`POST /api/messages` →
`process_embedding_with_debounce` → `embed_message`), with a standing
`api/scripts/embed_all_messages.py` for backfilling any writes that predate
the embedding column mattering.

## 2. `docker-compose`-managed, fixed schedule

| Service | Schedule | What it does |
|---|---|---|
| `pg_backup` (`prodrigestivill/postgres-backup-local`) | every 6h (`17 */6 * * *`) | Dumps the Postgres database to `./volumes/backups/postgres`, custom format, 14 daily / 1 weekly / 1 monthly rotation. |

Nothing else in `docker-compose.yml` is cron-driven; everything else is
request-driven (the API, frontend, tusd, adminer).

## 3. Ingestion: how content gets in, and from where

The API has exactly one front door for writes — `POST /api/messages` (plus
its bulk-import variant) — and every source below ends up calling it. There
is no separate "ingestion service"; each source is a thin client of the same
public API the frontend itself uses. See `docs/superpowers/OPEN-FINDINGS.md`
§1 for why that API carries no auth today (a conscious tradeoff for a
single-user instance reachable only over a private network).

### a) Local AI-assistant transcripts → `api/scripts/nuul_sync/`

A small sync client, run from the *client* machine (not the server), that
watches local transcript files from AI coding tools and ships new ones to the
server:

- **What it reads**: `~/.codex/sessions` (Codex), `~/.claude/projects` (Claude
  Code), and Claude's local Cowork session directory — see
  `client.py`'s provider list.
- **How it schedules itself**: a user-level `launchd` agent (macOS) —
  `RunAtLoad` plus `StartInterval=900` (every 15 minutes). There's no cron
  entry or host-side daemon; it's a local client polling local files. (A Linux
  user would use a systemd user timer or plain cron with the same interval —
  nothing in `client.py` is macOS-specific except the Cowork path.)
- **Transport**: gzip the new envelope, pipe it over `ssh host` to
  `docker exec -i api python -m scripts.nuul_sync.ingest --gzip` — i.e.
  authentication is "you have an SSH key for this host", not an API token.
  The receiving side only ever acknowledges a durable write back
  (content-hash receipt); it never echoes arbitrary output from the
  destination, so a compromised or noisy server can't get arbitrary text
  printed back into the client's logs.
- **What happens on arrival**: `ingest.py` normalizes the transcript into
  `(role, content, kind)` messages (`enrich.py::classify_kind` tells a tool
  call apart from prose apart from a browser-history-shaped entry) and writes
  them through the normal message path, so they get embedded and classified
  exactly like anything typed in the editor.

### b) Web AI chats → `tools/nuul-browser-sync/`

A Manifest-V3 browser extension (Chrome/Brave), disabled by default:

- **Content scripts** run on `chatgpt.com` and `claude.ai`, capturing the
  conversation as you use it (not scraping a static export).
- **Scheduling**: `chrome.alarms.create('retry', {periodInMinutes: 1})` — a
  one-minute drain of a local queue, so a capture made while offline or while
  the server is unreachable is retried rather than lost.
- Same destination as (a): the public message-write API.

### c) Bulk, one-off imports (manual, not scheduled)

- `POST /api/bulk-import/chatgpt-production` — a full ChatGPT JSON export,
  timestamped from the export's own `create_time` field.
- `api/scripts/tiddlywiki_image_migration.py` — one-time migration of images
  out of a prior TiddlyWiki vault (see the `external_media` mount in
  `docker-compose.yml` / README).
- `api/scripts/embed_all_messages.py` — embedding backfill, run by hand when
  needed, not on a timer (see §1).

### d) Anything else that writes to the API

Nothing is special-cased beyond (a)–(c). Any other personal automation that
wants to add content — a scheduled writing job, another import script,
whatever — goes through the same `POST /api/messages` (and, if it wants the
content searchable immediately, `POST /api/analytics/messages/embed`)
that every client above already uses. There is no second, private write path.

## 4. Keys and configuration

Everything a fresh instance needs is in `.env.example`:

| Variable | Required? | Used for |
|---|---|---|
| `OPENAI_API_KEY` | Yes | Embeddings, classification, chat. Without it the API starts but those features fail at call time. |
| `OPENAI_MODEL` | No (default `gpt-4o-mini`) | Which OpenAI model backs classification/chat. |
| `DATABASE_URL` | Yes (compose sets a working default) | Postgres connection. |
| `BRAVE_API_KEY` | No | Optional paid fallback for `routes/lookup.py`'s dictionary lookups; the feature degrades gracefully without it. |
| `EXTERNAL_MEDIA_DIR` | No | Only if you're bridging in an old TiddlyWiki image folder (§3c). |

The sync client (§3a) and browser extension (§3b) need no API key at all —
they authenticate at the transport layer (SSH, or same-origin browser
storage), not the application layer, which is consistent with the no-auth
API described above.
