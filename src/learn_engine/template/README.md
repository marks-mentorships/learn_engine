# __COURSE_NAME__

An interactive course in your terminal. You read a short lesson, do an exercise and check it.

## Before you start

You need [uv](https://docs.astral.sh/uv/) and a terminal. New to the terminal? Start with [learn_terminal](https://github.com/marks-mentorships/learn_terminal).

## Start

```bash
git clone https://github.com/marks-mentorships/__REPO__.git ~/__REPO__
cd ~/__REPO__
uv sync
uv run __COMMAND__
```

## Keys and commands

In the course: `l` opens the lesson, `e` opens the exercise, `v` checks it, `w` checks it each time you save, `h` shows one hint per press, `n` moves on, `g` goes to the next item you have not finished.

| Command | What it does |
|---|---|
| `uv run __COMMAND__ list` | shows every item and your progress |
| `uv run __COMMAND__ --go 2` | jumps to an item |
| `uv run __COMMAND__ quiz` | asks the quiz questions |
| `uv run __COMMAND__ tutor` | prints a text that makes a chat AI your tutor |
| `uv run __COMMAND__ reset` | deletes your work and starts again |

## Study with an AI tutor

If you use an AI coding agent (Claude Code, Codex, Copilot, Cursor or Gemini CLI), the course has a tutor for it. Open the agent in the course folder and type:

```
tutor me
```

- The tutor asks a few questions to see what you already know. Then it teaches with one question at a time.
- Say `I'm stuck` when an exercise does not pass. The tutor checks your file with the course's own check and helps you find the mistake. It does not hand you the solution.
- Say `resume` next time. The tutor keeps your skill map in `tutor-state.md`, a private file that git ignores.
- Say `just tell me` if you want the answer to one question anyway.

No agent? Run `uv run __COMMAND__ tutor --copy`. It copies a text that holds the same tutor and your progress. Paste it into Claude, ChatGPT or another chat AI.

You do not need an agent for the course. Everything works without one.

## For authors

Read [CLAUDE.md](CLAUDE.md). The course runs on [learn_engine](https://github.com/marks-mentorships/learn_engine).

## License

[MIT](LICENSE)
