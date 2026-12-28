"""SSH/stdin ingestion. No network listener, source credential or AI dependency."""
import argparse
import gzip
import hashlib
import json
import os
import sys
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter
from contextlib import closing

from .archive import archive, digest
from .enrich import PATH_TITLED_PROVIDERS, best_candidate, enrich_envelope, resolve_title


REJECTED = 65  # sysexits EX_DATAERR


def timestamp(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    if isinstance(value, str) and value:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    return datetime.now(timezone.utc)


def storable(content):
    """Content as the messages table holds it. Postgres text cannot store NUL; the archive keeps the original."""
    return content.replace('\r\n', '\n').replace('\r', '\n').replace('\x00', '')


def content_hash(content):
    return hashlib.sha256(content.replace('\r\n', '\n').replace('\r', '\n').encode()).hexdigest()


def advisory_key(source_key):
    """Signed 64-bit pg advisory-lock key for a source key. One lock per source conversation, shared with the backfill."""
    lock = int(source_key[:16], 16)
    return lock if lock < 2**63 else lock - 2**64


def ingest(conn, envelope, archive_root):
    from psycopg2.extras import Json, execute_values
    e = envelope
    if e.get('version') != 1 or not e.get('workspace') or not e.get('source_id'):
        raise ValueError('version, workspace and source_id required')
    ids = [m['source_id'] for m in e['messages']]
    if len(set(ids)) != len(ids):
        raise ValueError('duplicate source message IDs')
    key = digest([e['provider'], e['workspace'], e['source_id']])
    path = archive(archive_root, e)
    enriched = enrich_envelope(e)  # after archive(), and it does not mutate e: archive bytes stay as received
    kinds, best = enriched['kinds'], best_candidate(enriched['candidates'])
    receipt = dict(inserted=0, updated=0, unchanged=0, conflicts=0,
                   archive=path, source_key=key, durable=False)
    sync_meta = {'provider': e['provider'], 'workspace': e['workspace'],
                 'source_id': e['source_id'], 'source_key': key, 'archive': path,
                 'coverage': e['coverage'], 'expected_messages': len(e['messages'])}
    with conn:
        with conn.cursor() as c:
            c.execute('SELECT pg_advisory_xact_lock(%s)', (advisory_key(key),))
            c.execute("SELECT id,meta,title FROM conversations WHERE session_id=%s OR meta->'nuul_sync'->>'source_key'=%s FOR UPDATE", ('nuul_sync_'+key, key))
            row = c.fetchone()
            if not row and e['provider'] in {'chatgpt', 'claude'}:
                # Only adopt a legacy row before it has a scoped sync identity.
                c.execute("SELECT id,meta,title FROM conversations WHERE "
                          "(meta->>'original_chatgpt_id'=%s OR meta->>'source_conversation_id'=%s) "
                          "AND meta->'nuul_sync' IS NULL FOR UPDATE", (e['source_id'], e['source_id']))
                legacy = c.fetchall()
                if len(legacy) > 1:
                    raise ValueError('ambiguous legacy conversation identity')
                row = legacy[0] if legacy else None
            # Web providers (chatgpt, claude) keep the source's own title: no title and no nuul_title write for them.
            derive_title = e['provider'] in PATH_TITLED_PROVIDERS
            if row:
                cid, meta = str(row[0]), row[1] or {}
                meta['nuul_sync'] = sync_meta
                resolved = resolve_title(row[2], meta.get('nuul_title'), e['title'], best) if derive_title else None
                if resolved:
                    # One statement: title and meta['nuul_title']['title'] must land together, or the next sync
                    # would read this write as a manual rename.
                    meta['nuul_title'] = resolved['nuul_title']
                    c.execute('UPDATE conversations SET title=%s,meta=%s,updated_at=NOW() WHERE id=%s',
                              (resolved['title'], Json(meta), cid))
                else:
                    c.execute('UPDATE conversations SET meta=%s,updated_at=NOW() WHERE id=%s', (Json(meta), cid))
            else:
                cid = str(uuid.uuid4())
                title, new_meta = e['title'], {'nuul_sync': sync_meta}
                resolved = resolve_title(None, None, e['title'], best) if derive_title else None
                if resolved:
                    title, new_meta['nuul_title'] = resolved['title'], resolved['nuul_title']
                c.execute('INSERT INTO conversations(id,session_id,title,created_at,updated_at,meta) '
                          'VALUES (%s,%s,%s,%s,NOW(),%s)',
                          (cid, 'nuul_sync_'+key, title, timestamp(e.get('created_at')), Json(new_meta)))
            receipt['conversation_id'] = cid
            c.execute('SELECT id,content,meta,current_revision_id,role FROM messages WHERE conversation_id=%s FOR UPDATE', (cid,))
            existing = c.fetchall()
            scoped = {r[2]['nuul_sync']['source_id']: r for r in existing if (r[2] or {}).get('nuul_sync', {}).get('source_key') == key}
            source_text_counts = Counter((m['role'],storable(m['content'])) for m in e['messages'])
            new_records = []
            for m in e['messages']:
                text = storable(m['content'])
                sha = content_hash(text)
                metadata = {'source_key': key, 'source_id': m['source_id'], 'content_hash': sha,
                            'archive': path, 'order': m['order'], 'parent_id': m.get('parent_id'),
                            'assets': [{k: v for k, v in a.items() if k != 'data_base64'} for a in m.get('assets', [])]}
                if m.get('internal'):
                    metadata.update(archived_internal=True,internal_type='api-request-blob')
                # kind and agent_id live in metadata, which the insert, update and conflict branches all write.
                # Every provider gets a kind: web providers map by role (classify_kind), so the rule is uniform.
                msg_kind, agent_id = kinds[m['source_id']]
                metadata['kind'] = msg_kind
                if agent_id is not None:
                    metadata['agent_id'] = agent_id
                old = scoped.get(m['source_id'])
                if not old:
                    matches = [r for r in existing if not (r[2] or {}).get('nuul_sync') and r[1] == text and r[4] == m['role']]
                    if matches and (len(matches) != 1 or source_text_counts[(m['role'],text)] != 1):
                        raise ValueError('ambiguous legacy message sequence; original identity reconciliation required')
                    if len(matches) == 1:
                        old = matches[0]
                if not old:
                    mid = str(uuid.uuid4())
                    kind='nuul_sync_internal' if m.get('internal') else 'nuul_sync'
                    new_records.append((mid, cid, m['role'], text, kind, timestamp(m.get('created_at')), Json({'nuul_sync': metadata})))
                    receipt['inserted'] += 1
                    continue
                mid, previous, meta, revision, role = old
                meta = dict(meta or {})
                prior = meta.get('nuul_sync') or {}
                if previous == text:
                    receipt['unchanged'] += 1
                elif prior.get('content_hash') == content_hash(previous):
                    rid = str(uuid.uuid4())
                    c.execute('INSERT INTO message_revisions(id,message_id,parent_revision_id,content,content_hash,save_kind,edit_session_id) '
                              "VALUES (%s,%s,%s,%s,%s,'checkpoint','nuul-sync')", (rid, mid, revision, text, sha))
                    c.execute('UPDATE messages SET content=%s,current_revision_id=%s,updated_at=NOW(),'
                              'embedding=NULL,embedded_at=NULL,deep_analyzed_at=NULL WHERE id=%s', (text, rid, mid))
                    receipt['updated'] += 1
                else:
                    # Preserve local edits. The source revision remains in the immutable archive.
                    metadata['conflict'] = {'incoming_archive': path, 'incoming_content_hash': sha}
                    metadata['content_hash'] = prior.get('content_hash')
                    receipt['conflicts'] += 1
                meta['nuul_sync'] = metadata
                c.execute('UPDATE messages SET meta=%s WHERE id=%s', (Json(meta), mid))
            if new_records:
                execute_values(c,'INSERT INTO messages(id,conversation_id,role,content,message_type,created_at,meta) VALUES %s',new_records,page_size=100)
            c.execute("SELECT count(*) FROM messages WHERE conversation_id=%s AND meta->'nuul_sync'->>'source_key'=%s", (cid, key))
            receipt['stored_messages'] = c.fetchone()[0]
            if receipt['stored_messages'] < len(e['messages']):
                raise ValueError('stored message count mismatch')
    receipt['durable'] = True
    receipt['coverage'] = e['coverage']
    return receipt


def main():
    import psycopg2
    p = argparse.ArgumentParser()
    p.add_argument('--archive-root', default='/media_storage/source_archive')
    p.add_argument('--gzip', action='store_true')
    args = p.parse_args()
    if (Path(args.archive_root)/'PAUSE').exists():
        print(json.dumps({'durable':False,'error':'maintenance'}))
        raise SystemExit(75)
    stream = gzip.GzipFile(fileobj=sys.stdin.buffer) if args.gzip else sys.stdin.buffer
    from .normalize import upgrade_internal
    from .media import prepare_media
    try:
        e = json.load(stream)
        upgrade_internal(e)
        prepare_media(e)
        with closing(psycopg2.connect(os.environ['DATABASE_URL'])) as conn:
            result = ingest(conn, e, Path(args.archive_root))
    except (ValueError, psycopg2.DataError):
        # The batch itself is at fault, so a retry cannot succeed. The client sets it aside on this code.
        traceback.print_exc()
        raise SystemExit(REJECTED)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
