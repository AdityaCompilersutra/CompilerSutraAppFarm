import contextlib
import os
import signal
import subprocess
import time


def run_cli(args, cwd=None, timeout=30):
    start = time.time()
    proc = None
    stdout = ""
    stderr = ""
    status = "failed"
    try:
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=cwd,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            status = "ok" if proc.returncode == 0 else "failed"
        except subprocess.TimeoutExpired as exc:
            # Capture partial output accumulated before timeout.
            stdout = exc.stdout or ""
            stderr = exc.stderr or ""
            # Graceful termination: SIGTERM to the whole process group.
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(proc.pid, signal.SIGTERM)
            try:
                out, err = proc.communicate(timeout=2)
                if out:
                    stdout += out
                if err:
                    stderr += err
            except subprocess.TimeoutExpired:
                # Force termination: SIGKILL to the process group.
                with contextlib.suppress(ProcessLookupError, OSError):
                    os.killpg(proc.pid, signal.SIGKILL)
                with contextlib.suppress(Exception):
                    out, err = proc.communicate()
                    if out:
                        stdout += out
                    if err:
                        stderr += err
            status = "timeout"
        except Exception:
            # Unexpected error — kill the tree and reap.
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(proc.pid, signal.SIGKILL)
            with contextlib.suppress(Exception):
                proc.communicate()
            status = "failed"
    except (FileNotFoundError, OSError, ValueError):
        # Missing executable or invalid working directory.
        proc = None
        status = "failed"
    duration = time.time() - start
    return {
        "args": args,
        "exit_code": None if proc is None else proc.returncode,
        "stdout": "" if proc is None else stdout,
        "stderr": "" if proc is None else stderr,
        "duration_sec": round(duration, 3),
        "status": status,
    }
