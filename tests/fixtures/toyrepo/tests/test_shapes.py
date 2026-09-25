from toypkg import Circle
from toypkg.api import describe_all
from toypkg.shapes import Square


def test_circle_area():
    assert round(Circle(1).area(), 2) == 3.14


def test_square_describe():
    assert Square(2).describe() == "square: 4.00"


def test_describe_all():
    assert describe_all([1, 2]) == ["circle: 3.14", "square: 4.00"]
