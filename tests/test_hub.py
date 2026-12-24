import shutil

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
def calls(tmp_path, monkeypatch):
    """Stand-ins for git and uv on the PATH: a clone makes the folder, nothing touches the network.

    Returns a function that gives the commands that ran.
    """
    log = tmp_path / "calls.log"
    monkeypatch.setenv("CALLS", str(log))
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    monkeypatch.setenv("VIRTUAL_ENV", "/another/course/.venv")
    stand_in(tmp_path, "git", 'mkdir "$4"; echo "Receiving objects: 100%" >&2')
    stand_in(tmp_path, "uv", 'echo "in $PWD, VIRTUAL_ENV=$VIRTUAL_ENV" >> "$CALLS"')
    return lambda: log.read_text().splitlines() if log.exists() else []


def stand_in(tmp_path, name, script):
    path = tmp_path / "bin" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(f'#!/bin/sh\necho "{name} $*" >> "$CALLS"\n{script}\n')
    path.chmod(0o755)


def test_catalogue():
    courses = load_catalogue()
    # the order of marklearndata.com/courses/: the finish screen names the course after this one
    assert " ".join(c["slug"].removeprefix("learn_") for c in courses) == (
        "terminal git_github sql python docker dbt snowflake ingestion data_modeling dashboards "
        "airflow spark streaming terraform cicd ai_agents capstone")
    private = {c["slug"] for c in courses if c["visibility"] == "private"}
    assert private == {"learn_" + name for name in PRIVATE}
    assert all(("url" in c) == (c["slug"] not in private) for c in courses)
    assert next(c["command"] for c in courses if c["slug"] == "learn_data_modeling") == "modeling-learn"
    out = learn("list")
    assert "learn_cicd" in out and "github.com/marks-mentorships/learn_dbt" not in out


@pytest.mark.parametrize("slug, command", [("learn_sql", "sql-learn"), ("learn_dbt", "dbt-learn")])
def test_install(tmp_path, calls, slug, command):
    target = tmp_path.resolve() / slug
    out = learn("install", slug, "--dir", tmp_path)
    assert calls() == [f"git clone --progress https://github.com/marks-mentorships/{slug} {target}",
                       "uv sync", f"in {target}, VIRTUAL_ENV="]  # uv would warn about another course's environment
    assert "Receiving objects: 100%" in out and f"cd {target} && uv run {command}" in out
    assert "is private" not in out


def test_install_refuses_an_unknown_course(tmp_path, calls):
    assert "No course called" in learn("install", "nope", "--dir", tmp_path, exit_code=1)
    assert not calls()


ASK = "https://markmentorship.com/?stuck=Access%20to%20Learn%20CI/CD.%20My%20GitHub%3A%20#note"
SIGN_IN = "  gh auth login\n  gh auth setup-git\n"  # the first alone does not help those who pick SSH
NETWORK, INVITED = "Check your internet connection", "orgs/marks-mentorships/invitation"
PRIVATE_COURSE = "Learn CI/CD is private"


@pytest.mark.parametrize("slug, reason, shown", [
    ("learn_cicd", "repository 'https://github.com/x/' not found", {PRIVATE_COURSE, INVITED, ASK}),
    ("learn_cicd", "unable to access 'https://github.com/x/': The requested URL returned error: 403",
     {PRIVATE_COURSE, INVITED, ASK}),
    ("learn_cicd", "could not read Username for 'https://github.com': terminal prompts disabled",
     {PRIVATE_COURSE, SIGN_IN}),
    ("learn_cicd", "Authentication failed for 'https://github.com/x/'", {PRIVATE_COURSE, SIGN_IN}),
    ("learn_cicd", "unable to access 'https://github.com/x/': Could not resolve host: github.com", {NETWORK}),
    ("learn_cicd", "unable to access 'https://github.com/x/': The requested URL returned error: 503", {NETWORK}),
    ("learn_sql", "unable to access 'https://github.com/x/': Failed to connect to github.com port 443", {NETWORK}),
    ("learn_sql", "early EOF", {NETWORK}),
    ("learn_cicd", "could not create work tree dir 'x': Permission denied", set()),
])
def test_install_says_what_to_do_when_the_clone_fails(tmp_path, calls, slug, reason, shown):
    stand_in(tmp_path, "git", f"""mkdir "$4"
echo "$LC_ALL $GIT_TERMINAL_PROMPT $GCM_INTERACTIVE" >> "$CALLS"
echo "fatal: {reason}" >&2
exit 128""")
    out = learn("install", slug, "--dir", tmp_path, exit_code=1)
    assert calls()[1:] == ["C 0 never"]  # git's English, no password question, no login window, and no uv
    assert reason in out and not (tmp_path / slug).exists()  # a half-made folder would block the next try
    assert {a for a in (PRIVATE_COURSE, INVITED, ASK, SIGN_IN, NETWORK) if a in out} == shown


def test_install_without_git(tmp_path, calls, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    out = learn("install", "learn_cicd", "--dir", tmp_path, exit_code=1)
    assert "xcode-select --install" in out and "sudo apt install git" in out and "is private" not in out


def test_install_leaves_an_existing_folder_alone(tmp_path, calls):
    target = tmp_path.resolve() / "learn_sql"
    target.mkdir()
    out = learn("install", "learn_sql", "--dir", tmp_path, exit_code=1)
    assert "already exists" in out and f"cd {target} && uv run sql-learn" in out
    assert not calls()


@pytest.mark.parametrize("uv", ["exit 2", None])  # uv fails and says why, or is not there
def test_install_says_how_to_finish_when_uv_fails(tmp_path, calls, uv):
    if uv:
        stand_in(tmp_path, "uv", "echo 'error: no space left' >&2; " + uv)
    else:
        (tmp_path / "bin" / "uv").unlink()
    out = learn("install", "learn_dbt", "--dir", tmp_path, exit_code=1)
    assert "not installed" in out and f"cd {tmp_path.resolve() / 'learn_dbt'} && uv sync" in out
    assert (tmp_path / "learn_dbt").is_dir() and "is private" not in out
    assert uv or "`uv` was not found" in out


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
