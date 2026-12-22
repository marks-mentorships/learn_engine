"""Walk the whole course with the real CLI: every solution passes, every untouched scaffold fails.

The solution for exercises/<path> is solutions/<path>. It all runs in a temporary copy of the course.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from learn_engine import Course

ROOT = Path(__file__).resolve().parent.parent


def verify(course: Path, item_id: str) -> str:
    (course / "progress.txt").write_text(f"{item_id}\n", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(course), "PYTHONDONTWRITEBYTECODE": "1", "COLUMNS": "200"}
    env.pop("STATE_DIR", None)
    env.pop("COURSE_ROOT", None)
    done = subprocess.run([sys.executable, "-m", "cli.main", "verify"], cwd=course, env=env,
                          capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def test_every_exercise(tmp_path):
    course = tmp_path / "course"
    shutil.copytree(ROOT, course, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "progress.txt"))
    exercises = [i for i in Course(ROOT, name="smoke").items if i.type == "exercise" and i.has_verifier]
    assert exercises, "curriculum.yaml has no exercise with a verifier"
    for item in exercises:
        solution = course / "solutions" / Path(item.exercise).relative_to("exercises")
        if item.original:
            assert (ROOT / item.original).read_bytes() == (ROOT / item.exercise).read_bytes(), \
                f"{item.id}: exercise and original differ"

        before = verify(course, item.id)
        assert "FAIL" in before and "Exercise passed" not in before, f"{item.id}: scaffold must fail\n{before}"

        shutil.copyfile(solution, course / item.exercise)
        after = verify(course, item.id)
        assert "Exercise passed" in after, f"{item.id}: solution must pass\n{after}"
