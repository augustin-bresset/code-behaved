from . import helpers as h
from .ranking import sum_of_squares, top_two
from .registry import dispatch
from .shapes import Circle, Square


def build_shapes(sizes):
    return [Circle(s) if s % 2 else Square(s) for s in sizes]


def run_pipeline(values, op="double"):
    h.log("pipeline")
    normalized = h.normalize(values)
    transformed = [dispatch(op, v) for v in normalized]
    return top_two(transformed), sum_of_squares(transformed)


def describe_all(sizes):
    return [shape.describe() for shape in build_shapes(sizes)]
