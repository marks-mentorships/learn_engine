"""Read curriculum.yaml into a flat list of items."""

import platform
from dataclasses import dataclass
from pathlib import Path

import yaml


def detect_platform() -> str:
    """'mac', 'wsl' or 'linux'."""
    if platform.system() == "Darwin":
        return "mac"
    try:
        if "microsoft" in Path("/proc/version").read_text().lower():
            return "wsl"
    except OSError:
        pass
    return "linux"


@dataclass
class CurriculumItem:
    root: Path
    id: str
    type: str           # "lesson" | "exercise"
    stage_id: str
    stage_title: str
    file: str = ""      # lesson items
    lesson: str = ""    # exercise items, from here down
    exercise: str = ""
    test: str = ""
    hints_file: str = ""
    original: str = ""
    verifier: str = ""
    quiz_file: str = ""
    label: str = ""     # curriculum.yaml `title:`; falls back to the id
    platform: str = ""  # "mac" | "wsl" | "" (always shown)

    @property
    def has_verifier(self) -> bool:
        return bool(self.verifier)

    @property
    def title(self) -> str:
        return self.label or self.id.replace("_", " ").title()

    def _path(self, relative: str) -> Path | None:
        return (self.root / relative) if relative else None

    @property
    def lesson_path(self) -> Path | None:
        return self._path(self.file if self.type == "lesson" else self.lesson)

    @property
    def exercise_path(self) -> Path | None:
        return self._path(self.exercise)

    @property
    def test_path(self) -> Path | None:
        return self._path(self.test)

    @property
    def quiz_path(self) -> Path | None:
        path = self._path(self.quiz_file)
        return path if path and path.exists() else None

    @property
    def hints(self) -> list[str]:
        path = self._path(self.hints_file)
        if not path or not path.exists():
            return []
        hints = []
        for section in path.read_text(encoding="utf-8").split("## Hint ")[1:]:
            lines = section.strip().splitlines()
            hints.append("\n".join(lines[1:]).strip())  # skip the "N" header line
        return hints


def load_curriculum(root: Path) -> list[CurriculumItem]:
    """Every item of the course at `root`, in order, without items meant for another platform."""
    data = yaml.safe_load((root / "curriculum.yaml").read_text(encoding="utf-8"))
    here = detect_platform()
    items = []
    for stage in data.get("stages") or []:
        for item in stage.get("items") or []:
            if item.get("platform") and item["platform"] != here:
                continue
            items.append(CurriculumItem(
                root=root,
                id=item["id"],
                type=item["type"],
                stage_id=stage["id"],
                stage_title=stage["title"],
                file=item.get("file", ""),
                lesson=item.get("lesson", ""),
                exercise=item.get("exercise", ""),
                test=item.get("test", ""),
                hints_file=item.get("hints", ""),
                original=item.get("original", ""),
                verifier=item.get("verifier", ""),
                quiz_file=item.get("quiz", ""),
                label=item.get("title", ""),
                platform=item.get("platform", ""),
            ))
    return items
