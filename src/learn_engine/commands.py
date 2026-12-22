"""Run outside programs and explain in plain words why one could not run."""

import subprocess
from pathlib import Path


def describe_error(error: BaseException) -> str:
    """One plain sentence for an exception raised while running a check or a reset step."""
    if isinstance(error, subprocess.TimeoutExpired):
        cmd = error.cmd if isinstance(error.cmd, str) else " ".join(map(str, error.cmd))
        return f"`{cmd}` took longer than {error.timeout:g} seconds and was stopped."
    if isinstance(error, FileNotFoundError) and error.filename:
        name = str(error.filename)
        if "/" not in name and not Path(name).suffix:  # subprocess names the program it could not find
            return f"`{name}` was not found. Install it, or check that it is on your PATH."
        return f"File not found: {name}"
    return f"{type(error).__name__}: {error}" if str(error) else type(error).__name__


def run_command(args: list[str], cwd: Path | str, timeout: float = 300) -> str:
    """Run a program and return its output. Raises RuntimeError with a readable message if it fails."""
    try:
        done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, errors="replace",
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(describe_error(e)) from e
    if done.returncode != 0:
        detail = (done.stderr.strip() or done.stdout.strip()).splitlines()
        raise RuntimeError(f"`{' '.join(args)}` failed: {detail[-1] if detail else f'exit code {done.returncode}'}")
    return done.stdout
