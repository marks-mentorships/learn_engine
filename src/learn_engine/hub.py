"""The `list`, `install` and `status` commands of `learn`: find, install and track courses."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import typer

from learn_engine import state as st
from learn_engine.catalogue import load_catalogue
from learn_engine.commands import describe_error
from learn_engine.curriculum import load_curriculum

# Inside a container /workspace is the course folder, so progress can sit in one of these too.
PROGRESS_FILES = ("progress.txt", ".course/progress.txt", ".spark-learn/progress.txt")


def list_cmd() -> None:
    """Show every course."""
    for course in load_catalogue():
        typer.echo(f"{course['slug']}  [{course['visibility']}]  {course['title']}")
        typer.echo(f"  {course['description']}")
        typer.echo(f"  command: {course['command']}" + (f"  repo: {course['url']}" if "url" in course else ""))


def _clone(url: str, target: Path) -> None:
    """Clone with git's own progress on the screen. Raises RuntimeError with what git said when it fails."""
    env = {
        **os.environ,
        "LC_ALL": "C",  # _clone_advice() reads git's English
        "GIT_TERMINAL_PROMPT": "0",  # a repo that is not there must fail, not ask for a password
        "GCM_INTERACTIVE": "never",  # the same for Git Credential Manager (Windows, WSL): no login window
    }
    said = b""
    with subprocess.Popen(["git", "clone", "--progress", url, str(target)], env=env,
                          stdin=subprocess.DEVNULL, stderr=subprocess.PIPE) as git:
        while part := git.stderr.read1():
            said += part
            sys.stderr.buffer.write(part)
            sys.stderr.buffer.flush()
    if git.returncode:
        raise RuntimeError(said.decode(errors="replace"))


def _clone_advice(error: str, course: dict) -> list[str]:
    """What to do about git's reason for a failed clone. Nothing when the reason says it all."""
    private = course["visibility"] == "private"
    if "could not read Username" in error or "Authentication failed" in error:
        advice = [
            "Git is not signed in to GitHub. Run these two commands, then try again:",
            "  gh auth login",
            "  gh auth setup-git",  # gh auth login does this only for those who pick HTTPS
            "No `gh` yet? Get it at https://cli.github.com",
        ]
    elif private and ("not found" in error or "returned error: 403" in error):
        ask = quote(f"Access to {course['title']}. My GitHub: ")
        advice = [
            "If GitHub sent you an invitation, accept it and try again:",
            "  https://github.com/orgs/marks-mentorships/invitation",
            "If not, ask Mark for access and give your GitHub username:",
            f"  https://markmentorship.com/?stuck={ask}#note",
        ]
    elif "unable to access" in error or "early EOF" in error:
        return ["GitHub could not be reached. Check your internet connection, then try again."]
    else:
        return []
    return [f"{course['title']} is private: the repo is for mentees."] * private + advice


def install(
    slug: str = typer.Argument(..., help="A slug from `learn list`, such as learn_sql."),
    directory: Path = typer.Option(Path("."), "--dir", help="Folder to clone the course into."),
) -> None:
    """Clone a course and install it."""
    course = next((c for c in load_catalogue() if c["slug"] == slug), None)
    if course is None:
        typer.echo(f"No course called '{slug}'. Run `learn list` to see the slugs.")
        raise typer.Exit(1)
    # The catalogue lists no url for a private course. The clone works only with the learner's own access.
    url = course.get("url", f"https://github.com/marks-mentorships/{slug}")
    target = directory.expanduser().resolve() / slug
    start = f"cd {target} && uv run {course['command']}"
    if target.exists():
        typer.echo(f"{target} already exists. If it is the course, start it with:\n  {start}")
        typer.echo("To install the course somewhere else, use --dir.")
        raise typer.Exit(1)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        _clone(url, target)
    except RuntimeError as e:  # git's reason is on the screen already
        shutil.rmtree(target, ignore_errors=True)  # a half-made folder would block the next try
        for line in _clone_advice(str(e), course):
            typer.echo(line)
        raise typer.Exit(1)
    except OSError as e:
        no_git = isinstance(e, FileNotFoundError)
        typer.echo("Git is not installed. Install it, then try again:\n  Mac: xcode-select --install\n"
                   "  Ubuntu or WSL: sudo apt install git" if no_git else describe_error(e))
        raise typer.Exit(1)
    typer.echo("Installing with uv sync ...")
    # uv draws its own progress. VIRTUAL_ENV is this course's environment under `uv run learn`: uv would warn about it.
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    try:
        installed = subprocess.run(["uv", "sync"], cwd=target, env=env).returncode == 0
    except OSError as e:
        typer.echo(describe_error(e))
        installed = False
    if not installed:
        typer.echo(f"The course is downloaded but not installed. To finish, run:\n  cd {target} && uv sync")
        raise typer.Exit(1)
    typer.echo(f"Done. Start with: {start}")


def _progress(folder: Path) -> str:
    items = load_curriculum(folder)
    saved = [folder / name for name in PROGRESS_FILES if (folder / name).is_file()]
    if not items:
        return "no items"
    if not saved:
        return f"0/{len(items)} done"
    state = st.read_state(max(saved, key=lambda p: p.stat().st_mtime), items[0].id)
    done = sum(st.is_done(state, item.id) for item in items)
    skipped = sum(st.is_skipped(state, item.id) for item in items)
    return f"{done}/{len(items)} done" + (f" ({skipped} skipped)" if skipped else "")


def status(directory: Path = typer.Option(Path("."), "--dir", help="Folder that holds your courses.")) -> None:
    """Show how far you are in each course under a folder."""
    root = directory.expanduser().resolve()
    if not root.is_dir():
        typer.echo(f"{root} is not a folder.")
        raise typer.Exit(1)
    folders = [f for f in [root, *sorted(root.iterdir())] if os.path.isfile(f / "curriculum.yaml")]  # False, not a crash, when locked
    if not folders:
        typer.echo(f"No courses found in {root}.")
    for folder in folders:
        try:
            line = _progress(folder)
        except Exception as e:  # one broken checkout must not hide the others
            line = f"could not read this course ({type(e).__name__})"
        typer.echo(f"{folder.name}: {line}")


def register(app: typer.Typer) -> None:
    app.command(name="list")(list_cmd)
    app.command()(install)
    app.command()(status)
