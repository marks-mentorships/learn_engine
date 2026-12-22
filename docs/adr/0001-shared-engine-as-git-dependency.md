# 1. One shared engine, used as a git dependency pinned to a tag

Date: 2026-12-22. Status: accepted.

## Context

Seven courses each carried their own copy of the same runner, about 1,400 lines. The copies had drifted, and the same bugs were in most of them: a fix in one course did not reach the others. Ten more courses are planned, and each would have added another copy.

## Decision

The runner lives in one package, `learn_engine`. A course depends on it through git, pinned to a tag:

```toml
"learn-engine @ git+https://github.com/marks-mentorships/learn_engine@v0.1.0"
```

A course keeps its content, its own verifiers and a short `cli/main.py`. Behaviour that only one course needs is a setting, a hook or a command the course adds. The engine never names a course.

We rejected two alternatives:

- **PyPI.** It adds accounts, tokens and a release step, and nobody outside these courses needs the package.
- **Vendoring** (copying the engine into each repo with a sync script). That is the situation we are leaving. Copies get edited in place.

## Consequences

- A bug is fixed once. Each course gets the fix when it moves its tag, so a change to the engine cannot break a course by surprise.
- Courses can sit on different tags for a while. Moving a tag means running that course's tests.
- Installing a course needs git and access to GitHub. The engine repo must be public, because learners install from it.
- A published tag is never moved. A mistake gets a new tag.
- `progress.txt` and the `curriculum.yaml` keys are a contract across all courses. A change to either must keep old files working.
