"""Pure adapters. Raw events survive even when their presentation is unknown."""
import io
import json
import os
import shutil
import subprocess
from pathlib import Path

from .archive import digest

PROVIDERS = {'chatgpt', 'claude', 'codex', 'claude_code', 'claude_cowork'}
KNOWN_BLOCKS = {'text', 'input_text', 'output_text', 'thinking', 'reasoning',
                'tool_use', 'tool_result', 'image', 'image_asset_pointer',
                'input_image', 'output_image', 'document', 'code',
                'function_call', 'function_call_output', 'message'}


def upgrade_internal(envelope):
    """Request-cache context remains available, with content identity and event role."""
    if envelope.get('provider') not in {'claude_code','claude_cowork'}:
        return envelope
    kept=[];seen=set();internal=set(envelope['coverage'].get('archived_internal_types',[]))
    for m in envelope['messages']:
        raw=m.get('raw') or {}
        if isinstance(raw,dict) and raw.get('type')=='api-request-blob':
            internal.add('api-request-blob')
            source_hash=raw.get('hash')
            if not isinstance(source_hash,str) or not source_hash:
                source_hash=digest(raw.get('message') or raw)
            m.update(source_id='api-request-blob:'+source_hash,role='event',internal=True)
            prefix='[Internal request context; not an additional chat turn]\n\n'
            if not m['content'].startswith(prefix):m['content']=prefix+m['content']
            if m['source_id'] in seen:continue
        seen.add(m['source_id']);kept.append(m)
    envelope['messages']=kept
    envelope['coverage']['archived_internal_types']=sorted(internal)
    envelope['coverage']['internal_events']=sum(bool(m.get('internal')) for m in kept)
    return envelope


def _open_jsonl(path):
    if path.suffix != '.zst':
        return path.open('rb')
    # launchd starts the client without Homebrew on PATH.
    zstd = shutil.which('zstd', path=os.environ.get('PATH', '') + ':/opt/homebrew/bin:/usr/local/bin') or 'zstd'
    return io.BytesIO(subprocess.run([zstd, '-dcq', str(path)], check=True, capture_output=True).stdout)


def read_jsonl(path):
    out = []
    with _open_jsonl(Path(path)) as f:
        for number, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f'incomplete/invalid JSONL at line {number}') from e
            if not isinstance(value, dict):
                raise ValueError(f'non-object JSONL at line {number}')
            out.append(value)
    return out


def _assets(value):
    found = []
    if isinstance(value, list):
        for item in value:
            found.extend(_assets(item))
    elif isinstance(value, dict):
        kind = value.get('type') or value.get('content_type', '')
        if not isinstance(kind,str):
            kind = ''
        if kind in {'image', 'image_asset_pointer', 'input_image', 'output_image', 'document'}:
            source = value.get('source') or {}
            if not isinstance(source,dict):
                source = {}
            ref = value.get('asset_pointer') or value.get('image_url') or value.get('url') or source.get('url')
            if isinstance(ref, dict):
                ref = ref.get('url')
            asset = {'reference': ref or 'embedded:' + digest(value), 'status': 'missing', 'kind': kind}
            if isinstance(ref, str) and ref.startswith('data:') and ';base64,' in ref:
                head, asset['data_base64'] = ref.split(';base64,', 1)
                asset['mime_type'] = head[5:]
                asset['reference'] = 'embedded:'+digest(ref)
            elif source.get('type') == 'base64':
                asset.update(data_base64=source.get('data', ''), mime_type=source.get('media_type', 'application/octet-stream'))
            elif value.get('path'):
                asset['local_path'] = value['path']
            found.append(asset)
        for key, child in value.items():
            if key not in ('source', 'data_base64'):
                found.extend(_assets(child))
    return found


def _text(value, unknown):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return '\n\n'.join(filter(None, (_text(x, unknown) for x in value)))
    if not isinstance(value, dict):
        return '' if value is None else str(value)
    kind = value.get('type') or value.get('content_type')
    if kind is not None and not isinstance(kind,str):
        kind = None
    if kind and kind not in KNOWN_BLOCKS and kind not in {'text', 'multimodal_text'}:
        unknown.add(str(kind))
    if kind in {'image', 'image_asset_pointer', 'input_image', 'output_image', 'document'}:
        return '[Attachment: ' + str(value.get('asset_pointer') or value.get('path') or kind) + ']'
    if kind in {'tool_use', 'tool_result', 'function_call', 'function_call_output', 'code'}:
        return '```json\n' + json.dumps(value, ensure_ascii=False, indent=2) + '\n```'
    if 'parts' in value:
        return _text(value['parts'], unknown)
    for key in ('text', 'thinking', 'thoughts', 'content', 'output', 'summary'):
        if key in value:
            return _text(value[key], unknown)
    return '```json\n' + json.dumps(value, ensure_ascii=False, indent=2) + '\n```'


def normalize(provider, workspace, raw, source_id=None):
    if provider not in PROVIDERS:
        raise ValueError('unsupported provider')
    if not isinstance(workspace, str) or not workspace.strip():
        raise ValueError('workspace is required')
    messages, unknown, internal = [], set(), set()
    title, created = '', None

    def add(sid, role, body, timestamp, original, parent=None):
        assets = _assets(body)
        content = _text(body, unknown)
        messages.append({'source_id': str(sid), 'role': role or 'event',
                         'content': content or '[Source event retained in archive]',
                         'created_at': timestamp, 'parent_id': parent,
                         'order': len(messages), 'assets': assets, 'raw': original})

    if provider == 'chatgpt':
        source_id = raw.get('id') or raw.get('conversation_id') or source_id
        title, created = raw.get('title', ''), raw.get('create_time')
        if isinstance(raw.get('mapping'), dict):
            nodes = [(nid, node.get('message'), node.get('parent')) for nid, node in raw['mapping'].items()]
        elif isinstance(raw.get('messages'), list):
            # Since late 2026 the web app loads a chat in pages of turns; ingest adds each page to the same conversation.
            nodes = [(f'event:{i}', m, ((m or {}).get('metadata') or {}).get('parent_id')) for i, m in enumerate(raw['messages'])]
        else:
            raise ValueError('ChatGPT mapping or messages required; previews are not conversations')
        for nid, m, parent in nodes:
            if isinstance(m, dict):
                add(m.get('id') or nid, (m.get('author') or {}).get('role'),
                    m.get('content'), m.get('create_time'), m, parent)
    elif provider == 'claude':
        source_id = raw.get('uuid') or source_id
        title, created = raw.get('name', ''), raw.get('created_at')
        if not isinstance(raw.get('chat_messages'), list):
            raise ValueError('Claude chat_messages required')
        for i, m in enumerate(raw['chat_messages']):
            role = {'human': 'user'}.get(m.get('sender'), m.get('sender', 'event'))
            body = m.get('content') or m.get('text') or ''
            if m.get('attachments'):
                body = [body, {'type': 'attachments', 'content': m['attachments']}]
                unknown.add('attachments')
            add(m.get('uuid') or f'event:{i}', role, body, m.get('created_at'), m, m.get('parent_message_uuid'))
    elif provider == 'codex':
        if not isinstance(raw, list):
            raise ValueError('Codex records required')
        for i, e in enumerate(raw):
            p = e.get('payload') or {}
            if e.get('type') == 'session_meta':
                source_id = p.get('id') or source_id
                title, created = p.get('cwd', ''), e.get('timestamp')
            elif e.get('type') == 'response_item':
                kind = p.get('type')
                role = p.get('role') or ('tool' if kind in ('function_call_output', 'custom_tool_call_output') else 'assistant')
                body = p.get('content') if kind == 'message' else p
                add(p.get('id') or f'event:{i}', role, body, e.get('timestamp'), e)
            elif e.get('type') not in {'event_msg', 'turn_context', 'compacted'}:
                unknown.add('event:'+str(e.get('type')))
    else:
        if not isinstance(raw, list):
            raise ValueError('Claude transcript records required')
        seen = set()
        for i, e in enumerate(raw):
            source_id = e.get('sessionId') or source_id
            if e.get('type') == 'attachment' and isinstance(e.get('attachment'),dict):
                add(e.get('uuid') or f'event:{i}', 'tool',
                    {'type':'tool_result','attachment':e['attachment']},e.get('timestamp'),e,e.get('parentUuid'))
                continue
            m = e.get('message')
            if not isinstance(m, dict):
                if e.get('type') not in {'file-history-snapshot', 'queue-operation', 'progress', 'system', 'summary', 'last-prompt', 'pr-link'}:
                    unknown.add('event:'+str(e.get('type')))
                continue
            sid = str(e.get('uuid') or m.get('id') or f'event:{i}')
            if sid in seen:
                continue
            seen.add(sid)
            title = title or e.get('cwd', '')
            created = created or e.get('timestamp')
            add(sid, m.get('role') or e.get('type'), m.get('content'), e.get('timestamp'), e, e.get('parentUuid'))
    if not source_id:
        raise ValueError('original source conversation/session ID required')
    if len({m['source_id'] for m in messages}) != len(messages):
        raise ValueError('duplicate source message IDs')
    return upgrade_internal({'version': 1, 'provider': provider, 'workspace': workspace,
            'source_id': str(source_id), 'title': title or str(source_id),
            'created_at': created, 'messages': messages, 'raw': raw,
            'coverage': {'history_complete': provider not in {'chatgpt', 'claude'} and not unknown,
                         'media_complete': not any(m['assets'] for m in messages),
                         'archived_internal_types': sorted(internal),
                         'unknown_types': sorted(unknown)}})
