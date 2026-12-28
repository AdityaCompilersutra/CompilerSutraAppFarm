# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

import csfarm.doctor as doctor
import csfarm.runners as runners
import csfarm.tool_path as tool_path
from csfarm.models import BuildSpec, Recipe
from csfarm.patterns import CompilerOptions, CsperfOptions, JobContext, StageStatus
from csfarm.reports import dashboard_markdown, junit_xml
from csfarm.resolve import FarmSession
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

    parts = runners._with_tool_path({}, meson=True)["PATH"].split(":")
    assert parts[0] == str(venv_bin)
    assert str(base.parent) in parts

    other = runners._with_tool_path({})["PATH"].split(":")
    assert str(venv_bin) not in other
    assert other[0] == str(base.resolve().parent)


def test_fallback_dirs_follow_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brew = tmp_path / "brew"
    brew.mkdir()
    monkeypatch.setattr(tool_path, "fallback_bin_dirs", lambda: [str(brew)])
    monkeypatch.setenv("PATH", "/usr/bin")
    parts = runners._with_tool_path({}, meson=True)["PATH"].split(":")
    assert parts[-1] == str(brew)
    assert str(brew) not in runners._with_tool_path({})["PATH"].split(":")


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
    monkeypatch.setattr(runners, "_with_tool_path", lambda env, **_: {**env, "PATH": str(empty)})
    ctx = _ctx(tmp_path, "graphics/cairo", _recipe(MESON_APPS[0]))
    result = runners.BuildStage().run(ctx)
    assert result.status == StageStatus.FAILED
    assert result.detail.startswith("missing tool: meson, ninja")


def test_meson_setup_error_includes_stdout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NINJA", raising=False)
    bin_dir = tmp_path / "bin"
    _exe(bin_dir / "meson", "#!/bin/sh\necho \"ERROR: Program 'nasm' not found\"\nexit 1\n")
    _exe(bin_dir / "ninja")
    monkeypatch.setattr(runners, "_with_tool_path", lambda env, **_: {**env, "PATH": str(bin_dir)})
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
    assert runners.unsupported_platform(recipe, "systems/busybox") is None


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


def test_doctor_matches_build_tool_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    meson = _exe(tmp_path / "venv" / "bin" / "meson")
    host = _exe(tmp_path / "host" / "meson")
    monkeypatch.setenv("PATH", str(host.parent))
    monkeypatch.setattr(tool_path, "python_bin_dirs", lambda: [str(meson.parent)])
    monkeypatch.setattr(tool_path, "fallback_bin_dirs", lambda: [])
    check = doctor._build_tool("meson", tmp_path)
    assert check.ok and check.detail == str(meson)
    missing = doctor._build_tool("ninja", tmp_path)
    assert not missing.ok and not missing.required


def _fake_meson(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    monkeypatch.delenv("NINJA", raising=False)
    bin_dir = tmp_path / "bin"
    _exe(bin_dir / "meson", "#!/bin/sh\n" + body)
    _exe(bin_dir / "ninja")
    monkeypatch.setattr(runners, "_with_tool_path", lambda env, **_: {**env, "PATH": str(bin_dir)})


@pytest.mark.parametrize(("host", "disabled"), [("darwin", True), ("linux", False)])
def test_cairo_disables_x11_on_darwin(
    host: str, disabled: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "meson.log"
    _fake_meson(tmp_path, monkeypatch, f'echo "$@" >> {log}\n')
    monkeypatch.setattr(runners, "_host_platform", lambda: host)
    result = runners.BuildStage().run(_ctx(tmp_path, "graphics/cairo", _recipe(MESON_APPS[0])))
    assert result.status == StageStatus.OK
    setup, compile_cmd = log.read_text(encoding="utf-8").splitlines()
    for feature in ("xlib", "xcb", "tests", "glib", "spectre", "symbol-lookup"):
        assert (f"-D{feature}=disabled" in setup) is disabled
    assert compile_cmd.endswith(" src/cairo") is disabled


def test_meson_setup_error_ignores_earlier_probes() -> None:
    out = (
        "Dependency foo not found\n"
        "meson.build:3:0: ERROR: Compiler cc cannot compile programs.\n\n"
        "A full log can be found at /tmp/meson-log.txt\n"
    )
    detail = runners._meson_setup_error(subprocess.CompletedProcess([], 1, out, ""))
    assert detail == "meson.build:3:0: ERROR: Compiler cc cannot compile programs."
    assert classify_failure(detail) == "compiler"


def test_meson_compile_error_reports_failed_command() -> None:
    out = (
        "[1/3] Compiling C object a.o\n"
        "FAILED: [code=1] a.o\n"
        "clang -c a.c\n"
        "a.c:1:1: warning: unused\n"
        "a.c:2:1: \x1b[31merror:\x1b[0m use of undeclared identifier 'FC_HINT_FULL'\n"
        "[2/3] Compiling C object b.o\n"
        "ninja: build stopped: subcommand failed.\n"
    )
    detail = runners._meson_compile_error(subprocess.CompletedProcess([], 1, out, "noise"))
    assert detail.splitlines() == [
        "FAILED: [code=1] a.o",
        "a.c:2:1: error: use of undeclared identifier 'FC_HINT_FULL'",
    ]


@pytest.mark.parametrize(
    "field",
    [
        {"platforms": ["macos"]},
        {"platform_args": {"macos": ["-Dx=1"]}},
        {"platform_targets": {"macos": ["x"]}},
    ],
)
def test_unknown_platform_is_rejected(field: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        BuildSpec.model_validate({"system": "meson", **field})


def test_run_skips_unsupported_platform_before_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runners, "_host_platform", lambda: "darwin")
    session = FarmSession(ROOT, ROOT / "configs" / "default.yaml")
    job = session.run("systems/busybox@1.37.0", toolchain_id="clang", result_dir=tmp_path / "r")
    assert job.status == "unavailable" and not job.ok
    assert [r["name"] for r in job.pipeline_results] == ["platform"]


def test_batch_records_unsupported_platform_as_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = importlib.util.spec_from_file_location("batch_run", ROOT / "scripts" / "batch_run.py")
    assert spec and spec.loader
    batch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(batch)
    monkeypatch.setattr(runners, "_host_platform", lambda: "darwin")
    run = FarmSession.run
    monkeypatch.setattr(
        FarmSession, "run", lambda self, *a, **kw: run(self, *a, **{**kw, "result_dir": tmp_path / "r"})
    )
    report_path = tmp_path / "report.json"
    monkeypatch.setattr(
        "sys.argv", ["batch_run", "--only", "systems/busybox", "--report", str(report_path)]
    )
    assert batch.main() == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["skipped"] == 1 and report["red"] == 0
    assert "<skipped" in junit_xml(report)
    assert "skipped" in dashboard_markdown(report)
