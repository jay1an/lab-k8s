"""Assertions shared by the isolated paper API suites."""


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)
