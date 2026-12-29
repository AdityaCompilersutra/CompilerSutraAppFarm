import json
import os
import shutil
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

OWNER_FILE = ".tanjiro-owner.json"
PROTECTED_NAMES = {"cache", "evidence", "shared"}


def _temp_root() -> Path:
    return Path(tempfile.gettempdir()).resolve()


def _is_owned_boundary(path: Path) -> bool:
    resolved = path.resolve()
    root = _temp_root()
    try:
        resolved.relative_to(root)
    except ValueError:
        return False
    if not resolved.name.startswith("tanjiro-"):
        return False
    return True


def _write_owner(path: Path) -> dict:
    meta = {
        "id": uuid.uuid4().hex,
        "prefix": path.name.split("-", 1)[0] + "-" if "-" in path.name else "tanjiro-",
        "pid": os.getpid(),
        "created_at": time.time(),
        "path": str(path.resolve()),
    }
    (path / OWNER_FILE).write_text(json.dumps(meta), encoding="utf-8")
    return meta


def _read_owner(path: Path):
    owner_path = path / OWNER_FILE
    if not owner_path.exists():
        return None
    try:
        return json.loads(owner_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _safe_rmtree(path: Path) -> None:
    if not _is_owned_boundary(path):
        raise ValueError(f"refusing to delete path outside owned boundary: {path}")
    if _read_owner(path) is None:
        raise ValueError(f"refusing to delete unowned workspace: {path}")
    # Protect shared caches/evidence directories nested inside.
    for child in path.iterdir():
        if child.is_dir() and child.name in PROTECTED_NAMES:
            raise ValueError(f"refusing to delete protected directory: {child}")
    shutil.rmtree(path)


@contextmanager
def workspace(prefix="tanjiro-"):
    if not prefix.endswith("-"):
        prefix = prefix + "-"
    d = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        _write_owner(d)
        yield d
    finally:
        if d.exists():
            _safe_rmtree(d)


def cleanup_workspace(path) -> bool:
    """Explicitly clean an owned workspace. Returns True if removed."""
    p = Path(path)
    if not p.exists():
        return False
    _safe_rmtree(p)
    return True


def recover_stale_workspaces(max_age_seconds=3600) -> list:
    """Remove owned workspaces older than max_age_seconds. Returns removed paths."""
    removed = []
    root = _temp_root()
    now = time.time()
    for child in root.iterdir():
        if not child.is_dir() or not child.name.startswith("tanjiro-"):
            continue
        meta = _read_owner(child)
        if meta is None:
            continue
        if now - meta.get("created_at", now) < max_age_seconds:
            continue
        try:
            _safe_rmtree(child)
            removed.append(str(child))
        except (OSError, ValueError):
            # Do not silently ignore: re-raise so callers see failures.
            raise
    return removed
