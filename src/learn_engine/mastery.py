"""The mastery map: what the learner has proved in each stage, as a level from 0 to 5.

1 started. 2 every item finished: each exercise passed, none skipped. 3 the stage's quiz passed. 4 the last answer
to a question that came back was right. 5 the last two were, or every question the final check asked was right.
A level needs the one below it, so a skipped exercise keeps a stage at 1 whatever the quiz says.
"""

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from learn_engine import state as st
from learn_engine.course import Course
from learn_engine.quiz import stage_questions


def _quiz_levels(question_ids: set[str], state: dict) -> int:
    """0 until the stage's quiz is passed, then 1, 2 or 3.

    Passed: 80% of the stage's questions right at the first try, the last answer to each one counting. It
    stays passed. After that only answers to a question asked before count: a wrong one takes back what
    the right ones gave.
    """
    final_of = {position: final for final, (_, asked, _, after) in enumerate(state.get("final", []))
                for position in range(max(after - asked, 0), after)}
    last: dict[str, bool] = {}
    all_right: dict[int, bool] = {}  # per final check: every question of this stage in it was right
    passed, in_a_row = False, 0
    for position, (question_id, right, _) in enumerate(state.get("quiz", [])):
        if question_id not in question_ids:
            continue
        again = question_id in last
        last[question_id] = right
        passed = passed or 5 * sum(last.values()) >= 4 * len(question_ids)
        if position in final_of:
            final = final_of[position]
            all_right[final] = all_right.get(final, True) and right
            in_a_row = 2 if all_right[final] else 0
        elif again:
            in_a_row = in_a_row + 1 if right else 0
    return 1 + min(in_a_row, 2) if passed else 0


def stage_levels(course: Course, state: dict) -> dict[str, int]:
    """Stage id -> level, in the order of the course."""
    levels = {}
    for stage_id, questions in stage_questions(course).items():
        items = course.get_stage_items(stage_id)
        if all(st.is_verified(state, i.id) if i.has_verifier else st.is_done(state, i.id) for i in items):
            levels[stage_id] = 2 + _quiz_levels({q.id for q in questions}, state)
        else:
            levels[stage_id] = int(any(st.is_done(state, i.id) or st.is_skipped(state, i.id) for i in items))
    return levels


def _bar(filled: int) -> str:
    return "[[green]" + "#" * filled + "[/]" + "-" * (10 - filled) + "]"


def render_map(console: Console, course: Course, state: dict) -> None:
    levels = stage_levels(course, state)
    current = course.get_item(state["current"])
    percent = 100 * sum(levels.values()) // (5 * len(levels))
    table = Table.grid(padding=(0, 2))
    for stage_id, level in levels.items():
        here = "[yellow]<- you are here[/]" if current and current.stage_id == stage_id else ""
        table.add_row(" ", escape(course.get_stage_items(stage_id)[0].stage_title), _bar(2 * level), f"{level}/5", here)
    # highlight=False: Rich would colour the numbers
    console.print(f"\n[bold]Mastery map[/]  ·  overall {_bar(percent // 10)}  {percent}%\n", highlight=False)
    console.print(table, highlight=False)
    console.print("\n[dim]  1 started · 2 every exercise passed · 3 quiz 80% right at the first try\n"
                  "  4 right when a question came back · 5 twice in a row, or in the final check[/]", highlight=False)
    if state.get("final"):
        right, asked, day, _ = state["final"][-1]
        console.print(f"  Final check: [bold]{right}/{asked}[/] on {escape(day)}", highlight=False)
