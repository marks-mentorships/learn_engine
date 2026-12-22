"""The list of courses that ships with the engine (courses.yaml)."""

from importlib.resources import files

import yaml


def load_catalogue() -> list[dict]:
    text = files("learn_engine").joinpath("courses.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["courses"]
