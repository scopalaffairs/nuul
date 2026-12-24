# Nuul private conversation sync

This is a source-preserving sync to the existing Nuul on scopallab. It makes no
model calls and does not re-enable paused embedding/graph jobs.

## Current capability boundary

- Local Codex, Claude Code and Claude Cowork JSONL files, including the
  `.jsonl.zst` files Codex compresses older sessions to (needs the `zstd` CLI): raw source archive,
  stable message identities, tool calls/results, idempotent updates and local-edit
  conflict protection. Unrecognized events remain archived and flagged.
- Codex generated images: original files in a provenance-labelled gallery;
  session association is explicitly unknown unless present in source records.
- Cowork PNG/JPEG/WebP/GIF and PDF artifacts: original files and provenance
  notes. SVG bytes remain in the immutable archive with visible source text;
  SVG image previews are unavailable. Individual-file receipts do not assert
  that the entire artifact gallery or source history is complete.
- Browser: a **disabled, passive collector** for recognized full-conversation JSON
  responses the signed-in ChatGPT/Claude pages already fetch. It records no
  authorization headers/cookies and exposes no localhost listening port.
- **Not yet established:** current live response shapes, account-wide enumeration,
  automatic historical backfill, project/archive coverage, original web image/file
  retrieval, and long/new/updated web conversations. Merely opening a browser page
  is not proof these capabilities work. Do not advertise complete web sync until
  the activation/capture tests demonstrate it.

## Explicit Mac installation / activation

Requires an action-time approval to install this inspectable local extension and
grant it access to ChatGPT and Claude. The helper and timer are not installed by
the development tests. Python 3.11 and the existing SSH alias `scopallab` are used.

From this repository, run:

```sh
/opt/homebrew/bin/python3.11 tools/nuul-browser-sync/install.py
```

The installer writes code under `~/.local/share/nuul-sync`, private queue/state
under `~/.local/state/nuul-sync`, a Brave native-messaging manifest and a user
LaunchAgent template. Existing installations/configuration are preserved. These
workspace labels denote the user's own selected accounts; verify active workspace
identity during capture, and pause collection before switching accounts.

In Brave's `brave://extensions`, enable Developer mode and Load unpacked from the
printed extension directory. Expected ID: `gnngecgjcjlnakpblgfbndkdmkjkjdgg`.
After checking the configured accounts and granting access, activate capture in
the extension popup, reload one existing conversation, and verify a durable server
receipt. The collector does not itself enumerate or open historical conversations.

Enable the coding-session timer after checking a bounded manual run:

```sh
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.scopal.nuul-sync.plist"
```

Every 15 minutes it sends changed coding sources and retries queued captures;
the Mac must be awake. Browser capture requires provider pages to fetch recognized
histories. Login expiry or unknown provider format remains an explicit gap.

## Server

The additive package lives at `api/scripts/nuul_sync` in the existing deployment,
currently `/opt/knowledge/agentic`; `/opt/stacks/knowledge` was not present when
verified. Transport runs only this fixed command over existing private SSH:

```sh
docker exec -i api python -m scripts.nuul_sync.ingest --gzip
```

Archives are immutable SHA256 JSON objects under
`/media_storage/source_archive`; media uses Nuul's existing deduplicated original
storage. No new network listener or API key is created. Import receipts distinguish
stored, conflict, history coverage and missing original-media states.

## Full-corpus readers

`GET /api/conversations` returns only three preview messages per conversation.
Fetch `GET /api/conversations/{id}` for the complete messages and compare the
array length to `message_count`. `scripts.nuul_sync.pull_corpus` implements this
and refuses a changing inventory that fails to converge within three passes.

## Rejected batches

A batch the server refuses for its content moves to `~/.local/state/nuul-sync/rejected`
and the queue goes on. After fixing the cause, move the file back to `pending`.

ChatGPT serves long chats in pages: opening one captures the latest turns, scrolling
up captures the older ones. Replies streamed while you chat arrive on the next load.

## Pause / removal

Disable capture in the extension popup and unload the user timer with
`launchctl bootout gui/$(id -u)/com.scopal.nuul-sync`. Retain private queues and
server archives until receipts/coverage are checked; unloading never deletes data.

Native messaging protocol and manifest scope follow the official
[Chrome native messaging documentation](https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging)
and [content-script manifest documentation](https://developer.chrome.com/docs/extensions/reference/manifest/content-scripts).

## Fidelity and maintenance

Complete conversation reads expose source metadata and preserve synced code, including Bash `[[ … ]]`; legacy wiki conversion remains available for older notes. Internal Claude request-cache context uses stable content identities and the event role, preserving context without inventing user/assistant turns. Existing cache projections can be conservatively reclassified with `scripts.nuul_sync.maintenance`; it verifies source identity, archive checksum and content hash, skips local edits, and writes rollback metadata before changes.

To pause before an API restart, create `/media_storage/source_archive/PAUSE` inside the API container and wait for active ingestion processes to exit. Subsequent attempts return temporary failure with their queues intact. Remove the marker and resume the client after the API is healthy.
