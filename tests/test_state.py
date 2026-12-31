"""progress.txt: the format, where it lives, and recovery when the curriculum changed."""

from datetime import date

import pytest

from learn_engine import Course
from learn_engine import course as course_module
from learn_engine import state as st


def test_the_file_format_is_the_one_older_engines_wrote(course):
    text = "DON'T EDIT THIS FILE!\n\nrecap\nwelcome\nsay_hello\nverified:say_hello\nskipped:make_report\n"
    course.state_file.write_text(text)
    state = course.load_state()
    assert state == {"current": "recap", "done": ["welcome", "say_hello"],
                     "verified": ["say_hello"], "skipped": ["make_report"], "quiz": [], "final": []}
    course.save_state(state)
    assert course.state_file.read_text() == text  # byte for byte: no quiz answers, no new lines


def test_quiz_answers_are_lines_at_the_end_of_the_file(course, monkeypatch):
    text = ("DON'T EDIT THIS FILE!\n\nrecap\nwelcome\nverified:say_hello\nskipped:make_report\n"
            "quiz:q1:0:2026-12-30\nquiz:q2:1:2026-12-30\nquiz:q1:1:2026-12-31\n")
    course.state_file.write_text(text)
    state = course.load_state()
    assert state["quiz"] == [("q1", False, "2026-12-30"), ("q2", True, "2026-12-30"), ("q1", True, "2026-12-31")]
    assert state["done"] == ["welcome"]
    course.save_state(state)
    assert course.state_file.read_text() == text

    monkeypatch.setattr(st, "today", lambda: "2027-01-02")
    st.record_quiz(state, "q2", False)
    course.save_state(state)
    assert course.state_file.read_text() == text + "quiz:q2:0:2027-01-02\n"
    assert course.new_state()["quiz"] == []  # a reset forgets the answers too


def test_the_date_of_an_answer_is_today():
    assert st.today() == date.today().isoformat()


def test_quiz_lines_survive_an_older_engine(course):
    # An engine without quiz lines reads them as finished ids and writes them back above the verified: lines.
    course.state_file.write_text(
        "DON'T EDIT THIS FILE!\n\nrecap\nwelcome\nquiz:a:b:0:2026-12-30\nquiz:q2:1:2026-12-30\nverified:say_hello\n")
    state = course.load_state()
    assert state["quiz"] == [("a:b", False, "2026-12-30"), ("q2", True, "2026-12-30")]  # an id may hold a colon
    assert state["done"] == ["welcome"] and course.done_count(state) == 2


def test_a_quiz_line_that_cannot_be_read_is_kept(course):
    text = "DON'T EDIT THIS FILE!\n\nrecap\nwelcome\nquiz:broken\n"
    course.state_file.write_text(text)
    state = course.load_state()
    assert state["quiz"] == []
    course.save_state(state)
    assert course.state_file.read_text() == text


def test_a_final_check_is_a_line_after_its_answers(course, monkeypatch):
    text = ("DON'T EDIT THIS FILE!\n\nrecap\nwelcome\nverified:say_hello\n"
            "quiz:q1:0:2026-12-30\nquiz:q1:1:2026-12-31\nquiz:q2:1:2026-12-31\nfinal:2/2:2026-12-31\n"
            "quiz:q2:0:2027-01-01\n")
    course.state_file.write_text(text)
    state = course.load_state()
    assert state["final"] == [(2, 2, "2026-12-31", 3)]  # after 3 answers: the final check asked the last 2 of them
    assert state["done"] == ["welcome"] and len(state["quiz"]) == 4
    course.save_state(state)
    assert course.state_file.read_text() == text  # the line keeps its place among the answers

    monkeypatch.setattr(st, "today", lambda: "2027-01-02")
    st.record_final(state, 0, 1)
    course.save_state(state)
    assert course.state_file.read_text() == text + "final:0/1:2027-01-02\n"
    assert course.new_state()["final"] == []  # a reset forgets the final checks too


def test_a_final_line_survives_an_older_engine(course):
    # An engine without final lines reads one as a finished id and writes it back above the quiz: lines.
    text = "DON'T EDIT THIS FILE!\n\nrecap\nwelcome\nfinal:1/2:2026-12-31\nverified:say_hello\nquiz:q1:1:2026-12-31\n"
    course.state_file.write_text(text)
    state = course.load_state()
    assert state["final"] == [(1, 2, "2026-12-31", 0)]  # its answers can no longer be told apart
    assert state["done"] == ["welcome"] and course.done_count(state) == 2
    course.save_state(state)
    assert course.state_file.read_text().endswith("verified:say_hello\nfinal:1/2:2026-12-31\nquiz:q1:1:2026-12-31\n")


def test_a_final_line_that_cannot_be_read_is_kept(course):
    text = "DON'T EDIT THIS FILE!\n\nrecap\nwelcome\nfinal:broken\n"
    course.state_file.write_text(text)
    state = course.load_state()
    assert state["final"] == []
    course.save_state(state)
    assert course.state_file.read_text() == text


def test_a_new_learner_starts_at_the_first_item(course):
    assert course.load_state() == {"current": "welcome", "done": [], "verified": [], "skipped": [], "quiz": [],
                                   "final": []}
    course.state_file.write_text("")
    assert course.load_state()["current"] == "welcome"


def test_unknown_current_moves_to_the_item_after_the_last_finished_one(course, progress):
    progress("renamed_item", "welcome", "say_hello")
    assert course.load_state()["current"] == "recap"


def test_unknown_current_stays_near_the_most_recent_work_after_a_jump(course, progress):
    progress("renamed_item", "make_report", "welcome")
    assert course.load_state()["current"] == "say_hello"


def test_unknown_current_after_the_last_item_goes_to_the_first_unfinished_one(course, progress):
    progress("renamed_item", "welcome", "goodbye")
    assert course.load_state()["current"] == "say_hello"
    progress("renamed_item", *(item.id for item in course.items))
    assert course.load_state()["current"] == ""


def test_unknown_current_with_nothing_finished_starts_over(course, progress):
    progress("renamed_item", "also_removed")
    assert course.load_state()["current"] == "welcome"


def test_finished_learner_gets_items_appended_later(course, progress):
    progress("COMPLETED", "welcome", "say_hello", "recap", "make_report")  # finished before `goodbye` existed
    assert course.load_state()["current"] == "goodbye"


def test_finished_learner_stays_finished_even_after_jumping_over_items(course, progress):
    progress("COMPLETED", "goodbye", "welcome")
    assert course.load_state()["current"] == ""


def test_ids_of_removed_items_stay_in_the_file_but_do_not_count(course, progress):
    progress("recap", "welcome", "removed_item", "say_hello")
    state = course.load_state()
    assert course.done_count(state) == 2
    course.save_state(state)
    assert "removed_item" in course.state_file.read_text()


def test_state_file_location(root, tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    monkeypatch.setattr(course_module, "WORKSPACE", workspace)
    plain = Course(root, name="demo")
    mounted = Course(root, name="demo", workspace_state_dir=".course")
    assert mounted.state_file == root / "progress.txt"  # no /workspace on this machine
    workspace.mkdir()
    assert mounted.state_file == workspace / ".course" / "progress.txt"
    assert plain.state_file == root / "progress.txt"
    monkeypatch.setenv("STATE_DIR", str(tmp_path / "elsewhere"))
    assert mounted.state_file == plain.state_file == tmp_path / "elsewhere" / "progress.txt"


def test_root_env_moves_the_content_but_not_the_progress(root, tmp_path, monkeypatch):
    (tmp_path / "mounted").mkdir()
    (tmp_path / "mounted" / "curriculum.yaml").write_text((root / "curriculum.yaml").read_text())
    monkeypatch.setenv("OTHER_ROOT", str(tmp_path / "mounted"))
    assert Course(root, name="demo").root == root
    moved = Course(root, name="demo", root_env="OTHER_ROOT")
    assert moved.root == (tmp_path / "mounted").resolve()
    assert moved.items[0].lesson_path.is_relative_to(moved.root)
    assert moved.state_file == root / "progress.txt"


def test_a_save_that_fails_keeps_the_old_progress(course, progress, monkeypatch):
    progress("recap", "welcome")
    before = course.state_file.read_text()

    def disk_full(path, *args, **kwargs):
        path.touch()
        raise OSError("No space left on device")

    monkeypatch.setattr("pathlib.Path.write_text", disk_full)
    with pytest.raises(OSError):
        course.save_state(course.new_state())
    assert course.state_file.read_text() == before


def test_passing_replaces_a_skip(course):
    state = course.new_state()
    st.mark_skipped(state, "say_hello")
    st.mark_verified(state, "say_hello")
    assert st.is_verified(state, "say_hello") and not st.is_skipped(state, "say_hello")


def test_a_curriculum_without_items_is_an_error(root):
    (root / "curriculum.yaml").write_text("stages: []")
    with pytest.raises(ValueError, match="no items"):
        Course(root, name="demo")
