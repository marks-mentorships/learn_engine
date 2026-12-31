"""One course: its settings, its items and where the learner's progress lives."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from learn_engine import state as st
from learn_engine.curriculum import CurriculumItem, load_curriculum
from learn_engine.verifiers import BaseVerifier, FileVerifier, LocalVerifier

WORKSPACE = Path("/workspace")


@dataclass
class Hooks:
    """Course code the engine calls at fixed points."""

    # Extra line under an exercise's file name, or None. Plain text.
    item_note: Callable[[CurriculumItem], str | None] | None = None
    # Run in order by `reset`, after progress and files are restored. Each gets the course and
    # whether --yes was given. A step that raises prints its error and the next step still runs.
    reset_steps: Sequence[Callable[[Course, bool], None]] = ()


@dataclass
class Course:
    """See README.md for what each setting does."""

    course_root: Path | str
    name: str
    verifiers: Mapping[str, Callable[[], BaseVerifier]] = field(default_factory=dict)
    hooks: Hooks = field(default_factory=Hooks)
    skip_note: str = ""
    reset_warning: str = ""
    cover: str = ""
    playground: bool = False
    placement: bool = False
    seed_env: Mapping[str, str] = field(default_factory=dict)
    root_env: str = "COURSE_ROOT"
    workspace_state_dir: str = ""

    def __post_init__(self) -> None:
        self.course_root = Path(self.course_root).resolve()
        # Inside a container the course can be mounted somewhere else than the installed code.
        self.root = Path(os.environ.get(self.root_env) or self.course_root).resolve()
        self.items = load_curriculum(self.root)
        if not self.items:
            raise ValueError(f"{self.root / 'curriculum.yaml'} has no items")
        self.verifiers = {
            "local": lambda: LocalVerifier(self.root),
            "file": lambda: FileVerifier(self.root),
            **self.verifiers,
        }

    # --- Items ---

    def get_index(self, item_id: str) -> int:
        return next((i for i, item in enumerate(self.items) if item.id == item_id), -1)

    def get_item(self, item_id: str) -> CurriculumItem | None:
        return next((item for item in self.items if item.id == item_id), None)

    def find_item(self, target: str) -> CurriculumItem | None:
        """An item by its 1-based position or its id, as `--go` and the g key take it."""
        if target.isdecimal():
            return self.items[int(target) - 1] if 1 <= int(target) <= len(self.items) else None
        return self.get_item(target)

    def get_stage_items(self, stage_id: str) -> list[CurriculumItem]:
        return [item for item in self.items if item.stage_id == stage_id]

    def is_last_in_stage(self, item: CurriculumItem) -> bool:
        return self.get_stage_items(item.stage_id)[-1].id == item.id

    # --- Progress ---

    @property
    def state_file(self) -> Path:
        if os.environ.get("STATE_DIR"):
            folder = Path(os.environ["STATE_DIR"])
        elif self.workspace_state_dir and WORKSPACE.exists():
            folder = WORKSPACE / self.workspace_state_dir  # a mounted volume, so it survives a container restart
        else:
            folder = self.course_root
        return folder / "progress.txt"

    def load_state(self) -> dict:
        """The saved progress, with `current` moved to a real item if the curriculum changed since."""
        state = st.read_state(self.state_file, self.items[0].id)
        if self.get_index(state["current"]) == -1:
            state["current"] = self._recover_current(state)
        return state

    def _recover_current(self, state: dict) -> str:
        """The item after the learner's last finished one, or "" when the course is finished."""
        finished = [i for i in map(self.get_index, state["done"]) if i != -1]
        if not finished:
            return self.items[0].id
        # A finished learner continues after the furthest item. Otherwise the most recent one is nearest.
        following = (finished[-1] if state["current"] else max(finished)) + 1
        if following < len(self.items):
            return self.items[following].id
        if not state["current"]:
            return ""
        return next((item.id for item in self.items if not st.is_done(state, item.id)), "")

    def save_state(self, state: dict) -> None:
        st.write_state(self.state_file, state)

    def new_state(self) -> dict:
        return st.new_state(self.items[0].id)

    def done_count(self, state: dict) -> int:
        """Finished items that still exist. Ids of removed items stay in the file but do not count."""
        return sum(st.is_done(state, item.id) for item in self.items)
