"""Read and write progress.txt, and mark items in the state dict it holds.

The file format is a contract with learners who already have progress: a file written by an older
engine must load, and write back unchanged.
"""

import re
from datetime import date
from pathlib import Path

_FINAL = re.compile(r"final:(\d+)/(\d+):(.+)")


def new_state(first_id: str) -> dict:
    return {"current": first_id, "done": [], "verified": [], "skipped": [], "quiz": [], "final": []}


def read_state(path: Path, first_id: str) -> dict:
    """The state saved at `path`. `current` is "" when the learner finished the course."""
    state = new_state(first_id)
    if not path.exists():
        return state
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    content = [ln.strip() for ln in lines if ln.strip() and not ln.startswith("DON'T")]
    if not content:
        return state

    state["current"] = "" if content[0] == "COMPLETED" else content[0]
    for entry in content[1:]:
        if entry.startswith("verified:"):
            state["verified"].append(entry[len("verified:"):])
        elif entry.startswith("skipped:"):
            state["skipped"].append(entry[len("skipped:"):])
        elif entry.startswith("quiz:") and entry.count(":") >= 3:
            question_id, right, day = entry[len("quiz:"):].rsplit(":", 2)
            state["quiz"].append((question_id, right == "1", day))
        elif final := _FINAL.fullmatch(entry):
            # The place among the quiz lines says which answers the final check asked: the `asked` ones before it.
            state["final"].append((int(final[1]), int(final[2]), final[3], len(state["quiz"])))
        else:
            state["done"].append(entry)
    return state


def write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["DON'T EDIT THIS FILE!\n", state["current"] or "COMPLETED"]
    lines.extend(state.get("done", []))
    lines.extend(f"verified:{v}" for v in state.get("verified", []))
    lines.extend(f"skipped:{v}" for v in state.get("skipped", []))
    # Last, and found by their prefix when read: an older engine moves them up among the finished ids.
    answers = [f"quiz:{question_id}:{int(right)}:{day}" for question_id, right, day in state.get("quiz", [])]
    for right, asked, day, after in reversed(state.get("final", [])):  # from the end: the places before it stay true
        answers.insert(after, f"final:{right}/{asked}:{day}")
    lines.extend(answers)
    # Written aside, then swapped in: stopping the course mid-write must not empty the learner's progress.
    draft = path.with_suffix(".tmp")
    draft.write_text("\n".join(lines) + "\n", encoding="utf-8")
    draft.replace(path)


def mark_done(state: dict, item_id: str) -> None:
    if item_id not in state["done"]:
        state["done"].append(item_id)


def is_done(state: dict, item_id: str) -> bool:
    # A passed exercise is done before the learner moves on. Resetting it clears only the pass.
    return item_id in state["done"] or is_verified(state, item_id)


def mark_verified(state: dict, item_id: str) -> None:
    if item_id not in state["verified"]:
        state["verified"].append(item_id)
    # A pass replaces an earlier skip.
    state["skipped"] = [s for s in state["skipped"] if s != item_id]


def is_verified(state: dict, item_id: str) -> bool:
    return item_id in state["verified"]


def unmark_verified(state: dict, item_id: str) -> None:
    state["verified"] = [v for v in state["verified"] if v != item_id]


def mark_skipped(state: dict, item_id: str) -> None:
    if item_id not in state["skipped"]:
        state["skipped"].append(item_id)


def is_skipped(state: dict, item_id: str) -> bool:
    return item_id in state["skipped"]


def is_unfinished(state: dict, item_id: str) -> bool:
    # A skipped exercise is marked done, so the learner can move on, but it is not finished.
    return is_skipped(state, item_id) or not is_done(state, item_id)


def today() -> str:
    """The date a quiz answer is saved with. Tests set it."""
    return date.today().isoformat()


def record_quiz(state: dict, question_id: str, right: bool) -> None:
    """Add one quiz answer. `right` means right at the first try. Earlier answers to the question stay."""
    state["quiz"].append((question_id, right, today()))


def record_final(state: dict, right: int, asked: int) -> None:
    """Add the score of a final check that was answered to its end. Its answers are the last `asked` quiz answers."""
    state["final"].append((right, asked, today(), len(state["quiz"])))
