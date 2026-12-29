import contextlib
import os
import signal
import subprocess
import time
from pathlib import Path


def _decode(value):
    """Normalize bytes/None to str."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _truncate(text, max_output):
    """Return (truncated_text, was_truncated)."""
    if max_output is None or max_output <= 0:
        return text, False
    if len(text) <= max_output:
        return text, False
    return text[:max_output] + "\n... [truncated]", True


def run_cli(args, cwd=None, timeout=30, *, max_output=10000, log_path=None):
    start = time.time()
    proc = None
    raw_stdout = ""
    raw_stderr = ""
    status = "failed"
    error_msg = ""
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
            raw_stdout, raw_stderr = proc.communicate(timeout=timeout)
            status = "ok" if proc.returncode == 0 else "failed"
        except subprocess.TimeoutExpired as exc:
            # TimeoutExpired.stdout/stderr are always bytes (even with
            # text=True), so normalize to str.
            raw_stdout = _decode(exc.stdout)
            raw_stderr = _decode(exc.stderr)
            # Graceful termination: SIGTERM to the whole process group.
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                # Force termination: SIGKILL to the process group.
                with contextlib.suppress(ProcessLookupError, OSError):
                    os.killpg(proc.pid, signal.SIGKILL)
                with contextlib.suppress(Exception):
                    proc.communicate()
            status = "timeout"
        except Exception:
            # Unexpected error — kill the tree and reap.
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(proc.pid, signal.SIGKILL)
            with contextlib.suppress(Exception):
                proc.communicate()
            status = "failed"
    except (FileNotFoundError, OSError, ValueError) as exc:
        # Missing executable or invalid working directory.
        proc = None
        status = "failed"
        error_msg = str(exc)

    duration = time.time() - start

    # Preserve diagnostic evidence for process-start failures.
    if proc is None and error_msg:
        raw_stderr = error_msg

    # Truncate for in-memory return.
    stdout, stdout_truncated = _truncate(raw_stdout, max_output)
    stderr, stderr_truncated = _truncate(raw_stderr, max_output)

    # Write complete output to persistent log if requested.
    resolved_log_path = None
    if log_path is not None:
        resolved_log_path = Path(log_path)
        resolved_log_path.parent.mkdir(parents=True, exist_ok=True)
        exit_code_for_log = None if proc is None or status == "timeout" else proc.returncode
        with resolved_log_path.open("a", encoding="utf-8") as fh:
            fh.write(
                f"$ {' '.join(args)}\n"
                f"cwd={cwd}\n"
                f"exit={exit_code_for_log}\n"
                f"duration={round(duration, 3)}s\n"
                f"truncated_stdout={stdout_truncated}\n"
                f"truncated_stderr={stderr_truncated}\n\n"
                f"--- stdout ---\n{raw_stdout}\n--- stderr ---\n{raw_stderr}\n\n"
            )

    return {
        "args": args,
        "exit_code": None if proc is None or status == "timeout" else proc.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "duration_sec": round(duration, 3),
        "status": status,
        "stdout_truncated": stdout_truncated,
        "stderr_truncated": stderr_truncated,
        "truncated": stdout_truncated or stderr_truncated,
        "log_path": str(resolved_log_path) if resolved_log_path is not None else None,
    }
