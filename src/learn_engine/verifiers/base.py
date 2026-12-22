"""The result types and the base class every verifier uses."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class TestResult:
    __test__ = False  # not a pytest test class

    name: str
    passed: bool
    message: str = ""


@dataclass
class VerifyResult:
    exercise_path: str
    syntax_ok: bool
    syntax_error: str = ""  # also says why there are no tests
    tests: list[TestResult] = field(default_factory=list)
    extra: str | None = None  # optional display text shown after test results

    @property
    def passed(self) -> bool:
        return self.syntax_ok and bool(self.tests) and all(t.passed for t in self.tests)

    @property
    def failed_tests(self) -> list[TestResult]:
        return [t for t in self.tests if not t.passed]


class BaseVerifier(ABC):
    @abstractmethod
    def verify(self, exercise_path: str) -> VerifyResult:
        """Run all checks for the given exercise file and return a VerifyResult."""
        ...


def find_item_spec(root: Path, item_path: str) -> dict | None:
    """The raw curriculum.yaml entry whose exercise (or lesson file) is `item_path`."""
    wanted = Path(item_path).resolve()
    data = yaml.safe_load((root / "curriculum.yaml").read_text(encoding="utf-8"))
    for stage in data.get("stages") or []:
        for item in stage.get("items") or []:
            candidate = item.get("exercise") or item.get("file")
            if candidate and (root / candidate).resolve() == wanted:
                return item
    return None
