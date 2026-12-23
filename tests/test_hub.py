import shutil

import pytest
from typer.testing import CliRunner

from learn_engine import hub
from learn_engine.__main__ import app
from learn_engine.catalogue import load_catalogue


def learn(*args, exit_code=0):
    result = CliRunner().invoke(app, [str(a) for a in args])
    assert result.exit_code == exit_code, f"{result.output}\n{result.exception!r}"
    return result.output


@pytest.fixture
def calls(monkeypatch):
    """Stands in for git and uv: a clone makes the folder, nothing touches the network."""
    seen = []
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")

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
    assert private == {"learn_dbt", "learn_airflow", "learn_spark"}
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


@pytest.mark.parametrize("slug, message", [("learn_dbt", "ask Mark for access"), ("nope", "No course called")])
def test_install_refuses(tmp_path, calls, slug, message):
    assert message in learn("install", slug, "--dir", tmp_path, exit_code=1)
    assert not calls


def test_install_leaves_an_existing_folder_alone(tmp_path, calls):
    (tmp_path / "learn_sql").mkdir()
    assert "already exists" in learn("install", "learn_sql", "--dir", tmp_path, exit_code=1)
    assert not calls


def test_install_says_how_to_finish_when_uv_fails(tmp_path, monkeypatch, calls):
    clone = hub.run_command

    def fail_sync(args, cwd, timeout):
        if args[0] == "uv":
            raise RuntimeError("`uv sync` failed: no network")
        clone(args, cwd, timeout)

    monkeypatch.setattr(hub, "run_command", fail_sync)
    out = learn("install", "learn_sql", "--dir", tmp_path, exit_code=1)
    assert "no network" in out and "uv sync" in out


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
