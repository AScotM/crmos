"""Persistent local session signing key, with an explicit environment override."""
import os
import secrets
import stat
import tempfile
from pathlib import Path


def load_secret(database):
    """Publish a complete private key atomically, even with multiple workers."""
    path = Path(str(database) + '.session-key').absolute()
    if not path.exists():
        fd, temporary = tempfile.mkstemp(prefix='.crmos-key-', dir=path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='ascii') as stream:
                stream.write(secrets.token_hex(32) + '\n')
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass  # Another worker published its key first.
        finally:
            os.unlink(temporary)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'r', encoding='ascii') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077):
            raise RuntimeError('Session key must be a private regular file owned by the service user')
        key = stream.read(66).strip()
    if len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
        raise RuntimeError('Invalid local session key; restore it from backup or set CRMOS_SECRET_KEY')
    return key
