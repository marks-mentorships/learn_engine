"""__COMMAND__: __COURSE_NAME__."""

from pathlib import Path

from learn_engine import run

ROOT = Path(__file__).resolve().parent.parent

app = run(ROOT, name="__COMMAND__")

if __name__ == "__main__":
    app()
