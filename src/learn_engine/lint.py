"""Check a course's files for authoring mistakes.

The raw YAML is read, not the engine's loaders: those drop items for other platforms and stop at the first mistake.
"""

import re
from collections import Counter
from collections.abc import Collection, Iterator
from pathlib import Path

import typer
import yaml

BUILTIN_VERIFIERS = {"local", "file"}
LENGTH_TELL = 0.30
SKIP_DIRS = {"__pycache__", "logs", "target", "dbt_packages"}
SKIP_NAMES = {"__init__.py", "conftest.py"}
SKIP_SUFFIXES = {".pyc", ".log", ".png", ".jpg", ".jpeg", ".gif", ".svg"}
# The tutor skill sits in two folders, because an AI agent reads only one of them. The first is the one to edit.
TUTOR_FOLDERS = (".agents/skills/tutor", ".claude/skills/tutor")


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.notes: list[str] = []

    def error(self, path: str, problem: str) -> None:
        self.errors.append(f"{path}: {problem}")


def _read_yaml(root: Path, rel: str, report: Report) -> dict:
    try:
        data = yaml.safe_load((root / rel).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        report.error(rel, f"could not be read: {' '.join(str(e).split())}")
        return {}
    if not isinstance(data, dict):
        report.error(rel, "is not a YAML mapping")
        return {}
    return data


def _strings(value) -> Iterator[str]:
    """Every string anywhere inside an item, so files named by a course's own checks count as used."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def _files(root: Path, folder: str) -> Iterator[Path]:
    """Authored files under root/folder, as paths relative to root."""
    for path in sorted((root / folder).rglob("*")):
        rel = path.relative_to(root)
        if (path.is_file() and not SKIP_DIRS.intersection(rel.parts) and not any(p.startswith(".") for p in rel.parts)
                and path.name not in SKIP_NAMES and path.suffix.lower() not in SKIP_SUFFIXES):
            yield rel


def _check_item(root: Path, item: dict, verifiers: Collection[str] | None, report: Report) -> None:
    where = "curriculum.yaml"
    name, kind = item["id"], item.get("type")

    def points_at(key: str, required: bool = False) -> None:
        rel = item.get(key)
        if not rel:
            if required:
                report.error(where, f"{name}: {kind} has no `{key}:`")
        elif not (root / str(rel)).is_file():
            report.error(where, f"{name}: {key} file does not exist: {rel}")

    if kind == "lesson":
        points_at("file", required=True)
    elif kind == "exercise":
        points_at("lesson", required=True)
        points_at("exercise", required=True)
        points_at("hints", required=True)
        # A playground course has no originals/ folder: seed/ rebuilds the learner's files instead.
        points_at("original", required=(root / "originals").is_dir())
    else:
        report.error(where, f"{name}: type must be lesson or exercise, not {kind!r}")
    points_at("test")
    points_at("quiz")

    verifier = item.get("verifier")
    if verifier and verifiers is not None and verifier not in verifiers:
        report.error(where, f"{name}: verifier `{verifier}` is not registered")
    if verifier == "local" and not item.get("test"):
        report.error(where, f"{name}: the local verifier needs a `test:`")
    if verifier == "file" and not item.get("file_checks"):
        report.error(where, f"{name}: the file verifier needs `file_checks:`")


def _check_orphans(root: Path, items: list[dict], report: Report) -> None:
    def used_by(*keys: str) -> set[Path]:
        return {Path(str(item[key])) for item in items for key in keys if item.get(key)}

    pages = used_by("file", "lesson")
    suffixes = {".html"} | {page.suffix for page in pages}
    for rel in _files(root, "lessons"):
        if rel.suffix in suffixes and rel not in pages:
            report.error(rel.as_posix(), "no item uses this lesson page")

    hints = used_by("hints")
    for rel in _files(root, "hints"):
        if rel.suffix == ".md" and rel not in hints:
            report.error(rel.as_posix(), "no item uses this hints file")

    exercises = used_by("exercise")
    sources = {path.with_suffix(".md") for path in exercises if path.suffix == ".html"}  # the .md a page is built from
    named = {text for item in items for text in _strings(item)}
    # A companion file (a dbt project, an app) is used when a live lesson or hint mentions its name.
    # Pages no item uses do not count, or a removed item's leftovers would vouch for each other.
    live = hints | pages | {page.with_suffix(".md") for page in pages}
    prose = "\n".join((root / rel).read_text(encoding="utf-8", errors="replace")
                      for rel in sorted(live) if (root / rel).is_file())
    for rel in _files(root, "exercises"):
        path = rel.as_posix()
        if (rel in exercises or rel in sources
                or re.search(rf"(?<![\w-]){re.escape(rel.name)}(?![\w-])", prose)
                or any(path == text or path.endswith("/" + text) for text in named)):
            continue
        report.error(path, "no item uses this exercise file")


def _check_quiz(root: Path, rel: str, item_ids: set[str], seen: dict[str, str], report: Report) -> None:
    data = _read_yaml(root, rel, report)
    if not data:
        return
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        report.error(rel, "has no questions")
        return

    longest = choices = 0
    positions: Counter[int] = Counter()
    for number, q in enumerate(questions, 1):
        if not isinstance(q, dict) or "id" not in q:
            report.error(rel, f"question {number} has no `id:`")
            continue
        qid = str(q["id"])
        if qid in seen:
            report.error(rel, f"{qid}: question id already used in {seen[qid]}")
        seen[qid] = rel
        if not q.get("prompt"):
            report.error(rel, f"{qid}: has no `prompt:`")
        related = q.get("related_item")
        if related and str(related) not in item_ids:
            report.error(rel, f"{qid}: related_item `{related}` is not a curriculum item")
        if not isinstance(q.get("options"), dict) or len(q["options"]) < 2:
            report.error(rel, f"{qid}: needs at least two options")
            continue
        options = {str(key): str(text) for key, text in q["options"].items()}
        answer = str(q.get("answer"))
        if answer not in options:
            report.error(rel, f"{qid}: answer {q.get('answer')!r} is not one of the options")
            continue
        if {text.strip().lower() for text in options.values()} == {"true", "false"}:
            continue  # neither tell applies: the words and their order are fixed
        choices += 1
        positions[list(options).index(answer)] += 1
        longest += all(len(options[answer]) > len(text) for key, text in options.items() if key != answer)

    if choices and longest / choices > LENGTH_TELL:
        report.error(rel, f"length tell: the correct option is the longest in {longest} of {choices} questions")
    for position, count in positions.items():
        if count * 2 > choices:
            report.warnings.append(
                f"{rel}: warning: position tell: answer {position + 1} is correct in {count} of {choices} questions")


def _check_tutor(root: Path, report: Report) -> None:
    first, second = ({path.relative_to(root / folder).as_posix(): path.read_bytes()
                      for path in (root / folder).rglob("*") if path.is_file() and not path.name.startswith(".")}
                     for folder in TUTOR_FOLDERS)
    for folder, files in zip(TUTOR_FOLDERS, (first, second)):
        for needed in ("SKILL.md", "references/course.md"):
            if needed not in files:
                report.error(f"{folder}/{needed}", "the tutor skill needs this file")
    if first and second:  # a folder that is missing as a whole is reported above
        for rel in sorted(first.keys() | second.keys()):
            if first.get(rel) != second.get(rel):
                report.error(f"{TUTOR_FOLDERS[1]}/{rel}", f"is not the same as {TUTOR_FOLDERS[0]}/{rel}")


def lint(root: Path | str, verifiers: Collection[str] | None = None) -> Report:
    """Check the course at `root`. `verifiers` are the registered names, or None when they are unknown."""
    root = Path(root)
    report = Report()
    data = _read_yaml(root, "curriculum.yaml", report)
    if not data:
        return report

    items: list[dict] = []
    stages: list[tuple[str, list[dict]]] = []
    for number, stage in enumerate(data.get("stages") or [], 1):
        if not isinstance(stage, dict) or not stage.get("id") or not stage.get("title"):
            report.error("curriculum.yaml", f"stage {number} needs an `id:` and a `title:`")
            continue
        own = []
        for item in stage.get("items") or []:
            if isinstance(item, dict) and item.get("id"):
                own.append(item)
            else:
                report.error("curriculum.yaml", f"{stage['id']}: an item has no `id:`")
        stages.append((stage["id"], own))
        items += own
    if not items:
        report.error("curriculum.yaml", "has no items")

    for item_id, count in Counter(str(item["id"]) for item in items).items():
        if count > 1:
            report.error("curriculum.yaml", f"duplicate item id `{item_id}` ({count} times)")
    for item in items:
        _check_item(root, item, verifiers, report)
    if verifiers is None:
        custom = sorted({str(i["verifier"]) for i in items if i.get("verifier")} - BUILTIN_VERIFIERS)
        if custom:
            report.notes.append(f"not checked: whether the verifiers {', '.join(custom)} are registered "
                                "(run lint through the course command)")

    for stage_id, own in stages:
        if not any(item.get("quiz") for item in own):
            report.error("curriculum.yaml", f"{stage_id}: stage has no quiz")
    _check_orphans(root, items, report)
    _check_tutor(root, report)

    named = {Path(str(item["quiz"])) for item in items if item.get("quiz")}
    on_disk = {rel for rel in _files(root, "quiz") if rel.suffix in {".yaml", ".yml"}}
    for rel in sorted(on_disk - named):
        report.error(rel.as_posix(), "no item uses this quiz file")
    seen: dict[str, str] = {}
    item_ids = {str(item["id"]) for item in items}
    for rel in sorted(on_disk | {path for path in named if (root / path).is_file()}):
        _check_quiz(root, rel.as_posix(), item_ids, seen, report)
    return report


def run_lint(root: Path | str, verifiers: Collection[str] | None = None) -> int:
    """Print the problems of the course at `root`. Returns the exit code: 1 if there is any error."""
    report = lint(root, verifiers)
    # typer.echo, not Rich: paths and ids must not be wrapped or read as markup.
    for line in report.errors + report.warnings + report.notes:
        typer.echo(line)
    typer.echo(f"{len(report.errors)} errors, {len(report.warnings)} warnings")
    return 1 if report.errors else 0
