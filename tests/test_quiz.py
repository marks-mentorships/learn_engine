import io
import re

import pytest
import yaml
from rich.console import Console

from learn_engine.quiz import Question, check_answer, load_topics, relabel, render_summary, run_all, shown_options


@pytest.fixture
def topic(course):
    return load_topics(course.items)[0]


def play(course, topics, choose):
    """Run the quiz, answering each question with choose(question). Returns results and the printed text."""
    out = io.StringIO()
    console = Console(file=out, width=200)
    questions = {q.prompt: q for t in topics for q in t.questions}

    def answer():
        prompt = max(questions, key=out.getvalue().rfind)
        return choose(questions[prompt])

    results = run_all(topics, course, console=console, input_fn=answer)
    render_summary(console, course, results)
    return results, out.getvalue()


def right_letter(q):
    return next(letter for letter, option_id in shown_options(q).items() if option_id == q.answer)


def test_a_file_shared_by_two_items_is_asked_once(course):
    assert [i.id for i in course.items if i.quiz_path] == ["say_hello", "recap"]
    assert [t.title for t in load_topics(course.items)] == ["First Steps"]


def test_a_stage_file_is_found_from_the_items_that_name_it(course):
    # The file is quiz/stage0.yaml, not quiz/<item id>.yaml.
    assert [q.id for q in load_topics([course.get_item("recap")])[0].questions] == ["q1", "q2"]


def test_an_empty_or_missing_quiz_file_is_no_questions(course):
    path = course.root / "quiz" / "stage0.yaml"
    path.write_text("")
    assert load_topics(course.items)[0].questions == []
    path.unlink()
    assert load_topics(course.items) == []


def test_right_answers_score_and_letters_follow_the_shuffle(course, topic):
    results, _ = play(course, [topic], right_letter)
    assert (results[0].correct, results[0].total) == (2, 2)


def test_wrong_answers_show_the_right_option_and_the_lesson(course, topic):
    results, text = play(course, [topic], lambda q: next(x for x in shown_options(q) if x != right_letter(q)))
    q1 = topic.questions[0]
    assert results[0].correct == 0
    assert f"Answer: {right_letter(q1)}) rm [/tmp/x]" in text
    assert "Review these lessons" in text and "lessons/welcome.html" in text


def test_brackets_in_quiz_text_are_printed_as_written(course, topic):
    _, text = play(course, [topic], right_letter)
    assert "Which one clears [/tmp/x]?" in text and "ls [learn]" in text


def test_skip_and_quit(course, topic):
    results, _ = play(course, [topic], lambda q: "s")
    assert results[0].total == 0 and len(results[0].outcomes) == 2
    results, _ = play(course, [topic, topic], lambda q: "q")
    assert len(results) == 1 and results[0].quit


@pytest.mark.parametrize("typo", ["", "x", "ab", "1"])
def test_an_answer_that_is_not_an_option_is_asked_again(course, topic, typo):
    typed = []

    def typo_then_right(q):
        typed.append(q.id)
        return typo if typed.count(q.id) == 1 else right_letter(q)

    results, text = play(course, [topic], typo_then_right)
    assert (results[0].correct, results[0].total) == (2, 2) and len(typed) == 4
    assert "Type one of: a/b/c/d, s or q." in text


def test_the_prompt_says_to_press_enter(course, topic):
    assert "then Enter" in play(course, [topic], right_letter)[1]


def test_the_summary_names_missed_questions_by_their_text(course, topic):
    _, text = play(course, [topic], lambda q: next(x for x in shown_options(q) if x != right_letter(q)))
    review = text.split("Review these lessons")[1]
    assert "Which one clears [/tmp/x]?" in review and "q1" not in review


def test_option_order_is_fixed_per_question_and_spreads_the_right_answer():
    questions = [Question(f"q{i}", "?", "b", dict(a="1", b="2", c="3", d="4")) for i in range(200)]
    assert [shown_options(q) for q in questions] == [shown_options(q) for q in questions]
    assert shown_options(questions[0]) == {"a": "d", "b": "b", "c": "a", "d": "c"}  # the same on every machine
    letters = [right_letter(q) for q in questions]
    assert all(30 <= letters.count(x) <= 70 for x in "abcd")
    assert all(check_answer(q, f" {right_letter(q).upper()} ") for q in questions)
    assert not any(check_answer(q, "x") for q in questions)


def test_true_and_false_keep_their_order(topic):
    assert shown_options(topic.questions[1]) == {"a": "a", "b": "b"}


def test_letters_in_an_explanation_follow_the_shuffle(topic):
    q = topic.questions[0]
    letter = {option_id: shown for shown, option_id in shown_options(q).items()}
    assert letter != {x: x for x in "abcd"}, "pick another id: this question is not shuffled"
    assert relabel(q.explanation, q) == (
        f"Only option {letter['a']} deletes. Options {letter['b']}, {letter['c']} and {letter['d']} change nothing.")
    assert relabel("Pick an optional a. The options are here.", q) == "Pick an optional a. The options are here."


def test_quiz_file_with_unquoted_values_loads(course):
    path = course.root / "quiz" / "stage0.yaml"
    data = yaml.safe_load(path.read_text())
    data["questions"] = [{"id": 1, "prompt": 5, "options": {"a": 1, "b": 2}, "answer": "a"}]
    path.write_text(yaml.safe_dump(data))
    results, text = play(course, load_topics(course.items), right_letter)
    assert results[0].correct == 1 and re.search(r"\) 2\b", text)
