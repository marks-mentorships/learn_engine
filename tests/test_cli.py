"""The commands and the interactive session, driven the way a learner types them."""

import os
import pty
import re
import select
import signal
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import pytest
from conftest import SOLVED
from rich.console import Console

import learn_engine
from learn_engine import BaseVerifier, TestResult, VerifyResult, page, quiz, session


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
    out = cli(keys="n\nc\nq\n")  # no certificate while an exercise is unfinished
    assert "1 exercise left before" in out and "4. Make a report" in out and "completed all exercises" not in out
    assert "Unknown command: 'c'" in out and not (root / "certificate.html").exists()
    assert saved(root)[0] == "COMPLETED"
    cli(keys="g\nq\n")
    assert saved(root)[0] == "make_report"


def test_the_finish_screen_lists_what_is_left_and_goes_there(cli, root, progress):
    everything = ["welcome", "say_hello", "recap", "make_report", "goodbye"]
    progress("COMPLETED", *everything, "skipped:say_hello", "skipped:make_report")
    out = cli(keys="g 9\ng 4\nq\n")
    assert "2 exercises left before" in out and "2. Say hello [learn]" in out and "4. Make a report" in out
    assert "No item '9'" in out and saved(root)[0] == "make_report"
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    out = cli(keys="g\nv\nq\n")  # from 4 to 2: past the end it starts again at the first item
    assert saved(root)[0] == "say_hello" and "press g to advance" in out  # n would lead through finished items
    path = root / "curriculum.yaml"  # a long course: the list stops at ten
    extra = "".join(f"      - {{id: more_{i}, type: exercise, verifier: file}}\n" for i in range(12))
    path.write_text(path.read_text() + extra)
    progress("COMPLETED", *everything, *(f"more_{i}" for i in range(12)), *(f"skipped:more_{i}" for i in range(12)))
    out = cli(keys="q\n")
    assert "15. More 9" in out and "More 10" not in out and "and 2 more: demo-learn list" in out


def test_the_finish_screen_keeps_progress_made_in_another_terminal(cli, root, progress, monkeypatch):
    done = ["welcome", "say_hello", "recap", "make_report", "goodbye"]
    progress("COMPLETED", *done, "skipped:say_hello", "skipped:make_report")

    def second_terminal_then_go():
        progress("COMPLETED", *done, "verified:say_hello", "skipped:make_report")
        monkeypatch.setattr("builtins.input", lambda: "q")
        return "g"

    monkeypatch.setattr("builtins.input", second_terminal_then_go)
    cli()
    assert saved(root) == ["make_report", *done, "verified:say_hello", "skipped:make_report"]


def test_a_finished_course_offers_the_certificate(cli, root, opened, progress):
    progress("COMPLETED", "welcome", "say_hello", "recap", "make_report", "goodbye")
    out = cli(keys="c\n\nc\nNguyễn Văn An\nq\n")
    assert "completed all exercises" in out and "c:certificate" in out and "No name, no certificate" in out
    certificate = root / "certificate.html"
    assert "Nguyễn Văn An" in certificate.read_text(encoding="utf-8")
    assert opened == [certificate.as_uri()] and str(certificate) in out


@pytest.mark.parametrize("name, following", [
    ("terminal-learn", ["learn_git_github"]),
    ("docker-learn", ["learn_dbt", "learn_ingestion"]),  # only mentees can open dbt
    ("snowflake-learn", ["learn_ingestion"]),
    ("dashboards-learn", ["learn_airflow"]),  # no public course follows
    ("capstone-learn", []),
    ("demo-learn", []),  # not in the catalogue
])
def test_the_finish_screen_names_the_next_course(cli, progress, name, following):
    for state in ([], ["skipped:say_hello"]):
        progress("COMPLETED", "welcome", "say_hello", "recap", "make_report", "goodbye", *state)
        out = cli(keys="q\n", name=name)
        assert re.findall(r"uv run learn install (\w+) --dir \.\.", out) == following
        private = {"learn_dbt", "learn_airflow"} & set(following)
        assert out.count("(private, for mentees)") == len(private)
        assert out.count("(open to everyone)") == len(following) - len(private)


def test_go_key_jumps_to_the_next_unfinished_item_or_to_a_number(cli, root, progress):
    assert " g:" not in cli(keys="g 5\nq\n")  # not offered here: n does the same
    assert saved(root)[0] == "goodbye"
    out = cli(keys="g recap\ng 9\nq\n")
    assert saved(root)[0] == "recap" and "No item '9'" in out
    progress("welcome", "welcome", "say_hello", "recap", "goodbye", "skipped:say_hello")
    assert "g:next-unfinished" in cli(keys="g\nq\n")
    assert saved(root)[0] == "say_hello"  # a skipped exercise is not finished
    cli(keys="g\nq\n")
    assert saved(root)[0] == "make_report"
    progress("make_report", "welcome", "say_hello", "recap", "goodbye")
    assert "only unfinished item" in cli(keys="g\nq\n")
    progress("welcome", "welcome", "say_hello", "recap", "make_report", "goodbye")
    out = cli(keys="g\ng\nq\n")
    assert "completed all exercises" in out and "Every item is finished" in out and saved(root)[0] == "COMPLETED"


def test_go_key_finishes_a_lesson_and_leaves_an_exercise_open(cli, root, progress):
    cli(keys="g\ng\nq\n")
    assert saved(root) == ["recap", "welcome"]
    progress("recap", "welcome", "say_hello", "make_report")
    out = cli(keys="g\nq\nq\n")  # recap ends stage 0. make_report, after it, is finished
    assert "Time for a quick quiz" in out and "[4/5]" not in out and saved(root)[0] == "goodbye"


def test_an_exercise_passed_after_the_item_behind_it_leads_on_with_go(cli, root, progress):
    progress("say_hello", "welcome", "recap")
    (root / "exercises" / "say_hello.py").write_text(SOLVED)
    out = cli(keys="v\ng\nq\n")  # n would lead to recap, which is finished
    assert "press g to advance" in out and "g:next-unfinished" in out
    assert "[3/5]" not in out and saved(root)[0] == "make_report"


SLOW_COURSE = """
import sys, time
from pathlib import Path
import learn_engine as engine

class Slow(engine.BaseVerifier):
    def verify(self, path):
        text = Path(path).read_text()
        print("the check read the file", flush=True)
        while not Path("go").exists():
            time.sleep(0.01)
        return engine.VerifyResult(path, True, tests=[engine.TestResult("says hello", "hello" in text)])

engine.run(sys.argv.pop(), name="demo-learn", verifiers={"local": Slow})()
"""


class Terminal:
    """The course in a real terminal: autocheck waits for keys and for a save at the same time."""

    def __init__(self, root):
        self.out = ""
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            signal.signal(signal.SIGINT, signal.SIG_DFL)  # tests that run in the background ignore Ctrl-C
            os.execv(sys.executable, [sys.executable, "-c", SLOW_COURSE, str(root)])

    def expect(self, text):
        """Read until `text` shows. Returns what came before it."""
        while text not in self.out:
            assert select.select([self.fd], [], [], 120)[0], self.out  # seconds without a sign of life
            data = os.read(self.fd, 4096)
            assert data, self.out  # the course is gone
            self.out += data.decode(errors="replace")
        before, self.out = self.out.split(text, 1)
        return before

    def keys(self, text):
        os.write(self.fd, text.encode())


def test_autocheck_in_a_real_terminal(root, progress, monkeypatch):
    progress("say_hello", "welcome")
    exercise = root / "exercises" / "say_hello.py"
    monkeypatch.chdir(root)
    monkeypatch.setenv("TERM", "dumb")  # plain text: no colours, no spinner
    window = Terminal(root)
    assert "w:autocheck" in window.expect("Enter ? ")
    window.keys("w\n")
    window.expect("Autocheck is on: save exercises/say_hello.py")
    window.expect("Enter ? ")
    window.keys("n")  # no Enter: it must not join the next key
    exercise.write_text("# not yet\n")
    window.expect("the check read the file")
    draft = root / "draft.py"
    draft.write_text(SOLVED)
    draft.replace(exercise)  # some editors save this way
    (root / "go").touch()  # until now the first check was still running
    assert "Verifying" not in window.expect("Fix and save to retry")  # one check at a time
    window.expect("Verifying say_hello")
    window.expect("Exercise passed")
    window.expect("Enter ? ")
    window.keys("x\n")
    window.expect("(y/N)")
    window.keys("y\n")
    window.expect("reset. Fresh again")
    window.expect("Enter ? ")
    time.sleep(3 * session.WATCH_SECONDS)  # the reset is not a save
    window.keys("\x03")
    assert "Verifying" not in window.expect("Autocheck is off")
    window.expect("Enter ? ")
    window.keys("\x03\n")  # Enter too: Python holds a Ctrl-C that comes just before input() until a line ends
    window.expect("See you next time!")
    assert os.waitpid(window.pid, 0)[1] == 0


def test_autocheck_is_not_offered_without_a_file_to_edit(cli, root, progress, monkeypatch):
    progress("say_hello", "welcome")
    assert "w:autocheck" not in cli(keys="q\n")  # keys from a pipe
    monkeypatch.setattr(session, "_can_watch", lambda: True)
    assert "w:autocheck" in cli(keys="q\n")
    out = cli(keys="p\nw\nq\n")
    assert "This item has none" in out and "Autocheck is on" not in out
    monkeypatch.setattr(session, "read_command", lambda watch, checked: input())
    out = cli(keys="n\nw\np\nw\nn\nq\n")  # turned on at an exercise, w turns it off at a lesson too
    assert out.count("Autocheck is on") == 1 and "Autocheck is off" in out and "This item has none" not in out
    path = root / "curriculum.yaml"
    path.write_text(path.read_text().replace("exercises/say_hello.py", "exercises/say_hello.html"))
    progress("say_hello", "welcome")
    assert "w:autocheck" not in cli(keys="q\n")  # an .html exercise is a page to read


def quiz_in_stage_1(root):
    (root / "quiz" / "stage1.yaml").write_text(
        'topic: files\nquestions: [{id: f1, prompt: "Files?", options: {a: "True", b: "False"}, answer: a}]')
    path = root / "curriculum.yaml"
    path.write_text(path.read_text().replace("verifier: file\n", "verifier: file\n        quiz: quiz/stage1.yaml\n"))


def test_quiz_of_one_stage(cli, root, monkeypatch):
    monkeypatch.setattr("learn_engine.state.today", lambda: "2026-12-31")
    quiz_in_stage_1(root)
    out = cli("quiz", "--stage", "1", keys="a\nq\n")
    assert "Files?" in out and "First Steps" not in out
    assert "Review of earlier stages" in out and saved(root)[-1] == "quiz:f1:1:2026-12-31"  # the answer is saved
    out = cli("quiz", "--stage", "0", keys="s\ns\n")
    assert "First Steps" in out and "Files?" not in out and "Review of earlier stages" not in out
    assert "Review of earlier stages" not in cli("quiz", keys="s\ns\ns\n")  # every stage is asked: nothing to review
    assert saved(root)[-1] == "quiz:f1:1:2026-12-31"  # a skipped question is not an answer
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


def test_a_question_missed_in_stage_0_is_asked_again_after_stage_1(cli, root, progress, monkeypatch):
    quiz_in_stage_1(root)
    path = root / "quiz" / "stage0.yaml"
    path.write_text(path.read_text().split("  - id: q2")[0])  # one question: the order of the keys is known
    q1 = quiz.load_topic(path).questions[0]
    right = next(letter for letter in "abcd" if quiz.check_answer(q1, letter))
    wrong = next(letter for letter in "abcd" if letter != right)

    monkeypatch.setattr("learn_engine.state.today", lambda: "2026-12-30")
    progress("recap", "welcome", "say_hello")
    out = cli(keys=f"n\n{wrong}\n{right}\nq\n")  # end of stage 0: wrong, then right at the second try
    assert "Not that one." in out and "Answer:" not in out and "Review of earlier stages" not in out
    assert saved(root)[-1] == "quiz:q1:0:2026-12-30"  # right at the second try is not known yet

    monkeypatch.setattr("learn_engine.state.today", lambda: "2026-12-31")
    out = cli(keys=f"s\ny\nn\na\n{right}\nq\n")  # skip make_report, end of stage 1: its question, then q1 again
    review = out.split("Review of earlier stages", 1)[1]
    assert "Files?" not in review and "Which one clears [/tmp/x]?" in review
    assert saved(root)[-3:] == ["quiz:q1:0:2026-12-30", "quiz:f1:1:2026-12-31", "quiz:q1:1:2026-12-31"]


@pytest.mark.parametrize("command, keys, before", [
    (["quiz", "--stage", "0"], "b\n", ["say_hello", "welcome"]),  # the quiz command
    ([], "n\nb\nq\n", ["recap", "welcome", "say_hello"]),  # the quiz at the end of stage 0
])
def test_a_quiz_keeps_what_another_terminal_saved_while_it_waited(cli, root, progress, monkeypatch, command, keys, before):
    monkeypatch.setattr("learn_engine.state.today", lambda: "2026-12-31")
    (root / "quiz" / "stage0.yaml").write_text(
        'topic: first\nquestions: [{id: q2, prompt: "True or false?", options: {a: "True", b: "False"}, answer: b}]')
    progress(*before)
    elsewhere = ["goodbye", "welcome", "say_hello", "recap", "make_report", "skipped:make_report"]
    ask = session.run_all

    def ask_after_the_other_terminal(*args, **kwargs):
        progress(*elsewhere)  # saved while this quiz sits at its question
        return ask(*args, **kwargs)

    monkeypatch.setattr(session, "run_all", ask_after_the_other_terminal)
    cli(*command, keys=keys)
    assert saved(root) == [*elsewhere, "quiz:q2:1:2026-12-31"]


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
    assert str(exercise) in out and "Open the exercise in your editor" in out and "VS Code" not in out

    stand_in = tmp_path / "code"
    stand_in.write_text('#!/bin/sh\nprintf %s "$1" > "$0.opened"\n')
    stand_in.chmod(0o755)
    out = cli(keys="e\nq\n")
    assert (tmp_path / "code.opened").read_text() == str(exercise)
    assert str(exercise) in out and "VS Code" in out and opened == []


def test_ctrl_c_while_the_editor_opens_keeps_the_course_open(cli, root, progress, monkeypatch):
    progress("say_hello", "welcome")
    printed, before_code = [], []

    def slow_code(args, **kwargs):
        before_code.extend(printed)
        raise KeyboardInterrupt

    monkeypatch.setattr(session.console, "print", lambda *text, **k: printed.extend(text))
    monkeypatch.setattr(page.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(page.subprocess, "run", slow_code)
    cli(keys="e\nq\n")
    assert str(root / "exercises" / "say_hello.py") in before_code[-1] and "See you next time!" in printed[-1]


@pytest.mark.parametrize("explorer", [subprocess.CompletedProcess([], 1), FileNotFoundError(2, "no such file")])
def test_on_wsl_a_page_opens_with_the_windows_explorer(cli, root, opened, monkeypatch, explorer):
    ran = []
    windows = "\\\\wsl.localhost\\Ubuntu\\course\\lessons\\welcome.html"

    def run(args, **kwargs):  # explorer.exe exits 1 also when the page opened
        ran.append(args)
        if args[0] == "wslpath":
            return subprocess.CompletedProcess(args, 0, stdout=windows + "\n")
        if isinstance(explorer, Exception):
            raise explorer
        return explorer

    monkeypatch.setattr(page.curriculum, "detect_platform", lambda: "wsl")
    monkeypatch.setattr(subprocess, "run", run)
    out = cli(keys="l\nq\n")
    assert ran == [["wslpath", "-w", str(root / "lessons" / "welcome.html")], ["explorer.exe", windows]]
    assert windows in out and opened == []  # the path a learner can paste in a Windows browser


def test_in_a_container_on_windows_a_page_opens_the_usual_way(cli, root, opened, monkeypatch):
    monkeypatch.setattr(page.curriculum, "detect_platform", lambda: "wsl")  # by its kernel. It has no wslpath
    monkeypatch.setenv("PATH", str(root))
    lesson = root / "lessons" / "welcome.html"
    assert str(lesson) in cli(keys="l\nq\n") and opened == [lesson.as_uri()]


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
