# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import csfarm.doctor as doctor
import csfarm.runners as runners
import csfarm.tool_path as tool_path
from csfarm.models import Recipe
from csfarm.patterns import CompilerOptions, CsperfOptions, JobContext, StageStatus
from csfarm.run_artifact import classify_failure

ROOT = Path(__file__).resolve().parents[1]
MESON_APPS = (
    "graphics/cairo/versions/1.18.2",
    "graphics/harfbuzz/versions/10.0.1",
    "graphics/pixman/versions/0.43.4",
    "media/dav1d/versions/1.5.0",
)


def _recipe(app: str) -> Recipe:
    return Recipe.model_validate(json.loads((ROOT / "apps" / app / "recipe.json").read_text()))


def _exe(path: Path, body: str = "#!/bin/sh\nexit 0\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return path


def _ctx(tmp_path: Path, app_id: str, recipe: Recipe) -> JobContext:
    src = tmp_path / "src"
    src.mkdir()
    return JobContext(
        app_id=app_id,
        version=recipe.version,
        toolchain_id="clang",
        compiler=CompilerOptions(),
        csperf=CsperfOptions(enabled=False),
        result_dir=str(tmp_path / "result"),
        extras={"recipe": recipe, "src_dir": str(src), "build_dir": str(tmp_path / "build")},
    )


def test_tool_path_includes_unactivated_venv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = _exe(tmp_path / "base" / "bin" / "python")
    venv_bin = tmp_path / "venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").symlink_to(base)
    monkeypatch.setattr(tool_path.sys, "executable", str(venv_bin / "python"))
    monkeypatch.setenv("PATH", "/nonexistent")

    parts = runners._with_tool_path({})["PATH"].split(":")
    assert parts[0] == str(venv_bin)
    assert str(base.parent) in parts


def test_fallback_dirs_follow_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brew = tmp_path / "brew"
    brew.mkdir()
    monkeypatch.setattr(runners, "fallback_bin_dirs", lambda: [str(brew)])
    monkeypatch.setenv("PATH", "/usr/bin")
    parts = runners._with_tool_path({})["PATH"].split(":")
    assert parts[-1] == str(brew)


def test_homebrew_dirs_only_on_darwin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brew = tmp_path / "brew"
    brew.mkdir()
    monkeypatch.setattr(tool_path, "HOMEBREW_BIN_DIRS", (str(brew),))
    monkeypatch.setattr(tool_path.sys, "platform", "darwin")
    assert str(brew) in tool_path.fallback_bin_dirs()
    monkeypatch.setattr(tool_path.sys, "platform", "linux")
    assert str(brew) not in tool_path.fallback_bin_dirs()


def test_missing_meson_tools_is_infrastructure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NINJA", raising=False)
    detail = runners._missing_meson_tools({"PATH": str(tmp_path)})
    assert detail is not None
    assert "meson, ninja" in detail
    assert classify_failure(detail) == "infrastructure"

    _exe(tmp_path / "meson")
    _exe(tmp_path / "ninja-build")
    assert runners._missing_meson_tools({"PATH": str(tmp_path)}) is None


def test_meson_build_reports_missing_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NINJA", raising=False)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setattr(runners, "_with_tool_path", lambda env: {**env, "PATH": str(empty)})
    ctx = _ctx(tmp_path, "graphics/cairo", _recipe(MESON_APPS[0]))
    result = runners.BuildStage().run(ctx)
    assert result.status == StageStatus.FAILED
    assert result.detail.startswith("missing tool: meson, ninja")


def test_meson_setup_error_includes_stdout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NINJA", raising=False)
    bin_dir = tmp_path / "bin"
    _exe(bin_dir / "meson", "#!/bin/sh\necho \"ERROR: Program 'nasm' not found\"\nexit 1\n")
    _exe(bin_dir / "ninja")
    monkeypatch.setattr(runners, "_with_tool_path", lambda env: {**env, "PATH": str(bin_dir)})
    ctx = _ctx(tmp_path, "media/dav1d", _recipe(MESON_APPS[3]))
    result = runners.BuildStage().run(ctx)
    assert result.status == StageStatus.FAILED
    assert "Program 'nasm' not found" in result.detail
    assert classify_failure(result.detail) == "infrastructure"


def test_busybox_unavailable_off_linux(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recipe = _recipe("systems/busybox/versions/1.37.0")
    monkeypatch.setattr(runners, "_host_platform", lambda: "darwin")
    result = runners.BuildStage().run(_ctx(tmp_path, "systems/busybox", recipe))
    assert result.status == StageStatus.FAILED
    assert "unavailable on darwin" in result.detail
    assert classify_failure(result.detail) == "infrastructure"
    assert not (tmp_path / "build").exists()

    monkeypatch.setattr(runners, "_host_platform", lambda: "linux")
    assert runners._unsupported_platform(recipe, "systems/busybox") is None


def test_busybox_script_without_nproc(tmp_path: Path) -> None:
    script = _recipe("systems/busybox/versions/1.37.0").build.commands[0][2]
    assert "sed -i" not in script
    bin_dir = tmp_path / "bin"
    _exe(bin_dir / "make", '#!/bin/sh\necho "$@" >> make.log\n')
    _exe(bin_dir / "sysctl", "#!/bin/sh\necho 3\n")
    for tool in ("sed", "mv", "grep"):
        target = subprocess.run(["sh", "-c", f"command -v {tool}"], capture_output=True, text=True)
        (bin_dir / tool).symlink_to(target.stdout.strip())
    work = tmp_path / "work"
    work.mkdir()
    (work / ".config").write_text("CONFIG_WERROR=y\nCONFIG_TC=y\nCONFIG_FOO=y\n", encoding="utf-8")
    subprocess.run(["/bin/sh", "-c", script], cwd=work, env={"PATH": str(bin_dir)}, check=True)
    config = (work / ".config").read_text(encoding="utf-8")
    assert "# CONFIG_TC is not set" in config
    assert "CONFIG_FOO=y" in config
    assert "-j3 SKIP_STRIP=y" in (work / "make.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("app", MESON_APPS)
def test_meson_recipes_accept_dylib(app: str, tmp_path: Path) -> None:
    recipe = _recipe(app)
    assert recipe.test is not None
    lib = tmp_path / "build" / "src" / ("libdav1d.dylib" if "dav1d" in app else "libx.dylib")
    lib.parent.mkdir(parents=True)
    lib.write_text("", encoding="utf-8")
    subprocess.run(recipe.test.command, cwd=tmp_path, check=True)


def test_doctor_finds_venv_meson(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    meson = _exe(tmp_path / "venv" / "bin" / "meson")
    monkeypatch.setattr(doctor.shutil, "which", lambda cmd: None)
    monkeypatch.setattr(doctor, "python_bin_dirs", lambda: [str(meson.parent)])
    monkeypatch.setattr(doctor, "fallback_bin_dirs", lambda: [])
    check = doctor._build_tool("meson", tmp_path)
    assert check.ok and check.detail == str(meson)
    missing = doctor._build_tool("ninja", tmp_path)
    assert not missing.ok and not missing.required
