"""LocalVerifier: a syntax check, then the item's pytest file, on this machine or in a Docker container.

The functions are public so a course verifier can run a pytest file as one part of a bigger check.
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

from learn_engine.commands import describe_error
from learn_engine.verifiers.base import BaseVerifier, TestResult, VerifyResult, find_item_spec

MAX_MESSAGE = 200
PYTEST_TIMEOUT = 300  # seconds


def check_syntax(exercise_path: str) -> tuple[bool, str]:
    try:
        ast.parse(Path(exercise_path).read_text(encoding="utf-8"))
        return True, ""
    except SyntaxError as e:
        return False, f"SyntaxError on line {e.lineno}: {e.msg}"
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return False, f"Could not read {exercise_path}: {type(e).__name__}: {e}"


def run_pytest(
    root: Path,
    test: str,
    *,
    env: dict | None = None,
    container: str | None = None,
    container_root: str = "/workspace",
    timeout: float = PYTEST_TIMEOUT,
) -> tuple[str, int]:
    """Run one pytest file under the course root. Returns its combined output and its exit code.

    `env` replaces os.environ as the base environment on this machine; PYTHONPATH is always the course root.
    With `container`, pytest runs there through `docker exec`, with the course mounted at `container_root`.
    Raises OSError when the program is missing and subprocess.TimeoutExpired when it takes too long.
    """
    flags = ["-v", "--tb=short", "--no-header", "--capture=no"]
    if container:
        args = ["docker", "exec", "-w", container_root, "-e", f"PYTHONPATH={container_root}",
                container, "python3", "-m", "pytest", f"{container_root}/{test}", *flags]
    else:
        args = [sys.executable, "-m", "pytest", str(Path(root) / test), *flags]
    env = {**(os.environ if env is None else env), "PYTHONPATH": str(root)}
    done = subprocess.run(args, capture_output=True, text=True, errors="replace", cwd=str(root), env=env,
                          timeout=timeout, stdin=subprocess.DEVNULL)
    return done.stdout + done.stderr, done.returncode


def shorten(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= MAX_MESSAGE else text[: MAX_MESSAGE - 3] + "..."


def _failure_messages(output: str) -> dict[str, str]:
    """Map each test in pytest's FAILURES section to the first `E   ` line of its traceback.

    Section headers look like `____ test_name ____`; a pytest.fail() message loses its `Failed: ` prefix.
    """
    messages: dict[str, str] = {}
    current = None
    in_failures = False
    for line in output.splitlines():
        if line.startswith("=") and "FAILURES" in line:
            in_failures = True
        elif line.startswith("=") and in_failures:
            break
        elif in_failures and line.startswith("_") and line.endswith("_") and line.strip("_ "):
            current = line.strip("_ ")
        elif in_failures and current and current not in messages and line.startswith("E   "):
            messages[current] = shorten(line[4:].strip().removeprefix("Failed: "))
    return messages


def collection_error(output: str) -> str:
    """Why pytest ran no test: an exception, a missing file, or whatever was printed last (Docker errors)."""
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    for line in lines:
        if line.startswith("ERROR ") and " - " in line:
            return shorten(line[len("ERROR "):])
    errors = [ln[1:].strip() for ln in lines if ln.startswith("E ")]
    if errors:
        return shorten(" ".join(errors[-3:]))
    return shorten(lines[-1].removeprefix("ERROR: ").strip("= ")) if lines else ""


# The status sits right behind whatever the test printed last, so it may follow text without a space.
_STATUS = re.compile(r"(PASSED|FAILED|ERROR)(?:\s+\[\s*\d+%\])?\s*$")
# The first line after the tests: a report section, or the final count when everything passed (stderr follows it).
_REPORT = re.compile(
    r"=+ (?:FAILURES|ERRORS|warnings summary.*|short test summary info|no tests ran in .*"
    r"|\d+ (?:passed|failed|errors?|skipped|deselected|xfailed|xpassed|warnings?)\b.* in [\d.]+s.*) =+$"
)


def parse_pytest_output(output: str) -> tuple[list[TestResult], str | None]:
    """Turn `pytest -v` output into results, plus the text of any `OUTPUT:` lines the tests printed."""
    found: list[list] = []  # [test name, status or None]
    output_lines = []
    running = True  # False from the first report section on
    for line in output.splitlines():
        if "OUTPUT:" in line:
            output_lines.append(line[line.index("OUTPUT:") + len("OUTPUT:"):].strip())
        if _REPORT.match(line):
            running = False
        if not running:
            continue
        inline = None
        if ".py::" in line and not line.startswith(("FAILED ", "ERROR ")):
            rest = line.split(".py::", 1)[1]
            found.append([rest.split("::")[0].split(" ")[0], None])
            inline = re.match(r"\S+ (PASSED|FAILED|ERROR)", rest)
        status = _STATUS.search(line) or inline
        if status and found:
            found[-1][1] = status[1]  # the last one counts: a test may print such a word itself

    messages = _failure_messages(output)
    results = []
    for name, status in found:
        if status == "PASSED":
            results.append(TestResult(name=name, passed=True))
        elif status == "FAILED":
            results.append(TestResult(name=name, passed=False, message=messages.get(name, "")))
        elif status == "ERROR":
            results.append(TestResult(name=name, passed=False, message=collection_error(output)))
    return results, "\n".join(output_lines) if output_lines else None


class LocalVerifier(BaseVerifier):
    def __init__(
        self,
        root: Path,
        *,
        container: str | None = None,
        container_root: str = "/workspace",
        timeout: float = PYTEST_TIMEOUT,
    ):
        self.root = Path(root)
        self.container = container
        self.container_root = container_root
        self.timeout = timeout

    def verify(self, exercise_path: str) -> VerifyResult:
        if not Path(exercise_path).is_file():
            missing = f"Exercise file not found: {exercise_path}. Press x to restore it."
            return VerifyResult(exercise_path, True, tests=[TestResult("exercise_file", False, missing)])

        syntax_ok, syntax_error = check_syntax(exercise_path)
        if not syntax_ok:
            return VerifyResult(exercise_path, False, syntax_error)

        test = (find_item_spec(self.root, exercise_path) or {}).get("test")
        if not test:
            return VerifyResult(exercise_path, True, "No test file found for this exercise in curriculum.yaml")

        def broken(message: str) -> TestResult:
            if self.container:
                message = (f"{message.rstrip('.')}. Is Docker running, and is the container `{self.container}` up? "
                           "Try: docker compose up -d")
            return TestResult("tests", False, message)

        try:
            output, code = run_pytest(self.root, test, container=self.container,
                                      container_root=self.container_root, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            message = f"The tests took longer than {self.timeout:g} seconds and were stopped. Is there an endless loop?"
            return VerifyResult(exercise_path, True, tests=[TestResult("tests", False, message)])
        except OSError as e:
            return VerifyResult(exercise_path, True, tests=[broken(describe_error(e))])

        tests, extra = parse_pytest_output(output)
        detail = collection_error(output)
        if not tests:
            tests = [broken(f"pytest collected no tests from {test}: {detail or f'exit code {code}'}")]
        elif code != 0 and all(t.passed for t in tests):  # it died before it ran every test
            tests.append(TestResult("tests", False, f"pytest stopped early with exit code {code}: {detail}"))
        return VerifyResult(exercise_path, True, tests=tests, extra=extra)
