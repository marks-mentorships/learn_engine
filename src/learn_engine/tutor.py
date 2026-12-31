"""The `tutor` command: one text that makes a chat AI the tutor of this course, with the learner's progress in it."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import typer

from learn_engine import state as st
from learn_engine.certificate import course_title
from learn_engine.course import Course
from learn_engine.lint import TUTOR_FOLDERS
from learn_engine.quiz import load_topics
from learn_engine.scaffold import TEMPLATE

CLIPBOARDS = (["pbcopy"], ["clip.exe"], ["wl-copy"], ["xclip", "-selection", "clipboard"])

INTRO = """\
You are my tutor for the course "{title}". I pasted this text into a chat, so you cannot open my files or run commands. Follow SKILL.md below with these changes:

- Where it tells you to read a file or run a command, ask me to do it and to paste what I see. Do not ask for the list of stages: my progress is at the end of this text.
- Never ask me to paste a closed file, a hints file or a quiz file.
- Where it tells you to write `tutor-state.md`, print the whole file in one code block and ask me to save it under that name in the course folder. The `tutor` command puts it into my next prompt."""


def notes_path(course: Course) -> Path:
    """tutor-state.md: what the tutor remembers. The learner's AI agent writes it, or the learner saves it from a chat."""
    return course.root / "tutor-state.md"


def _skill_file(course: Course, name: str) -> str:
    own = course.root / TUTOR_FOLDERS[0] / name
    if own.is_file():
        return own.read_text(encoding="utf-8").strip()
    # A course without the skill gets the template's, with the card filled in for this course.
    text = (TEMPLATE / "agents" / "skills" / "tutor" / name).read_text(encoding="utf-8")
    return text.replace("__COMMAND__", course.name).replace("__COURSE_NAME__", course_title(course)).strip()


def missed_questions(course: Course, state: dict) -> list[str]:
    """The prompts of the quiz questions whose latest answer was wrong. Never an option, answer or explanation."""
    latest = {answer[0]: answer[1] for answer in state.get("quiz", [])}  # (question id, right, date), oldest first
    missed = [question_id for question_id, right in latest.items() if not right]
    if not missed:
        return []
    prompts = {q.id: " ".join(q.prompt.split()) for topic in load_topics(course.items) for q in topic.questions}
    return [prompts[question_id] for question_id in missed if question_id in prompts]


def build_prompt(course: Course, state: dict) -> str:
    card = re.sub(r"<!--.*?-->\n*", "", _skill_file(course, "references/course.md"), flags=re.DOTALL)  # notes to the author
    parts = [
        INTRO.format(title=course_title(course)),
        "===== SKILL.md =====",
        _skill_file(course, "SKILL.md"),
        "===== references/course.md =====",
        card,
    ]

    progress = ["===== My progress ====="]
    for stage_id in dict.fromkeys(item.stage_id for item in course.items):
        items = course.get_stage_items(stage_id)
        done = sum(not st.is_unfinished(state, item.id) for item in items)
        skipped = sum(st.is_skipped(state, item.id) for item in items)
        # The titles tell a chat AI what the stage teaches: it cannot run `list` as an agent does.
        progress.append(f"- {items[0].stage_title}: {done} of {len(items)} items done"
                        + (f", {skipped} skipped" if skipped else "")
                        + f". Items: {'; '.join(item.title for item in items)}.")
    current = course.get_item(state["current"])
    if current:
        progress.append(f"I am on item {course.get_index(current.id) + 1}, `{current.id}`: "
                        f"the {current.type} \"{current.title}\" in {current.stage_title}.")
    else:
        progress.append("I have reached the end of the course.")
    parts.append("\n".join(progress))

    missed = missed_questions(course, state)
    if missed:
        parts.append("\n".join(["Quiz questions I got wrong. Test the idea behind each one in new words, with other values:",
                                *(f"- {prompt}" for prompt in missed)]))

    notes = notes_path(course)
    if notes.is_file():
        parts += ["===== tutor-state.md =====", notes.read_text(encoding="utf-8", errors="replace").strip(), "Resume."]
    else:
        parts.append("Tutor me.")
    return "\n\n".join(parts)


def copy_text(text: str) -> bool:
    """Put `text` on the clipboard with the first program that is installed and works."""
    for command in CLIPBOARDS:
        if not shutil.which(command[0]):
            continue
        # clip.exe reads UTF-16: from UTF-8 the bars of the skill map would arrive as other signs.
        data = text.encode("utf-16-le" if command[0] == "clip.exe" else "utf-8")
        # pbcopy reads in the encoding of the locale: in a shell that has none it would garble them too.
        env = {**os.environ, "LC_ALL": "en_US.UTF-8"}
        try:
            subprocess.run(command, input=data, env=env, check=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        return True
    return False


def register(app: typer.Typer, course: Course) -> None:
    @app.command()
    def tutor(
        copy: bool = typer.Option(False, "--copy", help="Put the text on the clipboard and do not print it."),
    ) -> None:
        """Print a text to paste into a chat AI. It makes the AI your tutor for this course, and it holds your progress."""
        prompt = build_prompt(course, course.load_state())
        if copy and copy_text(prompt):
            typer.echo("Copied the tutor text. Paste it into Claude, ChatGPT or another chat AI, and send it.")
            return
        typer.echo(prompt)
        # On stderr, so `tutor | pbcopy` copies the text alone.
        advice = ("No clipboard program was found (pbcopy, clip.exe, wl-copy or xclip). Select the text above and copy it."
                  if copy else f"`{course.name} tutor --copy` puts this text on the clipboard for you.")
        typer.echo(f"\nPaste the text above into Claude, ChatGPT or another chat AI. {advice}", err=True)
