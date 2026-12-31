# Course card: __COURSE_NAME__

<!-- For the course author. The tutor works from this card, so keep it true as the course grows:
     - the first paragraph: what the course teaches, for whom, and what the learner writes;
     - "Must be running": every program a check needs, and how the learner starts it;
     - "Move to another item": say so when a jump is not safe, because later items need earlier work;
     - "Skill map": with more than 10 stages or fewer than 4, name the groups the tutor shows;
     - "Closed": every path that holds an answer.
     One line per point, about 15 lines in all. Delete this note when the card is true. Then copy
     this folder over .claude/skills/tutor/: `__COMMAND__ lint` fails when the two are not the same. -->

An interactive course in the terminal. The learner reads a short lesson, does an exercise in a file and checks it.

- **Command:** `uv run __COMMAND__`, from the course folder. If `.venv` is missing, the learner has not installed the course yet: send them to "Start" in `README.md`.
- **Stages and place:** `uv run __COMMAND__ list`. `>>` marks the item the course is on. Its id is the first line of `progress.txt` after the warning (no file yet: the first item).
- **Files of an item:** exercise `exercises/stageN/<id>.<ext>`, with the task in the comment at the top. Hints `hints/stageN/<id>.md`. Lesson pages `lessons/stageN/*.md` (not the `.html`).
- **Check:** `uv run __COMMAND__ verify <id>`. With the id it checks that item wherever the course is, and the course stays where it is: nobody has to move it first. It exits with 0 on a fail too: read the `PASS` and `FAIL` lines. A pass is saved in the learner's progress.
- **Must be running:** nothing.
- **Move to another item:** the learner types `uv run __COMMAND__ --go <number from list>` in the course tab. Do not run it yourself: it opens the course screen. A jump is safe.
- **Skill map:** the stages from `list`, one line each.
- **Closed, never open:** `solutions/`, `checks/`, `tests/`, `curriculum.yaml`, and the `answer` and `explanation` lines in `quiz/`.
- **Your eyes only, never show or reword:** `hints/` (Hint 3 is the solution) and the quiz prompts. Read prompts only with `grep "prompt:" quiz/stageN.yaml`, and change the values when you use one.
- **Open:** `README.md`, `GLOSSARY.md`, `lessons/`, `exercises/`, `originals/` (the untouched exercise files).
