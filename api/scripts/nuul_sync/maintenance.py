"""Reversible cleanup of this sync's internal request-cache projections only."""
import argparse
import hashlib
import json
import os
import re
from contextlib import closing
from pathlib import Path

from .archive import archive, digest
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


def main():
    import psycopg2
    p=argparse.ArgumentParser()
    p.add_argument('--archive-root',type=Path,default=Path('/media_storage/source_archive'))
    p.add_argument('--apply',action='store_true')
    args=p.parse_args()
    with closing(psycopg2.connect(os.environ['DATABASE_URL'])) as conn:
        print(json.dumps(reclassify_internal(conn,args.archive_root,args.apply)))


if __name__=='__main__':
    main()
