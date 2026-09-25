"""Small utilities shared by the whole package."""

MESSAGES = []


def log(msg):
    MESSAGES.append(msg)


def scale(x, factor=2):
    return x * factor


def normalize(values):
    log("normalize")
    top = max(values)
    return [scale(v) / top for v in values]
