import pathlib
import sys

sys_path = str(pathlib.Path(__file__).resolve().parents[2])
sys.path.insert(0, sys_path)
REPO_ROOT = pathlib.Path(sys_path)
from csfarm.resolve import FarmSession


def test_plan_isolation():
    """Two default-config plans produce distinct per-run result_dirs."""
    cfg = REPO_ROOT / "configs" / "default.yaml"
    session = FarmSession(REPO_ROOT, cfg)

    job1 = session.plan(
        "database/sqlite@3.53",
        preset_name="baseline",
    )
    assert job1.ok
    assert (pathlib.Path(job1.per_run_result_dir) / "plan.json").exists()
    (pathlib.Path(job1.per_run_result_dir) / "run1-marker.txt").write_text("run1", encoding="utf-8")
    (pathlib.Path(job1.build_dir) / "workspace-marker.txt").write_text("run1", encoding="utf-8")

    job2 = session.plan(
        "database/sqlite@3.53",
        preset_name="baseline",
    )
    assert job2.ok
    assert (pathlib.Path(job2.per_run_result_dir) / "plan.json").exists()

    assert job1.per_run_result_dir != job2.per_run_result_dir
    assert job1.build_dir != job2.build_dir
    assert not (pathlib.Path(job2.per_run_result_dir) / "run1-marker.txt").exists()
    assert not (pathlib.Path(job2.build_dir) / "workspace-marker.txt").exists()
    assert (pathlib.Path(job1.per_run_result_dir) / "run1-marker.txt").exists()
    assert (pathlib.Path(job1.build_dir) / "workspace-marker.txt").exists()
    assert (pathlib.Path(job1.per_run_result_dir) / "run1-marker.txt").exists()
    assert (pathlib.Path(job1.build_dir) / "workspace-marker.txt").exists()


def test_run_isolation():
    """Two default-config runs produce distinct per-run result_dirs and build_dirs."""
    cfg = REPO_ROOT / "configs" / "default.yaml"
    session = FarmSession(REPO_ROOT, cfg)

    job1 = session.run(
        "database/sqlite@3.53",
        preset_name="baseline",
        skip_test=True,
        skip_perf=True,
    )
    assert job1.ok
    assert job1.status == "ok"
    assert (pathlib.Path(job1.per_run_result_dir) / "run.json").exists()
    (pathlib.Path(job1.per_run_result_dir) / "run1-marker.txt").write_text("run1", encoding="utf-8")
    (pathlib.Path(job1.build_dir) / "workspace-marker.txt").write_text("run1", encoding="utf-8")

    job2 = session.run(
        "database/sqlite@3.53",
        preset_name="baseline",
        skip_test=True,
        skip_perf=True,
    )
    assert job2.ok
    assert job2.status == "ok"
    assert (pathlib.Path(job2.per_run_result_dir) / "run.json").exists()

    assert job1.per_run_result_dir != job2.per_run_result_dir
    assert job1.build_dir != job2.build_dir
    assert not (pathlib.Path(job2.per_run_result_dir) / "run1-marker.txt").exists()
    assert not (pathlib.Path(job2.build_dir) / "workspace-marker.txt").exists()
    assert (pathlib.Path(job1.per_run_result_dir) / "run1-marker.txt").exists()
    assert (pathlib.Path(job1.build_dir) / "workspace-marker.txt").exists()
