import io
import re
from collections import Counter

import pytest
import yaml
from rich.console import Console

from learn_engine.quiz import (
    Question,
    Topic,
    check_answer,
    load_topics,
    relabel,
    render_summary,
    review_questions,
    run_all,
    shown_options,
)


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


def wrong_letters(q):
    return [letter for letter in shown_options(q) if letter != right_letter(q)]


def picks(*plan):
    """Answer each question with the steps of `plan` in turn: "wrong" (another wrong letter each time), "right" or a key."""
    asked = Counter()

    def choose(q):
        step = plan[asked[q.id]]
        asked[q.id] += 1
        wrong = wrong_letters(q)
        return {"right": right_letter(q), "wrong": wrong[(asked[q.id] - 1) % len(wrong)]}.get(step, step)

    return choose


def only(topic, question_id):
    return Topic(topic.key, topic.title, [q for q in topic.questions if q.id == question_id])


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


def test_two_wrong_picks_show_the_right_option_and_the_lesson(course, topic):
    results, text = play(course, [topic], picks("wrong", "wrong"))
    q1 = topic.questions[0]
    assert results[0].correct == 0 and results[0].second_try == 0
    assert [o.tries for o in results[0].outcomes if o.question_id == "q1"] == [2]
    assert f"Answer: {right_letter(q1)}) rm [/tmp/x]" in text
    assert "Review these lessons" in text and "lessons/welcome.html" in text


def test_a_first_wrong_pick_gets_one_more_try_and_no_answer(course, topic):
    q1 = topic.questions[0]
    results, text = play(course, [only(topic, "q1")], picks("wrong", "right"))
    first, second = text.split("Not that one.")
    assert "Answer:" not in text and "PASS" not in first
    assert "lessons/welcome.html" in second.split("second try")[0]  # the lesson is named before the question returns
    assert f"Answer ({'/'.join(shown_options(q1))})" in first
    assert f"Answer ({'/'.join(x for x in shown_options(q1) if x != wrong_letters(q1)[0])})" in second
    assert "PASS: Correct on the second try." in second and "Only option" in second


def test_the_score_counts_first_tries_and_shows_second_tries_apart(course, topic):
    results, text = play(course, [only(topic, "q1")], picks("wrong", "right"))
    outcome = results[0].outcomes[0]
    assert (outcome.correct, outcome.tries, outcome.first_try) == (True, 2, False)
    assert (results[0].correct, results[0].second_try, results[0].total, results[0].failed_ids) == (0, 1, 1, [])
    assert "First Steps: 0/1  (0%)  ·  1 more on the second try" in text
    assert "Second try" in text and "Review these lessons" not in text
    assert "Second try" not in play(course, [topic], right_letter)[1]


def test_the_pick_that_was_wrong_cannot_be_picked_again(course, topic):
    q1 = topic.questions[0]
    wrong = wrong_letters(q1)[0]
    results, text = play(course, [only(topic, "q1")], picks(wrong, wrong, "right"))
    left = "/".join(x for x in shown_options(q1) if x != wrong)
    assert f"Type one of: {left}, s or q." in text and results[0].outcomes[0].tries == 2


def test_a_question_with_two_options_gets_one_try(course, topic):
    results, text = play(course, [only(topic, "q2")], picks("wrong"))
    assert "Not that one." not in text and "Answer: b) False" in text
    assert (results[0].correct, results[0].total, results[0].outcomes[0].tries) == (0, 1, 1)


def test_skip_or_quit_at_the_second_try_keeps_the_wrong_pick(course, topic):
    results, text = play(course, [only(topic, "q1")], picks("wrong", "s"))
    outcome = results[0].outcomes[0]
    assert "Answer: " in text and "Skipped." not in text  # giving up the second try shows the answer
    assert (outcome.correct, outcome.skipped, results[0].total) == (False, False, 1)
    results, text = play(course, [only(topic, "q1")], picks("wrong", "q"))
    assert results[0].quit and "Answer: " not in text
    assert [(o.correct, o.skipped) for o in results[0].outcomes] == [(False, False)]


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
    _, text = play(course, [topic], picks("wrong", "wrong"))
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


# --- Questions that come back ---

def four_questions(course):
    path = course.root / "quiz" / "stage0.yaml"
    question = {"prompt": "?", "options": {"a": "1", "b": "2", "c": "3"}, "answer": "a"}
    path.write_text(yaml.safe_dump({"questions": [{"id": f"q{n}", **question} for n in (1, 2, 3, 4)]}))


def test_review_takes_missed_questions_first_then_new_ones_then_the_oldest_right_one(course):
    four_questions(course)
    state = course.new_state()
    assert [q.id for q in review_questions(course, state, "stage_1")] == ["q1", "q2", "q3"]
    # q1 never answered. q2 right, then wrong. q3 and q4 right, q4 first. All on one day: the order in the file decides.
    state["quiz"] = [("q4", False, "2026-01-01"), ("q4", True, "2026-01-01"), ("q2", True, "2026-01-01"),
                     ("q3", True, "2026-01-01"), ("q2", False, "2026-01-01")]
    assert [q.id for q in review_questions(course, state, "stage_1")] == ["q2", "q1", "q4"]
    assert [q.id for q in review_questions(course, state, "stage_1", k=1)] == ["q2"]


def test_review_asks_only_about_earlier_stages(course):
    four_questions(course)
    assert review_questions(course, course.new_state(), "stage_0") == []
    # A quiz file that the stage itself names is not an earlier one.
    path = course.root / "curriculum.yaml"
    path.write_text(path.read_text().replace("verifier: file\n", "verifier: file\n        quiz: quiz/stage0.yaml\n"))
    assert review_questions(type(course)(course.root, name="demo-learn"), course.new_state(), "stage_1") == []
