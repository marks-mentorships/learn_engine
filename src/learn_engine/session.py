"""What the learner sees and does: showing items, the keys, and the interactive loop."""

import os
import select
import sys
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape
from rich.panel import Panel

from learn_engine import state as st
from learn_engine.certificate import next_course, unfinished_exercises, write_certificate
from learn_engine.commands import describe_error
from learn_engine.course import Course
from learn_engine.curriculum import CurriculumItem
from learn_engine.exercises import reset_exercise, seed_exercise
from learn_engine.page import open_page, write_curriculum_page
from learn_engine.quiz import load_topics, render_summary, run_all
from learn_engine.verifiers import TestResult, VerifyResult

# Every text that comes from course files, a verifier or the learner goes through escape():
# Rich reads "[/tmp/x]" and "[learn]" as markup. emoji=False: it would also print "root:x:0" with an icon.
console = Console(emoji=False)

BAR_WIDTH = 50
WATCH_SECONDS = 0.5  # how often watch mode looks at the exercise file


# --- Display ---

def show_item(course: Course, item: CurriculumItem, state: dict) -> None:
    try:
        seed_exercise(course, item, force=False)  # make sure playground/<id>/ exists
    except (RuntimeError, OSError) as e:
        console.print(f"[red]{escape(str(e))}[/]")

    total = len(course.items)
    done = course.done_count(state)
    filled = BAR_WIDTH * done // total
    bar = "[green]" + "#" * filled + "[/]" + "-" * (BAR_WIDTH - filled)

    details = ""
    if item.exercise:
        details = (f"\nFile: [green]{escape(item.exercise)}[/]\n"
                   "[dim]Press [bold]e[/] to open it for step-by-step instructions.[/]")
    note = course.hooks.item_note(item) if course.hooks.item_note else None
    if note:
        details += f"\n[yellow]{escape(note)}[/]"

    console.print()
    console.print(Panel(
        f"[cyan][{course.get_index(item.id) + 1}/{total}][/] [bold]{escape(item.title)}[/]  "
        f"{'Lesson' if item.type == 'lesson' else 'Exercise'}{details}",
        title=escape(f"{course.name}  ·  {item.stage_title}"),
        border_style="bright_blue",
    ))
    skipped = sum(st.is_skipped(state, i.id) for i in course.items)
    skipped_note = f"  [dim]({skipped} skipped)[/]" if skipped else ""
    console.print(f"Progress: [{bar}]  {done}/{total}{skipped_note}")


def _can_skip(item: CurriculumItem, state: dict) -> bool:
    return item.has_verifier and not st.is_verified(state, item.id) and not st.is_skipped(state, item.id)


def watch_path(item: CurriculumItem) -> Path | None:
    """The file watch mode looks at: an exercise file the engine can check. Not a page, not a folder."""
    path = item.exercise_path
    return path if item.has_verifier and path and path.is_file() and path.suffix != ".html" else None


def _can_watch() -> bool:
    return os.name == "posix" and sys.stdin.isatty()  # select() cannot wait on a pipe's keys or on Windows stdin


def _mtime(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def read_command(watch: Path | None) -> str:
    """The line the learner typed. With a file to watch: "v" as soon as that file is saved."""
    if watch is None:
        return input()
    before = _mtime(watch)
    while not select.select([sys.stdin], [], [], WATCH_SECONDS)[0]:
        now = _mtime(watch)
        if now and now != before:  # 0: an editor that saves by replacing the file has it gone for a moment
            console.print("\n[dim]Saved.[/]", end="")
            return "v"
    return input()


def show_prompt(item: CurriculumItem, state: dict, watching: bool = False) -> None:
    can_watch = bool(watch_path(item)) and _can_watch()
    if watching and can_watch:
        console.print(f"\n[dim]Watching [/][green]{escape(item.exercise)}[/][dim]: save it and the check runs.[/]",
                      highlight=False)
    elif not st.is_verified(state, item.id):
        console.print("\n[dim]Press [bold]l[/] to read the lesson before starting.[/]")
    parts = ["[bold]l[/]:lesson"]
    if item.exercise:
        parts.append("[bold]e[/]:exercise")
    if item.has_verifier:
        parts += ["[bold]h[/]:hint", "[bold]v[/]:verify"]
    if can_watch:
        parts.append("[bold]w[/]:stop-watching" if watching else "[bold]w[/]:watch")
    parts.append("[bold]n[/]:next")
    if _can_skip(item, state):
        parts.append("[bold]s[/]:skip")
    parts += ["[bold]p[/]:previous", "[bold]g[/]:go", "[bold]c[/]:curriculum"]
    if item.type == "exercise":
        parts.append("[bold]x[/]:reset-exercise")
    parts += ["[bold]r[/]:reset-progress", "[bold]q[/]:quit"]
    # highlight=False: Rich would colour "e:e" and "c:c" as if they were part of an address
    console.print("\n" + "  ".join(parts) + ", then Enter ? ", end="", highlight=False)


def _ask_yes(question: str) -> bool:
    console.print(f"{question} [dim](y/N)[/] ", end="")
    try:
        ok = input().strip().lower() == "y"
    except (KeyboardInterrupt, EOFError):
        ok = False
    if not ok:
        console.print("[dim]Cancelled.[/]")
    return ok


# --- Actions ---

def show_and_open(path: Path, what: str) -> None:
    """Say what is opening and where it is, then open it: a page in the browser, any other file in VS Code.

    The path comes first. `code` can take seconds, and a browser can fail to show the page without an error.
    """
    path = path.resolve()
    where = "browser" if path.suffix == ".html" else "VS Code"
    console.print(f"\n[dim]Opening {what} in {where}...[/]\n[cyan]{escape(str(path))}[/]", soft_wrap=True)
    try:
        opened = open_page(path)
    except KeyboardInterrupt:  # Ctrl-C while `code` starts ends the wait, not the course
        opened = False
    if not opened:
        console.print("[dim]It did not open. Open the file above yourself.[/]")


def action_read(item: CurriculumItem) -> None:
    path = item.lesson_path
    if not path or not path.exists():
        console.print("\n[dim]No lesson found for this item.[/]")
        return
    show_and_open(path, "lesson")


def action_open_exercise(item: CurriculumItem) -> None:
    path = item.exercise_path
    if not path or not path.exists():
        console.print("\n[dim]No exercise file found for this item.[/]")
        return
    show_and_open(path, "exercise")


def run_verifier(course: Course, item: CurriculumItem) -> VerifyResult:
    """Check an item. A verifier that is unknown or crashes gives one failed result, never an exception."""
    path = str(item.exercise_path or item.lesson_path)
    make_verifier = course.verifiers.get(item.verifier)
    if make_verifier is None:
        known = ", ".join(sorted(course.verifiers))
        message = f"curriculum.yaml names a verifier '{item.verifier}' that this course does not have. Known: {known}."
        return VerifyResult(path, True, tests=[TestResult("verifier", False, message)])
    try:
        return make_verifier().verify(path)
    except (Exception, SystemExit) as e:  # learner code run in-process may call sys.exit()
        return VerifyResult(path, True, tests=[TestResult("check could not run", False, describe_error(e))])


def action_verify(course: Course, item: CurriculumItem, state: dict) -> bool:
    if not item.has_verifier:
        console.print("\n[dim]Nothing to verify for this item. Press [bold]n[/] to advance.[/]")
        return False
    console.print(f"\nVerifying [cyan]{escape(item.id)}[/]...")
    with console.status("[dim]Ctrl-C stops the check.[/]", spinner="line"):  # "line" is ASCII: no icons in the engine
        result = run_verifier(course, item)

    if not result.syntax_ok:
        console.print(f"\n[red]FAIL: Syntax error[/] — {escape(str(result.syntax_error))}\n")
        return False
    if not result.tests:
        reason = f" {escape(str(result.syntax_error))}" if result.syntax_error else ""
        console.print(f"\n[red]FAIL: No tests were collected.[/]{reason}\n")
        return False

    for t in result.tests:
        icon = "[green]PASS[/]" if t.passed else "[red]FAIL[/]"
        suffix = f" — {escape(str(t.message))}" if t.message else ""
        console.print(f"  {icon} {escape(str(t.name))}{suffix}")
    if result.extra:
        console.print(result.extra, markup=False)

    if result.passed:
        st.mark_verified(state, item.id)
        course.save_state(state)
        console.print("\n[green]Exercise passed[/]")
        console.print("When done experimenting, press [bold]n[/] to advance.\n")
    else:
        console.print(f"\n[red]FAIL: {len(result.failed_tests)}/{len(result.tests)} test(s) failed.[/] "
                      "Fix and press [bold]v[/] to retry.\n")
    return result.passed


def action_hint(item: CurriculumItem) -> None:
    hints = item.hints
    if not hints:
        console.print("\n[dim]No hints available for this item.[/]")
        return
    console.print(f"\n[bold]Hints for {escape(item.id)}:[/]\n")
    for i, hint in enumerate(hints, 1):
        console.print(f"[bold yellow]-- Hint {i} --[/]")
        console.print(Markdown(hint))
        console.print()


def action_next_hint(item: CurriculumItem, seen: int) -> int:
    """Print the hint after the `seen` ones the learner already has, or all of them once every one was seen.

    Returns the new count.
    """
    hints = item.hints
    if seen >= len(hints):
        action_hint(item)
        return seen
    left = len(hints) - seen - 1
    console.print(f"\n[bold yellow]-- Hint {seen + 1} of {len(hints)} --[/]")
    console.print(Markdown(hints[seen]))
    console.print(f"\n[dim]Press [bold]h[/] again for the next hint ({left} left).[/]" if left
                  else "\n[dim]That was the last hint. Press [bold]h[/] again to see them all.[/]")
    return seen + 1


def action_reset_exercise(course: Course, item: CurriculumItem) -> bool:
    ok, message = reset_exercise(course, item)
    if ok:
        state = course.load_state()
        st.unmark_verified(state, item.id)
        course.save_state(state)
    console.print(f"\n{'[green]PASS[/]' if ok else '[red]FAIL[/]'} {escape(message)}\n")
    return ok


def run_stage_quiz(course: Course, stage_id: str) -> None:
    items = course.get_stage_items(stage_id)
    topics = load_topics(items)
    if not topics:
        return
    console.print()
    console.print(Panel(
        f"You've finished [bold]{escape(items[0].stage_title)}[/]!\n"
        "[dim]Time for a quick quiz on what you've learned.[/]",
        border_style="magenta",
    ))
    render_summary(console, course, run_all(topics, course, console=console))
    console.print()


def action_quiz(course: Course, items: list[CurriculumItem]) -> None:
    topics = load_topics(items)
    if not topics:
        console.print("[dim]No quiz questions available yet.[/]")
        return
    render_summary(console, course, run_all(topics, course, console=console))


def action_list(course: Course, state: dict) -> None:
    console.print(f"\n[bold]{escape(course.name)} — Curriculum[/]\n")
    stage = None
    for i, item in enumerate(course.items, 1):
        if item.stage_id != stage:
            stage = item.stage_id
            console.print(f"  [bold]{escape(item.stage_title)}[/]")
        if st.is_skipped(state, item.id):
            status = "[yellow]Skip[/]"
        elif st.is_done(state, item.id):
            status = "[green]Done[/]"
        elif item.id == state["current"]:
            status = "[yellow]>>  [/]"
        else:
            status = "    "
        console.print(f"    {status} {i:>2}. [dim]{item.type:<8}[/]  {escape(item.title)}")
    console.print()


def action_curriculum(course: Course) -> None:
    show_and_open(write_curriculum_page(course), f"curriculum index ({len(course.items)} items)")


def action_previous(course: Course, item: CurriculumItem, state: dict) -> CurriculumItem:
    idx = course.get_index(item.id)
    if idx <= 0:
        console.print("\n[dim]Already at the first item.[/]")
        return item
    return _go_to(course, course.items[idx - 1], state)


def _go_to(course: Course, item: CurriculumItem, state: dict) -> CurriculumItem:
    state["current"] = item.id
    course.save_state(state)
    show_item(course, item, state)
    return item


def _is_open(item: CurriculumItem, state: dict) -> bool:
    return st.is_skipped(state, item.id) or not st.is_done(state, item.id)


def action_go(course: Course, item: CurriculumItem, state: dict, target: str = "") -> CurriculumItem | None:
    """Go to item `target` (a position or an id), or with no target to the next skipped or unfinished item.

    Returns the item the learner is on now, or None when no item is open.
    """
    if target:
        found = course.find_item(target)
        if found is None:
            console.print(f"\n[red]No item at '{escape(target)}'.[/] "
                          f"Type [bold]g[/] and a number from 1 to {len(course.items)}, or an item's id.")
            return item
        return _go_to(course, found, state)
    idx = course.get_index(item.id)
    found = next((i for i in course.items[idx + 1:] + course.items[:idx] if _is_open(i, state)), None)
    if found:
        return _go_to(course, found, state)
    if _is_open(item, state):
        console.print("\n[dim]This is the only item left.[/]")
        return item
    return None


def confirm_skip(course: Course, item: CurriculumItem, state: dict) -> bool:
    if not _can_skip(item, state):
        console.print("\n[dim]Nothing to skip here. Press [bold]n[/] to advance.[/]")
        return False
    note = f"\n[dim]{escape(course.skip_note)}[/]" if course.skip_note else ""
    return _ask_yes(
        "\n[yellow]Skip this exercise without checking it?[/] "
        f"It shows as Skip in [bold]{escape(course.name)} list[/] until you pass it.{note}\n"
    )


def action_next(course: Course, item: CurriculumItem, state: dict, skip: bool = False) -> CurriculumItem | None:
    """Move to the following item, or after the last one to the first unfinished item. Returns None when all are done."""
    if skip:
        st.mark_skipped(state, item.id)
    elif _can_skip(item, state):
        open_it = "[bold]e[/] to open it, " if item.exercise else ""
        console.print(
            "\n[yellow]Warning: Finish the current exercise first.[/] "
            f"Press {open_it}[bold]v[/] to verify, or [bold]s[/] to skip it.\n"
        )
        return item

    review = item.id in state["done"]  # not is_done(): a pass counts as done before the learner first moves on
    st.mark_done(state, item.id)
    idx = course.get_index(item.id)
    is_last = idx + 1 == len(course.items)
    following = (next((i for i in course.items if not st.is_done(state, i.id)), None) if is_last
                 else course.items[idx + 1])
    state["current"] = following.id if following else ""
    course.save_state(state)  # before the quiz, so a problem there cannot lose the step

    if course.is_last_in_stage(item) and not review:
        run_stage_quiz(course, item.stage_id)
    if following:
        if is_last:
            console.print("\n[yellow]Some items are not finished yet.[/] Going to the first one.")
        show_item(course, following, state)
    return following


def _ask_line(question: str) -> str:
    console.print(question, end="")
    try:
        return input().strip()
    except (KeyboardInterrupt, EOFError):
        console.print()
        return ""


def show_completion_screen(course: Course, state: dict) -> CurriculumItem | None:
    """Say what is still open, or offer the certificate and name the next course. Then go to an open exercise,
    review, reset or quit. Returns the item to switch to, or None to exit."""
    left = unfinished_exercises(course, state)
    if left:
        rows = [f"  {course.get_index(i.id) + 1:>2}. {escape(i.title)}" for i in left[:10]]
        if len(left) > 10:
            rows.append(f"  and {len(left) - 10} more: [bold]{escape(course.name)} list[/] shows them all")
        body = (f"[bold yellow]You reached the end with {len(left)} exercise{'s' * (len(left) != 1)} still open:[/]\n"
                + "\n".join(rows) + "\n\nPass every exercise to get your certificate.\n\n"
                "What's next?\n  [bold]g[/]  go to the first open exercise\n")
        keys = "[bold]g[/]:go-to-open"
    else:
        following = next_course(course)
        body = "[bold green]You've completed all exercises![/]\n\n"
        if following:
            body += (f"Next course: [bold]{escape(following['title'])}[/]\n"
                     f"  [cyan]uv run learn install {escape(following['slug'])} --dir ..[/]\n\n")
        body += "What's next?\n  [bold]c[/]  make your certificate\n"
        keys = "[bold]c[/]:certificate"
    console.print()
    console.print(Panel(
        body
        + "  [bold]p[/]  go back and review previous lessons\n"
        "  [bold]r[/]  reset progress and start over\n"
        "  [bold]q[/]  quit",
        title=escape(f"{course.name}  ·  {'Almost there' if left else 'Complete'}"),
        border_style="yellow" if left else "green",
    ), highlight=False)
    while True:
        console.print(f"\n{keys}  [bold]p[/]:review  [bold]r[/]:reset  [bold]q[/]:quit ? ", end="", highlight=False)
        try:
            cmd = input().strip().lower()
        except (KeyboardInterrupt, EOFError):
            console.print()
            return None
        if cmd in ("q", ""):
            console.print("See you next time!")
            return None
        if cmd == "g" and left:
            return _go_to(course, left[0], state)
        if cmd == "c" and not left:
            learner = _ask_line("Your name, as it should appear on the certificate: ")
            if learner:
                show_and_open(write_certificate(course, learner, preview=False), "your certificate")
            else:
                console.print("[dim]No name, no certificate. Press [bold]c[/] to try again.[/]")
            continue
        if cmd == "p":
            return _go_to(course, course.items[-1], state)
        if cmd == "r":
            if _ask_yes("[yellow]Reset progress and start over?[/]"):
                return _restart(course)
            continue
        console.print(f"[dim]Unknown command: '{escape(cmd)}'[/]")


def _restart(course: Course) -> CurriculumItem:
    console.print("\n[green]Progress reset.[/]")
    return _go_to(course, course.items[0], course.new_state())


# --- Interactive session ---

def interactive_session(course: Course) -> None:
    state = course.load_state()
    course.save_state(state)
    hints_seen: dict[str, int] = {}  # item id -> hints shown in this session
    watching = False  # stays on from one exercise to the next
    item = course.get_item(state["current"])
    if item:
        show_item(course, item, state)
    else:
        item = show_completion_screen(course, state)

    while item:
        state = course.load_state()
        show_prompt(item, state, watching)
        try:
            typed = read_command(watch_path(item) if watching and _can_watch() else None).strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n\nSee you next time!")
            break
        state = course.load_state()  # another terminal may have changed the progress while this one waited
        cmd = typed.lower()

        if cmd == "q":
            console.print("\nSee you next time!")
            break
        elif cmd == "l":
            action_read(item)
        elif cmd == "e":
            action_open_exercise(item)
        elif cmd == "v":
            try:
                action_verify(course, item, state)
            except KeyboardInterrupt:  # Ctrl-C ends a slow check, not the course
                console.print("\n[yellow]Check stopped.[/]")
        elif cmd == "w":
            if not watch_path(item):
                console.print("\n[dim]Nothing to watch here: this item has no exercise file to check.[/]")
            elif not _can_watch():
                console.print("\n[dim]Watching needs a terminal. Press [bold]v[/] to check.[/]")
            else:
                watching = not watching
                if not watching:
                    console.print("\n[dim]Stopped watching. Press [bold]v[/] to check.[/]")
        elif cmd == "h":
            hints_seen[item.id] = action_next_hint(item, hints_seen.get(item.id, 0))
        elif cmd in ("n", "s"):
            if cmd == "s" and not confirm_skip(course, item, state):
                continue
            item = action_next(course, item, state, skip=cmd == "s") or show_completion_screen(course, state)
        elif cmd == "p":
            item = action_previous(course, item, state)
        elif cmd.split()[:1] == ["g"]:
            item = action_go(course, item, state, typed[1:].strip()) or show_completion_screen(course, state)
        elif cmd == "c":
            action_curriculum(course)
        elif cmd == "x":
            if item.type == "lesson":
                console.print("\n[dim]Nothing to reset for a lesson.[/]")
            elif _ask_yes("\n[yellow]Reset this exercise to its starting files?[/] This deletes your work in it."):
                action_reset_exercise(course, item)
        elif cmd == "r":
            if _ask_yes("\n[yellow]Reset progress and jump back to step 1?[/]"):
                item = _restart(course)
        else:
            console.print(f"\n[dim]Unknown command: '{escape(cmd)}'[/]")
