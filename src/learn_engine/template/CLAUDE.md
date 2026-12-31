@AGENTS.md

Everything below is the authoring guide: it applies only when a maintainer asks you to change the course itself, not when you help a learner.

# __REPO__: authoring guide

An interactive, rustlings-style CLI course (`__COMMAND__`): __COURSE_NAME__. It runs on **Mac** (zsh) and on **Windows through WSL** (Ubuntu, bash). Learners have finished [learn_terminal](https://github.com/marks-mentorships/learn_terminal). Do not teach `cd`, `ls` or how to install `uv` again; link back when needed.

The course runs on the shared engine (`learn_engine`). This repo holds only content, `verifier/` and a short `cli/main.py`. The clone lives at `~/__REPO__`. Words are defined in [GLOSSARY.md](GLOSSARY.md).

## Files for one item

| What | Path |
|---|---|
| Lesson page | `lessons/stageN/<id>.md` and its built `.html` |
| Exercise file | `exercises/stageN/<id>.<ext>`: the task in comments, then the scaffold |
| Original | `originals/stageN/<id>.<ext>`: byte for byte the same as the exercise file; `reset` restores it |
| Solution | `solutions/stageN/<id>.<ext>`: the smoke test copies it over the exercise |
| Check | `checks/stageN/test_<id>.py`, named by `test:` on the item |
| Hints | `hints/stageN/<id>.md`: exactly 3 `## Hint N` sections |
| Quiz | `quiz/stageN.yaml`, attached to the stage's last item |

Every item is listed in `curriculum.yaml`. An exercise's `lesson:` points at the page that teaches it, so one page may serve several exercises. An `id` never changes: `progress.txt` stores it.

After writing Markdown, build the HTML: `uv run python build_lessons.py lessons/stageN/<id>.md`. Never edit `.html` by hand.

## Writing style

- Short, plain sentences. Active voice. One idea per sentence. Bold a term the first time you define it.
- Show the command or code, then say what each part does.
- Show real output. Run it and paste what you see. Never type a result by hand.
- Where Mac and WSL differ, write both, as `**Mac:** ...` and `**WSL:** ...` lines.
- No filler words, no hype, no em dashes.

**Lesson page:** `# Title`, short `##` sections, drawings next to the text they explain, `## Common mistakes`, and a last line: `Press \`n\` and do the exercise.` or `Press \`n\` to move on.`

**Exercise file:** title, why it matters, `Task:`, an optional `Tip:`, and `Check it:`.

**Hints:** Hint 1 says where to look. Hint 2 names the tool. Hint 3 gives the decisive lines.

## Checks

- Every exercise fails on its untouched scaffold and passes with its solution.
- Check what the code does, not how it is written, so any correct answer passes.
- Think of a typical wrong answer and make sure it fails.
- Give every assert a message that says the fix in one sentence.
- Checks live in `checks/`, not `tests/`: they fail until the learner solves the exercise.
- `verifier: local` runs the `test:` file. `verifier: file` checks `file_checks` (`path`, `min_bytes`). Your own verifiers go in `verifier/`.

## Quizzes

One file per stage, 8 to 12 questions: `multiple_choice` with options `a` to `d` or True/False, an `explanation`, and a `related_item` that names an item id from this stage.

- The correct option must not be the longest one.
- Spread the correct answers across a, b, c and d.
- The engine shuffles options. In an explanation write "option b"; never "the first option" or "all of the above".

## Drawings

Ink on white, handwriting, one violet highlight on the point, at most one blue accent. Put them in `images/stageN/<id>/`. The alt text says what the picture shows. Open every picture and check for cut-off text, overlaps and wrong data.

## Tests

```bash
uv run pytest -q tests                    # solutions pass, scaffolds fail
uv run python -m learn_engine lint .      # curriculum and files agree
```

## Rules for agents working in parallel

- Touch only your own stage's files: `lessons/stageN/`, `exercises/stageN/`, `originals/stageN/`, `solutions/stageN/`, `checks/stageN/`, `hints/stageN/`, `quiz/stageN.yaml`, and its images.
- Do not edit `curriculum.yaml`, `cli/`, `verifier/` or `tests/`. If something there is wrong, say so in your report.
- Do not commit or push unless your task says so.
- Never link to a private repo from this course.
