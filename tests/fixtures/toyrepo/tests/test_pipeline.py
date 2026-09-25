from toypkg import run
from toypkg.helpers import normalize


def test_run_double():
    best, _ = run([1, 2, 4])
    assert len(best) == 2


def test_run_negate():
    _, total = run([3, 1], op="negate")
    assert total > 0


def test_normalize():
    assert normalize([2, 4]) == [1.0, 2.0]
