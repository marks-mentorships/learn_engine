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

    monkeypatch.setattr(hub, "run_command", fake)
    return seen


def test_catalogue():
    courses = load_catalogue()
    assert len(courses) == 17 == len({c["slug"] for c in courses})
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


def test_install_private_course_without_access(tmp_path, monkeypatch, calls):
    clone = hub.run_command

    def fail_clone(args, cwd, timeout):
        clone(args, cwd, timeout)  # leaves a half-made folder
        assert os.environ["GIT_TERMINAL_PROMPT"] == "0" and os.environ["GCM_INTERACTIVE"] == "never"
        raise RuntimeError("`git clone` failed: fatal: could not read Username")

    monkeypatch.setattr(hub, "run_command", fail_clone)
    out = learn("install", "learn_cicd", "--dir", tmp_path, exit_code=1)
    assert len(calls) == 1 and not (tmp_path / "learn_cicd").exists()
    assert "could not read Username" in out and "Learn CI/CD is private" in out
    assert "https://markmentorship.com/?stuck=Access%20to%20Learn%20CI/CD.%20My%20GitHub%3A%20#note" in out
    assert "gh auth login" in out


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
    clone = hub.run_command

    def fail_sync(args, cwd, timeout):
        if args[0] == "uv":
            raise RuntimeError("`uv sync` failed: no network")
        clone(args, cwd, timeout)

    monkeypatch.setattr(hub, "run_command", fail_sync)
    out = learn("install", slug, "--dir", tmp_path, exit_code=1)
    assert "no network" in out and f"cd {tmp_path.resolve() / slug} && uv sync" in out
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
