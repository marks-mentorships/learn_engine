"""Build a course's command-line app."""

from collections.abc import Callable, Mapping
from pathlib import Path

import typer
from rich.markup import escape

from learn_engine import certificate, doctor, session, tutor
from learn_engine.commands import describe_error
from learn_engine.course import Course, Hooks
from learn_engine.curriculum import CurriculumItem
from learn_engine.exercises import reset_all_exercises
from learn_engine.lint import run_lint
from learn_engine.session import console
from learn_engine.verifiers import BaseVerifier


def run(
    course_root: Path | str,
    *,
    name: str,
    verifiers: Mapping[str, Callable[[], BaseVerifier]] | None = None,
    hooks: Hooks | None = None,
    skip_note: str = "",
    reset_warning: str = "",
    cover: str = "",
    playground: bool = False,
    seed_env: Mapping[str, str] | None = None,
    root_env: str = "COURSE_ROOT",
    workspace_state_dir: str = "",
) -> typer.Typer:
    """Load the course at `course_root` and return its Typer app. README.md explains each setting.

    The app is returned, not started: point the console script at it, and add the course's own
    commands to it with `@app.command()`.
    """
    course = Course(
        course_root,
        name=name,
        verifiers=verifiers or {},
        hooks=hooks or Hooks(),
        skip_note=skip_note,
        reset_warning=reset_warning,
        cover=cover,
        playground=playground,
        seed_env=seed_env or {},
        root_env=root_env,
        workspace_state_dir=workspace_state_dir,
    )
    app = typer.Typer(name=name, help="Interactive learning CLI.", add_completion=False)

    def current_item(state: dict) -> CurriculumItem:
        item = course.get_item(state["current"])
        if item is None:
            console.print("[green]All done![/]")
            raise typer.Exit()
        return item

    def find_item(target: str) -> CurriculumItem:
        item = course.find_item(target)
        if item is None:
            console.print(f"\n[red]No lesson at '{escape(target)}'.[/] "
                          f"Run [bold]{escape(name)} list[/] to see valid positions and ids.\n")
            raise typer.Exit(1)
        return item

    def jump_to(target: str) -> None:
        item = find_item(target)
        state = course.load_state()
        state["current"] = item.id
        course.save_state(state)
        console.print(f"\n[green]→ Jumped to[/] [cyan]{course.get_index(item.id) + 1}. {escape(item.title)}[/] "
                      f"[dim]({escape(item.id)})[/]\n")

    @app.callback(invoke_without_command=True)
    def main(
        ctx: typer.Context,
        go: str | None = typer.Option(
            None, "--go", "-g",
            help="Jump to a specific item by 1-based position or id (e.g. --go 49 or --go welcome).",
        ),
    ) -> None:
        if ctx.invoked_subcommand is None:
            if go is not None:
                jump_to(go)
            session.interactive_session(course)

    @app.command(hidden=True)
    def verify(
        item: str | None = typer.Argument(None, help="Check this item, by 1-based position or id, and stay where you are."),
    ) -> None:
        """Verify the current exercise, or the one you name."""
        state = course.load_state()
        session.action_verify(course, find_item(item) if item else current_item(state), state)

    @app.command(name="next", hidden=True)
    def next_cmd() -> None:
        """Advance to the next item."""
        state = course.load_state()
        if session.action_next(course, current_item(state), state) is None:
            console.print("[green]All done![/]")

    @app.command(hidden=True)
    def hint() -> None:
        """Show hints for the current exercise."""
        session.action_hint(current_item(course.load_state()))

    @app.command(name="list")
    def list_cmd() -> None:
        """List all curriculum items and their status."""
        session.action_list(course, course.load_state())

    @app.command()
    def curriculum() -> None:
        """Build a one-page HTML index of every lesson and open it in the browser."""
        session.action_curriculum(course)

    @app.command()
    def quiz(
        stage: int | None = typer.Option(None, "--stage", help="Ask only this stage's questions. The first stage is 0."),
    ) -> None:
        """Run the quizzes of all stages, or of one."""
        items = course.items
        if stage is not None:
            stage_ids = list(dict.fromkeys(item.stage_id for item in items))
            if not 0 <= stage < len(stage_ids):
                console.print(f"[red]No stage {stage}.[/] This course has stages 0 to {len(stage_ids) - 1}.")
                raise typer.Exit(1)
            items = course.get_stage_items(stage_ids[stage])
        session.action_quiz(course, items)

    @app.command()
    def lint() -> None:
        """Check the course's files for mistakes."""
        raise typer.Exit(run_lint(course.root, course.verifiers))

    certificate.register(app, course)
    doctor.register(app, course)
    tutor.register(app, course)

    # --yes also answers the questions of the course's reset steps, so the help has to name what those delete.
    @app.command(help="Reset progress and put every exercise back to its starting files. "
                      f"It also deletes the tutor's notes (tutor-state.md). {escape(reset_warning)}".strip())
    def reset(
        yes: bool = typer.Option(False, "--yes", "-y", help="Answer yes to every question, also the course's own."),
    ) -> None:
        if not yes:
            files = "the playground/ and answers/ folders" if playground else "every exercise file"
            console.print(f"This deletes your progress and your work in {files}.")
            if tutor.notes_path(course).exists():
                console.print("It also deletes tutor-state.md, the notes of your AI tutor.")
            if reset_warning:
                console.print(reset_warning, markup=False)
            if not typer.confirm("Reset the course?", default=False):
                console.print("Nothing was reset.")
                return

        console.print("[dim]Resetting progress...[/]")
        course.save_state(course.new_state())
        tutor.notes_path(course).unlink(missing_ok=True)
        console.print("[dim]Restoring exercise files...[/]")
        problems = reset_all_exercises(course)
        for problem in problems:
            console.print(f"[red]{escape(problem)}[/]")
        for step in course.hooks.reset_steps:
            try:
                step(course, yes)
            except (typer.Abort, typer.Exit):
                raise
            except Exception as e:
                problem = str(e) if type(e) is RuntimeError else describe_error(e)
                problems.append(problem)
                console.print(f"[yellow]{escape(problem)}[/]")
        if problems:
            console.print("[yellow]Your progress was reset, but the steps above did not finish.[/]")
        else:
            console.print("[green]Reset complete.[/]")

    @app.command(name="reset-progress")
    def reset_progress() -> None:
        """Reset progress only: start from step 1 without touching exercise files. It also deletes the tutor's notes."""
        course.save_state(course.new_state())
        tutor.notes_path(course).unlink(missing_ok=True)
        console.print(f"[green]Progress reset.[/] Next run will start at [cyan]{escape(course.items[0].id)}[/].")

    @app.command(name="reset-exercise", hidden=True)
    def reset_exercise_cmd() -> None:
        """Restore the current exercise to its starting files."""
        session.action_reset_exercise(course, current_item(course.load_state()))

    return app
