"""Mac spool and private SSH transport. Checkpoints require durable receipts."""
import argparse
import base64
import fcntl
import gzip
import hashlib
import json
import mimetypes
import os
import socket
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .archive import archive, digest, encoded
from .normalize import normalize, read_jsonl

REMOTE_COMMAND = 'docker exec -i api python -m scripts.nuul_sync.ingest --gzip'


class Rejected(ValueError):
    """The server refused this batch for its content; it is kept in state/rejected and not retried."""


def ssh_transport(path, host='scopallab'):
    if host.startswith('-') or not all(c.isalnum() or c in '.-@_' for c in host):
        raise ValueError('invalid SSH host')
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', host, REMOTE_COMMAND],
                            input=gzip.compress(Path(path).read_bytes()), capture_output=True, timeout=600)
    if result.returncode == 65:  # ingest.REJECTED
        raise Rejected('batch rejected by server')
    if result.returncode:
        # Never echo arbitrary remote output, which could contain source content.
        raise RuntimeError(f'SSH ingestion failed (exit {result.returncode})')
    return json.loads(result.stdout)


def send(envelope, state, transport=ssh_transport):
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    relative = archive(state/'objects', envelope)
    sha = Path(relative).stem
    pending, receipts = state/'pending', state/'receipts'
    pending.mkdir(exist_ok=True, mode=0o700)
    receipts.mkdir(exist_ok=True, mode=0o700)
    path = pending/(sha+'.json')
    with (state/'send.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not path.exists() and not (state/'rejected'/path.name).exists() and not (receipts/(sha+'.json')).exists():
            os.link(state/'objects'/relative, path)
        _drain(state, transport)
        if (state/'rejected'/path.name).exists():
            raise Rejected('batch rejected by server')
        return json.loads((receipts/(sha+'.json')).read_text())


def _drain(state, transport):
    receipts = state/'receipts'
    receipts.mkdir(exist_ok=True, mode=0o700)
    paths = sorted((state/'pending').glob('*.json'), key=lambda p:p.stat().st_mtime_ns)
    for path in paths:
        e = json.loads(path.read_text())
        try:
            result = transport(path)
        except Rejected:
            # One bad batch must not hold up everything queued behind it.
            (state/'rejected').mkdir(exist_ok=True, mode=0o700)
            path.replace(state/'rejected'/path.name)
            continue
        expected = digest([e['provider'],e['workspace'],e['source_id']])
        if result.get('durable') is not True or result.get('source_key') != expected:
            raise ValueError('invalid durable acknowledgement')
        temporary = receipts/(path.stem+'.tmp')
        with temporary.open('wb') as f:
            os.chmod(temporary,0o600)
            f.write(encoded(result)); f.flush(); os.fsync(f.fileno())
        temporary.replace(receipts/path.name)
        path.unlink()


def drain_pending(state, transport=ssh_transport):
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (state/'send.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        _drain(state,transport)


def materialize_assets(envelope, allowed_roots):
    roots = [Path(r).resolve() for r in allowed_roots]
    for m in envelope['messages']:
        for a in m.get('assets', []):
            if not a.get('local_path'):
                continue
            path = Path(a['local_path']).resolve()
            if not any(path.is_relative_to(r) for r in roots):
                a['status'] = 'outside-approved-roots'; continue
            if not path.is_file():
                a['status'] = 'missing'; continue
            if path.stat().st_size > 200*1024*1024:
                a['status'] = 'requires-large-file-transfer'; continue
            data = path.read_bytes()
            a.update(data_base64=base64.b64encode(data).decode(),
                     sha256=hashlib.sha256(data).hexdigest(), filename=path.name,
                     mime_type=mimetypes.guess_type(path.name)[0] or 'application/octet-stream',
                     size_bytes=len(data), status='available-for-upload')


def sources(home):
    home = Path(home)
    mirrored = set()
    p = home/'.codex/external_agent_session_imports.json'
    if p.exists():
        for r in json.loads(p.read_text()).get('records', []):
            if Path(r['source_path']).is_file():
                mirrored.add(r['imported_thread_id'])
    found = []
    for provider, root in (
        ('codex', home/'.codex/sessions'),
        ('claude_code', home/'.claude/projects'),
        ('claude_cowork', home/'Library/Application Support/Claude/local-agent-mode-sessions'),
    ):
        # Codex compresses older sessions in place to .jsonl.zst.
        for path in [*root.rglob('*.jsonl'), *root.rglob('*.jsonl.zst')]:
            if provider == 'codex' and any(sid in path.name for sid in mirrored):
                continue
            found.append((provider, path))
    # Newest first, so a backlog never holds up today's sessions.
    yield from sorted(found, key=lambda s: s[1].stat().st_mtime_ns, reverse=True)


def artifact_envelopes(home):
    home = Path(home)
    for folder, source_id in (('generated_images','local-generated-images'),('attachments','local-attachments')):
        root = home/'.codex'/folder
        for path in sorted(root.rglob('*')):
            if not path.is_file() or path.suffix not in {'.png','.jpg','.jpeg','.webp','.txt','.json'}:
                continue
            stat = path.stat()
            unavailable = _unavailable_artifact(path,root)
            body = ([{'type':'input_text','text':f'Artifact unavailable: {path.name} ({unavailable})'}] if unavailable else
                    [{'type':'input_image','path':str(path)}] if folder == 'generated_images'
                    else [{'type':'input_text','text':path.read_text(encoding='utf-8')}])
            raw = [{'type':'session_meta','payload':{'id':source_id,'cwd':f'Codex {folder} — session association unknown'}},
                   {'type':'response_item','timestamp':datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat(),
                    'payload':{'type':'message','id':str(path.relative_to(home/'.codex'/folder)),
                               'role':'user','content':body}}]
            e = normalize('codex','local:'+socket.gethostname(),raw)
            _artifact_coverage(e,unavailable)
            yield path, [stat.st_size,stat.st_mtime_ns], e

    root = home/'Library/Application Support/Claude/local-agent-mode-sessions'
    for path in sorted(root.rglob('*')):
        suffix = path.suffix.lower()
        if not path.is_file() or suffix not in {'.png','.jpg','.jpeg','.webp','.gif','.pdf','.svg'}:
            continue
        stat = path.stat()
        unavailable = _unavailable_artifact(path,root)
        event = {'sessionId':'local-cowork-artifacts', 'uuid':str(path.relative_to(root)),
                 'timestamp':datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat(),
                 'type':'artifact', 'cwd':'Claude Cowork artifacts — session association unknown'}
        if unavailable:
            event['message'] = {'role':'event', 'content':f'Artifact unavailable: {path.name} ({unavailable})'}
        elif suffix == '.svg':
            data = path.read_bytes()
            event['artifact_original_bytes'] = base64.b64encode(data).decode()
            event['message'] = {'role':'event', 'content':
                f'SVG source: {path.name}\n\nOriginal bytes archived; image preview unavailable.\n\n```svg\n'
                + data.decode('utf-8',errors='replace') + '\n```'}
        else:
            event['message'] = {'role':'event', 'content':[
                {'type':'document' if suffix == '.pdf' else 'image', 'path':str(path)}]}
        e = normalize('claude_cowork','local:'+socket.gethostname(),[event])
        _artifact_coverage(e,unavailable)
        if suffix == '.svg':
            e['coverage'].update(archive_only_media=True,media_complete=False)
        yield path, [stat.st_size,stat.st_mtime_ns], e


def _unavailable_artifact(path,root):
    if not path.resolve().is_relative_to(root.resolve()):
        return 'outside-approved-roots'
    if path.stat().st_size > 200*1024*1024:
        return 'requires-large-file-transfer'
    return None


def _artifact_coverage(envelope,unavailable):
    envelope['coverage'].update(history_complete=False,media_complete=False,
        artifact_inventory_complete=False,
        source_scope='artifact-only snapshot; session association unknown')
    if unavailable:
        envelope['coverage']['unavailable_artifact'] = unavailable


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--state', type=Path, required=True)
    p.add_argument('--home', type=Path, default=Path.home())
    p.add_argument('--host', default='scopallab')
    p.add_argument('--limit', type=int, default=0)
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args()
    args.state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (args.state/'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not args.dry_run:
            drain_pending(args.state,transport=lambda p:ssh_transport(p,args.host))
        checkpoint = args.state/'checkpoints.json'
        done = json.loads(checkpoint.read_text()) if checkpoint.exists() else {}
        stats = {'imported': 0, 'unchanged_files': 0, 'failures': [], 'messages': 0, 'conflicts': 0}
        for provider, path in sources(args.home):
            stat = path.stat()
            fingerprint = [stat.st_size, stat.st_mtime_ns]
            # Compressing keeps the mtime but not the size, so the mtime alone tells whether a session changed.
            key = str(path).removesuffix('.zst')
            if key in done and done[key][1] == stat.st_mtime_ns:
                stats['unchanged_files'] += 1; continue
            try:
                raw = read_jsonl(path)
                e = normalize(provider, 'local:'+socket.gethostname(), raw, source_id=Path(key).stem)
                if not e['messages']:
                    continue
                materialize_assets(e, [args.home/'.codex', args.home/'.claude', path.parent])
                if args.dry_run:
                    stats['imported'] += 1; stats['messages'] += len(e['messages'])
                else:
                    result = send(e, args.state, transport=lambda p: ssh_transport(p, args.host))
                    stats['messages'] += result['inserted']
                    stats['conflicts'] += result['conflicts']
                    stats['imported'] += 1
                    done[key] = fingerprint
                    temporary = checkpoint.with_suffix('.tmp')
                    temporary.write_bytes(encoded(done)); temporary.chmod(0o600)
                    temporary.replace(checkpoint)
                if args.limit and stats['imported'] >= args.limit:
                    break
            except Exception as exc:
                stats['failures'].append({'provider': provider, 'file': path.name, 'error': type(exc).__name__})
                if isinstance(exc, (RuntimeError, subprocess.TimeoutExpired)):
                    break
        if not args.limit or stats['imported'] < args.limit:
            for path, fingerprint, e in artifact_envelopes(args.home):
                if done.get(str(path)) == fingerprint:
                    stats['unchanged_files'] += 1; continue
                try:
                    materialize_assets(e,[args.home/'.codex',
                        args.home/'Library/Application Support/Claude/local-agent-mode-sessions'])
                    if args.dry_run:
                        stats['messages'] += len(e['messages'])
                    else:
                        result = send(e,args.state,transport=lambda p:ssh_transport(p,args.host))
                        stats['messages'] += result['inserted']
                        stats['conflicts'] += result['conflicts']
                        done[str(path)] = fingerprint
                        temp = checkpoint.with_suffix('.tmp')
                        temp.write_bytes(encoded(done));temp.chmod(0o600);temp.replace(checkpoint)
                    stats['imported'] += 1
                    if args.limit and stats['imported'] >= args.limit:
                        break
                except Exception as exc:
                    stats['failures'].append({'provider':e['provider']+'-artifact','file':path.name,'error':type(exc).__name__})
                    if isinstance(exc,(RuntimeError,subprocess.TimeoutExpired)):
                        break
        print(json.dumps(stats))
        return 1 if stats['failures'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
