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
| `uv run __COMMAND__ reset` | deletes your work and starts again |

## For authors

Read [CLAUDE.md](CLAUDE.md). The course runs on [learn_engine](https://github.com/marks-mentorships/learn_engine).

## License

[MIT](LICENSE)
