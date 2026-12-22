from exercises.stage0.greeting import greet


def test_greets_by_name():
    assert greet("Linh") == "Hello, Linh!", 'greet("Linh") must return "Hello, Linh!"'


def test_uses_the_name_it_is_given():
    assert greet("Bao") == "Hello, Bao!", "Use the name argument, not one fixed name."
