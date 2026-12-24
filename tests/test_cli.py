"""The commands and the interactive session, driven the way a learner types them."""

import os
import re
import subprocess
import time
import unicodedata
from pathlib import Path

import pytest
from conftest import SOLVED
from rich.console import Console

import learn_engine
from learn_engine import BaseVerifier, TestResult, VerifyResult, page, session


def verifier(result):
    """A verifier class that returns `result`, or raises it when it is an exception."""

    class Fixed(BaseVerifier):
        def verify(self, exercise_path):
            if isinstance(result, BaseException):
                raise result
            return result

    return Fixed


def saved(root):
    return (root / "progress.txt").read_text().split("\n\n", 1)[1].split()


# --- The session ---

def test_a_whole_course_from_start_to_finish(cli, root):
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    (root / "work").mkdir()
    (root / "work" / "report.txt").write_text("a report")
    # welcome: n. say_hello: read, hint, verify, next. recap: next, quit the quiz. make_report: verify, next. goodbye: next.
    out = cli(keys="\n".join(["n", "l", "h", "v", "n", "n", "q", "v", "n", "n", "q"]) + "\n")
    assert out.count("Exercise passed") == 2
    assert "Hint 1 of 2" in out and "Time for a quick quiz" in out and "You've completed all exercises!" in out
    assert saved(root) == ["COMPLETED", "welcome", "say_hello", "recap", "make_report", "goodbye",
                           "verified:say_hello", "verified:make_report"]


def test_skip_exercise(cli, root, progress):
    progress("say_hello", "welcome")
    assert "Finish the current exercise first" in cli(keys="n\nq\n")
    out = cli(keys="s\nn\ns\ny\nq\n", skip_note="Later items need [this].")
    assert "Cancelled." in out and "Later items need [this]." in out
    assert saved(root) == ["recap", "welcome", "say_hello", "skipped:say_hello"]
    assert "(1 skipped)" in cli(keys="p\nn\nq\n")  # back on a skipped exercise, n moves on
    assert "Skip" in cli("list")
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    cli(keys="p\nv\nq\n")  # passing it later clears the skip
    assert "skipped:say_hello" not in saved(root) and "verified:say_hello" in saved(root)


def test_progress_made_in_another_terminal_is_kept(cli, root, progress, monkeypatch):
    progress("say_hello", "welcome")

    def second_terminal_then_next():
        progress("say_hello", "welcome", "verified:say_hello")
        keys = iter(["n", "q"])
        monkeypatch.setattr("builtins.input", lambda: next(keys))
        return "p"  # an old copy of the progress would be saved here

    monkeypatch.setattr("builtins.input", second_terminal_then_next)
    cli()
    assert saved(root) == ["say_hello", "welcome", "verified:say_hello"]


def test_unknown_progress_id_does_not_look_like_a_finished_course(cli, progress):
    progress("renamed_item", "welcome")
    out = cli(keys="q\n")
    assert "completed all exercises" not in out and "Say hello" in out
    for command in ("verify", "hint", "reset-exercise"):
        progress("renamed_item", "welcome")
        assert "All done" not in cli(command)


def test_finished_learner_is_shown_a_new_item(cli, progress):
    progress("COMPLETED", "welcome", "say_hello", "recap", "make_report")
    out = cli(keys="q\n")
    assert "completed all exercises" not in out and "Goodbye" in out


def test_completion_screen_reviews_and_resets(cli, root, progress):
    everything = ["welcome", "say_hello", "recap", "make_report", "goodbye"]
    progress("COMPLETED", *everything)
    assert "Unknown command: '[/]'" in cli(keys="[/]\np\nq\n")
    assert saved(root)[0] == "goodbye"
    progress("COMPLETED", *everything)
    cli(keys="r\nn\nr\ny\nq\n")
    assert saved(root) == ["welcome"]


def test_reset_progress_key_asks_first(cli, root, progress):
    progress("recap", "welcome", "say_hello")
    cli(keys="r\nn\nq\n")
    assert saved(root)[0] == "recap"
    cli(keys="r\ny\nq\n")
    assert saved(root) == ["welcome"]


def test_end_of_input_leaves_quietly(cli):
    assert "See you next time!" in cli(keys="")


def test_a_pass_shows_as_done_without_next(cli, root, progress):
    progress("say_hello", "welcome")
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    before, after = cli(keys="v\nq\n").split("Exercise passed")
    assert "to read the lesson before starting" in before and "to read the lesson before starting" not in after
    assert re.search(r"Done +2\.", cli("list"))
    cli("reset-exercise")
    assert not re.search(r"Done +2\.", cli("list"))


def test_the_key_prompt_says_to_press_enter(cli):
    assert "then Enter ?" in cli(keys="q\n")


def test_the_last_item_leads_back_to_unfinished_ones(cli, root, progress):
    progress("goodbye", "welcome", "say_hello", "recap")
    out = cli(keys="n\nq\n")
    assert "completed all exercises" not in out and "not finished yet" in out
    assert saved(root)[0] == "make_report"
    progress("goodbye", "welcome", "say_hello", "recap", "make_report", "skipped:make_report")
    out = cli(keys="n\nc\nq\n")  # no certificate while an exercise is open
    assert "1 exercise still open" in out and "4. Make a report" in out and "completed all exercises" not in out
    assert "Unknown command: 'c'" in out and not (root / "certificate.html").exists()
    assert saved(root)[0] == "COMPLETED"
    cli(keys="g\nq\n")
    assert saved(root)[0] == "make_report"


def test_a_finished_course_offers_the_certificate_and_the_next_course(cli, root, opened, progress):
    progress("COMPLETED", "welcome", "say_hello", "recap", "make_report", "goodbye")
    out = cli(keys="c\n\nc\nAn\nq\n", name="terminal-learn")
    assert "completed all exercises" in out and "c:certificate" in out and "No name, no certificate" in out
    assert "Next course: Learn Git and GitHub" in out and "learn install learn_git_github" in out
    assert "An" in (root / "certificate.html").read_text() and opened == [(root / "certificate.html").as_uri()]
    assert str(root / "certificate.html") in out
    assert "Next course" not in cli(keys="q\n", name="capstone-learn")  # the last course names none


def test_go_key_jumps_to_an_item_or_to_the_next_open_one(cli, root, progress):
    cli(keys="g 4\nq\n")
    assert saved(root)[0] == "make_report"
    out = cli(keys="g recap\ng 9\nq\n")
    assert saved(root)[0] == "recap" and "No item at '9'" in out and "g:go" in out
    progress("welcome", "welcome", "say_hello", "recap", "goodbye", "skipped:say_hello")
    cli(keys="g\nq\n")
    assert saved(root)[0] == "say_hello"  # a skipped exercise is open
    cli(keys="g\nq\n")
    assert saved(root)[0] == "make_report"
    progress("make_report", "welcome", "say_hello", "recap", "goodbye")
    assert "only item left" in cli(keys="g\nq\n")
    progress("welcome", "welcome", "say_hello", "recap", "make_report", "goodbye")
    assert "completed all exercises" in cli(keys="g\nq\n")


def test_watch_checks_the_exercise_when_it_is_saved(cli, root, progress, monkeypatch):
    progress("say_hello", "welcome")
    exercise = root / "exercises" / "say_hello.py"
    out = cli(keys="w\nq\n")  # the tests have no terminal: nothing is offered
    assert "w:watch" not in out and "Watching needs a terminal" in out
    waits = []

    def no_key_then_a_key(readers, _w, _x, timeout):
        waits.append(timeout)
        if len(waits) == 1:  # the learner saves a solved file while the course waits
            exercise.write_text(SOLVED)
            os.utime(exercise, ns=(1, 1))
            return [], [], []
        return readers, [], []

    monkeypatch.setattr(session, "_can_watch", lambda: True)
    monkeypatch.setattr(session.select, "select", no_key_then_a_key)
    out = cli(keys="w\nw\nq\n")
    assert "w:watch" in out and "Watching exercises/say_hello.py" in out and "w:stop-watching" in out
    assert out.index("Saved.") < out.index("Verifying say_hello") < out.index("Exercise passed")
    assert waits == [session.WATCH_SECONDS] * 2 and "Stopped watching" in out
    progress("make_report", "welcome")  # a .md file with a check is watched too; a lesson is not
    assert "w:watch" in cli(keys="q\n") and "Nothing to watch here" in cli(keys="p\np\np\nw\nq\n")


def test_quiz_of_one_stage(cli, root):
    (root / "quiz" / "stage1.yaml").write_text(
        'topic: files\nquestions: [{id: f1, prompt: "Files?", options: {a: "True", b: "False"}, answer: a}]')
    path = root / "curriculum.yaml"
    path.write_text(path.read_text().replace("verifier: file\n", "verifier: file\n        quiz: quiz/stage1.yaml\n"))
    out = cli("quiz", "--stage", "1", keys="a\n")
    assert "Files?" in out and "First Steps" not in out
    out = cli("quiz", "--stage", "0", keys="s\ns\n")
    assert "First Steps" in out and "Files?" not in out
    for bad in ("2", "-1"):
        assert f"No stage {bad}" in cli("quiz", "--stage", bad, exit_code=1)


def test_go_jumps_by_position_or_id(cli, root):
    cli("--go", "4", keys="q\n")
    assert saved(root)[0] == "make_report"
    cli("--go", "recap", keys="q\n")
    assert saved(root)[0] == "recap"
    for bad in ("0", "99", "[/tmp/x]"):
        assert f"No lesson at '{bad}'" in cli("--go", bad, exit_code=1)


def test_progress_is_saved_before_the_stage_quiz(cli, root, progress):
    progress("recap", "welcome", "say_hello")
    (root / "quiz" / "stage0.yaml").write_text("questions: [{id: broken}]")
    cli(keys="n\n", exit_code=1)
    assert saved(root)[0] == "make_report"


def test_the_stage_quiz_is_asked_once(cli, root, progress):
    progress("make_report", "welcome", "say_hello", "recap")
    out = cli(keys="p\nn\nq\n")  # a review that passes the end of stage 0 again
    assert "Time for a quick quiz" not in out and saved(root)[0] == "make_report"

    path = root / "curriculum.yaml"
    path.write_text(path.read_text().replace("      - id: recap\n", "      - id: recap\n        verifier: ok\n"))
    progress("recap", "welcome", "say_hello")
    passing = {"ok": verifier(VerifyResult("x", True, tests=[TestResult("t", True)]))}
    assert "Time for a quick quiz" in cli(keys="v\nn\nq\n", verifiers=passing)  # passed, first time at the stage end


# --- The keys ---

def test_hint_key_gives_one_more_hint_each_time(cli, progress):
    progress("say_hello", "welcome")
    out = cli(keys="h\nq\n")
    assert "Hint 1 of 2" in out and "(1 left)" in out and "Hint 2" not in out
    out = cli(keys="h\np\nn\nh\nq\n")  # the count stays with the exercise while the learner looks elsewhere
    assert "Hint 2 of 2" in out and "last hint" in out and "Hints for say_hello" not in out
    out = cli(keys="h\nh\nh\nq\n")  # after the last one, all of them together
    assert "Hint 1 of 2" in out and "Hint 2 of 2" in out and "Hints for say_hello" in out
    out = cli("hint")
    assert "Hint 1" in out and "Hint 2" in out  # the command still prints every hint
    progress("make_report", "welcome", "say_hello", "recap")
    assert "No hints available" in cli(keys="h\nq\n")


def test_exercise_key_opens_a_page_in_the_browser(cli, root, opened, progress):
    path = root / "curriculum.yaml"
    path.write_text(path.read_text().replace("exercises/make_report.md", "exercises/make_report.html"))
    page = root / "exercises" / "make_report.html"
    page.write_text("<h1>Make a report</h1>")
    progress("make_report", "welcome")
    out = cli(keys="e\nn\nq\n")
    assert opened == [page.as_uri()] and str(page) in out
    assert "e:exercise" in out and "Press e to open it, v to verify" in out


def test_exercise_key_opens_another_file_in_vs_code(cli, root, opened, progress, tmp_path, monkeypatch):
    progress("say_hello", "welcome")
    exercise = root / "exercises" / "say_hello.py"
    monkeypatch.setenv("PATH", str(tmp_path))  # no `code` here, and never the real one
    out = cli(keys="e\nq\n")
    assert str(exercise) in out and "It did not open" in out

    stand_in = tmp_path / "code"
    stand_in.write_text('#!/bin/sh\nprintf %s "$1" > "$0.opened"\n')
    stand_in.chmod(0o755)
    out = cli(keys="e\nq\n")
    assert (tmp_path / "code.opened").read_text() == str(exercise)
    assert str(exercise) in out and "VS Code" in out and "It did not open" not in out and opened == []


def test_ctrl_c_while_the_editor_opens_keeps_the_course_open(cli, root, progress, monkeypatch):
    progress("say_hello", "welcome")
    shown = []

    def slow_code(args, cwd, timeout):
        shown.append(str(root / "exercises" / "say_hello.py") in "".join(printed))
        raise KeyboardInterrupt

    printed = []
    monkeypatch.setattr(session.console, "print", lambda *a, **k: printed.append(str(a[0]) if a else ""))
    monkeypatch.setattr(page, "run_command", slow_code)
    cli(keys="e\nq\n")
    assert shown == [True]  # the path was on the screen before `code` was started
    assert any("It did not open" in line for line in printed) and any("See you next time" in line for line in printed)


def test_on_wsl_a_page_opens_with_the_windows_explorer(cli, root, opened, monkeypatch):
    ran = []

    def fake_run_command(args, cwd, timeout):
        ran.append(args)
        return "\\\\wsl.localhost\\Ubuntu\\course\\lessons\\welcome.html\n"

    def fake_run(args, **kwargs):
        ran.append(args)
        return subprocess.CompletedProcess(args, 1)  # explorer.exe exits 1 also when the page opened

    monkeypatch.setattr(page.curriculum, "detect_platform", lambda: "wsl")
    monkeypatch.setattr(page, "run_command", fake_run_command)
    monkeypatch.setattr(page.subprocess, "run", fake_run)
    lesson = root / "lessons" / "welcome.html"
    out = cli(keys="l\nq\n")
    assert ran == [["wslpath", "-w", str(lesson)], ["explorer.exe", "\\\\wsl.localhost\\Ubuntu\\course\\lessons\\welcome.html"]]
    assert opened == [] and str(lesson) in out and "It did not open" not in out


def test_exercise_key_on_a_lesson_opens_nothing(cli, opened):
    out = cli(keys="e\nq\n")
    assert "No exercise file" in out and "e:exercise" not in out and opened == []


def test_reset_exercise_key_asks_first(cli, root, progress):
    progress("say_hello", "welcome", "verified:say_hello")
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    assert "Cancelled." in cli(keys="x\nn\nq\n")
    assert (root / "exercises" / "say_hello.py").read_text() == SOLVED and "verified:say_hello" in saved(root)


def test_ctrl_c_stops_a_check_and_not_the_course(cli, root, progress):
    progress("say_hello", "welcome")
    out = cli(keys="v\nq\n", verifiers={"local": verifier(KeyboardInterrupt())})
    assert "Check stopped" in out and "See you next time!" in out
    assert "verified:say_hello" not in saved(root)


def test_a_spinner_shows_while_a_check_runs(cli, progress, monkeypatch):
    class Slow(BaseVerifier):
        def verify(self, exercise_path):
            time.sleep(0.5)  # Rich draws the first frame after 0.08 seconds
            return VerifyResult(exercise_path, True, tests=[TestResult("t", True)])

    progress("say_hello", "welcome")
    assert "Ctrl-C stops the check" not in cli("verify", verifiers={"local": Slow})  # plain when not a terminal
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setattr(session, "console", Console(emoji=False, force_terminal=True, force_interactive=True))
    out = cli("verify", verifiers={"local": Slow})
    assert "Ctrl-C stops the check" in out and "Exercise passed" in out


# --- Printing ---

def test_brackets_in_verifier_text_are_printed_as_written(cli, progress):
    progress("say_hello", "welcome")
    tests = [TestResult("rule [/tmp/x]", False, "missing [/tmp/x] and [learn]")]
    out = cli("verify", verifiers={"local": verifier(VerifyResult("x", True, tests=tests, extra="extra [/b]"))})
    assert "rule [/tmp/x] — missing [/tmp/x] and [learn]" in out and "extra [/b]" in out
    out = cli("verify", verifiers={"local": verifier(VerifyResult("x", False, "bad [/tmp/x] token"))})
    assert "bad [/tmp/x] token" in out


def test_brackets_in_titles_are_printed_as_written(cli, progress):
    progress("say_hello", "welcome")
    for out in (cli("list"), cli(keys="q\n")):
        assert "Say hello [learn]" in out and "Start [draft]" in out


def test_colons_are_not_turned_into_icons(cli, progress):
    progress("say_hello", "welcome")
    tests = [TestResult("passwd", False, "found root:x:0:0")]
    out = cli("verify", verifiers={"local": verifier(VerifyResult("x", True, tests=tests, extra="extra:x:1"))})
    assert "found root:x:0:0" in out and "extra:x:1" in out


def test_skipped_items_that_were_removed_do_not_count(cli, progress):
    progress("recap", "welcome", "say_hello", "skipped:removed_item", "skipped:say_hello")
    assert "(1 skipped)" in cli(keys="q\n")


def test_no_icons_in_the_engine():
    files = Path(learn_engine.__file__).parent.rglob("*.py")
    bad = [(f.name, ch) for f in files for ch in f.read_text() if unicodedata.category(ch) == "So"]
    assert not bad, f"icons found: {bad[:10]}"


# --- Verifying ---

@pytest.mark.parametrize(("error", "shown"), [
    (FileNotFoundError(2, "No such file", "dbt"), "`dbt` was not found. Install it, or check that it is on your PATH."),
    (subprocess.TimeoutExpired(["dbt", "run"], 60), "`dbt run` took longer than 60 seconds"),
    (KeyError("[/x]"), "KeyError: '[/x]'"),
    (SystemExit(1), "SystemExit: 1"),
])
def test_a_verifier_that_raises_is_a_failed_check(cli, progress, error, shown):
    progress("say_hello", "welcome")
    out = cli("verify", verifiers={"local": verifier(error)})
    assert "FAIL check could not run" in out and shown in out


def test_a_verifier_name_the_course_does_not_have_is_a_failed_check(cli, root, progress):
    path = root / "curriculum.yaml"
    path.write_text(path.read_text().replace("verifier: local", "verifier: locale"))
    progress("say_hello", "welcome")
    out = cli("verify")
    assert "names a verifier 'locale'" in out and "file, local" in out


def test_no_results_shows_the_verifiers_reason(cli, root, progress):
    progress("say_hello", "welcome")
    out = cli("verify", verifiers={"local": verifier(VerifyResult("x", True, "No rules for this item"))})
    assert "No tests were collected. No rules for this item" in out
    assert "verified:say_hello" not in saved(root)


def test_a_lesson_with_a_verifier_can_be_verified(cli, root, progress):
    path = root / "curriculum.yaml"
    path.write_text(path.read_text().replace("      - id: welcome\n", "      - id: welcome\n        verifier: ok\n"))
    out = cli("verify", verifiers={"ok": verifier(VerifyResult("x", True, tests=[TestResult("t", True)]))})
    assert "Exercise passed" in out and "verified:welcome" in saved(root)


# --- Resetting ---

def test_reset_asks_and_changes_nothing_when_declined(cli, root, progress):
    progress("recap", "welcome", "say_hello")
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    steps = []
    settings = {"hooks": learn_engine.Hooks(reset_steps=[lambda c, yes: steps.append(yes)]),
                "reset_warning": "It also deletes [work]."}
    assert "It also deletes [work]." in cli("reset", keys="n\n", **settings)
    cli("reset", keys="", exit_code=1, **settings)  # no terminal to answer
    assert (root / "exercises" / "say_hello.py").read_text() == SOLVED
    assert saved(root)[0] == "recap" and steps == []

    cli("reset", keys="y\n", **settings)
    cli("reset", "--yes", **settings)
    assert (root / "exercises" / "say_hello.py").read_text() == (root / "originals" / "say_hello.py").read_text()
    assert saved(root) == ["welcome"] and steps == [False, True]


def test_reset_help_says_what_the_course_steps_delete(cli):
    text = " ".join(cli("reset", "--help", reset_warning="It also drops [your] database.").split())
    assert "It also drops [your] database." in text and "Answer yes to every question" in text


@pytest.mark.parametrize("command", ["reset-exercise", None])
def test_resetting_an_exercise_clears_the_verified_mark(cli, root, progress, command):
    progress("say_hello", "welcome", "verified:say_hello")
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    cli(command) if command else cli(keys="x\ny\nq\n")
    assert (root / "exercises" / "say_hello.py").read_text() != SOLVED
    assert "verified:say_hello" not in saved(root)


def test_a_failed_reset_keeps_the_verified_mark(cli, root, progress):
    progress("say_hello", "welcome", "verified:say_hello")
    (root / "originals" / "say_hello.py").unlink()
    assert "Original file not found" in cli("reset-exercise")
    assert "verified:say_hello" in saved(root)


def test_reset_progress_leaves_files_alone(cli, root, progress):
    progress("recap", "welcome")
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    cli("reset-progress")
    assert saved(root) == ["welcome"] and (root / "exercises" / "say_hello.py").read_text() == SOLVED


# --- The curriculum page ---

def test_curriculum_page_links_are_relative_and_resolve(cli, root, opened, progress):
    progress("say_hello", "welcome")
    cli("curriculum", cover="images/cover.png")
    page = (root / "curriculum.html").read_text(encoding="utf-8")
    assert "file://" not in page
    refs = [a or b for a, b in re.findall(r'(?:href|src)="([^"]+)"|url\("([^"]+)"\)', page)]
    assert "images/cover.png" in refs and len(refs) == 6  # font, cover, 4 lessons
    for ref in refs:
        assert (root / ref).exists(), ref
    assert '<li class="here"><span class="pos">2</span>' in page and page.count("you are here") == 1
    assert '<span class="missing">Goodbye</span>' in page
    assert opened == [(root / "curriculum.html").as_uri()]
