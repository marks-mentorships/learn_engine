"""FileVerifier: check that files or folders exist and are big enough.

Reads `file_checks` from the matching curriculum.yaml item:

    - id: my_exercise
      type: exercise
      verifier: file
      file_checks:
        - path: work/output.json
          min_bytes: 100
"""

from pathlib import Path

from learn_engine.verifiers.base import BaseVerifier, TestResult, VerifyResult, find_item_spec


class FileVerifier(BaseVerifier):
    def __init__(self, root: Path):
        self.root = Path(root)

    def verify(self, exercise_path: str) -> VerifyResult:
        checks = (find_item_spec(self.root, exercise_path) or {}).get("file_checks")
        if not checks:
            return VerifyResult(exercise_path, True, "No file_checks defined for this exercise in curriculum.yaml")

        tests: list[TestResult] = []
        for entry in checks:
            rel = entry["path"]
            path = self.root / rel
            min_bytes = entry.get("min_bytes", 0)
            if not path.exists():
                tests.append(TestResult(f"exists:{rel}", False, f"Expected path does not exist: {rel}"))
                continue
            files = [f for f in path.rglob("*") if f.is_file()] if path.is_dir() else [path]
            total = sum(f.stat().st_size for f in files)
            ok = total >= min_bytes
            tests.append(TestResult(
                f"size:{rel}", ok, "" if ok else f"{rel}: {total:,} bytes found, need at least {min_bytes:,} bytes"
            ))
        return VerifyResult(exercise_path, True, tests=tests)
