"""Safe CSV cells and atomic replacement of individual local files."""
import os
from pathlib import Path
import tempfile


def an_toan_csv(value):
    text = str(value if value is not None else '')
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')) or text.startswith(('\t', '\r', '\n')) else text


def ghi_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name, suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data.encode('utf-8') if isinstance(data, str) else data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def ghi_nhom_atomic(updates):
    """Replace files individually; roll back completed writes on a caught failure.

    This is not a filesystem transaction across a power failure. Callers keep
    durable backups for recovery and serialize writers before calling.
    """
    before={Path(path):Path(path).read_bytes() if Path(path).exists() else None for path in updates}
    changed=[]
    try:
        for path,data in updates.items():
            ghi_atomic(path,data)
            changed.append(Path(path))
    except Exception:
        for path in reversed(changed):
            if before[path] is None:
                path.unlink(missing_ok=True)
            else:
                ghi_atomic(path,before[path])
        raise
