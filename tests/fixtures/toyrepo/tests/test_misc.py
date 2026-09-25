from toypkg.ranking import make_counter, top_two
from toypkg.registry import dispatch


def test_counter():
    inc = make_counter()
    inc()
    assert inc(2) == 3


def test_top_two():
    assert top_two([5, -1, 3]) == [-1, 3]


def test_dispatch():
    assert dispatch("negate", 2) == -2
