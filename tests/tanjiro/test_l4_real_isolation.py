import pathlib
import sys

sys_path = str(pathlib.Path(__file__).resolve().parents[2])
sys.path.insert(0, sys_path)
REPO_ROOT = pathlib.Path(sys_path)
from csfarm.resolve import FarmSession


def test_run_isolation(tmp_path):
    """Two default-config runs produce distinct result_dirs.

    FarmSession.run() called twice with the default config (no explicit
    build_dir/result_dir) produces distinct per-run result directories. A
    marker written in run 1 is not visible to run 2.
    """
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
    assert (pathlib.Path(job1.result_dir) / "run.json").exists()
    (pathlib.Path(job1.result_dir) / "run1-marker.txt").write_text("run1", encoding="utf-8")

    job2 = session.run(
        "database/sqlite@3.53",
        preset_name="baseline",
        skip_test=True,
        skip_perf=True,
    )
    assert job2.ok
    assert job2.status == "ok"
    assert (pathlib.Path(job2.result_dir) / "run.json").exists()

    assert job1.result_dir != job2.result_dir
    assert not (pathlib.Path(job2.result_dir) / "run1-marker.txt").exists()
