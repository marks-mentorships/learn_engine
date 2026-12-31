# learn_engine

The shared runner behind the marks-mentorships terminal courses. It shows lessons, checks exercises, asks quizzes and saves progress. A course repo holds only its content, its own verifiers and a short `cli/main.py`.

Words used here are defined in [GLOSSARY.md](GLOSSARY.md). Why it is a git dependency: [docs/adr/0001](docs/adr/0001-shared-engine-as-git-dependency.md).

## Use it in a course

`pyproject.toml`:

```toml
dependencies = [
    "learn-engine @ git+https://github.com/marks-mentorships/learn_engine@v0.1.3",
]

[project.scripts]
demo-learn = "cli.main:app"
```

`cli/main.py`, complete, for an invented course that uses every kind of setting. Keep only what your course needs:

```python
"""demo-learn: an invented course."""

import shutil
from pathlib import Path

import typer
from learn_engine import Course, Hooks, run, run_command
from verifier.shell import ShellVerifier

ROOT = Path(__file__).resolve().parent.parent


def clear_downloads(course: Course, yes: bool) -> None:
    shutil.rmtree(course.root / "downloads", ignore_errors=True)


def stop_containers(course: Course, yes: bool) -> None:
    run_command(["docker", "compose", "down", "-v"], cwd=course.root)


app = run(
    ROOT,
    name="demo-learn",
    verifiers={"shell": ShellVerifier},
    hooks=Hooks(reset_steps=[clear_downloads, stop_containers]),
    reset_warning="It also deletes downloads/ and stops the course containers.",
    skip_note="Later exercises may need the files this one creates.",
    cover="docs/images/hero.png",
    playground=True,
    workspace_state_dir=".course",
)


@app.command()
def setup() -> None:
    """Start the course containers."""
    try:
        run_command(["docker", "compose", "up", "-d"], cwd=ROOT)
    except RuntimeError as e:
        typer.echo(e)
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
```

`run()` returns the Typer app and does not start it. Add course commands such as `setup` or `catch-up` with `@app.command()`.

## `run()` settings

| Setting | What it does |
| --- | --- |
| `course_root` | The repo folder. It holds `curriculum.yaml` and, by default, `progress.txt`. |
| `name` | The command name, shown in titles and messages. Use the real console-script name. |
| `verifiers` | Maps a `verifier:` value in `curriculum.yaml` to a class, or to any function without arguments that returns a verifier. `local` and `file` are built in and can be replaced. |
| `hooks` | A `Hooks` object, see below. |
| `skip_note` | Shown when a learner skips an exercise: what later items need from it. |
| `reset_warning` | Shown before `reset` asks for confirmation: what the reset steps delete. |
| `cover` | Path of the image at the top of the curriculum page. |
| `playground` | Turns on playground folders, see below. |
| `seed_env` | Extra environment variables for `setup.sh`, such as git author names and dates. |
| `root_env` | The environment variable that moves the content root, for a course mounted in a container. Default `COURSE_ROOT`. Progress stays with `course_root`. |
| `workspace_state_dir` | When `/workspace` exists (inside a container), keep `progress.txt` in this folder under it. |

The `STATE_DIR` environment variable overrides where `progress.txt` lives.

## Hooks

- `item_note(item) -> str | None`: one extra line under an exercise's file name, for example a warning.
- `reset_steps: [step(course, yes), ...]`: run in order by `reset`, after progress and exercise files are restored. `yes` is true when the learner passed `--yes`; when it is false, a step may ask its own question. A step that raises has its error printed, and the next step still runs. `run_command(args, cwd, timeout=300)` runs a program and raises `RuntimeError` with a plain message when it is missing, fails or takes too long.

## Verifiers

```python
from learn_engine import BaseVerifier, TestResult, VerifyResult, find_item_spec


class MyVerifier(BaseVerifier):
    def verify(self, exercise_path: str) -> VerifyResult:
        checks = find_item_spec(ROOT, exercise_path)["my_checks"]
        return VerifyResult(exercise_path, syntax_ok=True, tests=[TestResult("a check", passed=True)])
```

- A result without tests does not pass. Put the reason in `syntax_error`.
- A verifier that raises becomes one failed check. The learner never sees a traceback.
- `LocalVerifier(root, container=None, container_root="/workspace", timeout=300)` checks syntax and runs the item's `test:` file with pytest. With `container` it runs through `docker exec`: `verifiers={"local": lambda: LocalVerifier(ROOT, container="my-box")}`.
- `FileVerifier(root)` checks the item's `file_checks:` (`path`, `min_bytes`).
- `learn_engine.verifiers.local` also exports `check_syntax`, `run_pytest`, `parse_pytest_output`, `collection_error` and `shorten` for verifiers that run a pytest file as one part of a bigger check.

## curriculum.yaml

```yaml
stages:
  - id: stage_0
    title: "Stage 0 — Setup"
    items:
      - id: welcome            # never rename an id without a reason: progress.txt stores it
        title: "Welcome"
        type: lesson
        file: lessons/stage0/welcome.html
      - id: first_file
        title: "Your first file"
        type: exercise
        lesson: lessons/stage0/welcome.html
        exercise: exercises/stage0/first_file.py
        original: originals/stage0/first_file.py   # what reset restores
        test: tests/stage0/test_first_file.py      # for the local verifier
        hints: hints/stage0/first_file.md          # sections named "## Hint 1", "## Hint 2", ...
        quiz: quiz/stage0.yaml
        verifier: local
        platform: mac                              # optional: mac or wsl
```

Paths are free, so lessons can sit in one flat folder or in `stageN/` folders.

**Keys.** `e` opens the item's `exercise:` file: an `.html` page in the browser, any other file in VS Code when `code` is on the PATH. It always prints the path. `w` checks that file each time the learner saves it, until `w` or Ctrl-C; an `.html` exercise is a page to read, so `w` is not offered there. `h` shows one hint per press, in order, so the answer belongs in the last hint. `g` goes to the next unfinished item, `g 12` to item 12.

**Quizzes.** A stage ends with the quiz files its items name. A file that several items name is asked once. A learner who goes back and passes the end of a stage again is not asked again. `<name>-learn quiz` asks the quizzes of all stages, and `--stage 2` only those of one stage, counted from 0. Options are shuffled when shown, always in the same order for one question id; True and False keep their order. In an explanation, write "option b" for the option with key `b`: the engine changes it to the letter the learner saw. Do not write "the first option", "all of the above", or "option a" where "a" is only the article.

**Playground folders.** With `playground=True`, `seed/<id>/` is copied to `playground/<id>/` when the exercise is first shown, and its `setup.sh` runs there and is deleted. The learner's git config is hidden from `setup.sh`. Resetting an exercise builds the folder again and deletes `answers/<id>.txt`. `reset` deletes all of `playground/` and `answers/*.txt`.

**Generated files.** Add `progress.txt`, `curriculum.html`, `certificate.html`, `tutor-state.md`, `playground/` and `answers/*.txt` to the course's `.gitignore`. The curriculum page is written in the course root because its links are relative: on WSL a Windows browser cannot open `file:///home/...` links.

## progress.txt

The format is a contract with learners who already have progress: the current item id (or `COMPLETED`), then finished ids, `verified:<id>` and `skipped:<id>` lines. If the current id no longer exists, the learner continues after the item they finished last, or at the first unfinished one when nothing follows it. A learner who finished the course continues with items added after their last one.

## Lint a course

`<name>-learn lint`, or `python -m learn_engine lint <course_root>`. It reports missing and unused files, duplicate ids, stages without a quiz, quiz mistakes and a tutor skill that is missing or not the same in its two folders, and exits 1 on any error. Only the course command can tell whether a custom verifier is registered.

## Tutor

A course ships a tutor skill for AI agents: `SKILL.md`, the course card `references/course.md` and `LICENSE.md`, in `.agents/skills/tutor/` and, as a real copy, in `.claude/skills/tutor/`. An agent reads only one of the two folders. Edit the first, then copy it over the second: lint fails when they differ. A learner opens their agent in the course folder and says "tutor me".

For a learner without an agent, `<name>-learn tutor` prints one text to paste into any chat AI, and `--copy` puts it on the clipboard (`pbcopy`, `clip.exe`, `wl-copy` or `xclip`). The text holds:

- a note that the AI cannot open files or run commands, so it asks the learner to do that;
- the course's `SKILL.md` and its card, or those of the course template when the course has none;
- one line per stage with its item titles and how many are done and skipped, and the current item;
- the quiz questions the learner got wrong the last time, as prompts only: never an option, an answer or an explanation;
- `tutor-state.md` from the course root, when it exists.

`tutor-state.md` is the tutor's memory: the skill map and the wrong ideas it saw. The learner's agent writes it, or the learner saves it from a chat. `reset`, `reset-progress` and the `r` key delete it.

`<name>-learn verify <id>` checks one item, by id or position, and leaves the course where it is. The tutor uses it to check an earlier exercise. `verify` alone checks the current item.

## Certificate, doctor and the `learn` command

`<name>-learn certificate` writes `certificate.html` in the course root once every exercise is done and not skipped (`--preview` any time, `--name` to skip the question). The page draws a 1200x627 picture with a Download PNG button. The finish screen offers it too, or lists the exercises that are left, and names the next course in the catalogue.

`<name>-learn doctor` checks the optional `requires:` block of `curriculum.yaml`:

```yaml
requires:
  python: "3.11"        # minimum, quoted
  uv: true
  docker: true          # installed and running
  ports: [8080]         # free
  commands: [git, gh]   # on PATH
  env: [API_KEY]        # set; values are never printed
```

`learn list`, `learn install <slug> [--dir]` and `learn status [--dir]` (also `python -m learn_engine ...`) read the catalogue in `src/learn_engine/courses.yaml`.

## Start a new course

```bash
uv run learn new-course ../learn_sql --name "Learn SQL" --slug sql --command sql-learn
```

It writes a runnable one-stage course into a new or empty folder: one lesson, one exercise, a quiz, tests, CI, the tutor skill with a course card to fill in, a note for AI agents (`AGENTS.md`) and an authoring guide (`CLAUDE.md`).

## Work on the engine

```bash
uv run pytest -q
```
