"""Chromium native messaging host, no localhost listening port."""
import json
import os
import struct
import sys
import traceback
from pathlib import Path

from .client import Rejected, send
from .normalize import normalize

MAX_MESSAGE = 64*1024*1024


def _read(stream, n):
    result = bytearray()
    while len(result) < n:
        part = stream.read(n-len(result))
        if not part:
            if not result:
                return b''
            raise ValueError('truncated native frame')
        result.extend(part)
    return bytes(result)


def read_message(stream):
    header = _read(stream, 4)
    if not header:
        return None
    if len(header) != 4:
        raise ValueError('truncated frame header')
    size = struct.unpack('<I', header)[0]
    if size > MAX_MESSAGE:
        raise ValueError('native message too large')
    payload = _read(stream, size)
    if len(payload) != size:
        raise ValueError('truncated frame body')
    return json.loads(payload)


def write_message(stream, value):
    payload = json.dumps(value, ensure_ascii=False).encode()
    stream.write(struct.pack('<I', len(payload))+payload)
    stream.flush()


def main():
    config = json.loads(Path(os.environ['NUUL_SYNC_CONFIG']).read_text())
    if len(sys.argv) < 2 or sys.argv[1].rstrip('/') != config['extension_origin'].rstrip('/'):
        raise SystemExit('unapproved native messaging origin')
    while True:
        try:
            message = read_message(sys.stdin.buffer)
            if message is None:
                break
            provider = message.get('provider')
            workspace = config.get('workspaces', {}).get(provider)
            if provider not in {'chatgpt', 'claude'} or not workspace:
                raise ValueError('provider/workspace not configured')
            e = normalize(provider, workspace, message['raw'])
            try:
                result = send(e, config['state'])
            except Rejected:
                # Kept in state/rejected; without this the extension would resend it forever and block its queue.
                result = {'durable': True, 'rejected': True}
            write_message(sys.stdout.buffer, result)
        except Exception as exc:
            traceback.print_exc()  # the wrapper sends stderr to native-host.log; the browser only sees the type
            write_message(sys.stdout.buffer, {'durable': False, 'error': type(exc).__name__})


if __name__ == '__main__':
    main()
