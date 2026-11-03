"""Maintenance of stored sync data: reversible cleanup of internal request-cache projections, and the enrichment
backfill (message kind and conversation titles) for rows synced before ingest() derived them."""
import argparse
import hashlib
import json
import os
import re
from collections import Counter
from contextlib import closing
from itertools import groupby
from operator import attrgetter
from pathlib import Path
from typing import NamedTuple, Optional

from .archive import archive, digest
from .enrich import (COMPACTION_PREFIX, KINDS, PATH_TITLED_PROVIDERS, best_candidate, enrich_envelope,
                     resolve_title)
from .ingest import content_hash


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


def enrich_backfill(conn, archive_root, apply=False, source_keys=None):
    """What the enrichment of already-stored synced rows would change, computed from the immutable archive.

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
    """
    if apply:
        raise NotImplementedError('apply is implemented in the next task')
    root, tally = Path(archive_root), _Tally()
    with conn:
        with conn.cursor() as c:
            c.execute('SET TRANSACTION READ ONLY')  # guard: this path must never write
        for conv in _scan_conversations(conn, root, source_keys):
            tally.add(conv)
    return tally.report()


# --- CLI ----------------------------------------------------------------------------------------

TASKS = ('reclassify-internal', 'enrich')


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    # reclassify-internal stays the default, so the invocation without a task keeps working as before.
    p.add_argument('task', nargs='?', choices=TASKS, default=TASKS[0])
    p.add_argument('--archive-root', type=Path, default=Path('/media_storage/source_archive'))
    p.add_argument('--apply', action='store_true')
    p.add_argument('--source-key', action='append', metavar='K', help='limit to one source key; repeatable')
    return p


def main(argv=None):
    import psycopg2
    args = build_parser().parse_args(argv)
    with closing(psycopg2.connect(os.environ['DATABASE_URL'])) as conn:
        if args.task == 'enrich':
            print(json.dumps(enrich_backfill(conn, args.archive_root, args.apply, args.source_key), indent=2, ensure_ascii=False))
        else:
            print(json.dumps(reclassify_internal(conn, args.archive_root, args.apply, args.source_key)))


if __name__ == '__main__':
    main()
