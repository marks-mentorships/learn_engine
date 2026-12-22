"""What a course can plug in: notes, reset steps, extra commands, playground folders."""

import subprocess

import pytest
import typer
from typer.testing import CliRunner

import learn_engine
from learn_engine import Course, Hooks, run_command
from learn_engine.exercises import reset_all_exercises, reset_exercise, seed_exercise

SETUP_SH = """git init -q
printf 'hi\\n' > note.txt
git add note.txt
git commit -qm "Add note"
"""
SEED_ENV = {
    "GIT_AUTHOR_NAME": "Sam Lee", "GIT_AUTHOR_EMAIL": "sam@example.com",
    "GIT_COMMITTER_NAME": "Sam Lee", "GIT_COMMITTER_EMAIL": "sam@example.com",
    "GIT_AUTHOR_DATE": "2026-01-05T10:00:00+0000", "GIT_COMMITTER_DATE": "2026-01-05T10:00:00+0000",
}


def test_item_note_is_shown_under_the_file(cli, progress):
    progress("say_hello", "welcome")
    note = lambda item: f"Careful with [{item.id}]" if item.verifier == "local" else None
    assert "Careful with [say_hello]" in cli(keys="q\n", hooks=Hooks(item_note=note))


def test_a_failing_reset_step_is_reported_and_the_next_one_runs(cli, root, progress):
    progress("recap", "welcome")
    ran = []

    def docker_down(course, yes):
        run_command(["no-such-docker", "compose", "down"], cwd=course.root)

    out = cli("reset", "--yes", hooks=Hooks(reset_steps=[docker_down, lambda course, yes: ran.append(course.root)]))
    assert "`no-such-docker` was not found" in out and "Reset complete" not in out
    assert ran == [root]


def test_run_command(tmp_path):
    assert run_command(["echo", "ok"], cwd=tmp_path) == "ok\n"
    with pytest.raises(RuntimeError, match=r"`sh -c echo no >&2; exit 3` failed: no"):
        run_command(["sh", "-c", "echo no >&2; exit 3"], cwd=tmp_path)
    assert run_command(["printf", r"\377"], cwd=tmp_path) == "\ufffd"  # output that is not UTF-8
    with pytest.raises(RuntimeError, match="longer than 0.2 seconds"):
        run_command(["sleep", "5"], cwd=tmp_path, timeout=0.2)


def test_a_course_adds_its_own_commands(root):
    app = learn_engine.run(root, name="demo-learn")

    @app.command(name="catch-up")
    def catch_up(stage: int = typer.Argument(...)) -> None:
        """Rebuild everything up to the end of STAGE."""
        print(f"stage {stage}")

    assert "stage 3" in CliRunner().invoke(app, ["catch-up", "3"]).output
    assert "catch-up" in CliRunner().invoke(app, ["--help"]).output


@pytest.fixture
def playground(root):
    seed = root / "seed" / "say_hello"
    seed.mkdir(parents=True)
    (seed / "setup.sh").write_text(SETUP_SH)
    (root / "answers").mkdir()
    return Course(root, name="demo-learn", playground=True, seed_env=SEED_ENV)


def test_showing_an_exercise_builds_its_playground_once(cli, root, playground, progress):
    progress("say_hello", "welcome")
    note = root / "playground" / "say_hello" / "note.txt"
    cli(keys="q\n", playground=True, seed_env=SEED_ENV)
    assert note.read_text() == "hi\n" and not (note.parent / "setup.sh").exists()
    note.write_text("my work")
    cli(keys="q\n", playground=True, seed_env=SEED_ENV)
    assert note.read_text() == "my work"


def test_setup_builds_the_same_history_everywhere(playground, monkeypatch, tmp_path):
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n  name = Learner\n[commit]\n  gpgsign = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    seed_exercise(playground, playground.get_item("say_hello"))
    repo = playground.root / "playground" / "say_hello"
    log = subprocess.run(["git", "log", "--format=%an %h %D"], cwd=repo, capture_output=True, text=True).stdout
    assert log == "Sam Lee e533c7b HEAD -> main\n"


def test_reset_exercise_rebuilds_the_playground_and_clears_the_answer(playground):
    item = playground.get_item("say_hello")
    seed_exercise(playground, item)
    (playground.root / "playground" / "say_hello" / "note.txt").write_text("my work")
    answer = playground.root / "answers" / "say_hello.txt"
    answer.write_text("42")
    ok, message = reset_exercise(playground, item)
    assert ok and "playground/say_hello/" in message and not answer.exists()
    assert (playground.root / "playground" / "say_hello" / "note.txt").read_text() == "hi\n"


def test_reset_clears_playground_and_answers_only_in_a_playground_course(playground):
    root = playground.root
    (root / "playground").mkdir()
    (root / "playground" / "mine.txt").write_text("x")
    (root / "answers" / "old.txt").write_text("x")
    assert reset_all_exercises(Course(root, name="demo-learn")) == []
    assert (root / "playground" / "mine.txt").exists() and (root / "answers" / "old.txt").exists()
    assert reset_all_exercises(playground) == []
    assert not (root / "playground" / "mine.txt").exists() and not (root / "answers" / "old.txt").exists()
    assert (root / "playground" / "say_hello" / "note.txt").exists()


def test_a_broken_setup_script_is_reported_and_leaves_no_folder(cli, root, playground, progress):
    (root / "seed" / "say_hello" / "setup.sh").write_text("echo '[/tmp/x] broke' >&2; exit 1\n")
    progress("say_hello", "welcome")
    assert "[/tmp/x] broke" in cli(keys="q\n", playground=True)
    assert not (root / "playground" / "say_hello").exists()
    assert reset_exercise(playground, playground.get_item("say_hello"))[0] is False


def test_stopping_setup_with_ctrl_c_leaves_no_half_built_folder(playground, monkeypatch):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("learn_engine.exercises.subprocess.run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        seed_exercise(playground, playground.get_item("say_hello"))
    assert not (playground.root / "playground" / "say_hello").exists()


def test_seeding_never_leaves_the_playground_folder(playground):
    item = playground.get_item("say_hello")
    item.id = "../exercises"
    (playground.root / "seed" / "x").mkdir()
    (playground.root / "exercises" / "keep.txt").write_text("x")
    with pytest.raises(ValueError, match="outside playground"):
        seed_exercise(playground, item)
    assert (playground.root / "exercises" / "keep.txt").exists()
