"""Handlers looked up by name at runtime: invisible to static call resolution."""

from .helpers import log

HANDLERS = {}


def register(name):
    def decorator(fn):
        HANDLERS[name] = fn
        return fn

    return decorator


@register("double")
def double(x):
    return x * 2


@register("negate")
def negate(x):
    return -x


def dispatch(name, x):
    log(f"dispatch {name}")
    return HANDLERS[name](x)
