import hashlib
import json
import os
import tempfile
from pathlib import Path


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def archive(root, payload):
    """Durably store immutable bytes, verifying retries rather than overwriting."""
    root = Path(root)
    data = encoded(payload)
    sha = hashlib.sha256(data).hexdigest()
    directory = root / sha[:2]
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / (sha + '.json')
    if directory.is_symlink() or path.is_symlink():
        raise ValueError('unsafe archive symlink')
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError('archive checksum mismatch')
    else:
        fd, temporary = tempfile.mkstemp(prefix='.pending-', dir=directory)
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                    raise ValueError('archive checksum mismatch')
        finally:
            os.unlink(temporary)
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return str(path.relative_to(root))
