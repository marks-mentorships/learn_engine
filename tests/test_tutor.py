"""The tutor command, verify with an item id, and what a reset does to the tutor's notes."""

import shutil
import subprocess

from conftest import SOLVED

from learn_engine import tutor
from learn_engine.lint import TUTOR_FOLDERS


def test_prompt_holds_the_skill_the_card_and_the_progress(cli, progress):
    progress("recap", "welcome", "say_hello", "skipped:say_hello")
    out = cli("tutor")
    assert "you cannot open my files or run commands" in out
    # The fixture course has no skill of its own, so the template's is used, filled in for this course.
    assert "# Tutor" in out and "# Course card: demo-learn" in out and "`uv run demo-learn verify <id>`" in out
    assert "__COMMAND__" not in out and "For the course author" not in out
    assert "- Stage 0 — Start [draft]: 1 of 3 items done, 1 skipped. Items: Welcome; Say hello [learn]; Recap.\n" in out
    assert "- Stage 1 — Files: 0 of 2 items done. Items: Make a report; Goodbye.\n" in out
    assert 'I am on item 3, `recap`: the lesson "Recap" in Stage 0 — Start [draft].' in out
    assert "\n\nTutor me.\n" in out and "Quiz questions I got wrong" not in out
    assert "demo-learn tutor --copy" in out


def test_a_finished_course_says_so(cli, progress):
    progress("COMPLETED", "welcome", "say_hello", "recap", "make_report", "goodbye")
    assert "I have reached the end of the course." in cli("tutor")


def test_the_course_s_own_skill_is_used_without_the_note_to_the_author(cli, root):
    skill = root / TUTOR_FOLDERS[0]
    (skill / "references").mkdir(parents=True)
    (skill / "SKILL.md").write_text("Own instructions")
    (skill / "references" / "course.md").write_text("# Own card\n\n<!-- remember\nto fill this in -->\n\nOwn facts")
    out = cli("tutor")
    assert "Own instructions" in out and "# Own card\n\nOwn facts" in out
    assert "# Tutor" not in out and "remember" not in out


def test_missed_quiz_questions_are_named_without_options_or_answers(course):
    quiz = [("q1", False, "2026-12-30"), ("q2", False, "2026-12-30"), ("q2", True, "2026-12-31"),
            ("removed_question", False, "2026-12-31")]
    text = tutor.build_prompt(course, {**course.new_state(), "quiz": quiz})
    assert "Quiz questions I got wrong." in text and "- Which one clears [/tmp/x]?" in text
    assert "True or false?" not in text  # answered right the last time
    for closed in ("rm [/tmp/x]", "ls [learn]", "Only option a deletes"):
        assert closed not in text


def test_notes_are_printed_and_every_reset_deletes_them(cli, root):
    notes = root / "tutor-state.md"
    notes.write_text("Stage 0: 3/5. Mixes up rm and ls.")
    out = cli("tutor")
    assert "===== tutor-state.md =====\n\nStage 0: 3/5. Mixes up rm and ls.\n\nResume.\n" in out and "Tutor me." not in out
    assert "It also deletes tutor-state.md" in cli("reset", keys="n\n")
    assert notes.exists()
    for reset in (lambda: cli("reset", "--yes"), lambda: cli("reset-progress"), lambda: cli(keys="r\ny\nq\n")):
        notes.write_text("old notes")
        reset()
        assert not notes.exists()


def test_copy_uses_the_first_clipboard_program_that_works(cli, monkeypatch):
    sent = []

    def run(command, input, **_):
        if command == ["clip.exe"]:
            raise subprocess.CalledProcessError(1, command)
        sent.append((command, input.decode("utf-8")))

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(shutil, "which", lambda name: name if name in ("clip.exe", "xclip") else None)
    out = cli("tutor", "--copy")
    assert out.startswith("Copied the tutor text.") and "Tutor me." not in out
    [(command, text)] = sent
    assert command == ["xclip", "-selection", "clipboard"] and text.endswith("Tutor me.")

    monkeypatch.setattr(shutil, "which", lambda name: None)
    out = cli("tutor", "--copy")
    assert "Tutor me." in out and "No clipboard program was found" in out


def test_verify_with_an_id_checks_that_item_and_stays_where_it_is(cli, root, progress):
    progress("make_report", "welcome", "say_hello", "recap", "skipped:say_hello")
    out = cli("verify", "say_hello")
    assert "Verifying say_hello" in out and "FAIL" in out
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    out = cli("verify", "2")  # by position, as --go takes it
    assert "Verifying say_hello" in out and "Exercise passed" in out
    saved = (root / "progress.txt").read_text().split("\n\n", 1)[1].split()
    assert saved == ["make_report", "welcome", "say_hello", "recap", "verified:say_hello"]
    assert "Verifying make_report" in cli("verify")
    assert "No lesson at 'nowhere'" in cli("verify", "nowhere", exit_code=1)
