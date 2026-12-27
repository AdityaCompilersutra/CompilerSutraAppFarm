# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from csfarm.patterns import CompilerOptions, CsperfOptions, JobContext
from csfarm.runners import (
    _host_system_lib_dirs,
    _nix_pcre2_lib_dirs,
    _nix_store_package,
    _run_env,
)


def test_nix_store_package_from_compiler_path() -> None:
    assert _nix_store_package("/usr/bin/clang") is None
    # Missing store packages stay unused.
    assert _nix_store_package("/nix/store/does-not-exist-clang/bin/clang") is None


def test_nix_pcre2_lib_dirs_from_compiler_closure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pkg = tmp_path / "clang-wrapper"
    pcre = tmp_path / "pcre2-10.44"
    other = tmp_path / "zlib-1.3.1"
    (pkg / "bin").mkdir(parents=True)
    (pcre / "lib").mkdir(parents=True)
    (other / "lib").mkdir(parents=True)
    cc = pkg / "bin" / "clang"
    cc.write_text("", encoding="utf-8")
    (pcre / "lib" / "libpcre2-8.so.0").write_text("", encoding="utf-8")
    (other / "lib" / "libz.so.1").write_text("", encoding="utf-8")

    monkeypatch.setattr("csfarm.runners._nix_store_package", lambda path: pkg)
    monkeypatch.setattr("csfarm.runners.shutil.which", lambda name: "/usr/bin/nix-store")

    def fake_run(cmd, **kwargs):  # noqa: ANN001, ANN003
        assert cmd[:2] == ["/usr/bin/nix-store", "-qR"]
        return subprocess.CompletedProcess(
            cmd, 0, stdout=f"{pcre}\n{other}\n", stderr=""
        )

    monkeypatch.setattr("csfarm.runners.subprocess.run", fake_run)
    assert _nix_pcre2_lib_dirs(str(cc)) == [str(pcre / "lib")]
    assert _nix_pcre2_lib_dirs("/usr/bin/clang") == [str(pcre / "lib")]


def test_run_env_prefers_nix_pcre2_over_host_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build_src = tmp_path / "build"
    build_src.mkdir()
    nix_lib = tmp_path / "nix-pcre2-lib"
    nix_lib.mkdir()
    monkeypatch.delenv("LD_LIBRARY_PATH", raising=False)
    monkeypatch.setattr(
        "csfarm.runners._nix_pcre2_lib_dirs",
        lambda cc: [str(nix_lib)],
    )
    ctx = JobContext(
        app_id="systems/findutils",
        version="4.10.0",
        toolchain_id="nix-clang",
        compiler=CompilerOptions(cc="/nix/store/clang/bin/clang"),
        csperf=CsperfOptions(enabled=False),
        extras={"build_src": str(build_src)},
    )
    env = _run_env(ctx)
    ld = env.get("LD_LIBRARY_PATH", "")
    parts = [p for p in ld.split(":") if p]
    assert str(nix_lib) in parts
    for host_dir in _host_system_lib_dirs():
        assert host_dir not in parts
