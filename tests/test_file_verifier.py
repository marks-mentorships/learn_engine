from learn_engine import FileVerifier


def test_file_checks(root):
    path = str(root / "exercises" / "make_report.md")
    report = root / "work" / "report.txt"
    result = FileVerifier(root).verify(path)
    assert not result.passed and "does not exist: work/report.txt" in result.tests[0].message
    report.parent.mkdir()
    report.write_text("abc")
    result = FileVerifier(root).verify(path)
    assert not result.passed and "3 bytes found, need at least 5 bytes" in result.tests[0].message
    report.write_text("abcdef")
    assert FileVerifier(root).verify(path).passed


def test_an_item_without_file_checks_does_not_pass(root):
    result = FileVerifier(root).verify(str(root / "exercises" / "say_hello.py"))
    assert not result.passed and "No file_checks" in result.syntax_error
