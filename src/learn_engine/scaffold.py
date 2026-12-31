"""Create a new course from the template that ships with the engine."""

import re
import shutil
from pathlib import Path

TEMPLATE = Path(__file__).parent / "template"
# Stored without the dot: package-data globs skip hidden files.
DOTTED = {"gitignore": ".gitignore", "github": ".github", "agents": ".agents", "claude": ".claude"}

SLUG = re.compile(r"[a-z][a-z0-9]*([-_][a-z0-9]+)*")
COMMAND = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")


def new_course(target: Path | str, *, name: str, slug: str, command: str) -> Path:
    """Write a runnable one-stage course into `target`, which must be missing or empty.

    Raises ValueError for a bad value or a target that holds files.
    """
    target = Path(target)
    # The name lands inside TOML, YAML and Python strings.
    if not name.strip() or not name.isprintable() or any(c in name for c in "\"'\\"):
        raise ValueError("--name must be one line of text without quotes or backslashes")
    if not SLUG.fullmatch(slug):
        raise ValueError(f"--slug must be lower case letters, digits, - or _, for example sql: got {slug!r}")
    if not COMMAND.fullmatch(command):
        raise ValueError(f"--command must be lower case letters, digits or -, for example sql-learn: got {command!r}")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"{target} already has files; new-course only writes into a new or empty folder")

    values = {"__COURSE_NAME__": name, "__COMMAND__": command, "__REPO__": "learn_" + slug.replace("-", "_")}
    tokens = re.compile("|".join(values))
    for source in sorted(TEMPLATE.rglob("*")):
        relative = source.relative_to(TEMPLATE)
        if source.is_dir() or "__pycache__" in relative.parts:
            continue
        path = target.joinpath(*(DOTTED.get(part, part) for part in relative.parts))
        path.parent.mkdir(parents=True, exist_ok=True)
        text = source.read_text(encoding="utf-8")
        path.write_text(tokens.sub(lambda m: values[m[0]], text), encoding="utf-8", newline="\n")
    return target
