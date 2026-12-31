import os
import shutil
import subprocess
from pathlib import Path

import pytest

from learn_engine.scaffold import new_course

ENGINE = Path(__file__).resolve().parent.parent
GIT_DEPENDENCY = "learn-engine @ git+https://github.com/marks-mentorships/learn_engine@v0.1.3"
ARGS = {"name": "Learn X", "slug": "x", "command": "x-learn"}


def files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("bad", [{"slug": "Bad Slug"}, {"command": "../x"}, {"name": 'a "b"'}])
def test_refuses_a_bad_value(tmp_path, bad):
    with pytest.raises(ValueError):
        new_course(tmp_path / "c", **{**ARGS, **bad})
    assert not (tmp_path / "c").exists()


def test_refuses_a_folder_with_files(tmp_path):
    (tmp_path / "keep.txt").write_text("mine")
    with pytest.raises(ValueError):
        new_course(tmp_path, **ARGS)
    assert files(tmp_path) == {"keep.txt"}


@pytest.mark.skipif(not shutil.which("uv"), reason="needs uv")
def test_new_course_installs_and_passes_ci(tmp_path):
    course = new_course(tmp_path / "course", **ARGS)
    created = files(course)
    assert {".gitignore", ".github/workflows/ci.yml", ".agents/skills/tutor/SKILL.md", ".claude/skills/tutor/SKILL.md"} <= created
    for path in created:
        text = (course / path).read_text()
        assert not any(left in text for left in ("COURSE_NAME", "__COMMAND__", "__REPO__")), path

    # The v0.1.0 tag may not exist yet: install the engine from this checkout instead.
    pyproject = course / "pyproject.toml"
    assert f'"{GIT_DEPENDENCY}"' in pyproject.read_text()
    pyproject.write_text(pyproject.read_text().replace(GIT_DEPENDENCY, f"learn-engine @ {ENGINE.as_uri()}"))
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH", "STATE_DIR", "COURSE_ROOT")}

    def run(*args: str) -> None:
        done = subprocess.run(["uv", *args], cwd=course, env=env, capture_output=True, text=True, timeout=600)
        assert done.returncode == 0, done.stdout + done.stderr

    # uv caches local builds by pyproject.toml only, so force a rebuild from the current source.
    run("sync", "--refresh-package", "learn-engine", "--reinstall-package", "learn-engine")
    # The shipped lesson page matches its source, and the build script works in a new course.
    page = course / "lessons/stage0/welcome.html"
    shipped = page.read_text()
    run("run", "python", "build_lessons.py")
    assert page.read_text() == shipped
    run("run", "pytest", "-q", "tests")
    run("run", "python", "-m", "learn_engine", "lint", ".")
    # The installed (non-editable) engine must carry the whole template.
    second = tmp_path / "second"
    run("run", "python", "-m", "learn_engine", "new-course", str(second),
        "--name", "Learn X", "--slug", "x", "--command", "x-learn")
    assert files(second) == created
