"""The mastery map, the final check and the placement test."""

import re

import pytest
import yaml

from learn_engine import Course
from learn_engine import state as st
from learn_engine.mastery import stage_levels
from learn_engine.quiz import final_questions

BAR = re.compile(r"\[#*-*\]  (\d)/5")


def build(root, stages=3, questions=8, keys="ab"):
    """A course of stages s0, s1, ...: a lesson, then an exercise that ends the stage with a quiz.

    The questions are true or false, so a typed letter is always the same option. The right key of a stage is
    the next one of `keys`: a in stages with an even number, b in the others. The last question of each stage
    is the hard one.
    """
    curriculum = []
    for n in range(stages):
        curriculum.append({"id": f"s{n}", "title": f"Stage {n} — Topic {n}", "items": [
            {"id": f"l{n}", "type": "lesson", "file": "lessons/welcome.html"},
            {"id": f"e{n}", "type": "exercise", "lesson": "lessons/welcome.html", "verifier": "file",
             "quiz": f"quiz/s{n}.yaml"},
        ]})
        (root / "quiz" / f"s{n}.yaml").write_text(yaml.safe_dump({"questions": [
            {"id": f"s{n}q{k}", "prompt": f"Stage {n}, question {k}?", "options": {"a": "True", "b": "False"},
             "answer": keys[n % len(keys)], "related_item": f"l{n}", "difficulty": "hard" if k == questions else "easy"}
            for k in range(1, questions + 1)]}))
    (root / "curriculum.yaml").write_text(yaml.safe_dump({"stages": curriculum}, allow_unicode=True))
    return Course(root, name="demo-learn")


def finished(course, *stages, right=8, of=8):
    """Progress with these stages finished, and `right` of the `of` questions of each answered right."""
    state = course.new_state()
    for n in stages:
        st.mark_done(state, f"l{n}")
        st.mark_done(state, f"e{n}")
        st.mark_verified(state, f"e{n}")
        state["quiz"] += [(f"s{n}q{k}", k <= right, "2026-12-30") for k in range(1, of + 1)]
    return state


def saved(root):
    return (root / "progress.txt").read_text().split("\n\n", 1)[1].split()


# --- Levels ---

def test_a_stage_is_at_0_until_it_is_started_and_at_2_when_every_item_is_finished(root):
    course = build(root)
    state = course.new_state()
    assert stage_levels(course, state) == {"s0": 0, "s1": 0, "s2": 0}
    st.mark_done(state, "l0")
    assert stage_levels(course, state)["s0"] == 1
    st.mark_verified(state, "e0")
    assert stage_levels(course, state) == {"s0": 2, "s1": 0, "s2": 0}
    st.unmark_verified(state, "e0")  # the exercise was reset: its pass is gone
    assert stage_levels(course, state)["s0"] == 1


def test_a_skipped_exercise_keeps_a_stage_at_1(root):
    course = build(root)
    state = finished(course, 0)
    assert stage_levels(course, state)["s0"] == 3
    st.unmark_verified(state, "e0")
    st.mark_skipped(state, "e0")
    assert stage_levels(course, state)["s0"] == 1  # the quiz was 8 of 8, and it does not count
    st.mark_verified(state, "e0")
    assert stage_levels(course, state)["s0"] == 3


@pytest.mark.parametrize("right, level", [(8, 3), (7, 3), (6, 2), (0, 2)])  # 7 of 8 is 87%, 6 of 8 is 75%
def test_a_quiz_at_80_percent_gives_3(root, right, level):
    course = build(root)
    assert stage_levels(course, finished(course, 0, right=right))["s0"] == level


def test_a_quiz_without_all_its_answers_is_not_passed(root):
    course = build(root)
    state = finished(course, 0)
    state["quiz"] = state["quiz"][:6]  # the learner left the quiz after 6 right answers
    assert stage_levels(course, state)["s0"] == 2


def test_a_right_review_gives_4_a_wrong_one_3_again_and_two_right_give_5(root):
    course = build(root)
    state = finished(course, 0, 1)
    state["quiz"].append(("s0q1", True, "2026-12-31"))
    assert stage_levels(course, state) == {"s0": 4, "s1": 3, "s2": 0}
    state["quiz"].append(("s0q2", False, "2026-12-31"))
    assert stage_levels(course, state)["s0"] == 3
    state["quiz"] += [("s0q2", True, "2027-01-01"), ("s1q1", False, "2027-01-01"), ("s0q3", True, "2027-01-01")]
    assert stage_levels(course, state) == {"s0": 5, "s1": 3, "s2": 0}  # another stage's answer does not break the row


def test_a_missed_quiz_is_passed_by_the_answers_that_come_later(root):
    course = build(root)
    state = finished(course, 0, right=6)
    state["quiz"].append(("s0q7", True, "2026-12-31"))  # now 7 of 8 by the last answer to each question
    assert stage_levels(course, state)["s0"] == 4


def test_a_stage_right_in_the_final_check_is_at_5(root):
    course = build(root)
    state = finished(course, 0, 1)
    state["quiz"] += [("s0q1", True, "2026-12-31"), ("s1q1", True, "2026-12-31"), ("s1q2", False, "2026-12-31")]
    st.record_final(state, 2, 3)
    assert stage_levels(course, state) == {"s0": 5, "s1": 3, "s2": 0}  # s1 missed one of its two questions
    state["final"] = [(2, 3, "2026-12-31", 0)]  # an older engine moved the line: these are review answers now
    assert stage_levels(course, state)["s0"] == 4
    course.save_state(state)
    assert stage_levels(course, course.load_state())["s0"] == 4


def test_a_stage_without_a_quiz_stops_at_2(root):
    course = build(root)
    (root / "quiz" / "s0.yaml").unlink()
    assert stage_levels(course, finished(course, 0))["s0"] == 2


# --- The map ---

def test_map_prints_one_bar_per_stage(cli, root):
    course = build(root)
    state = finished(course, 0)
    state["current"] = "l1"
    course.save_state(state)
    out = cli("map")
    assert BAR.findall(out) == ["3", "0", "0"]
    assert "[######----]  3/5" in out and out.count("<- you are here") == 1
    assert "overall [##--------]  20%" in out and "Final check:" not in out
    assert re.search(r"Stage 1 — Topic 1 +\[-{10}\]  0/5  <- you are here", out)


def test_the_map_shows_after_a_stage_quiz_and_once_at_the_end_of_the_course(cli, root, progress):
    build(root, stages=2)
    progress("e0", "l0", "verified:e0")
    out = cli(keys="n\nq\nq\n")  # the end of stage 0, out of its quiz, out of the course
    assert out.count("Mastery map") == 1 and BAR.findall(out) == ["2", "0"]
    assert out.index("Time for a quick quiz") < out.index("Mastery map") < out.index("[3/4]")
    progress("e1", "l0", "e0", "l1", "verified:e0", "verified:e1")
    out = cli(keys="n\nq\nq\n")  # the end of the course: the finish screen shows the map
    assert out.count("Mastery map") == 1 and out.index("Mastery map") < out.index("completed all exercises")
    assert cli(keys="q\n").count("Mastery map") == 1  # and again when the learner comes back


# --- The final check ---

def test_final_questions_come_from_all_stages_missed_and_hard_ones_first(root):
    course = build(root, stages=2, questions=15)
    state = course.new_state()
    questions = final_questions(course, state)
    assert len(questions) == 20 and [q.id for q in questions[:2]] == ["s0q15", "s1q15"]  # the hard one of each stage
    assert sorted(q.id[:2] for q in questions) == ["s0"] * 10 + ["s1"] * 10
    state["quiz"] = [("s1q3", False, "2026-12-30"), ("s0q15", True, "2026-12-30")]
    # the missed one, the first choice of the other stage, then the second choices: a hard one first
    assert [q.id for q in final_questions(course, state, n=4)] == ["s1q3", "s0q1", "s1q15", "s0q2"]
    assert final_questions(build(root, stages=7, questions=2), state, n=20)[6].id == "s6q2"  # one each, then a second


def test_final_asks_20_questions_from_all_stages_and_saves_the_score(cli, root, monkeypatch):
    monkeypatch.setattr("learn_engine.state.today", lambda: "2026-12-31")
    course = build(root, stages=2, questions=15)
    state = finished(course, 0, 1, right=15, of=15)
    state["current"] = ""
    course.save_state(state)
    out = cli("final", keys="a\n" * 20)  # a is right in stage 0 and wrong in stage 1
    assert "Final check" in out and "20 question(s)" in out and "[20/20]" in out
    assert len(set(re.findall(r"Stage (\d), question", out))) == 2
    assert re.search(r"Stage 0 — Topic 0 +│ +10/10 +│ +│", out)  # nothing to read again
    assert re.search(r"Stage 1 — Topic 1 +│ +0/10 +│ 3\. L1 +│", out) and "demo-learn --go" in out
    lines = saved(root)
    assert lines[-1] == "final:10/20:2026-12-31" and lines[-21:-1] == [x for x in lines if x.endswith(":2026-12-31")][:20]
    assert BAR.findall(out) == ["5", "3"] and "Final check: 10/20 on 2026-12-31" in out
    assert "Final check: 10/20 on 2026-12-31" in cli("map")


def test_a_final_check_that_is_left_early_saves_its_answers_and_no_score(cli, root):
    build(root, stages=2)
    out = cli("final", keys="a\nq\n")
    assert "not answered to its end" in out and "Final check by stage" not in out
    lines = saved(root)
    assert len(lines) == 2 and lines[1].startswith("quiz:") and not any(x.startswith("final:") for x in lines)
    assert "not answered to its end" in cli("final", keys="s\n" * 16)  # every question skipped: nothing to score
    for path in (root / "quiz").glob("*.yaml"):
        path.unlink()
    assert "No quiz questions available yet." in cli("final")


def test_the_finish_screen_offers_the_final_check_and_the_certificate_does_not_wait_for_it(cli, root, progress):
    build(root, stages=2, questions=1, keys="a")
    progress("COMPLETED", "l0", "e0", "l1", "e1", "verified:e0", "verified:e1")
    out = cli(keys="f\na\na\nc\nAn\nq\n")
    assert "f:final-check" in out and "take the final check" in out and "Final check by stage" in out
    assert "demo-learn --go" not in out  # every answer right: no lesson to read again
    assert out.count("f:final-check") == 3 and (root / "certificate.html").exists()
    assert saved(root)[-1].startswith("final:2/2:")
    progress("COMPLETED", "l0", "e0", "l1", "e1", "verified:e0", "skipped:e1")
    assert "f:final-check" in cli(keys="q\n")  # also while an exercise is left


# --- Placement ---

AT_THE_END_OF_STAGE_0 = ("e0", "l0", "verified:e0")


def test_placement_lands_on_the_stage_of_the_first_missed_question(cli, root, progress):
    build(root, stages=5, questions=2)
    progress(*AT_THE_END_OF_STAGE_0)
    # n ends stage 0, q leaves its quiz. Then the test: right in stage 1 (b) and 2 (a), wrong in 3, and yes.
    out = cli(keys="n\nq\nt\nb\na\na\ny\nq\n", placement=True)
    assert "placement test of up to 4 questions" in out and "Start at Stage 3 — Topic 3?" in out
    asked = re.findall(r"Stage (\d), question (\d)\?", out.split("placement test")[1])
    assert asked == [("1", "2"), ("2", "2"), ("3", "2")]  # the hard question of each stage, never one of stage 0
    assert "Answer:" not in out.split("placement test")[1]  # it measures: no answer is shown
    assert saved(root) == ["l3", "l0", "e0", "verified:e0"]  # nothing is marked as done: the stages stay open
    assert "[7/10]" in out


def test_placement_is_off_unless_the_course_turns_it_on(cli, root, progress):
    build(root, stages=5, questions=2)
    assert "placement test" not in cli(keys="q\n")
    assert "After Stage 0 — Topic 0 you can take a placement test" in cli(keys="q\n", placement=True)
    progress(*AT_THE_END_OF_STAGE_0)
    assert "placement test" not in cli(keys="n\nq\nq\n")
    assert saved(root)[0] == "l1"


@pytest.mark.parametrize("keys, lands_on", [
    ("\n", "l1"),               # Enter: no test
    ("t\na\n", "l1"),           # the first question missed: no jump
    ("t\nb\nb\nn\n", "l1"),     # a jump offered and declined
    ("t\nb\ns\ny\n", "l2"),     # a skipped question is a miss
    ("t\nb\na\nb\na\ny\n", "l4"),  # every question right: the last stage, not past it
])
def test_placement_goes_no_further_than_the_learner_knows_and_agrees(cli, root, progress, keys, lands_on):
    build(root, stages=5, questions=2)
    progress(*AT_THE_END_OF_STAGE_0)
    cli(keys=f"n\nq\n{keys}q\n", placement=True)
    assert saved(root)[0] == lands_on


def test_placement_is_offered_once_and_stops_at_a_stage_without_questions(cli, root, progress):
    build(root, stages=5, questions=2)
    (root / "quiz" / "s2.yaml").unlink()
    progress(*AT_THE_END_OF_STAGE_0)
    out = cli(keys="n\nq\nt\nb\ny\nq\n", placement=True)
    assert "placement test of up to 1 question shows" in out and saved(root)[0] == "l2"
    progress("e0", "l0", "e0", "verified:e0")  # back at the end of stage 0 after it was finished once
    assert "placement test" not in cli(keys="n\nq\n", placement=True)
    progress("e0", "l0")
    out = cli(keys="s\ny\nq\nq\n", placement=True)  # the exercise of stage 0 skipped: the setup may be missing
    assert "placement test" not in out and saved(root)[0] == "l1"
