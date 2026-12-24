"""Read and write progress.txt, and mark items in the state dict it holds.

The file format is a contract with learners who already have progress: do not change it.
"""

from pathlib import Path


def new_state(first_id: str) -> dict:
    return {"current": first_id, "done": [], "verified": [], "skipped": []}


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
        else:
            state["done"].append(entry)
    return state


def write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["DON'T EDIT THIS FILE!\n", state["current"] or "COMPLETED"]
    lines.extend(state.get("done", []))
    lines.extend(f"verified:{v}" for v in state.get("verified", []))
    lines.extend(f"skipped:{v}" for v in state.get("skipped", []))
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
