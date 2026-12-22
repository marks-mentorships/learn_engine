from learn_engine import Course, curriculum


def test_items_keep_their_order_and_fields(course):
    assert [i.id for i in course.items] == ["welcome", "say_hello", "recap", "make_report", "goodbye"]
    item = course.get_item("say_hello")
    assert item.title == "Say hello [learn]" and item.has_verifier
    assert item.hints == ["Return a string.", 'Return `"hello"`.']
    assert course.get_item("goodbye").title == "Goodbye"  # falls back to the id
    assert course.is_last_in_stage(course.get_item("recap")) and not course.is_last_in_stage(item)


def test_flat_and_staged_lesson_folders_both_resolve(course):
    assert course.get_item("welcome").lesson_path == course.root / "lessons" / "welcome.html"
    assert course.get_item("make_report").lesson_path == course.root / "lessons" / "stage1" / "files.html"
    assert course.get_item("make_report").lesson_path.exists()


def test_items_for_another_platform_are_left_out(root, monkeypatch):
    path = root / "curriculum.yaml"
    path.write_text(path.read_text().replace("      - id: recap\n", "      - id: recap\n        platform: wsl\n"))
    monkeypatch.setattr(curriculum, "detect_platform", lambda: "mac")
    assert not Course(root, name="demo").get_item("recap")
    monkeypatch.setattr(curriculum, "detect_platform", lambda: "wsl")
    assert Course(root, name="demo").get_item("recap")


def test_two_courses_can_be_loaded_in_one_process(root, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "curriculum.yaml").write_text(
        "stages: [{id: s, title: S, items: [{id: only, type: lesson, file: a.html}]}]")
    first, second = Course(root, name="one"), Course(other, name="two")
    assert len(first.items) == 5 and len(second.items) == 1
