"""LocalVerifier: syntax check, pytest run, result parsing, and every way a run can break."""

import subprocess
import textwrap

import pytest
from conftest import SOLVED

from learn_engine import LocalVerifier
from learn_engine.verifiers import local


@pytest.fixture
def check(root):
    """Verify exercises/say_hello.py after replacing the exercise or its test file."""

    def run(exercise=SOLVED, test=None, **settings):
        path = root / "exercises" / "say_hello.py"
        if exercise is not None:
            path.write_text(exercise)
        if test is not None:
            (root / "tests" / "test_say_hello.py").write_text(textwrap.dedent(test))
        return LocalVerifier(root, **settings).verify(str(path))

    return run


def by_name(result):
    return {t.name: t for t in result.tests}


def test_solved_exercise_passes(check):
    result = check()
    assert result.passed and len(result.tests) == 2, result.tests


def test_failed_test_carries_its_error_line(check):
    result = check(exercise=None)
    tests = by_name(result)
    assert not result.passed
    assert "NotImplementedError: write say" in tests["test_say_returns_hello"].message
    assert tests["test_passes"].passed and not tests["test_passes"].message


def test_assertion_and_pytest_fail_messages_are_kept(check):
    tests = by_name(check(test='''
    import pytest


    def test_asserts():
        assert 1 == 2, "Return the cleaned text."


    def test_calls_fail():
        pytest.fail("still raises NotImplementedError")
    '''))
    assert "Return the cleaned text." in tests["test_asserts"].message
    assert tests["test_calls_fail"].message == "still raises NotImplementedError"


def test_printed_output_lines_are_shown(check):
    assert check(test='def test_x():\n    print("OUTPUT: 3 rows")\n').extra == "3 rows"


@pytest.mark.parametrize("printed", [
    'print("loading", end="")',        # the status lands right behind the text
    'print("a::b\\nstatus: FAILED")',  # looks like a test id and a status, but the test printed it
    'print("=== done in 2.5s ===")',
    'import sys; print("job state: FAILED", file=sys.stderr)',  # stderr comes after the whole report
])
def test_what_a_test_prints_does_not_change_its_result(check, printed):
    result = check(test=f"def test_x():\n    {printed}\n")
    assert result.passed and [t.name for t in result.tests] == ["test_x"], result.tests
    result = check(test=f"def test_x():\n    {printed}\n    assert 1 == 2, 'not yet'\n")
    assert [(t.name, t.passed) for t in result.tests] == [("test_x", False)] and "not yet" in result.tests[0].message


def test_import_error_names_the_cause(check):
    result = check(test="import module_that_does_not_exist\n\n\ndef test_x():\n    assert True\n")
    assert not result.passed and len(result.tests) == 1
    assert "module_that_does_not_exist" in result.tests[0].message


def test_missing_test_file_names_the_cause(check, root):
    (root / "tests" / "test_say_hello.py").unlink()
    result = check()
    assert not result.passed
    assert "file or directory not found" in result.tests[0].message
    assert "test_say_hello.py" in result.tests[0].message


def test_file_without_tests_names_the_cause(check):
    result = check(test="x = 1\n")
    assert not result.passed and "no tests ran" in result.tests[0].message


def test_fixture_error_names_the_cause(check):
    result = check(test='''
    import pytest


    @pytest.fixture
    def db():
        raise RuntimeError("no database")


    def test_x(db):
        pass
    ''')
    assert not result.passed and "no database" in result.tests[0].message


def test_a_run_that_dies_halfway_does_not_pass(check):
    result = check(test='''
    import os


    def test_a():
        pass


    def test_b():
        os._exit(3)
    ''')
    assert not result.passed
    assert "exit code 3" in result.tests[-1].message


def test_no_test_in_the_curriculum_is_a_failure_with_a_reason(root):
    result = LocalVerifier(root).verify(str(root / "exercises" / "unlisted.py"))
    assert not result.passed
    (root / "exercises" / "unlisted.py").write_text("x = 1\n")
    result = LocalVerifier(root).verify(str(root / "exercises" / "unlisted.py"))
    assert not result.passed and "No test file found" in result.syntax_error


def test_endless_loop_is_stopped(check):
    result = check(test="def test_x():\n    while True:\n        pass\n", timeout=2)
    assert not result.passed and "longer than 2 seconds" in result.tests[0].message


def test_docker_missing_is_a_failed_check(check, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    result = check(container="box")
    assert not result.passed and "`docker` was not found" in result.tests[0].message


@pytest.fixture
def fake_docker(monkeypatch):
    """Replace subprocess.run; returns the list of commands and lets a test set the reply."""
    calls = []

    def install(stdout="", stderr="", code=0):
        def run(args, **kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args, code, stdout, stderr)

        monkeypatch.setattr(local.subprocess, "run", run)
        return calls

    return install


def test_docker_not_running_names_the_cause(check, fake_docker):
    fake_docker(stderr="Cannot connect to the Docker daemon at unix:///x.sock. Is the docker daemon running?", code=1)
    result = check(container="box")
    assert not result.passed
    assert "Cannot connect to the Docker daemon" in result.tests[0].message and "`box`" in result.tests[0].message


def test_container_runs_pytest_inside_docker(check, fake_docker):
    calls = fake_docker(stdout="tests/test_say_hello.py::test_a PASSED")
    assert check(container="box").passed
    assert calls == [["docker", "exec", "-w", "/workspace", "-e", "PYTHONPATH=/workspace", "box", "python3", "-m",
                      "pytest", "/workspace/tests/test_say_hello.py", "-v", "--tb=short", "--no-header", "--capture=no"]]


def test_run_pytest_takes_a_base_environment(root):
    (root / "tests" / "test_env.py").write_text(
        "import os\n\n\ndef test_x():\n    assert 'SECRET' not in os.environ and os.environ['KEEP'] == '1'\n")
    output, code = local.run_pytest(root, "tests/test_env.py", env={"KEEP": "1"})
    assert code == 0, output


def test_parse_maps_messages_by_test_name():
    output = textwrap.dedent('''
        tests/test_demo.py::test_a FAILED
        tests/test_demo.py::test_b[1] FAILED
        tests/test_demo.py::test_c PASSED

        =================================== FAILURES ===================================
        ____________________________________ test_a ____________________________________
        tests/test_demo.py:3: in test_a
            assert 1 == 2
        E   assert 1 == 2
        __________________________________ test_b[1] ___________________________________
        tests/test_demo.py:6: in test_b
            boom()
        E   ValueError: bad value
        E   second line
        =========================== short test summary info ============================
        FAILED tests/test_demo.py::test_a - assert 1 == 2
    ''')
    tests, _ = local.parse_pytest_output(output)
    assert [(t.name, t.passed, t.message) for t in tests] == [
        ("test_a", False, "assert 1 == 2"),
        ("test_b[1]", False, "ValueError: bad value"),
        ("test_c", True, ""),
    ]


def test_syntax_error_names_the_line(check):
    result = check(exercise="x = 1\ndef (:\n")
    assert not result.syntax_ok and "line 2" in result.syntax_error


def test_unreadable_exercise_fails_instead_of_raising(check, root):
    (root / "exercises" / "say_hello.py").write_bytes(b"\xff\xfe\x00bad bytes")
    result = check(exercise=None)
    assert not result.syntax_ok and "Could not read" in result.syntax_error


def test_missing_exercise_fails_instead_of_raising(check, root):
    (root / "exercises" / "say_hello.py").unlink()
    result = check(exercise=None)
    assert not result.passed and result.syntax_ok
    assert "Press x to restore it" in result.failed_tests[0].message


@pytest.mark.parametrize("error", [FileNotFoundError(2, "No such file", "docker"), None])
def test_container_failure_says_to_start_it(tmp_path, monkeypatch, error):
    def run(*args, **kwargs):
        if error:
            raise error
        return subprocess.CompletedProcess(args, 1, "Error: No such container: box", "")

    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "curriculum.yaml").write_text("stages: [{items: [{exercise: a.py, test: t.py}]}]\n")
    monkeypatch.setattr(subprocess, "run", run)
    message = LocalVerifier(tmp_path, container="box").verify(str(tmp_path / "a.py")).failed_tests[0].message
    assert ". Is Docker running" in message and message.endswith("Try: docker compose up -d")
