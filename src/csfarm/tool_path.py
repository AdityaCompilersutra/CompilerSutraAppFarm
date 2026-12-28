# SPDX-License-Identifier: Apache-2.0
"""Locate build tools installed alongside the Python interpreter running csfarm."""

from __future__ import annotations

import os
import site
import sys
import sysconfig
from pathlib import Path

HOMEBREW_BIN_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")


def _unique_dirs(candidates: list[str]) -> list[str]:
    out: list[str] = []
    for candidate in candidates:
        if candidate and candidate not in out and Path(candidate).is_dir():
            out.append(candidate)
    return out


def python_bin_dirs() -> list[str]:
    """Script dirs of the running interpreter, venv first.

    A venv's ``python`` is usually a symlink to the base interpreter, so the
    unresolved location is kept ahead of the resolved one.
    """
    if not sys.executable:
        return []
    executable = Path(sys.executable)
    return _unique_dirs([str(executable.absolute().parent), str(executable.resolve().parent)])


def base_python_bin_dirs() -> list[str]:
    """Dir of the resolved interpreter, used by builds that do not need meson."""
    if not sys.executable:
        return []
    return _unique_dirs([str(Path(sys.executable).resolve().parent)])


def fallback_bin_dirs() -> list[str]:
    """Dirs searched after PATH: pip script dirs and Homebrew."""
    candidates: list[str] = []
    scripts = sysconfig.get_path("scripts")
    if scripts:
        candidates.append(scripts)
    if site.ENABLE_USER_SITE:
        user_scripts = sysconfig.get_path("scripts", sysconfig.get_preferred_scheme("user"))
        if user_scripts:
            candidates.append(user_scripts)
    if sys.platform == "darwin":
        candidates.extend(HOMEBREW_BIN_DIRS)
    return _unique_dirs(candidates)


def extend_path(path: str, before: list[str], after: list[str]) -> str:
    """Add ``before`` dirs ahead of ``path`` and ``after`` dirs behind it.

    Dirs already on ``path`` keep their position.
    """
    present = set(path.split(os.pathsep))
    head = [d for d in _unique_dirs(before) if d not in present]
    tail = [d for d in _unique_dirs(after) if d not in present and d not in head]
    parts = [*head, *([path] if path else []), *tail]
    return os.pathsep.join(parts)


def meson_tool_path(path: str, root: Path) -> str:
    """PATH used by meson builds: venv and tools/bin first, fallback dirs last."""
    return extend_path(path, [*python_bin_dirs(), str(root / "tools" / "bin")], fallback_bin_dirs())


def find_tool(name: str, path: str) -> str | None:
    """Find an executable ``name`` on ``path``."""
    for directory in path.split(os.pathsep):
        if not directory:
            continue
        candidate = Path(directory) / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None
