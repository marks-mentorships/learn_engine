"""The tutor skill is kept twice: .agents/ for most agents, .claude/ for Claude Code. The copies must not drift."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_the_two_copies_are_identical():
    agents = files(ROOT / ".agents/skills/tutor")
    assert set(agents) == {"SKILL.md", "LICENSE.md", "references/course.md"}
    assert files(ROOT / ".claude/skills/tutor") == agents
