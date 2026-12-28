import pathlib
import sys

sys_path = str(pathlib.Path(__file__).resolve().parents[2])
sys.path.insert(0, sys_path)
from tanjiro.workspaces import workspace
import pytest


def test_workspace_lifecycle_success():
    with workspace() as d:
        assert d.exists()
        (d/"out").write_text("x")
        assert (d/"out").read_text() == "x"

def test_workspace_lifecycle_failure_cleanup():
    d = None
    with pytest.raises(RuntimeError, match="controlled"):
        with workspace() as d:
            assert d.exists()
            raise RuntimeError("controlled")
    assert d is not None
    assert not d.exists(), f"workspace not cleaned after exception: {d}"
