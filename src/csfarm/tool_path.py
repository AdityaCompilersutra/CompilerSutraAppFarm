# SPDX-License-Identifier: Apache-2.0
"""Locate build tools installed alongside the Python interpreter running csfarm."""

from __future__ import annotations

import os
import shutil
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


def find_tool(name: str, path: str | None = None) -> str | None:
    """Find ``name`` on ``path`` (default PATH), then the Python and fallback dirs."""
    search = os.environ.get("PATH", "") if path is None else path
    parts = [p for p in search.split(os.pathsep) if p]
    if path is None:
        parts = [*python_bin_dirs(), *parts, *fallback_bin_dirs()]
    return shutil.which(name, path=os.pathsep.join(parts))
