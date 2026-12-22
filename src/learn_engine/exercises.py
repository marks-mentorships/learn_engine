"""Put exercises back to their starting files, and build playground folders from seeds."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from learn_engine.commands import describe_error
from learn_engine.course import Course
from learn_engine.curriculum import CurriculumItem

SETUP_TIMEOUT = 60  # seconds

# Hides the learner's own git config, so a setup.sh builds the same history on every machine.
# A course adds its author names and dates through `seed_env`.
BASE_SEED_ENV = {
    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "init.defaultBranch", "GIT_CONFIG_VALUE_0": "main",
    "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C",
    "GIT_DEFAULT_HASH": "sha1",  # git 3.0 may default to sha256
}


def seed_exercise(course: Course, item: CurriculumItem, force: bool = True) -> bool:
    """Copy seed/<id>/ into playground/<id>/ and run its setup.sh. Returns True if a seed exists.

    Only ever writes inside playground/ (and deletes answers/<id>.txt when forced).
    Raises RuntimeError or OSError when the folder could not be built.
    """
    playground = course.root / "playground"
    src = course.root / "seed" / item.id
    dst = (playground / item.id).resolve()
    if not course.playground or item.type != "exercise" or not src.is_dir():
        return False
    if not dst.is_relative_to(playground.resolve()) or dst == playground.resolve():
        raise ValueError(f"refusing to seed outside playground/: {dst}")
    if dst.exists() and not force:
        return True
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    if (dst / "setup.sh").is_file():
        _run_setup(dst, course.seed_env)
    if force:
        (course.root / "answers" / f"{item.id}.txt").unlink(missing_ok=True)
    return True


def _run_setup(dst: Path, seed_env) -> None:
    """Run playground/<id>/setup.sh, then delete it.

    A committed seed cannot hold a nested .git, so each script makes its repo at seed time.
    HOME is a temp folder, so the learner's hooks, signing or editor never run here.
    On failure the half-built folder is removed so the next run seeds again.
    """
    with tempfile.TemporaryDirectory() as home:
        env = {**os.environ, **BASE_SEED_ENV, **seed_env, "HOME": home}
        for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            env.pop(var, None)
        try:
            done = subprocess.run(["bash", "setup.sh"], cwd=dst, env=env, capture_output=True,
                                  text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=SETUP_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as e:
            shutil.rmtree(dst, ignore_errors=True)
            raise RuntimeError(f"could not set up {dst.name}: {describe_error(e)}") from e
        except KeyboardInterrupt:  # Ctrl-C: a half-built folder would count as ready next time
            shutil.rmtree(dst, ignore_errors=True)
            raise
    if done.returncode != 0:
        shutil.rmtree(dst, ignore_errors=True)
        raise RuntimeError(f"setting up {dst.name} failed (is git installed?):\n{done.stderr.strip()}")
    (dst / "setup.sh").unlink()


def reset_exercise(course: Course, item: CurriculumItem) -> tuple[bool, str]:
    """Restore the exercise file from its original and rebuild its playground folder."""
    if item.type != "exercise":
        return False, f"'{item.id}' is a lesson, nothing to reset."
    try:
        restored = []
        if seed_exercise(course, item):
            restored.append(f"playground/{item.id}/")
        if item.original:
            src = course.root / item.original
            if not src.exists():
                return False, f"Original file not found: {src}"
            dst = course.root / item.exercise
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            restored.append(item.exercise)
    except (RuntimeError, OSError) as e:
        return False, str(e)
    if restored:
        return True, f"'{item.id}' reset. Fresh again: {', '.join(restored)}."
    if course.playground:
        return True, f"'{item.id}' has no playground folder, so there is nothing to reset."
    return False, f"No original defined for '{item.id}' in curriculum.yaml."


def reset_all_exercises(course: Course) -> list[str]:
    """Restore every exercise. In a playground course, also delete the learner's answers. Returns errors."""
    if course.playground:
        shutil.rmtree(course.root / "playground", ignore_errors=True)
        for answer in (course.root / "answers").glob("*.txt"):
            answer.unlink()
    errors = []
    for item in course.items:
        if item.type == "exercise" and (item.original or course.playground):
            ok, message = reset_exercise(course, item)
            if not ok:
                errors.append(message)
    return errors
