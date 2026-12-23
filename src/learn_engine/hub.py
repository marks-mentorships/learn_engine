"""The `list`, `install` and `status` commands of `learn`: find, install and track courses."""

import os
import shutil
from pathlib import Path
from urllib.parse import quote

import typer

from learn_engine import state as st
from learn_engine.catalogue import load_catalogue
from learn_engine.commands import describe_error, run_command
from learn_engine.curriculum import load_curriculum

# Inside a container /workspace is the course folder, so progress can sit in one of these too.
PROGRESS_FILES = ("progress.txt", ".course/progress.txt", ".spark-learn/progress.txt")


def list_cmd() -> None:
    """Show every course."""
    for course in load_catalogue():
        typer.echo(f"{course['slug']}  [{course['visibility']}]  {course['title']}")
        typer.echo(f"  {course['description']}")
        typer.echo(f"  command: {course['command']}" + (f"  repo: {course['url']}" if "url" in course else ""))


def install(
    slug: str = typer.Argument(..., help="A slug from `learn list`, such as learn_sql."),
    directory: Path = typer.Option(Path("."), "--dir", help="Folder to clone the course into."),
) -> None:
    """Clone a course and install it."""
    course = next((c for c in load_catalogue() if c["slug"] == slug), None)
    if course is None:
        typer.echo(f"No course called '{slug}'. Run `learn list` to see the slugs.")
        raise typer.Exit(1)
    private = course["visibility"] != "public"
    # The catalogue lists no url for a private course. The clone works only with the learner's own access.
    url = course.get("url", f"https://github.com/marks-mentorships/{slug}")
    target = directory.expanduser().resolve() / slug
    if target.exists():
        typer.echo(f"{target} already exists. Run `uv sync` in it, or pick another --dir.")
        raise typer.Exit(1)
    os.environ["GIT_TERMINAL_PROMPT"] = "0"  # a repo that is not there must fail, not ask for a password
    os.environ["GCM_INTERACTIVE"] = "never"  # the same for Git Credential Manager (Windows, WSL): no login window
    cloned = False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        typer.echo(f"Cloning {url} ...")
        run_command(["git", "clone", url, str(target)], cwd=target.parent, timeout=600)
        cloned = True
        typer.echo("Installing with uv sync ...")
        run_command(["uv", "sync"], cwd=target, timeout=1800)
    except (RuntimeError, OSError) as e:
        typer.echo(str(e) if isinstance(e, RuntimeError) else describe_error(e))
        if private and not cloned and isinstance(e, RuntimeError):  # git could not clone it
            shutil.rmtree(target, ignore_errors=True)
            # run_command chains the cause when git is missing or timed out: that is not about access
            if e.__cause__ is None:
                ask = quote(f"Access to {course['title']}. My GitHub: ")
                typer.echo(f"{course['title']} is private: the repo is for mentees.")
                typer.echo("Ask Mark for access and give your GitHub username:")
                typer.echo(f"  https://markmentorship.com/?stuck={ask}#note")
                typer.echo("After you are added, run `gh auth login` and try again.")
        elif target.exists():
            typer.echo(f"The course was cloned. To finish: cd {target} && uv sync")
        raise typer.Exit(1)
    typer.echo(f"Done. Start with: cd {target} && uv run {course['command']}")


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
