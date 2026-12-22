"""`learn <command>`, also `python -m learn_engine <command>`."""

from pathlib import Path

import typer

from learn_engine import hub
from learn_engine.lint import run_lint
from learn_engine.scaffold import new_course

app = typer.Typer(add_completion=False)


@app.callback()
def main() -> None:
    """Find, install and write courses."""


@app.command()
def lint(course_root: Path) -> None:
    """Check a course's files for mistakes."""
    raise typer.Exit(run_lint(course_root))


hub.register(app)  # list, install, status

@app.command("new-course")
def new_course_cmd(
    directory: Path,
    name: str = typer.Option(..., help='Course title, for example "Learn SQL".'),
    slug: str = typer.Option(..., help="Short topic name, for example sql."),
    command: str = typer.Option(..., help="Command learners run, for example sql-learn."),
) -> None:
    """Create a runnable one-stage course in a new or empty folder."""
    try:
        target = new_course(directory, name=name, slug=slug, command=command)
    except (ValueError, OSError) as e:
        typer.echo(e)
        raise typer.Exit(1)
    typer.echo(f"Created {target}. Next: cd {target} && uv sync && uv run {command}")


if __name__ == "__main__":
    app()
