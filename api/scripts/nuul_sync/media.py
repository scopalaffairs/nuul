"""Reuse private original-media storage without scheduling OCR or model calls."""
import asyncio
import base64
import hashlib
import mimetypes
import uuid


def prepare_media(envelope, upload=None):
    if upload is None:
        upload = _upload
    # Older queued gallery snapshots predate the explicit inventory flag.
    if envelope['coverage'].get('source_scope','').startswith('artifact-only'):
        envelope['coverage']['artifact_inventory_complete'] = False
    missing = 0
    for message in envelope['messages']:
        links = []
        for asset in message.get('assets', []):
            if not asset.get('data_base64'):
                missing += 1
                continue
            data = base64.b64decode(asset['data_base64'], validate=True)
            sha = hashlib.sha256(data).hexdigest()
            if asset.get('sha256') and asset['sha256'] != sha:
                raise ValueError('asset checksum mismatch')
            mime = asset.get('mime_type', 'application/octet-stream')
            filename = asset.get('filename') or sha+(mimetypes.guess_extension(mime) or '.bin')
            result = upload(data, filename, mime)
            if result['media_id'] != sha or result.get('size_bytes', len(data)) != len(data):
                raise ValueError('original media acknowledgement mismatch')
            asset.update(status='stored-original', sha256=sha, size_bytes=len(data),
                         media_id=sha, url='/api/media/render/'+sha)
            if len(asset['data_base64']) > 64:
                message['content'] = message['content'].replace(asset['data_base64'],
                    '[Image bytes preserved: /api/media/render/'+sha+']')
            label = filename.replace('\\','\\\\').replace('[','\\[').replace(']','\\]').replace('\n',' ')
            links.append(f'![{label}](/api/media/render/{sha})' if mime.startswith('image/') else f'[{label}](/api/media/render/{sha})')
        if links:
            message['content'] += '\n\n'+'\n\n'.join(links)
    complete = missing == 0 and not envelope['coverage'].get('archive_only_media') and not envelope['coverage'].get('unavailable_artifact')
    if envelope['coverage'].get('artifact_inventory_complete') is False:
        envelope['coverage']['current_artifact_media_complete'] = complete
        complete = False
    envelope['coverage']['media_complete'] = complete
    envelope['coverage']['missing_media'] = missing


def _upload(data, filename, mime):
    from routes.media import media_service, persist_media_result
    from models import SessionLocal, Media
    sha = hashlib.sha256(data).hexdigest()
    with SessionLocal() as db:
        existing = db.query(Media).filter(Media.sha256 == sha).first()
        if existing:
            return {'media_id': sha, 'size_bytes': existing.size_bytes}
        result = asyncio.run(media_service.ingest_file(data, filename, mime, uuid.uuid4(), 'private'))
        return persist_media_result(db, result, filename)
