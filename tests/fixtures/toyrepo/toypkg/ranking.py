import heapq

from .helpers import log


def weight(item):
    return abs(item)


def make_counter():
    count = 0

    def increment(step=1):
        nonlocal count
        count += step
        return count

    return increment


def top_two(values):
    log("top_two")
    # heapq.nsmallest is pure Python: `weight` is called from a stdlib frame.
    return heapq.nsmallest(2, values, key=weight)


def sum_of_squares(values):
    return sum(v * v for v in values)
