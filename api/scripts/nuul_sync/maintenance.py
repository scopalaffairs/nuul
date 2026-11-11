"""Maintenance of stored sync data: reversible cleanup of internal request-cache projections, and the enrichment
backfill (message kind and conversation titles) for rows synced before ingest() derived them, with its rollback."""
import argparse
import hashlib
import json
import os
import re
import signal
import sys
import uuid
from collections import Counter
from contextlib import closing, contextmanager
from itertools import groupby
from operator import attrgetter
from pathlib import Path
from typing import NamedTuple, Optional

from .archive import archive, digest
from .enrich import (COMPACTION_PREFIX, KINDS, PATH_TITLED_PROVIDERS, best_candidate, enrich_envelope,
                     resolve_title)
from .ingest import advisory_key, content_hash


def reclassify_internal(conn,archive_root,apply=False,source_keys=None):
    from psycopg2.extras import Json
    root=Path(archive_root)
    changed=[];unverified=0
    with conn:
        with conn.cursor() as c:
            sql="""SELECT m.id,m.role,m.message_type,m.meta,c.meta#>>'{nuul_sync,source_key}' FROM messages m
                JOIN conversations c ON c.id=m.conversation_id
                WHERE m.message_type='nuul_sync'
                  AND m.meta#>>'{nuul_sync,source_id}' LIKE 'event:%%'
                  AND c.meta#>>'{nuul_sync,provider}' IN ('claude_code','claude_cowork')
                  AND encode(digest(convert_to(m.content,'UTF8'),'sha256'),'hex')=m.meta#>>'{nuul_sync,content_hash}'"""
            params=[]
            if source_keys is not None:
                sql+=" AND m.meta#>>'{nuul_sync,source_key}'=ANY(%s)"
                params.append(source_keys)
            sql+=" ORDER BY m.meta#>>'{nuul_sync,archive}' FOR UPDATE OF m"
            c.execute(sql,params)
            current=None;archived={};archive_key=None
            for mid,role,kind,meta,conversation_key in c.fetchall():
                source=meta['nuul_sync'];relative=source['archive']
                if not re.fullmatch(r'[0-9a-f]{2}/[0-9a-f]{64}\.json',relative):
                    raise ValueError('invalid source archive reference')
                if relative!=current:
                    data=(root/relative).read_bytes()
                    if hashlib.sha256(data).hexdigest()!=Path(relative).stem:
                        raise ValueError('source archive checksum mismatch')
                    payload=json.loads(data)
                    archive_key=digest([payload.get('provider'),payload.get('workspace'),payload.get('source_id')])
                    archived={m['source_id']:m for m in payload['messages']}
                    current=relative
                message=archived.get(source['source_id'])
                if (archive_key!=source.get('source_key') or archive_key!=conversation_key or
                    not message or not isinstance(message.get('content'),str) or
                    content_hash(message['content'])!=source.get('content_hash')):
                    unverified+=1
                    continue
                if message.get('raw',{}).get('type')=='api-request-blob':
                    changed.append({'id':str(mid),'role':role,'message_type':kind,'meta':meta})
            result={'candidates':len(changed),'reclassified':0,'skipped_unverified':unverified}
            if changed and apply:
                result['rollback_archive']=archive(root/'maintenance',changed)
                result['rollback_archive']='maintenance/'+result['rollback_archive']
                for row in changed:
                    meta=dict(row['meta']);source=dict(meta['nuul_sync'])
                    source.update(archived_internal=True,original_role=row['role'],internal_type='api-request-blob')
                    meta['nuul_sync']=source
                    c.execute("UPDATE messages SET role='event',message_type='nuul_sync_internal',meta=%s WHERE id=%s",(Json(meta),row['id']))
                result['reclassified']=len(changed)
    return result


# --- Enrichment backfill: scan ------------------------------------------------------------------

# Why a row (or its archive file) did not verify. These strings are the keys of the report's skipped_reasons.
BAD_REFERENCE = 'bad archive reference'
FILE_UNREADABLE = 'archive file unreadable'
CHECKSUM_MISMATCH = 'archive checksum mismatch'
SOURCE_KEY_MISMATCH = 'source_key mismatch'
NOT_IN_ARCHIVE = 'message not in archive'
HASH_DIFFERS = 'content hash differs'
EDITED_LOCALLY = 'content edited locally'
EXAMPLE_LIMIT = 5   # distinct archive refs kept per reason
ID_LIMIT = 10       # conversation ids listed under titles_skipped_unverified

ARCHIVE_REF = re.compile(r'[0-9a-f]{2}/[0-9a-f]{64}\.json')
SAMPLE_LIMIT = 20
OPENING_LIMIT = 100

# One pass over every synced message row, one conversation after the other and one archive file at a time within it.
# Content is never selected: its hash is checked here.
SCAN_SQL = """
SELECT m.id::text, m.meta#>>'{nuul_sync,archive}', m.conversation_id::text, m.meta#>>'{nuul_sync,source_id}',
       m.meta#>>'{nuul_sync,source_key}', m.meta#>>'{nuul_sync,content_hash}',
       m.meta#>>'{nuul_sync,kind}', m.meta#>>'{nuul_sync,agent_id}',
       COALESCE(encode(digest(convert_to(m.content,'UTF8'),'sha256'),'hex')=m.meta#>>'{nuul_sync,content_hash}',false),
       c.title, c.meta->'nuul_title', c.meta#>>'{nuul_sync,source_key}', c.meta#>>'{nuul_sync,provider}'
FROM messages m JOIN conversations c ON c.id=m.conversation_id
WHERE jsonb_typeof(m.meta->'nuul_sync')='object'"""
SCAN_ORDER = " ORDER BY m.conversation_id, m.meta#>>'{nuul_sync,archive}', m.id"


class ScanRow(NamedTuple):
    """One stored message row as SCAN_SQL returns it, with the title state of its conversation."""
    message_id: str
    archive: Optional[str]           # meta.nuul_sync.archive: the file this row claims to come from
    conversation_id: str
    source_id: Optional[str]
    source_key: Optional[str]        # meta.nuul_sync.source_key of the row
    content_hash: Optional[str]      # meta.nuul_sync.content_hash
    stored_kind: Optional[str]
    stored_agent_id: Optional[str]
    content_ok: bool                 # sha256 of the stored content equals content_hash
    title: Optional[str]             # conversations.title
    nuul_title: Optional[dict]       # conversations.meta->nuul_title
    conversation_key: Optional[str]  # conversations.meta.nuul_sync.source_key
    conversation_provider: Optional[str]  # conversations.meta.nuul_sync.provider


class ArchiveFile(NamedTuple):
    """What the backfill needs from one verified archive file. Small: the parsed payload is not kept."""
    key: str
    provider: str
    title: Optional[str]
    kinds: dict       # source_id -> (kind, agent_id)
    hashes: dict      # source_id -> content_hash
    openings: dict    # source_id -> opening line, human messages only
    candidates: list  # title candidates


class MessageScan(NamedTuple):
    """The verdict on one row: skip_reason is None when it verified; kind and agent_id are set only then."""
    id: str
    archive: Optional[str]
    content_hash: Optional[str]
    stored_kind: Optional[str]
    stored_agent_id: Optional[str]
    skip_reason: Optional[str]
    kind: Optional[str]
    agent_id: Optional[str]
    provider: Optional[str]
    opening: str

    @property
    def verified(self):
        return self.skip_reason is None

    @property
    def kind_changes(self):
        return self.verified and (self.stored_kind, self.stored_agent_id) != (self.kind, self.agent_id)


class ConversationScan(NamedTuple):
    """Everything the backfill decides about one conversation, so dry-run and apply cannot disagree."""
    id: str
    source_key: Optional[str]
    title: Optional[str]         # stored title
    nuul_title: Optional[dict]   # stored meta['nuul_title']
    messages: list               # MessageScan, in scan order
    new_title: Optional[dict]    # {'title', 'nuul_title'} to write, or None for no title change
    title_withheld: bool         # a path-titled conversation with unverified evidence: no title decision was made


def _opening_line(content):
    """First non-blank line of a message, stripped and cut to OPENING_LIMIT characters ('' if there is none)."""
    for line in content.splitlines():
        if line.strip():
            return line.strip()[:OPENING_LIMIT]
    return ''


def _keep_sample(bucket, line):
    """Keep at most SAMPLE_LIMIT distinct lines in `bucket` ({line: rank}), independent of the order they arrive in.

    Lines that look like harness text leaking into a human turn (a tag wrapper such as <bash-input>, or a compaction
    summary) rank first, so a reviewer sees them even among thousands of ordinary turns. The rest is picked by
    SHA-256 of the line: deterministic, and not biased towards the first files read.
    """
    if not line or line in bucket:
        return
    leak = line.startswith('<') or line.startswith(COMPACTION_PREFIX)
    bucket[line] = (not leak, hashlib.sha256(line.encode('utf-8', 'replace')).hexdigest())
    if len(bucket) > SAMPLE_LIMIT:
        del bucket[max(bucket, key=bucket.get)]


def _read_archive(root, relative):
    """One archive file, verified and reduced to what the backfill needs: (ArchiveFile, None) or (None, reason).

    Same checks as reclassify_internal (reference shape, SHA-256 against the file name), but a bad file is reported by
    the caller instead of aborting the run. The parsed payload is local to this function, so one file at a time is in
    memory (they reach ~198 MB of JSON); the result is small: per message the kind, the content hash and, for human
    messages only, the opening line.
    """
    if not isinstance(relative, str) or not ARCHIVE_REF.fullmatch(relative):
        return None, BAD_REFERENCE
    try:
        data = (root / relative).read_bytes()
    except OSError:
        return None, FILE_UNREADABLE
    if hashlib.sha256(data).hexdigest() != Path(relative).stem:
        return None, CHECKSUM_MISMATCH
    try:
        payload = json.loads(data)
    except ValueError:
        return None, FILE_UNREADABLE
    del data
    if not isinstance(payload, dict) or not isinstance(payload.get('messages'), list):
        return None, FILE_UNREADABLE
    enriched = enrich_envelope(payload)
    kinds, hashes, openings = enriched['kinds'], {}, {}
    for message in payload['messages']:
        if not isinstance(message, dict) or message.get('source_id') not in kinds or not isinstance(message.get('content'), str):
            continue
        try:
            hashes[message['source_id']] = content_hash(message['content'])
        except UnicodeEncodeError:
            continue  # cannot have been stored, so no row verifies against it
        if kinds[message['source_id']][0] == 'human':
            openings[message['source_id']] = _opening_line(message['content'])
    provider, title = payload.get('provider'), payload.get('title')
    return ArchiveFile(digest([provider, payload.get('workspace'), payload.get('source_id')]),
                       provider if isinstance(provider, str) else 'unknown',
                       title if isinstance(title, str) else None,  # a list or dict title is checksum-valid but unhashable
                       kinds, hashes, openings, enriched['candidates']), None


def _verify(file, file_reason, row):
    """The verdict on one row against its archive file (file is None, with file_reason, when it could not be trusted)."""
    if file is None:
        reason = file_reason
    elif not (file.key == row.source_key == row.conversation_key):
        reason = SOURCE_KEY_MISMATCH
    elif row.source_id not in file.hashes:
        reason = NOT_IN_ARCHIVE
    elif file.hashes[row.source_id] != row.content_hash:
        reason = HASH_DIFFERS
    elif not row.content_ok:
        reason = EDITED_LOCALLY
    else:
        kind, agent_id = file.kinds[row.source_id]
        return MessageScan(row.message_id, row.archive, row.content_hash, row.stored_kind, row.stored_agent_id,
                           None, kind, agent_id, file.provider, file.openings.get(row.source_id, ''))
    return MessageScan(row.message_id, row.archive, row.content_hash, row.stored_kind, row.stored_agent_id,
                       reason, None, None, None, '')


def _scan_conversation(root, rows):
    """Verify one conversation's rows (ordered by archive file) and decide its title.

    Titles use every verified archive file of the conversation (not only the one its pointer names, which is merely the
    file that synced last). But a conversation with ANY row that does not verify (which includes every row of an
    unreadable or tampered file) gets no title change: the evidence is incomplete, and a title built from part of it
    could replace a better one. Its verified rows still get their kinds.
    """
    head = rows[0]
    best, titles, provider, messages = None, {}, None, []
    for relative, group in groupby(rows, key=attrgetter('archive')):
        (file, file_reason), contributed = _read_archive(root, relative), False
        for row in group:
            if file and file.key == row.conversation_key and not contributed:
                contributed = True  # the file is this conversation's own: its title events count
                provider = file.provider
                titles.setdefault(file.title, None)
                best = best_candidate([x for x in (best, *file.candidates) if x])
            messages.append(_verify(file, file_reason, row))
    new_title = None
    path_titled = (provider or head.conversation_provider) in PATH_TITLED_PROVIDERS  # web providers keep their own title
    withheld = path_titled and not all(m.verified for m in messages)
    if best is not None and path_titled and not withheld:
        # The conversation's stored title is the legacy one when it equals the working directory of any of its files.
        legacy = head.title if head.title in titles else next(iter(titles))
        new_title = resolve_title(head.title, head.nuul_title, legacy, best)
    return ConversationScan(head.conversation_id, head.conversation_key, head.title, head.nuul_title, messages,
                            new_title, withheld)


def _scan_conversations(conn, root, source_keys=None):
    """Yield a ConversationScan per conversation that has synced message rows (in scope). Read-only.

    The caller owns the transaction: it must already be open (and READ ONLY, for a dry-run). One archive file is in
    memory at a time and one conversation's verdicts; nothing else accumulates here.
    """
    sql, params = SCAN_SQL, None
    if source_keys is not None:
        # By the conversation's key, not the row's: a stray row of the conversation must be seen (and counted
        # unverified) so that a scoped run decides a title on the same evidence as a full run.
        sql += " AND c.meta#>>'{nuul_sync,source_key}'=ANY(%s)"
        params = (list(source_keys),)
    with conn.cursor(name='enrich_backfill_scan') as scan:
        scan.itersize = 2000
        scan.execute(sql + SCAN_ORDER, params)
        for _, rows in groupby(map(ScanRow._make, scan), key=attrgetter('conversation_id')):
            yield _scan_conversation(root, list(rows))


class _Tally:
    """The report numbers, accumulated over ConversationScans. Dry-run and apply both report from this."""

    def __init__(self):
        self.conversations = self.messages_seen = self.kind_changes = self.unchanged = 0
        self.skipped_unverified = self.null_kind = self.titles_skipped_unverified = 0
        self.by_kind, self.title_changes, self.samples = Counter(), Counter(), {}
        self.skipped_reasons, self.skipped_examples, self.unverified_conversations = Counter(), {}, []

    def add(self, conv):
        self.conversations += 1
        for message in conv.messages:
            if not message.verified:
                self.skipped_unverified += 1
                self.null_kind += message.stored_kind is None
                self.skipped_reasons[message.skip_reason] += 1
                examples = self.skipped_examples.setdefault(message.skip_reason, [])
                ref = message.archive if isinstance(message.archive, str) else '(none)'
                if ref not in examples and len(examples) < EXAMPLE_LIMIT:
                    examples.append(ref)
                continue
            self.messages_seen += 1
            self.by_kind[message.kind] += 1
            if message.kind_changes:
                self.kind_changes += 1
            else:
                self.unchanged += 1
            if message.kind == 'human':
                _keep_sample(self.samples.setdefault(message.provider, {}), message.opening)
        if conv.new_title:
            self.title_changes[conv.new_title['nuul_title']['source']] += 1
        if conv.title_withheld:
            self.titles_skipped_unverified += 1
            if len(self.unverified_conversations) < ID_LIMIT:
                self.unverified_conversations.append(conv.id)

    def report(self):
        human_samples = {provider: sorted(bucket, key=bucket.get) for provider, bucket in sorted(self.samples.items())}
        return {'conversations': self.conversations, 'messages_seen': self.messages_seen,
                'by_kind': {kind: self.by_kind[kind] for kind in KINDS}, 'null_kind': self.null_kind,
                'kind_changes': self.kind_changes, 'title_changes': dict(sorted(self.title_changes.items())),
                'skipped_unverified': self.skipped_unverified, 'unchanged': self.unchanged,
                'human_samples': human_samples, 'codex_human_samples': list(human_samples.get('codex', [])),
                'skipped_reasons': dict(sorted(self.skipped_reasons.items())),
                'skipped_examples': dict(sorted(self.skipped_examples.items())),
                'titles_skipped_unverified': {'count': self.titles_skipped_unverified,
                                              'conversation_ids': list(self.unverified_conversations)}}


# --- Enrichment backfill: plan, apply, restore -----------------------------------------------------

BATCH_ROWS = 1000       # message rows per UPDATE statement
MAX_ERRORS = 20         # conversations that may fail in one run before it stops; a later run picks up the rest
LOCK_TIMEOUT = '10s'    # how long one conversation's UPDATE may wait on a row another transaction holds
ROLLBACK_VERSION, ROLLBACK_TASK = 1, 'enrich-backfill'
ROLLBACK_REF = re.compile(r'maintenance/([0-9a-f]{2})/([0-9a-f]{64})\.json')


class PauseActive(RuntimeError):
    """<archive_root>/PAUSE already exists: ingest is paused by someone else (or a run that died). Left untouched."""


def _terminate(signum, frame):
    raise SystemExit(128 + signum)  # `docker stop` ends the run like Ctrl-C does: the finally blocks run, PAUSE is removed


@contextmanager
def _paused(root):
    """Hold <root>/PAUSE for the duration, the file ingest.main() looks for (it then exits 75 instead of syncing).

    Created atomically (O_EXCL), so two maintenance runs cannot both start, and an existing one is never overwritten or
    removed: PauseActive. Removed again on every way out of the block, including exceptions, Ctrl-C and SIGTERM (only
    SIGKILL or a power cut leave it behind; its 'maintenance pid N' line then tells whose it was).
    """
    pause = root / 'PAUSE'
    try:
        fd = os.open(pause, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        raise PauseActive(f'{pause} exists: sync is paused by someone else; it was left untouched and nothing was done') from None
    handler, installed = None, False
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(f'maintenance pid {os.getpid()}\n')
        try:
            handler, installed = signal.signal(signal.SIGTERM, _terminate), True
        except ValueError:
            pass  # not the main thread: signals cannot be handled here, Ctrl-C and exceptions still are
        yield
    finally:
        pause.unlink(missing_ok=True)  # ours: we created it above. First, so nothing below can leave it behind
        if installed:
            signal.signal(signal.SIGTERM, handler if handler is not None else signal.SIG_DFL)


class MessagePlan(NamedTuple):
    """One verified row whose stored (kind, agent_id) differs from the computed one."""
    id: str
    archive: str
    content_hash: str
    previous_kind: Optional[str]
    previous_agent_id: Optional[str]
    kind: str
    agent_id: Optional[str]


class ConversationPlan(NamedTuple):
    id: str
    source_key: str              # the key ingest locks on
    messages: list               # MessagePlan
    new_title: Optional[dict]    # {'title', 'nuul_title'}
    previous_title: Optional[str]
    previous_nuul_title: Optional[dict]


def _plan_conversation(conv):
    """What to write for one scanned conversation (None when nothing): the same decisions the dry-run reports."""
    messages = [MessagePlan(m.id, m.archive, m.content_hash, m.stored_kind, m.stored_agent_id, m.kind, m.agent_id)
                for m in conv.messages if m.kind_changes]
    if conv.source_key is None or not (messages or conv.new_title):
        return None  # without a key there is no lock to take; such a conversation has no verified row anyway
    return ConversationPlan(conv.id, conv.source_key, messages, conv.new_title, conv.title, conv.nuul_title)


def _plan_backfill(conn, root, source_keys, keep_plans):
    """Scan everything in one READ ONLY transaction: (tally, [ConversationPlan]); plans only when keep_plans.

    The plans are small (ids, hashes and kinds, never archive payloads or content) so they stay in memory, ~145k rows.
    """
    tally, plans = _Tally(), []
    with conn:
        with conn.cursor() as c:
            c.execute('SET TRANSACTION READ ONLY')  # guard: scanning must never write
        for conv in _scan_conversations(conn, root, source_keys):
            tally.add(conv)
            plan = _plan_conversation(conv) if keep_plans else None
            if plan:
                plans.append(plan)
    return tally, plans


def _write_rollback(root, plans):
    """Archive the previous and the written values of everything about to change; returns 'maintenance/<xx>/<sha>.json'.

    Content-addressed like every archive file, and read back and verified here, before the caller's first UPDATE: it is
    the only way back. Small on purpose: ids and the few values that change, never `meta` or message content.
    """
    payload = {'version': ROLLBACK_VERSION, 'task': ROLLBACK_TASK,
               'messages': [{'id': m.id, 'conversation': p.id, 'previous_kind': m.previous_kind,
                             'previous_agent_id': m.previous_agent_id, 'kind': m.kind, 'agent_id': m.agent_id}
                            for p in plans for m in p.messages],
               'conversations': [{'id': p.id, 'previous_title': p.previous_title,
                                  'previous_nuul_title': p.previous_nuul_title, 'title': p.new_title['title'],
                                  'nuul_title': p.new_title['nuul_title']} for p in plans if p.new_title]}
    relative = 'maintenance/' + archive(root / 'maintenance', payload)
    data = (root / relative).read_bytes()
    written = json.loads(data) if hashlib.sha256(data).hexdigest() == Path(relative).stem else None
    if (not written or not _is_rollback_payload(written)  # what restore would refuse can never be used for apply
            or (len(written['messages']), len(written['conversations'])) != (len(payload['messages']), len(payload['conversations']))):
        raise ValueError('rollback archive does not verify after writing; nothing was changed')
    return relative


# One UPDATE per batch of one conversation's rows. Only meta changes, and only inside meta->'nuul_sync': kind is set,
# agent_id is set or removed (ingest writes none for a row without one). The jsonb merge happens in the database, so
# keys that appear in meta meanwhile survive. A row is written only if it is still exactly what the scan verified.
MESSAGE_UPDATE = """UPDATE messages m SET meta=jsonb_set(m.meta,'{nuul_sync}',
    ((m.meta->'nuul_sync')-'agent_id') || jsonb_strip_nulls(jsonb_build_object('kind',v.kind,'agent_id',v.agent_id)))
FROM (VALUES %s) AS v(id,conversation_id,archive,content_hash,previous_kind,previous_agent_id,kind,agent_id)
WHERE m.id=v.id AND m.conversation_id=v.conversation_id AND jsonb_typeof(m.meta->'nuul_sync')='object'
  AND m.meta#>>'{nuul_sync,archive}'=v.archive AND m.meta#>>'{nuul_sync,content_hash}'=v.content_hash
  AND encode(digest(convert_to(m.content,'UTF8'),'sha256'),'hex')=v.content_hash
  AND m.meta#>'{nuul_sync,kind}' IS NOT DISTINCT FROM to_jsonb(v.previous_kind)
  AND m.meta#>'{nuul_sync,agent_id}' IS NOT DISTINCT FROM to_jsonb(v.previous_agent_id)
RETURNING m.id"""
# The conversation: title and meta['nuul_title'] in ONE statement (ingest relies on them landing together); updated_at
# is deliberately not in the SET list. Written only if title and nuul_title are still what the scan decided on.
TITLE_UPDATE = """UPDATE conversations SET title=%s, meta=jsonb_set(COALESCE(meta,'{}'::jsonb),'{nuul_title}',%s::jsonb)
WHERE id=%s AND meta#>>'{nuul_sync,source_key}'=%s AND title IS NOT DISTINCT FROM %s
  AND (meta->'nuul_title') IS NOT DISTINCT FROM %s::jsonb"""


def _json(value):
    from psycopg2.extras import Json
    return None if value is None else Json(value)


def _update_messages(c, conversation_id, rows):
    """Write the planned kinds of one conversation, at most BATCH_ROWS per statement; returns how many rows were written."""
    from psycopg2.extras import execute_values
    values = [(r.id, conversation_id, r.archive, r.content_hash, r.previous_kind, r.previous_agent_id, r.kind, r.agent_id)
              for r in rows]
    written = execute_values(c, MESSAGE_UPDATE, values, template='(%s::uuid,%s::uuid,%s::text,%s::text,%s::text,%s::text,%s::text,%s::text)',
                             page_size=BATCH_ROWS, fetch=True)
    return len(written)


def _update_title(c, plan):
    c.execute(TITLE_UPDATE, (plan.new_title['title'], _json(plan.new_title['nuul_title']), plan.id, plan.source_key,
                             plan.previous_title, _json(plan.previous_nuul_title)))
    return c.rowcount


class Applied(NamedTuple):
    locked: bool            # the conversation was busy: nothing written, a later run picks it up
    messages: int
    titles: int
    skipped_changed: int    # planned writes that found their row changed since the scan, and left it alone


def _apply_conversation(conn, plan):
    """One transaction for one conversation: the shared advisory lock (try), then its messages and its title."""
    with conn:
        with conn.cursor() as c:
            c.execute('SET LOCAL lock_timeout=%s', (LOCK_TIMEOUT,))
            c.execute('SELECT pg_try_advisory_xact_lock(%s)', (advisory_key(plan.source_key),))
            if not c.fetchone()[0]:
                return Applied(True, 0, 0, 0)  # ingest holds it: skip, do not wait
            messages = _update_messages(c, plan.id, plan.messages) if plan.messages else 0
            titles = _update_title(c, plan) if plan.new_title else 0
    return Applied(False, messages, titles, (len(plan.messages) - messages) + (1 if plan.new_title and not titles else 0))


def _error(conversation_id, exc):
    return {'conversation': conversation_id, 'error': f'{type(exc).__name__}: {exc}'[:300]}


def _emit(line):
    """One small JSON line on stderr, flushed: stdout stays the single JSON report the run ends with.

    This is what a person has when the run dies before it can print that report (SIGTERM, Ctrl-C, a dropped connection,
    out of memory): which rollback archive undoes what is already committed, and how far the run got. Best effort: a
    stderr that cannot be written must never decide what happens to the data, so its errors are swallowed.
    """
    try:
        print(json.dumps(line, ensure_ascii=False), file=sys.stderr, flush=True)
    except (OSError, ValueError):  # closed or broken pipe, closed file
        pass


def _progress(done, total, report, counters):
    """The heartbeat after each processed conversation (including skipped and failed ones): cumulative counters."""
    _emit({'progress': {'done': done, 'total': total, **{name: report[name] for name in counters},
                        'errors': len(report['errors'])}})


APPLY_COUNTERS = ('applied_messages', 'applied_titles', 'skipped_locked', 'skipped_changed')
RESTORE_COUNTERS = ('restored_messages', 'restored_titles', 'skipped_locked', 'skipped_changed')


def _enrich_apply(conn, root, source_keys):
    from psycopg2 import errors
    with _paused(root):  # before the scan: what is scanned is then not outdated by a sync in the meantime
        tally, plans = _plan_backfill(conn, root, source_keys, keep_plans=True)
        report = tally.report()
        report.update(rollback_archive=None, applied_messages=0, applied_titles=0, skipped_locked=0, skipped_changed=0,
                      errors=[], stopped_early=False)
        if not plans:
            return report
        report['rollback_archive'] = _write_rollback(root, plans)  # before the first UPDATE
        _emit({'rollback_archive': report['rollback_archive']})  # and named right away, in case no report is ever printed
        for number, plan in enumerate(plans, 1):
            try:
                done = _apply_conversation(conn, plan)
            except errors.LockNotAvailable:  # a row of it stayed locked past LOCK_TIMEOUT: busy, like the advisory lock
                report['skipped_locked'] += 1
            except Exception as exc:
                # The conversation was rolled back as a whole. Choice: carry on with the next one and report it, up to
                # MAX_ERRORS (then something systematic is wrong). A dead connection ends the run at once.
                if conn.closed:
                    raise
                report['errors'].append(_error(plan.id, exc))
            else:
                report['skipped_locked'] += done.locked
                report['applied_messages'] += done.messages
                report['applied_titles'] += done.titles
                report['skipped_changed'] += done.skipped_changed
            _progress(number, len(plans), report, APPLY_COUNTERS)
            if len(report['errors']) >= MAX_ERRORS:
                report['stopped_early'] = True
                break
        return report


def enrich_backfill(conn, archive_root, apply=False, source_keys=None):
    """What the enrichment of already-stored synced rows would change, computed from the immutable archive; with
    apply=True, writes it, reversibly.

    Reports what ingest() would write today: each message's kind (and agent_id) and each conversation's automatic
    title. apply=False is strictly read-only: one READ ONLY transaction, no lock, nothing written under archive_root.
    Report keys:
      conversations       conversations with at least one synced message row in scope
      messages_seen       rows that verified and were classified; by_kind sums to it
      by_kind             those rows per kind (all KINDS present, zeros included)
      null_kind           rows that would still have no kind: unverified rows that have none stored
      kind_changes        verified rows whose stored (kind, agent_id) differs from the computed one
      unchanged           verified rows already correct, so messages_seen == kind_changes + unchanged
      title_changes       conversations whose title would change, per title source (omitted at 0); web providers
                          (chatgpt, claude) keep their own title and never count here, though their rows get kinds
      skipped_unverified  rows failing a check: archive file missing/unreadable/checksum, source_key against the file
                          and the conversation, content_hash against the archive and the stored content
      skipped_reasons     {reason: rows}, the rows of skipped_unverified by why they failed
      skipped_examples    {reason: up to 5 distinct archive refs} to look at ("(none)" for a row without one)
      titles_skipped_unverified  {count, conversation_ids (up to 10)}: path-titled conversations (Claude Code, Cowork,
                          Codex) that got no title decision because at least one of their rows did not verify. They
                          still get their verified rows' kinds.
      human_samples       per provider, up to 20 distinct opening lines of messages classified human
      codex_human_samples the same for codex
    Titles use every verified archive file of a conversation (not only the one the conversation points at), and only
    when every row of the conversation verified.

    apply=True first refuses to start if <archive_root>/PAUSE exists (PauseActive, nothing touched), otherwise holds
    that file until it is done. It scans, writes one rollback archive (restore_enrichment reads it), then writes per
    conversation in its own transaction under the advisory lock ingest uses, re-checking every row before writing it.
    Only meta.nuul_sync.kind/agent_id (messages) and title + meta.nuul_title (conversations) are written; no
    updated_at, content, role, message_type, embedding or revision. The report gains:
      rollback_archive    'maintenance/<xx>/<sha>.json', or None when nothing needed changing
      applied_messages    rows written; applied_titles: conversations whose title was written
      skipped_locked      conversations whose lock (or a row) was busy: untouched, a later run picks them up
      skipped_changed     planned message and title writes whose row changed since the scan: left as they are
      errors              [{conversation, error}] of conversations that failed and were rolled back as a whole
      stopped_early       True when MAX_ERRORS failures ended the run; a later run continues
    A second run reports applied_messages 0 and applied_titles 0.
    On stderr (one JSON line each, flushed; stdout stays the single report): {"rollback_archive": ...} right after the
    archive is written and before the first UPDATE, so a run that dies (SIGTERM, Ctrl-C, dropped connection) still
    leaves the handle restore needs; then {"progress": {done, total, applied_messages, applied_titles, skipped_locked,
    skipped_changed, errors}} after each processed conversation. restore_enrichment(apply=True) does the same.
    """
    root = Path(archive_root)
    if apply:
        return _enrich_apply(conn, root, source_keys)
    tally, _ = _plan_backfill(conn, root, source_keys, keep_plans=False)
    return tally.report()


# --- Restore ---------------------------------------------------------------------------------------

# Classify rows against what the backfill wrote (restorable) and what it replaced (restored); anything else changed
# since. The UPDATE repeats the 'written' test, so a row changed in between is never overwritten.
RESTORE_MESSAGE_STATE = """SELECT v.id::text, CASE
    WHEN m.id IS NULL THEN 'missing'
    WHEN jsonb_typeof(m.meta->'nuul_sync')='object' AND m.meta#>'{nuul_sync,kind}' IS NOT DISTINCT FROM to_jsonb(v.kind)
     AND m.meta#>'{nuul_sync,agent_id}' IS NOT DISTINCT FROM to_jsonb(v.agent_id) THEN 'restorable'
    WHEN m.meta#>'{nuul_sync,kind}' IS NOT DISTINCT FROM to_jsonb(v.previous_kind)
     AND m.meta#>'{nuul_sync,agent_id}' IS NOT DISTINCT FROM to_jsonb(v.previous_agent_id) THEN 'restored'
    ELSE 'changed' END
FROM (VALUES %s) AS v(id,conversation_id,kind,agent_id,previous_kind,previous_agent_id)
LEFT JOIN messages m ON m.id=v.id AND m.conversation_id=v.conversation_id"""
RESTORE_MESSAGE_UPDATE = """UPDATE messages m SET meta=jsonb_set(m.meta,'{nuul_sync}',
    ((m.meta->'nuul_sync')-'kind'-'agent_id') || jsonb_strip_nulls(jsonb_build_object('kind',v.previous_kind,'agent_id',v.previous_agent_id)))
FROM (VALUES %s) AS v(id,conversation_id,kind,agent_id,previous_kind,previous_agent_id)
WHERE m.id=v.id AND m.conversation_id=v.conversation_id AND jsonb_typeof(m.meta->'nuul_sync')='object'
  AND m.meta#>'{nuul_sync,kind}' IS NOT DISTINCT FROM to_jsonb(v.kind)
  AND m.meta#>'{nuul_sync,agent_id}' IS NOT DISTINCT FROM to_jsonb(v.agent_id)
RETURNING m.id"""
RESTORE_TITLE_STATE = """SELECT (title IS NOT DISTINCT FROM %s AND (meta->'nuul_title') IS NOT DISTINCT FROM %s::jsonb),
       (title IS NOT DISTINCT FROM %s AND (meta->'nuul_title') IS NOT DISTINCT FROM %s::jsonb)
FROM conversations WHERE id=%s"""
RESTORE_TITLE_UPDATE = """UPDATE conversations SET title=%s,
    meta=CASE WHEN %s::jsonb IS NULL THEN COALESCE(meta,'{}'::jsonb)-'nuul_title'
              ELSE jsonb_set(COALESCE(meta,'{}'::jsonb),'{nuul_title}',%s::jsonb) END
WHERE id=%s AND title IS NOT DISTINCT FROM %s AND (meta->'nuul_title') IS NOT DISTINCT FROM %s::jsonb"""
RESTORE_TEMPLATE = '(%s::uuid,%s::uuid,%s::text,%s::text,%s::text,%s::text)'


def _is_uuid(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def _is_rollback_payload(payload):
    """Shape of what _write_rollback writes. Plain checks, not asserts: they must hold under python -O too."""
    text = lambda v: v is None or isinstance(v, str)
    try:
        if not (isinstance(payload, dict) and payload.get('version') == ROLLBACK_VERSION and payload.get('task') == ROLLBACK_TASK):
            return False
        messages, conversations = payload['messages'], payload['conversations']
        if not (isinstance(messages, list) and isinstance(conversations, list)):
            return False
        messages_ok = all(_is_uuid(m['id']) and _is_uuid(m['conversation']) and isinstance(m['kind'], str)
                          and text(m['agent_id']) and text(m['previous_kind']) and text(m['previous_agent_id'])
                          for m in messages)
        conversations_ok = all(_is_uuid(c['id']) and isinstance(c['title'], str) and isinstance(c['nuul_title'], dict)
                               and text(c['previous_title'])
                               and (c['previous_nuul_title'] is None or isinstance(c['previous_nuul_title'], dict))
                               for c in conversations)
        return (messages_ok and conversations_ok and len({m['id'] for m in messages}) == len(messages)
                and len({c['id'] for c in conversations}) == len(conversations))
    except (KeyError, TypeError):
        return False


def _read_rollback(root, relative):
    """The verified, shape-checked payload of a rollback archive; ValueError for anything else.

    The reference must be maintenance/<xx>/<sha256>.json (so nothing outside maintenance/, no traversal), the file no
    symlink, its SHA-256 equal to its name. A checksum-valid file that is not a rollback payload is refused as well.
    """
    match = ROLLBACK_REF.fullmatch(relative) if isinstance(relative, str) else None
    if not match or match.group(1) != match.group(2)[:2]:
        raise ValueError('rollback archive must be maintenance/<xx>/<sha256>.json under the archive root')
    path = root / relative
    if path.is_symlink() or path.parent.is_symlink() or (root / 'maintenance').is_symlink():
        raise ValueError('rollback archive path must not go through a symlink')
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ValueError(f'rollback archive unreadable: {type(exc).__name__}') from None
    if hashlib.sha256(data).hexdigest() != match.group(2):
        raise ValueError('rollback archive checksum mismatch')
    try:
        payload = json.loads(data)
    except ValueError:
        raise ValueError('rollback archive is not JSON') from None
    if not _is_rollback_payload(payload):
        raise ValueError('rollback archive is not a valid enrichment rollback payload')
    return payload


class Classified(NamedTuple):
    messages: list      # rollback message entries whose row still holds what the backfill wrote
    title: Optional[dict]
    already: int        # rows already back at their previous value
    changed: int        # rows (and titles) that are gone or changed since: never touched


def _classify(c, conversation_id, group):
    """Sort one conversation's rollback entries by what its rows hold now. Read-only."""
    entries = group['messages']
    states = {}
    if entries:
        from psycopg2.extras import execute_values
        values = [(m['id'], m['conversation'], m['kind'], m['agent_id'], m['previous_kind'], m['previous_agent_id']) for m in entries]
        states = dict(execute_values(c, RESTORE_MESSAGE_STATE, values, template=RESTORE_TEMPLATE, page_size=BATCH_ROWS, fetch=True))
    restorable = [m for m in entries if states.get(m['id']) == 'restorable']
    already = sum(1 for m in entries if states.get(m['id']) == 'restored')
    changed = len(entries) - len(restorable) - already  # changed since, or gone
    title, entry = None, group['title']
    if entry:
        c.execute(RESTORE_TITLE_STATE, (entry['title'], _json(entry['nuul_title']), entry['previous_title'],
                                        _json(entry['previous_nuul_title']), conversation_id))
        row = c.fetchone()  # None: the conversation is gone
        if row and row[0]:
            title = entry
        elif row and row[1]:
            already += 1
        else:
            changed += 1
    return Classified(restorable, title, already, changed)


def _restore_messages(c, rows):
    from psycopg2.extras import execute_values
    values = [(m['id'], m['conversation'], m['kind'], m['agent_id'], m['previous_kind'], m['previous_agent_id']) for m in rows]
    return len(execute_values(c, RESTORE_MESSAGE_UPDATE, values, template=RESTORE_TEMPLATE, page_size=BATCH_ROWS, fetch=True))


def _restore_title(c, entry):
    c.execute(RESTORE_TITLE_UPDATE, (entry['previous_title'], _json(entry['previous_nuul_title']),
                                     _json(entry['previous_nuul_title']), entry['id'], entry['title'], _json(entry['nuul_title'])))
    return c.rowcount


def _restore_conversation(conn, conversation_id, group):
    """One transaction for one conversation: lock (try), classify, restore what still holds the backfill's values."""
    with conn:
        with conn.cursor() as c:
            c.execute('SET LOCAL lock_timeout=%s', (LOCK_TIMEOUT,))
            c.execute("SELECT meta#>>'{nuul_sync,source_key}' FROM conversations WHERE id=%s", (conversation_id,))
            row = c.fetchone()
            if row is not None:  # a deleted conversation has nothing to lock, and all its rows count as changed
                if row[0] is None:
                    raise ValueError('conversation has no source_key, so ingest\'s lock cannot be taken')
                c.execute('SELECT pg_try_advisory_xact_lock(%s)', (advisory_key(row[0]),))
                if not c.fetchone()[0]:
                    return None
            classified = _classify(c, conversation_id, group)
            messages = _restore_messages(c, classified.messages) if classified.messages else 0
            titles = _restore_title(c, classified.title) if classified.title else 0
    changed = classified.changed + (len(classified.messages) - messages) + (1 if classified.title and not titles else 0)
    return classified.already, changed, messages, titles


def restore_enrichment(conn, archive_root, rollback_relpath, apply=False):
    """Put kinds and titles back to what a backfill's rollback archive recorded.

    rollback_relpath is the report's rollback_archive ('maintenance/<xx>/<sha256>.json', relative to archive_root);
    it is validated first (shape, symlinks, SHA-256 against its name, payload shape): ValueError, nothing touched.
    Per conversation, only rows that still hold what the backfill wrote are restored: a message's kind and agent_id
    (the key is removed when there was none) and a conversation's title with meta['nuul_title'] (removed when there was
    none) as ONE statement. A title or kind a person changed since stays; such rows count as skipped_changed.
    Rows already back at their previous value count as already_restored, so restoring twice changes nothing.
    Nothing else is written, never updated_at. apply=False (the default) only reports, read-only, no lock, no PAUSE.
    apply=True needs <archive_root>/PAUSE to be absent (PauseActive), holds it meanwhile, and works like the backfill:
    one transaction and try-lock per conversation, errors reported per conversation.
    Report: rollback_archive, messages_in_archive, titles_in_archive, already_restored, skipped_changed and
      dry-run: would_restore_messages, would_restore_titles
      apply:   restored_messages, restored_titles, skipped_locked, errors, stopped_early
    """
    root = Path(archive_root)
    payload = _read_rollback(root, rollback_relpath)
    groups = {}
    for m in payload['messages']:
        groups.setdefault(m['conversation'], {'messages': [], 'title': None})['messages'].append(m)
    for c in payload['conversations']:
        groups.setdefault(c['id'], {'messages': [], 'title': None})['title'] = c
    report = {'rollback_archive': rollback_relpath, 'messages_in_archive': len(payload['messages']),
              'titles_in_archive': len(payload['conversations'])}
    already = changed = 0
    if not apply:
        would_messages = would_titles = 0
        with conn:
            with conn.cursor() as c:
                c.execute('SET TRANSACTION READ ONLY')  # guard: a dry-run must never write
                for conversation_id, group in groups.items():
                    classified = _classify(c, conversation_id, group)
                    would_messages += len(classified.messages)
                    would_titles += classified.title is not None
                    already, changed = already + classified.already, changed + classified.changed
        return {**report, 'would_restore_messages': would_messages, 'would_restore_titles': would_titles,
                'already_restored': already, 'skipped_changed': changed}
    from psycopg2 import errors
    report.update(restored_messages=0, restored_titles=0, already_restored=0, skipped_changed=0, skipped_locked=0,
                  errors=[], stopped_early=False)
    with _paused(root):
        _emit({'rollback_archive': rollback_relpath})  # the archive in use, named before the first UPDATE like in enrich
        for number, (conversation_id, group) in enumerate(groups.items(), 1):
            try:
                done = _restore_conversation(conn, conversation_id, group)
            except errors.LockNotAvailable:
                report['skipped_locked'] += 1
            except Exception as exc:
                if conn.closed:
                    raise
                report['errors'].append(_error(conversation_id, exc))
            else:
                if done is None:
                    report['skipped_locked'] += 1
                else:
                    report['already_restored'] += done[0]
                    report['skipped_changed'] += done[1]
                    report['restored_messages'] += done[2]
                    report['restored_titles'] += done[3]
            _progress(number, len(groups), report, RESTORE_COUNTERS)
            if len(report['errors']) >= MAX_ERRORS:
                report['stopped_early'] = True
                break
    return report


# --- CLI ----------------------------------------------------------------------------------------

TASKS = ('reclassify-internal', 'enrich', 'restore')


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    # reclassify-internal stays the default, so the invocation without a task keeps working as before.
    p.add_argument('task', nargs='?', choices=TASKS, default=TASKS[0])
    p.add_argument('--archive-root', type=Path, default=Path('/media_storage/source_archive'))
    p.add_argument('--apply', action='store_true')
    p.add_argument('--source-key', action='append', metavar='K', help='limit to one source key; repeatable')
    p.add_argument('--rollback', metavar='RELPATH',
                   help="restore: the rollback archive an enrich --apply reported, e.g. maintenance/ab/<sha256>.json "
                        "(relative to --archive-root). Dry-run unless --apply")
    return p


def main(argv=None):
    import psycopg2
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.task == 'restore':
        if not args.rollback:
            parser.error('restore needs --rollback RELPATH')
        if args.source_key is not None:
            parser.error('--source-key does not apply to restore')
    elif args.rollback:
        parser.error('--rollback only applies to restore')
    try:
        with closing(psycopg2.connect(os.environ['DATABASE_URL'])) as conn:
            if args.task == 'enrich':
                print(json.dumps(enrich_backfill(conn, args.archive_root, args.apply, args.source_key), indent=2, ensure_ascii=False))
            elif args.task == 'restore':
                print(json.dumps(restore_enrichment(conn, args.archive_root, args.rollback, args.apply), indent=2, ensure_ascii=False))
            else:
                print(json.dumps(reclassify_internal(conn, args.archive_root, args.apply, args.source_key)))
    except PauseActive as exc:
        print(json.dumps({'error': 'maintenance', 'detail': str(exc)}))
        raise SystemExit(75)  # the code ingest.main() uses while PAUSE exists


if __name__ == '__main__':
    main()
