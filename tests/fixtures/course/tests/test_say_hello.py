from exercises.say_hello import say


def test_say_returns_hello():
    assert say() == "hello", "say() should return 'hello'."


def test_passes():
    assert True
