import json
import re

EXERCISES_DONE = ("first", "second")


def data_of(root):
    page = (root / "certificate.html").read_text(encoding="utf-8")
    return page, json.loads(re.search(r"const data = (.*);\n", page).group(1))


def exercise_ids(root):
    from learn_engine import Course

    return [i.id for i in Course(root, name="demo-learn").items if i.type == "exercise"]


def test_refused_until_every_exercise_is_done(cli, root):
    out = cli("certificate", "--name", "An", exit_code=1)
    assert "left before you get a certificate" in out
    assert not (root / "certificate.html").exists()


def test_skipped_exercises_do_not_count(cli, root, progress):
    ids = exercise_ids(root)
    progress("COMPLETED", *ids, f"skipped:{ids[0]}")
    assert "1 exercise(s) left" in cli("certificate", "--name", "An", exit_code=1)


def test_finished_course(cli, root, progress, opened):
    ids = exercise_ids(root)
    progress("COMPLETED", *ids)
    out = cli("certificate", keys="Nguyễn </script> An\n")
    page, data = data_of(root)
    assert str(root / "certificate.html") in out
    assert data["learner"] == "Nguyễn </script> An"
    assert page.count("</script>") == 1
    assert data["preview"] is False
    assert data["counts"].startswith(f"{len(ids)} exercise")
    assert "http" not in page
    assert opened


def test_preview_is_stamped_and_uses_the_catalogue_title(cli, root):
    cli("certificate", "--preview", "--name", "An", name="sql-learn")
    _, data = data_of(root)
    assert data["preview"] is True
    assert data["course"] == "Learn SQL"
