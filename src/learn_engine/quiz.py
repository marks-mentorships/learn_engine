"""Load quiz files, ask their questions in the terminal and add up the score."""

from __future__ import annotations

import random
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from itertools import takewhile
from pathlib import Path
from typing import Any

import yaml
from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from learn_engine.course import Course
from learn_engine.curriculum import CurriculumItem


@dataclass
class Question:
    id: str
    prompt: str
    answer: Any                 # the id of the right option
    options: dict[str, str]     # option id -> text, as written in the quiz file
    difficulty: str = "medium"
    explanation: str = ""
    related_item: str = ""


@dataclass
class Topic:
    key: str
    title: str
    questions: list[Question] = field(default_factory=list)


# --- Loading ---

def load_topic(path: Path) -> Topic:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Topic(
        key=path.stem,
        title=str(data.get("topic", path.stem)).replace("_", " ").title(),
        questions=[
            Question(
                id=str(raw["id"]),
                prompt=str(raw["prompt"]),
                answer=str(raw["answer"]),
                options={str(k): str(v) for k, v in raw["options"].items()},
                difficulty=str(raw.get("difficulty", "medium")),
                explanation=str(raw.get("explanation", "")),
                related_item=str(raw.get("related_item", "")),
            )
            for raw in data.get("questions") or []
        ],
    )


def load_topics(items: Iterable[CurriculumItem]) -> list[Topic]:
    """One topic per quiz file, even when several items name the same file."""
    paths = dict.fromkeys(item.quiz_path.resolve() for item in items if item.quiz_path)
    return [load_topic(path) for path in paths]


def stage_questions(course: Course) -> dict[str, list[Question]]:
    """Stage id -> the questions of the quiz files its items name, in the order of the course."""
    stage_ids = dict.fromkeys(item.stage_id for item in course.items)
    return {stage_id: [q for topic in load_topics(course.get_stage_items(stage_id)) for q in topic.questions]
            for stage_id in stage_ids}


def _need(state: dict) -> Callable[[Question], tuple[int, int]]:
    """A sort key: the last answer wrong first, then never answered, then answered right the longest time ago."""
    # The file holds the answers in the order they were given, so a position is more exact than a date.
    last = {question_id: (right, position) for position, (question_id, right, _) in enumerate(state.get("quiz", []))}

    def need(q: Question) -> tuple[int, int]:
        right, position = last.get(q.id, (None, 0))
        return {False: 0, None: 1, True: 2}[right], position

    return need


def review_questions(course: Course, state: dict, stage_id: str, k: int = 3) -> list[Question]:
    """Up to `k` questions from the stages before `stage_id`, those the learner needs most first.

    First the ones whose last answer was wrong, then the ones never answered, then the ones answered
    right the longest time ago.
    """
    own = {item.quiz_path for item in course.get_stage_items(stage_id)}
    earlier = [item for item in takewhile(lambda item: item.stage_id != stage_id, course.items)
               if item.quiz_path not in own]
    return sorted((q for topic in load_topics(earlier) for q in topic.questions), key=_need(state))[:k]


HARD_FIRST = {"hard": 0, "medium": 1, "easy": 2}


def final_questions(course: Course, state: dict, n: int = 20) -> list[Question]:
    """Up to `n` questions from all stages, for the final check.

    Every stage gives its first choice before any stage gives a second one. A stage's first choice is a
    question the learner missed, then a hard one.
    """
    need = _need(state)

    def rank(q: Question) -> tuple[int, int, int]:
        missed, position = need(q)
        return missed, HARD_FIRST.get(q.difficulty, 1), position

    choices: dict[str, tuple[tuple, Question]] = {}  # by question id: a file that two stages name is asked once
    for questions in stage_questions(course).values():
        for turn, q in enumerate(sorted(questions, key=rank)):
            choices.setdefault(q.id, ((turn, *rank(q)), q))
    return [q for _, q in sorted(choices.values(), key=lambda choice: choice[0])[:n]]


# --- Options as the learner sees them ---

def shown_options(q: Question) -> dict[str, str]:
    """Map each displayed letter to an option id, in an order that is fixed for the question.

    The order hides where the right answer sits in the quiz file. True and False keep their order.
    """
    ids = list(q.options)
    if {text.strip().lower() for text in q.options.values()} != {"true", "false"}:
        random.Random(q.id).shuffle(ids)
    return {chr(ord("a") + i): option_id for i, option_id in enumerate(ids)}


_OPTION_REFERENCE = re.compile(r"\b([Oo]ptions?\s+)([a-z]\b(?:(?:,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)[a-z]\b)*)")


def relabel(text: str, q: Question) -> str:
    """Rewrite "option b" in an explanation to the letter the learner saw for it."""
    letters = {option_id: letter for letter, option_id in shown_options(q).items()}

    def swap(match: re.Match) -> str:
        return match[1] + re.sub(r"\b[a-z]\b", lambda m: letters.get(m[0], m[0]), match[2])

    return _OPTION_REFERENCE.sub(swap, text)


def check_answer(q: Question, letter: str) -> bool:
    """Whether the displayed letter the learner typed stands for the right option."""
    return shown_options(q).get(letter.strip().lower()) == q.answer


# --- Results ---

@dataclass
class AnswerOutcome:
    question_id: str
    topic: str
    correct: bool               # the last pick was the right option
    skipped: bool = False
    tries: int = 1

    @property
    def first_try(self) -> bool:
        """Right at the first pick: the only answer that counts as known."""
        return self.correct and self.tries == 1


@dataclass
class TopicResult:
    topic: Topic
    outcomes: list[AnswerOutcome] = field(default_factory=list)
    quit: bool = False

    @property
    def correct(self) -> int:
        return sum(1 for o in self.outcomes if o.first_try)

    @property
    def second_try(self) -> int:
        return sum(1 for o in self.outcomes if o.correct and not o.first_try)

    @property
    def total(self) -> int:
        return sum(1 for o in self.outcomes if not o.skipped)

    @property
    def failed_ids(self) -> list[str]:
        return [o.question_id for o in self.outcomes if not o.correct and not o.skipped]

    @property
    def score_pct(self) -> float:
        return (self.correct / self.total * 100.0) if self.total else 0.0


# --- Running ---

def _render_question(console: Console, q: Question, idx: int, total: int, topic_title: str, tried: str = "") -> None:
    """Show the question. `tried` is the letter of a wrong first pick: it is shown dimmed."""
    header = f"[cyan][{idx}/{total}][/] [dim]{escape(topic_title)}[/]  ·  [dim]{escape(q.difficulty)}[/]"
    if tried:
        header += "  ·  [yellow]second try[/]"
    options = "\n".join(
        ("  [dim]{}) {}[/]" if letter == tried else "  [bold]{}[/]) {}").format(letter, escape(q.options[oid]))
        for letter, oid in shown_options(q).items()
    )
    console.print()
    console.print(Panel(f"{header}\n\n{escape(q.prompt)}\n\n{options}", border_style="bright_blue"))


def _render_lesson(console: Console, course: Course, q: Question) -> None:
    item = course.get_item(q.related_item)
    if item and item.lesson_path:
        console.print(f"[dim]Related lesson:[/] [cyan]{escape(str(item.lesson_path))}[/]")


def _render_feedback(console: Console, course: Course, q: Question, correct: bool, tries: int = 1) -> None:
    if correct:
        console.print(f"\n[green]PASS: Correct{' on the second try' * (tries > 1)}.[/]")
    else:
        letter = next((letter for letter, oid in shown_options(q).items() if oid == q.answer), "?")
        text = escape(q.options.get(q.answer, ""))
        console.print(f"\n[red]FAIL: Incorrect.[/] Answer: [bold]{letter}) {text}[/]")
    console.print(Markdown(relabel(q.explanation, q)))
    _render_lesson(console, course, q)


def _read_pick(console: Console, letters: list[str], input_fn: Callable[[], str]) -> str:
    """What the learner typed: one of `letters`, "s" or "q"."""
    choices = "/".join(letters)
    raw = None
    while raw not in {*letters, "s", "q"}:
        if raw is not None:
            console.print(f"[yellow]Type one of: {choices}, s or q.[/]")
        console.print(f"Answer ({choices}) · [bold]s[/]:skip  [bold]q[/]:quit, then Enter ? ", end="")
        try:
            raw = input_fn().strip().lower()
        except (EOFError, KeyboardInterrupt):
            raw = "q"
    return raw


def run_topic(
    topic: Topic,
    course: Course,
    *,
    console: Console,
    rng: random.Random | None = None,
    input_fn: Callable[[], str] = input,
) -> TopicResult:
    questions = list(topic.questions)
    (rng or random.Random()).shuffle(questions)

    console.print(Panel(
        f"[bold]{escape(topic.title)}[/]\n{len(questions)} question(s)",
        title="Quiz",
        border_style="magenta",
    ))

    result = TopicResult(topic=topic)
    for i, q in enumerate(questions, 1):
        _render_question(console, q, i, len(questions), topic.title)
        letters = list(shown_options(q))
        raw = _read_pick(console, letters, input_fn)
        tries = 1
        # One more try before the answer shows. With two options, the other one is the answer.
        if raw in letters and not check_answer(q, raw) and len(letters) > 2:
            console.print("\n[yellow]Not that one.[/] Think again: you have one more try.")
            _render_lesson(console, course, q)
            _render_question(console, q, i, len(questions), topic.title, tried=raw)
            again = _read_pick(console, [letter for letter in letters if letter != raw], input_fn)
            if again == "q":
                result.outcomes.append(AnswerOutcome(q.id, topic.key, correct=False))  # the first pick was an answer
                raw = "q"
            elif again != "s":  # s gives up the second try: the wrong pick stands and the answer shows
                raw, tries = again, 2
        if raw == "q":
            result.quit = True
            break
        if raw == "s":
            result.outcomes.append(AnswerOutcome(q.id, topic.key, correct=False, skipped=True))
            console.print("[yellow]Skipped.[/]")
            continue
        correct = check_answer(q, raw)
        _render_feedback(console, course, q, correct, tries)
        result.outcomes.append(AnswerOutcome(q.id, topic.key, correct=correct, tries=tries))

    console.print()
    console.print(
        f"[bold]{escape(topic.title)}[/]: "
        f"[green]{result.correct}[/]/[bold]{result.total}[/]  "
        f"([cyan]{result.score_pct:.0f}%[/])"
        + (f"  ·  {result.second_try} more on the second try" if result.second_try else "")
    )
    return result


def ask_until_miss(questions: list[Question], title: str, *, console: Console,
                   input_fn: Callable[[], str] = input) -> int:
    """Ask the questions in order, one try each, and stop at the first that is not answered right.

    Returns how many were right. It shows no answer and no explanation: it measures, it does not teach.
    """
    for right, q in enumerate(questions):
        _render_question(console, q, right + 1, len(questions), title)
        pick = _read_pick(console, list(shown_options(q)), input_fn)
        if not check_answer(q, pick):
            console.print(f"\n{'' if pick in ('s', 'q') else '[yellow]Not right.[/] '}The test stops here.")
            return right
        console.print("\n[green]Right.[/]")
    return len(questions)


def run_all(topics: list[Topic], course: Course, *, console: Console, **kwargs) -> list[TopicResult]:
    results: list[TopicResult] = []
    for topic in topics:
        if not topic.questions:
            continue
        results.append(run_topic(topic, course, console=console, **kwargs))
        if results[-1].quit:
            break
    return results


def render_summary(console: Console, course: Course, results: list[TopicResult]) -> None:
    if not results:
        console.print("[dim]No results to summarize.[/]")
        return

    table = Table(title="Quiz Summary", border_style="bright_blue")
    table.add_column("Topic", style="bold")
    table.add_column("Score", justify="right")
    table.add_column("Pct", justify="right")
    second = sum(r.second_try for r in results)  # the score counts first tries only: show the others apart
    if second:
        table.add_column("Second try", justify="right")
    for r in results:
        table.add_row(escape(r.topic.title), f"{r.correct}/{r.total}", f"{r.score_pct:.0f}%",
                      *([str(r.second_try)] if second else []))
    correct, asked = sum(r.correct for r in results), sum(r.total for r in results)
    table.add_section()
    table.add_row("[bold]Overall[/]", f"{correct}/{asked}", f"{correct / asked * 100 if asked else 0:.0f}%",
                  *([str(second)] if second else []))
    console.print()
    console.print(table)

    if any(r.failed_ids for r in results):
        console.print("\n[dim]Review these lessons:[/]")
    for r in results:
        for q in (q for q in r.topic.questions if q.id in r.failed_ids):
            item = course.get_item(q.related_item)
            path = (item.lesson_path if item else None) or q.related_item
            console.print(f"  [red]•[/] {escape(' '.join(q.prompt.split()))}  →  [cyan]{escape(str(path))}[/]")
