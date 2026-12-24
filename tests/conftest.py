import os

os.environ["COLUMNS"] = "240"  # Rich reads it when the console is made; long lines must not wrap in assertions

import shutil
import webbrowser
from pathlib import Path

import pytest
from typer.testing import CliRunner

import learn_engine
from learn_engine import Course

FIXTURE = Path(__file__).parent / "fixtures" / "course"
SOLVED = 'def say():\n    return "hello"\n'


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ("COURSE_ROOT", "STATE_DIR", "OTHER_ROOT"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """URLs the code tried to open in a browser."""
    urls = []
    monkeypatch.setattr(webbrowser, "open", lambda url: urls.append(url) or True)
    return urls


@pytest.fixture
def root(tmp_path):
    """A fresh copy of the fixture course."""
    return Path(shutil.copytree(FIXTURE, tmp_path.resolve() / "course"))


@pytest.fixture
def course(root):
    return Course(root, name="demo-learn")


@pytest.fixture
def cli(root):
    """Run the course's command: cli("reset", "--yes", keys="n\\n", <settings for learn_engine.run>)."""

    def invoke(*args, keys="", exit_code=0, **settings):
        app = learn_engine.run(root, **{"name": "demo-learn", **settings})
        result = CliRunner().invoke(app, list(args), input=keys)
        assert result.exit_code == exit_code, f"{result.output}\n{result.exception!r}"
        return result.output

    return invoke


@pytest.fixture
def progress(root):
    """Write progress.txt the way a learner's older engine did."""

    def write(current, *entries):
        lines = ["DON'T EDIT THIS FILE!\n", current, *entries]
        (root / "progress.txt").write_text("\n".join(lines) + "\n")

    return write
