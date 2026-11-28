"""Private local media storage. Files are never placed under the web/static directory."""
import os
from pathlib import Path
import uuid

from .config import PRIVATE_MEDIA_DIR


def _root() -> Path:
    root = Path(PRIVATE_MEDIA_DIR).expanduser().resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(root, 0o700)
    return root


def save_private(data: bytes) -> str:
    key = f"{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.bin"
    root = _root()
    target = (root / key).resolve()
    if root not in target.parents:
        raise ValueError("Invalid storage key")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(target.parent, 0o700)
    temporary = target.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return key


def read_private(key: str) -> bytes:
    root = _root()
    target = (root / key).resolve()
    if root not in target.parents or not target.is_file():
        raise FileNotFoundError("Private media object not found")
    return target.read_bytes()


def delete_private(key: str) -> None:
    root = _root()
    target = (root / key).resolve()
    if root not in target.parents:
        raise ValueError("Invalid storage key")
    target.unlink(missing_ok=True)
    try:
        target.parent.rmdir()
    except OSError:
        pass
