import os
import shutil
import subprocess

import pytest
from typer.testing import CliRunner

from learn_engine import hub
from learn_engine.__main__ import app
from learn_engine.catalogue import load_catalogue


PRIVATE = ("dbt", "airflow", "spark", "snowflake", "streaming", "terraform", "cicd", "ai_agents", "capstone")


def learn(*args, exit_code=0):
    result = CliRunner().invoke(app, [str(a) for a in args])
    assert result.exit_code == exit_code, f"{result.output}\n{result.exception!r}"
    return result.output


@pytest.fixture
def calls(monkeypatch):
    """Stands in for git and uv: a clone makes the folder, nothing touches the network."""
    seen = []
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")  # install sets both: monkeypatch puts them back
    monkeypatch.setenv("GCM_INTERACTIVE", "auto")

    def fake(args, cwd, timeout):
        seen.append((args, cwd))
        if args[:2] == ["git", "clone"]:
            (cwd / args[3].rsplit("/", 1)[1]).mkdir()

    def fake_run(args, cwd, timeout):  # uv sync runs with its output on the screen, not through run_command
        seen.append((args, cwd))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(hub, "run_command", fake)
    monkeypatch.setattr(hub.subprocess, "run", fake_run)
    return seen


def test_catalogue():
    courses = load_catalogue()
    assert len(courses) == 17 == len({c["slug"] for c in courses})
    # the order of the site's course list: a finished course names the next one
    assert [c["slug"] for c in courses][:4] == ["learn_terminal", "learn_git_github", "learn_sql", "learn_python"]
    assert courses[-1]["slug"] == "learn_capstone"
    private = {c["slug"] for c in courses if c["visibility"] == "private"}
    assert private == {"learn_" + name for name in PRIVATE}
    assert all(("url" in c) == (c["slug"] not in private) for c in courses)
    assert next(c["command"] for c in courses if c["slug"] == "learn_data_modeling") == "modeling-learn"
    out = learn("list")
    assert "learn_cicd" in out and "github.com/marks-mentorships/learn_dbt" not in out


def test_install(tmp_path, calls):
    target = tmp_path.resolve() / "learn_sql"
    out = learn("install", "learn_sql", "--dir", tmp_path)
    assert calls == [
        (["git", "clone", "https://github.com/marks-mentorships/learn_sql", str(target)], target.parent),
        (["uv", "sync"], target),
    ]
    assert "uv run sql-learn" in out


def test_install_refuses_an_unknown_course(tmp_path, calls):
    assert "No course called" in learn("install", "nope", "--dir", tmp_path, exit_code=1)
    assert not calls


def test_install_private_course_with_access(tmp_path, calls):
    slug, target = "learn_dbt", tmp_path.resolve() / "learn_dbt"
    out = learn("install", slug, "--dir", tmp_path)
    assert calls == [
        (["git", "clone", f"https://github.com/marks-mentorships/{slug}", str(target)], target.parent),
        (["uv", "sync"], target),
    ]
    assert "uv run dbt-learn" in out and "Ask Mark" not in out


ASK = "https://markmentorship.com/?stuck=Access%20to%20Learn%20CI/CD.%20My%20GitHub%3A%20#note"


@pytest.mark.parametrize("slug, reason, advice, not_shown", [
    ("learn_cicd", "fatal: repository 'https://github.com/marks-mentorships/learn_cicd/' not found",
     "orgs/marks-mentorships/invitation", "gh auth login"),
    ("learn_cicd", "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
     "Run `gh auth login`", "Ask Mark"),
    ("learn_cicd", "fatal: Authentication failed for 'https://github.com/marks-mentorships/learn_cicd/'",
     "Run `gh auth login`", "is private"),
    ("learn_cicd", "fatal: unable to access 'https://github.com/x/': Could not resolve host: github.com",
     "Check your internet connection", "is private"),
    ("learn_sql", "fatal: unable to access 'https://github.com/x/': Could not resolve host: github.com",
     "Check your internet connection", "was cloned"),
    ("learn_sql", "fatal: destination path is not empty", "destination path", "is private"),
])
def test_install_says_what_to_do_when_the_clone_fails(tmp_path, monkeypatch, calls, slug, reason, advice, not_shown):
    clone = hub.run_command

    def fail_clone(args, cwd, timeout):
        clone(args, cwd, timeout)  # leaves a half-made folder
        assert os.environ["GIT_TERMINAL_PROMPT"] == "0" and os.environ["GCM_INTERACTIVE"] == "never"
        raise RuntimeError(f"`git clone` failed: {reason}")

    monkeypatch.setattr(hub, "run_command", fail_clone)
    out = learn("install", slug, "--dir", tmp_path, exit_code=1)
    assert len(calls) == 1 and not (tmp_path / slug).exists()
    assert reason in out and advice in out and not_shown not in out
    assert (ASK in out) == ("not found" in reason)


@pytest.mark.parametrize("error, cause", [
    (FileNotFoundError(2, "No such file or directory", "git"), "`git` was not found"),
    (subprocess.TimeoutExpired(["git", "clone"], 600), "took longer than 600 seconds"),
])
def test_install_private_course_when_git_did_not_run(tmp_path, monkeypatch, error, cause):
    """A missing git or a clone that timed out is not about access: the cause is shown, the ask text is not."""
    def no_git(args, cwd, **kwargs):
        (tmp_path / "learn_cicd").mkdir()  # a clone that was stopped leaves a half-made folder
        raise error

    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    monkeypatch.setenv("GCM_INTERACTIVE", "auto")
    monkeypatch.setattr(subprocess, "run", no_git)  # under the real run_command, which chains the cause
    out = learn("install", "learn_cicd", "--dir", tmp_path, exit_code=1)
    assert cause in out and "private" not in out and "Ask Mark" not in out and "was cloned" not in out
    assert not (tmp_path / "learn_cicd").exists()


def test_install_leaves_an_existing_folder_alone(tmp_path, calls):
    (tmp_path / "learn_sql").mkdir()
    assert "already exists" in learn("install", "learn_sql", "--dir", tmp_path, exit_code=1)
    assert not calls


@pytest.mark.parametrize("slug", ["learn_sql", "learn_dbt"])  # a private course keeps its clone too
def test_install_says_how_to_finish_when_uv_fails(tmp_path, monkeypatch, calls, slug):
    def fail_sync(args, cwd, timeout, **captured):
        assert args == ["uv", "sync"] and not captured  # uv's progress and its reason go straight to the screen
        return subprocess.CompletedProcess(args, 2)

    monkeypatch.setattr(hub.subprocess, "run", fail_sync)
    out = learn("install", slug, "--dir", tmp_path, exit_code=1)
    assert "`uv sync` failed" in out and f"cd {tmp_path.resolve() / slug} && uv sync" in out
    assert (tmp_path / slug).is_dir() and "Ask Mark" not in out


def test_status(tmp_path, root, monkeypatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path / "elsewhere"))  # must not apply to every course
    home = tmp_path / "home"
    shutil.copytree(root, home / "learn_a")
    shutil.copytree(root, home / "learn_b")
    (home / "broken").mkdir()
    (home / "broken" / "curriculum.yaml").write_text("stages: [")
    first = hub.load_curriculum(home / "learn_b")[0].id
    (home / "learn_b" / ".spark-learn").mkdir()
    (home / "learn_b" / ".spark-learn" / "progress.txt").write_text(f"x\n{first}\nskipped:{first}\n")
    total = len(hub.load_curriculum(home / "learn_a"))
    (home / "locked").mkdir(mode=0)
    try:
        out = learn("status", "--dir", home)
    finally:
        (home / "locked").chmod(0o700)
    assert f"learn_a: 0/{total} done" in out
    assert f"learn_b: 1/{total} done (1 skipped)" in out
    assert "broken: could not read this course" in out
