import shutil
import subprocess
import sys

import pytest
import yaml

from learn_engine.lint import TUTOR_FOLDERS, lint
from learn_engine.scaffold import TEMPLATE, new_course


def question(qid, answer="a", **extra):
    return {"id": qid, "prompt": "Pick one", "options": {"a": "aa", "b": "bbbb", "c": "cc"}, "answer": answer, **extra}


@pytest.fixture
def clean(root):
    """The fixture course with its two deliberate gaps closed, a quiz without tells and the tutor skill."""
    for folder in TUTOR_FOLDERS:
        shutil.copytree(TEMPLATE / "agents" / "skills" / "tutor", root / folder)
    edit(root, "curriculum.yaml", lambda d: d["stages"][1]["items"][0].update(quiz="quiz/stage1.yaml", hints="hints/say_hello.md"))
    (root / "lessons/stage1/not_written_yet.html").write_text("<p>bye</p>")
    for stage, answers in (("stage0", "ac"), ("stage1", "ca")):
        questions = [question(f"{stage}_{n}", answer) for n, answer in enumerate(answers)]
        (root / f"quiz/{stage}.yaml").write_text(yaml.safe_dump({"questions": questions}))
    return root


def edit(root, rel, change):
    data = yaml.safe_load((root / rel).read_text(encoding="utf-8"))
    change(data)
    (root / rel).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def items(data):
    return [item for stage in data["stages"] for item in stage["items"]]


def test_a_clean_course_passes(clean):
    report = lint(clean, {"local", "file"})
    assert (report.errors, report.warnings, report.notes) == ([], [], [])


@pytest.mark.parametrize("key", ["lesson", "exercise", "original", "hints", "test", "quiz"])
def test_missing_file(clean, key):
    edit(clean, "curriculum.yaml", lambda d: items(d)[1].update({key: "nowhere/gone.txt"}))
    assert any(f"say_hello: {key} file does not exist" in e for e in lint(clean).errors)


def test_item_problems(clean):
    def change(d):
        items(d)[1].pop("original")
        items(d)[1].pop("test")
        items(d)[3].pop("file_checks")
        items(d)[3]["verifier"] = "typo"
        items(d)[4]["id"] = "welcome"

    edit(clean, "curriculum.yaml", change)
    text = "\n".join(lint(clean, {"local", "file"}).errors)
    for expected in ("has no `original:`", "needs a `test:`", "verifier `typo` is not registered",
                     "duplicate item id `welcome`"):
        assert expected in text


def test_playground_course_needs_no_originals(clean):
    for path in (clean / "originals").iterdir():
        path.unlink()
    (clean / "originals").rmdir()
    edit(clean, "curriculum.yaml", lambda d: [item.pop("original", None) for item in items(d)])
    assert lint(clean).errors == []


def test_orphans(clean):
    for rel in ("lessons/old.html", "exercises/old.py", "exercises/settings.py", "hints/old.md", "quiz/old.yaml"):
        (clean / rel).write_text("questions: [{id: z, prompt: p, options: {a: x, b: y}, answer: a}]")
    (clean / "lessons/old.html").write_text("Open old.py")  # an unused page does not make a file used
    (clean / "exercises/settings.py").write_text("")  # nor does a longer name that ends the same way
    (clean / "exercises/app").mkdir()
    (clean / "exercises/app/settings.yml").write_text("")
    (clean / "hints/say_hello.md").write_text("## Hint 1\nEdit settings.yml and my_settings.py")  # a mentioned companion file is used
    flagged = {e.split(":")[0] for e in lint(clean).errors if "no item uses" in e}
    assert flagged == {"lessons/old.html", "exercises/old.py", "exercises/settings.py", "hints/old.md", "quiz/old.yaml"}


def test_quiz_problems(clean):
    questions = [question("stage0_0", "b"), question("same", "z"), question("same", "b", related_item="gone")]
    (clean / "quiz/stage1.yaml").write_text(yaml.safe_dump({"questions": questions}))
    report = lint(clean)
    text = "\n".join(report.errors)
    for expected in ("stage0_0: question id already used", "answer 'z' is not one of the options",
                     "same: question id already used", "related_item `gone`", "longest in 2 of 2"):
        assert expected in text
    assert any("position tell: answer 2" in w for w in report.warnings)


def test_true_false_questions_have_no_tells(clean):
    pair = {"prompt": "?", "options": {"a": "True", "b": "False"}, "answer": "b"}
    (clean / "quiz/stage1.yaml").write_text(yaml.safe_dump({"questions": [{"id": "t", **pair}]}))
    report = lint(clean)
    assert report.errors == [] and report.warnings == []


def test_stage_without_quiz(clean):
    edit(clean, "curriculum.yaml", lambda d: d["stages"][1]["items"][0].pop("quiz"))
    assert "curriculum.yaml: stage_1: stage has no quiz" in lint(clean).errors


def test_broken_yaml_is_reported(clean):
    (clean / "quiz/stage1.yaml").write_text("a: [")
    assert any(e.startswith("quiz/stage1.yaml: could not be read") for e in lint(clean).errors)
    (clean / "curriculum.yaml").write_text("a: [")
    assert lint(clean).errors[0].startswith("curriculum.yaml: could not be read")


def test_tutor_skill_must_be_in_both_folders_and_the_same(tmp_path):
    course = new_course(tmp_path / "course", name="Learn X", slug="x", command="x-learn")
    report = lint(course)
    assert (report.errors, report.warnings, report.notes) == ([], [], [])

    (course / ".claude/skills/tutor/references/course.md").write_text("another card")
    (course / ".agents/skills/tutor/extra.md").write_text("only here")
    (course / ".agents/skills/tutor/.DS_Store").write_text("not a skill file")
    assert lint(course).errors == [
        ".claude/skills/tutor/extra.md: is not the same as .agents/skills/tutor/extra.md",
        ".claude/skills/tutor/references/course.md: is not the same as .agents/skills/tutor/references/course.md",
    ]

    shutil.rmtree(course / ".claude")
    assert lint(course).errors == [
        ".claude/skills/tutor/SKILL.md: the tutor skill needs this file",
        ".claude/skills/tutor/references/course.md: the tutor skill needs this file",
    ]


def test_course_command_knows_its_verifiers(clean, cli):
    assert "0 errors, 0 warnings" in cli("lint")
    edit(clean, "curriculum.yaml", lambda d: items(d)[1].update(verifier="shell"))
    assert "verifier `shell` is not registered" in cli("lint", exit_code=1)
    assert "0 errors" in cli("lint", verifiers={"shell": object})


def test_python_dash_m(clean):
    def run_module():
        return subprocess.run([sys.executable, "-m", "learn_engine", "lint", str(clean)], capture_output=True, text=True)

    assert run_module().returncode == 0
    (clean / "hints/old.md").write_text("")
    done = run_module()
    assert done.returncode == 1 and "hints/old.md: no item uses this hints file" in done.stdout
