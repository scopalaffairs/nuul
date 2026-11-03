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
from operator import itemgetter
from pathlib import Path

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


# --- Enrichment backfill: read-only path ------------------------------------------------------

ARCHIVE_REF = re.compile(r'[0-9a-f]{2}/[0-9a-f]{64}\.json')
SAMPLE_LIMIT = 20
OPENING_LIMIT = 100

# One pass over every synced message row, grouped by archive file. Content is never selected: its hash is checked here.
SCAN_SQL = """
SELECT m.meta#>>'{nuul_sync,archive}', m.conversation_id::text, m.meta#>>'{nuul_sync,source_id}',
       m.meta#>>'{nuul_sync,source_key}', m.meta#>>'{nuul_sync,content_hash}',
       m.meta#>>'{nuul_sync,kind}', m.meta#>>'{nuul_sync,agent_id}',
       COALESCE(encode(digest(convert_to(m.content,'UTF8'),'sha256'),'hex')=m.meta#>>'{nuul_sync,content_hash}',false),
       c.title, c.meta->'nuul_title', c.meta#>>'{nuul_sync,source_key}'
FROM messages m JOIN conversations c ON c.id=m.conversation_id
WHERE jsonb_typeof(m.meta->'nuul_sync')='object'"""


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
    """One archive file, verified and reduced to what the backfill needs; None when it cannot be trusted.

    Same checks as reclassify_internal (reference shape, SHA-256 against the file name), but a bad file is reported by
    the caller instead of aborting the run. The parsed payload is local to this function, so one file at a time is in
    memory (they reach ~198 MB of JSON); the result is small: per message the kind, the content hash and, for human
    messages only, the opening line.
    """
    if not isinstance(relative, str) or not ARCHIVE_REF.fullmatch(relative):
        return None
    try:
        data = (root / relative).read_bytes()
    except OSError:
        return None
    if hashlib.sha256(data).hexdigest() != Path(relative).stem:
        return None
    try:
        payload = json.loads(data)
    except ValueError:
        return None
    del data
    if not isinstance(payload, dict) or not isinstance(payload.get('messages'), list):
        return None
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
    provider = payload.get('provider')
    return {'key': digest([provider, payload.get('workspace'), payload.get('source_id')]),
            'provider': provider if isinstance(provider, str) else 'unknown', 'title': payload.get('title'),
            'kinds': kinds, 'hashes': hashes, 'openings': openings, 'candidates': enriched['candidates']}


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
      human_samples       per provider, up to 20 distinct opening lines of messages classified human
      codex_human_samples the same for codex
    Titles use every verified archive file of a conversation (not only the one the conversation points at), so a
    conversation whose files partly fail still gets a title, from the verified ones only.
    """
    if apply:
        raise NotImplementedError('apply is implemented in the next task')
    root = Path(archive_root)
    sql, params = SCAN_SQL, None
    if source_keys is not None:
        sql += " AND m.meta#>>'{nuul_sync,source_key}'=ANY(%s)"
        params = (list(source_keys),)
    sql += ' ORDER BY 1, m.id'
    n, by_kind, samples, conversations = Counter(), Counter(), {}, {}
    with conn:
        with conn.cursor() as c:
            c.execute('SET TRANSACTION READ ONLY')  # guard: this path must never write
        with conn.cursor(name='enrich_backfill_scan') as scan:
            scan.itersize = 2000
            scan.execute(sql, params)
            for relative, group in groupby(scan, key=itemgetter(0)):
                file, contributed = _read_archive(root, relative), set()
                for _, cid, source_id, row_key, row_hash, stored_kind, stored_agent, content_ok, title, nuul_title, conv_key in group:
                    conv = conversations.setdefault(cid, {'title': title, 'nuul_title': nuul_title, 'provider': None,
                                                          'best': None, 'titles': {}})
                    if file and file['key'] == conv_key and cid not in contributed:
                        contributed.add(cid)  # the file is this conversation's own: its title events count
                        conv['provider'] = file['provider']
                        conv['titles'].setdefault(file['title'], None)
                        conv['best'] = best_candidate([x for x in (conv['best'], *file['candidates']) if x])
                    in_archive = file['hashes'].get(source_id) if file else None
                    if not (content_ok and in_archive is not None and in_archive == row_hash
                            and file['key'] == row_key == conv_key):
                        n['skipped'] += 1
                        n['null_kind'] += stored_kind is None
                        continue
                    kind, agent_id = file['kinds'][source_id]
                    n['seen'] += 1
                    by_kind[kind] += 1
                    n['unchanged' if (stored_kind, stored_agent) == (kind, agent_id) else 'kind_changes'] += 1
                    bucket = samples.setdefault(file['provider'], {})
                    if kind == 'human':
                        _keep_sample(bucket, file['openings'].get(source_id, ''))
    title_changes = Counter()
    for conv in conversations.values():
        if conv['best'] is None or conv['provider'] not in PATH_TITLED_PROVIDERS:
            continue  # no verified file, or a web provider that keeps the source's own title
        # The conversation's stored title is the legacy one when it equals the working directory of any of its files.
        legacy = conv['title'] if conv['title'] in conv['titles'] else next(iter(conv['titles']))
        resolved = resolve_title(conv['title'], conv['nuul_title'], legacy, conv['best'])
        if resolved:
            title_changes[resolved['nuul_title']['source']] += 1
    human_samples = {provider: sorted(bucket, key=bucket.get) for provider, bucket in sorted(samples.items())}
    return {'conversations': len(conversations), 'messages_seen': n['seen'],
            'by_kind': {kind: by_kind[kind] for kind in KINDS}, 'null_kind': n['null_kind'],
            'kind_changes': n['kind_changes'], 'title_changes': dict(sorted(title_changes.items())),
            'skipped_unverified': n['skipped'], 'unchanged': n['unchanged'],
            'human_samples': human_samples, 'codex_human_samples': list(human_samples.get('codex', []))}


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
