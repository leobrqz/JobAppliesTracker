import re
from pathlib import Path
from uuid import uuid4

from app.core.config import settings

_UNSAFE_CHARS = re.compile(r"[^\w.\- ]+", re.UNICODE)


def _storage_root() -> Path:
    root = Path(settings.STORAGE_DIR).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_relative_path(name: str) -> Path:
    """Validate a stored path so nothing escapes STORAGE_DIR."""
    normalized = name.replace("\\", "/")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." or ":" in part for part in parts):
        raise ValueError("invalid storage path")
    return Path(*parts)


def _safe_filename(name: str) -> str:
    cleaned = _UNSAFE_CHARS.sub("-", name).strip(" .-")
    return (cleaned or "file")[:120]


def save_file(name: str, data: bytes) -> str:
    """Store bytes under STORAGE_DIR and return the relative path.

    The caller-provided name is validated (no traversal, no absolute paths),
    sanitized, and prefixed with a random id so two uploads with the same name
    never overwrite each other.
    """
    root = _storage_root()
    relative = _safe_relative_path(name)
    relative = relative.with_name(f"{uuid4().hex}-{_safe_filename(relative.name)}")

    stored_path = (root / relative).resolve()
    if root != stored_path and root not in stored_path.parents:
        raise ValueError("invalid storage path")

    stored_path.parent.mkdir(parents=True, exist_ok=True)
    stored_path.write_bytes(data)
    return stored_path.relative_to(root).as_posix()


def get_file_path(stored_path: str) -> str:
    root = _storage_root()
    resolved = (root / _safe_relative_path(stored_path)).resolve()
    if root != resolved and root not in resolved.parents:
        raise ValueError("invalid storage path")
    return str(resolved)


def delete_file(stored_path: str) -> None:
    file_path = Path(get_file_path(stored_path))
    if file_path.exists():
        file_path.unlink()
