"""Tokens shared by queries (English) and code: identifiers are split on
snake_case and camelCase, lowercased, lightly stemmed; compound identifiers
are also kept whole so an exact name still matches exactly."""

from __future__ import annotations

import re

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_SUBWORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_STOP = frozenset(
    """a an and are as at be been but by can could do does for from had has have he her his
    how i if in into is it its may might more most no not of on or our she should so such
    than that the their them then there these they this those to too us was we were what
    when where which who why will with would you your also any all each every just only
    other same some very via
    self cls def return none true false import class pass raise elif else try except
    finally while lambda yield async await global nonlocal assert del""".split()
)


def stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    tokens = []
    for word in _WORD.findall(text):
        parts = [s for piece in word.split("_") if piece for s in _SUBWORD.findall(piece)]
        for part in parts:
            token = stem(part.lower())
            if len(token) > 1 and token not in _STOP:
                tokens.append(token)
        if len(parts) > 1:
            tokens.append(word.lower().strip("_"))
    return tokens
