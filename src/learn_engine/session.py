"""What the learner sees and does: showing items, the keys, and the interactive loop."""

import os
import select
import sys
from itertools import takewhile
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from learn_engine import state as st
from learn_engine.certificate import next_courses, unfinished_exercises, write_certificate
from learn_engine.commands import describe_error
from learn_engine.course import Course
from learn_engine.curriculum import CurriculumItem
from learn_engine.exercises import reset_exercise, seed_exercise
from learn_engine.mastery import render_map
from learn_engine.page import open_page, write_curriculum_page
from learn_engine.quiz import (
    HARD_FIRST,
    Topic,
    TopicResult,
    ask_until_miss,
    final_questions,
    load_topics,
    render_summary,
    review_questions,
    run_all,
    run_topic,
    stage_questions,
)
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


def _next_is_finished(course: Course, item: CurriculumItem, state: dict) -> bool:
    """Whether n leads to a finished item. Then g is the key to offer."""
    following = course.get_index(item.id) + 1
    return following < len(course.items) and not st.is_unfinished(state, course.items[following].id)


def watch_path(item: CurriculumItem) -> Path | None:
    """The file autocheck looks at: an exercise file the engine can check. Not a page: a learner never edits it."""
    path = item.exercise_path
    return path if _can_watch() and item.has_verifier and path and path.suffix != ".html" else None


def _can_watch() -> bool:
    return os.name == "posix" and sys.stdin.isatty()  # select() does not work on Windows, nor on keys from a pipe


def _saved_at(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:  # an editor that saves by replacing the file has it gone for a moment
        return 0


def read_command(watch: Path | None, checked: int) -> str:
    """The line the learner typed. With a file to watch: "v" as soon as it was saved after the `checked` save."""
    while watch and not select.select([sys.stdin], [], [], WATCH_SECONDS)[0]:
        if _saved_at(watch) not in (0, checked):
            import termios  # not on Windows

            termios.tcflush(sys.stdin, termios.TCIFLUSH)  # a key typed without Enter would join the next one
            console.print("\n[dim]Saved.[/]", end="")
            return "v"
    return input()


def show_prompt(course: Course, item: CurriculumItem, state: dict, watching: bool) -> None:
    if watching:
        console.print(f"\n[dim]Autocheck is on: save [/][green]{escape(item.exercise)}[/][dim] and the check runs. "
                      "Press [bold]w[/] to turn it off.[/]", highlight=False)
    elif not st.is_verified(state, item.id):
        console.print("\n[dim]Press [bold]l[/] to read the lesson before starting.[/]")
    parts = ["[bold]l[/]:lesson"]
    if item.exercise:
        parts.append("[bold]e[/]:exercise")
    if item.has_verifier:
        parts += ["[bold]h[/]:hint", "[bold]v[/]:verify"]
    if watch_path(item):
        parts.append("[bold]w[/]:autocheck")
    parts.append("[bold]n[/]:next")
    if _can_skip(item, state):
        parts.append("[bold]s[/]:skip")
    parts.append("[bold]p[/]:previous")
    if _next_is_finished(course, item, state):
        parts.append("[bold]g[/]:next-unfinished")
    parts.append("[bold]c[/]:curriculum")
    if item.type == "exercise":
        parts.append("[bold]x[/]:reset-exercise")
    parts += ["[bold]r[/]:reset-progress", "[bold]q[/]:quit"]
    # highlight=False: Rich would colour "e:e" and "c:c" as if they were part of an address
    console.print("\n" + "  ".join(parts) + ", then Enter ? ", end="", highlight=False)


def _ask(question: str) -> str:
    """The learner's answer. "" for Ctrl-C or the end of input."""
    console.print(question, end="")
    try:
        return input().strip()
    except (KeyboardInterrupt, EOFError):
        console.print()
        return ""


def _ask_yes(question: str) -> bool:
    ok = _ask(f"{question} [dim](y/N)[/] ").lower() == "y"
    if not ok:
        console.print("[dim]Cancelled.[/]")
    return ok


# --- Actions ---

def action_read(item: CurriculumItem) -> None:
    path = item.lesson_path
    if not path or not path.exists():
        console.print("\n[dim]No lesson found for this item.[/]")
        return
    open_page(console, path, "lesson")


def action_open_exercise(item: CurriculumItem) -> None:
    path = item.exercise_path
    if not path or not path.exists():
        console.print("\n[dim]No exercise file found for this item.[/]")
        return
    open_page(console, path, "exercise")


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


def action_verify(course: Course, item: CurriculumItem, state: dict, watching: bool = False) -> bool:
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
        key = "g" if _next_is_finished(course, item, state) else "n"
        console.print(f"When done experimenting, press [bold]{key}[/] to advance.\n")
    else:
        console.print(f"\n[red]FAIL: {len(result.failed_tests)}/{len(result.tests)} test(s) failed.[/] "
                      f"Fix and {'save' if watching else 'press [bold]v[/]'} to retry.\n")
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


def _save_answers(course: Course, results: list[TopicResult], final: bool = False) -> dict:
    """Save every answer, and with `final` the score of the final check. Returns the progress they were saved onto."""
    fresh = course.load_state()  # another terminal may have changed the progress while this one waited
    for outcome in (o for r in results for o in r.outcomes if not o.skipped):
        st.record_quiz(fresh, outcome.question_id, outcome.first_try)
    if final:
        st.record_final(fresh, results[0].correct, results[0].total)
    course.save_state(fresh)
    return fresh


def _ask_quiz(course: Course, topics: list[Topic], stage_id: str, state: dict) -> None:
    """Ask the topics, then a few questions from the stages before `stage_id`. Save every answer."""
    review = review_questions(course, state, stage_id)
    if review:
        topics = [*topics, Topic("review", "Review of earlier stages", review)]
    results = run_all(topics, course, console=console)
    # only the answers: the session reads the rest again at its next prompt
    state["quiz"] = _save_answers(course, results)["quiz"]
    render_summary(console, course, results)


def run_stage_quiz(course: Course, stage_id: str, state: dict) -> None:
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
    _ask_quiz(course, topics, stage_id, state)
    if state["current"]:  # after the last stage the finish screen shows the map
        action_map(course, state)
    console.print()


def action_quiz(course: Course, items: list[CurriculumItem]) -> None:
    topics = load_topics(items)
    if not topics:
        console.print("[dim]No quiz questions available yet.[/]")
        return
    # With every stage asked, items[0] is in the first stage: nothing comes before it to review.
    _ask_quiz(course, topics, items[0].stage_id, course.load_state())


def action_map(course: Course, state: dict) -> None:
    render_map(console, course, state)


def action_final(course: Course) -> None:
    """Ask the final check, save its answers and its score, and show the score of each stage."""
    questions = final_questions(course, course.load_state())
    if not questions:
        console.print("[dim]No quiz questions available yet.[/]")
        return
    result = run_topic(Topic("final", "Final check", questions), course, console=console)
    finished = not result.quit and result.total > 0
    state = _save_answers(course, [result], final=finished)
    if not finished:
        console.print("\n[dim]The final check was not answered to its end. Your answers are saved, a score is not.[/]")
        return

    table = Table(title="Final check by stage", border_style="bright_blue")
    table.add_column("Stage", style="bold")
    table.add_column("Score", justify="right")
    table.add_column("Read again")
    left = {o.question_id: o for o in result.outcomes}
    lessons = False
    for stage_id, in_stage in stage_questions(course).items():
        asked = [(q, left.pop(q.id)) for q in in_stage if q.id in left]
        if not asked:
            continue
        missed = (course.get_item(q.related_item) for q, outcome in asked if not outcome.first_try)
        again = dict.fromkeys(f"{course.get_index(item.id) + 1}. {item.title}" for item in missed if item)
        lessons = lessons or bool(again)
        answered = [outcome for _, outcome in asked if not outcome.skipped]
        table.add_row(escape(course.get_stage_items(stage_id)[0].stage_title),
                      f"{sum(o.first_try for o in answered)}/{len(answered)}", escape("\n".join(again)))
    console.print()
    console.print(table)
    if lessons:
        console.print(f"[dim]To read one again: [bold]g[/] and its number in the course, "
                      f"or [bold]{escape(course.name)} --go[/] and its number.[/]", highlight=False)
    action_map(course, state)


PLACEMENT_QUESTIONS = 5


def placement(course: Course) -> CurriculumItem | None:
    """Offer a test: the hardest question of each stage after the first, until one is missed.

    Returns the first item of the stage the learner chose to start at, or None to go on as usual. It is offered
    when the first stage is finished and never before, because that stage sets up the learner's computer.
    """
    later = list(stage_questions(course).items())[1:]
    asked = [min(questions, key=lambda q: HARD_FIRST.get(q.difficulty, 1))
             for _, questions in takewhile(lambda stage: stage[1], later[:PLACEMENT_QUESTIONS])]
    if not asked or _ask(
        "\n[bold]Do you know some of this course already?[/] A placement test of up to "
        f"{len(asked)} question{'s' * (len(asked) != 1)} shows where you can start.\n"
        "[bold]t[/]:placement-test, or Enter alone to go on ? "
    ).lower() != "t":
        return None
    right = ask_until_miss(asked, "Placement test", console=console)
    target = course.get_stage_items(later[min(right, len(later) - 1)][0])[0]
    if not right:
        console.print(f"[bold]{escape(target.stage_title)}[/] is the right place to go on.")
        return None
    if not _ask_yes(f"\nStart at [bold]{escape(target.stage_title)}[/]? "
                    "The stages you jump over stay open: the certificate still needs their exercises."):
        return None
    fresh = course.load_state()  # another terminal may have changed the progress while this one waited
    fresh["current"] = target.id
    course.save_state(fresh)
    return target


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
    open_page(console, write_curriculum_page(course), f"curriculum index ({len(course.items)} items)")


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


def _next_unfinished(course: Course, item: CurriculumItem | None, state: dict) -> CurriculumItem | None:
    """The first unfinished item after `item`. Past the last item the search goes on from the first."""
    after = course.get_index(item.id) + 1 if item else 0
    return next((i for i in course.items[after:] + course.items[:after] if st.is_unfinished(state, i.id)), None)


def action_go(
    course: Course, item: CurriculumItem | None, state: dict, target: str = ""
) -> CurriculumItem | None:
    """Go to item `target` (its number or id), or without one to the next unfinished item.

    `item` is where the learner is, None on the finish screen. Returns where they are now, None for the finish screen.
    """
    if target:
        found = course.find_item(target)
        if found:
            return _go_to(course, found, state)
        console.print(f"\n[red]No item '{escape(target)}'.[/] "
                      f"Type [bold]g[/] and a number from 1 to {len(course.items)}, such as [bold]g 2[/].")
        return item

    if item and item.id not in state["done"] and not _can_skip(item, state):
        return action_next(course, item, state, unfinished=True)  # finish it as n does, stage quiz included
    found = _next_unfinished(course, item, state)
    if not found:
        if not item:
            console.print("\n[dim]Every item is finished.[/]")
        state["current"] = ""
        course.save_state(state)
        return None
    if found is item:
        console.print("\n[dim]This is the only unfinished item.[/]")
        return item
    return _go_to(course, found, state)


def confirm_skip(course: Course, item: CurriculumItem, state: dict) -> bool:
    if not _can_skip(item, state):
        console.print("\n[dim]Nothing to skip here. Press [bold]n[/] to advance.[/]")
        return False
    note = f"\n[dim]{escape(course.skip_note)}[/]" if course.skip_note else ""
    return _ask_yes(
        "\n[yellow]Skip this exercise without checking it?[/] "
        f"It shows as Skip in [bold]{escape(course.name)} list[/] until you pass it.{note}\n"
    )


def action_next(
    course: Course, item: CurriculumItem, state: dict, skip: bool = False, unfinished: bool = False
) -> CurriculumItem | None:
    """Move to the following item, or with `unfinished` to the next unfinished one.

    After the last one: to the first unfinished item. Returns None when all are done.
    """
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
    if is_last:
        following = next((i for i in course.items if not st.is_done(state, i.id)), None)
    else:
        following = _next_unfinished(course, item, state) if unfinished else course.items[idx + 1]
    state["current"] = following.id if following else ""
    course.save_state(state)  # before the quiz, so a problem there cannot lose the step

    if course.is_last_in_stage(item) and not review:
        run_stage_quiz(course, item.stage_id, state)
        first_stage = course.get_stage_items(course.items[0].stage_id)
        # Only with the whole first stage finished: a skipped exercise there may be the setup a later stage needs.
        if course.placement and following and item in first_stage and not any(
                st.is_unfinished(state, i.id) for i in first_stage):
            following = placement(course) or following
    if following:
        if is_last:
            console.print("\n[yellow]Some items are not finished yet.[/] Going to the first one.")
        show_item(course, following, state)
    return following


def show_completion_screen(course: Course, state: dict) -> CurriculumItem | None:
    """List the exercises that are left, or offer the certificate. Name the next course. Then ask what to do.

    Returns the item to switch to, or None to exit.
    """
    left = unfinished_exercises(course, state)
    if left:
        numbers = [course.get_index(i.id) + 1 for i in left[:10]]
        body = (f"[bold yellow]You reached the end. {len(left)} exercise{'s' * (len(left) != 1)} left "
                "before you get your certificate:[/]\n")
        body += "".join(f"  {n:>2}. {escape(i.title)}\n" for n, i in zip(numbers, left))
        if len(left) > 10:
            body += f"  and {len(left) - 10} more: [bold]{escape(course.name)} list[/] shows them all\n"
        action = f"  [bold]g[/]  go to the next one ([bold]g {numbers[-1]}[/] goes to number {numbers[-1]})\n"
        keys = "[bold]g[/]:next-unfinished"
    else:
        body = "[bold green]You've completed all exercises![/]\n"
        action = "  [bold]c[/]  make your certificate\n"
        keys = "[bold]c[/]:certificate"
    body += ("\nWhat's next?\n" + action
             + "  [bold]f[/]  take the final check: questions from all stages, missed ones first\n"
             "  [bold]p[/]  go back and review previous lessons\n"
             "  [bold]r[/]  reset progress and start over\n"
             "  [bold]q[/]  quit")
    if following := next_courses(course):
        who = {"private": "private, for mentees", "public": "open to everyone"}
        body += "\n\nNext course: " + " or ".join(f"[bold]{c['title']}[/] ({who[c['visibility']]})" for c in following)
        body += "\nQuit, then run:"
        body += "".join(f"\n  [cyan]uv run learn install {c['slug']} --dir ..[/]" for c in following)
    action_map(course, state)
    console.print()
    console.print(Panel(
        body,
        title=escape(f"{course.name}  ·  {'End of the course' if left else 'Complete'}"),
        border_style="yellow" if left else "green",
    ), highlight=False)
    while True:
        console.print(f"\n{keys}  [bold]f[/]:final-check  [bold]p[/]:review  [bold]r[/]:reset  [bold]q[/]:quit ? ",
                      end="", highlight=False)
        try:
            typed = input().strip()
        except (KeyboardInterrupt, EOFError):
            console.print()
            return None
        state = course.load_state()  # another terminal may have changed the progress while this one waited
        cmd = typed.lower()
        if cmd in ("q", ""):
            console.print("See you next time!")
            return None
        if cmd.split()[:1] == ["g"]:
            chosen = action_go(course, None, state, typed[1:].strip())
            if chosen:
                return chosen
        elif cmd == "c" and not left:
            learner = _ask("Your name, as it should appear on the certificate: ")
            if learner:
                open_page(console, write_certificate(course, learner, preview=False), "certificate")
            else:
                console.print("[dim]No name, no certificate. Press [bold]c[/] to try again.[/]")
        elif cmd == "f":
            action_final(course)
        elif cmd == "p":
            return _go_to(course, course.items[-1], state)
        elif cmd == "r":
            if _ask_yes("[yellow]Reset progress and start over?[/]"):
                return _restart(course)
        else:
            console.print(f"[dim]Unknown command: '{escape(cmd)}'[/]")


def _restart(course: Course) -> CurriculumItem:
    console.print("\n[green]Progress reset.[/]")
    return _go_to(course, course.items[0], course.new_state())


# --- Interactive session ---

def interactive_session(course: Course) -> None:
    state = course.load_state()
    course.save_state(state)
    hints_seen: dict[str, int] = {}  # item id -> hints shown in this session
    watching = False  # autocheck: stays on from one exercise to the next
    checked: dict[str, int] = {}  # item id -> the save of its file that autocheck looked at last
    item = course.get_item(state["current"])
    if item:
        show_item(course, item, state)
        if course.placement and state == course.new_state():
            console.print(f"[dim]Do you know some of this course already? After {escape(item.stage_title)} "
                          "you can take a placement test and jump ahead.[/]")
    else:
        item = show_completion_screen(course, state)

    while item:
        state = course.load_state()
        watch = watch_path(item) if watching else None
        if watch:
            checked.setdefault(item.id, _saved_at(watch))  # before the prompt asks for a save
        try:
            show_prompt(course, item, state, bool(watch))
            typed = read_command(watch, checked.get(item.id, 0)).strip()
        except (KeyboardInterrupt, EOFError) as stop:
            if watch and isinstance(stop, KeyboardInterrupt):  # Ctrl-C ends autocheck first, then the course
                console.print()
                typed = "w"
            else:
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
            if watch:
                checked[item.id] = _saved_at(watch)  # before the check: a save while it runs starts the next one
            try:
                action_verify(course, item, state, watching=bool(watch))
            except KeyboardInterrupt:  # Ctrl-C ends a slow check, not the course
                console.print("\n[yellow]Check stopped.[/]")
        elif cmd == "w":
            if not watching and not watch_path(item):
                console.print("\n[dim]Autocheck needs an exercise file that you edit. This item has none.[/]")
                continue
            watching = not watching
            checked.clear()  # only a save from now on counts
            if not watching:
                console.print("\n[dim]Autocheck is off.[/]")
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
                checked.pop(item.id, None)  # the reset is not a save by the learner
        elif cmd == "r":
            if _ask_yes("\n[yellow]Reset progress and jump back to step 1?[/]"):
                item = _restart(course)
        else:
            console.print(f"\n[dim]Unknown command: '{escape(cmd)}'[/]")
