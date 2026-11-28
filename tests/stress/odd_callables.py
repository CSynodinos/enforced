"""
A6: callables that are not plain functions, and decorating twice, on both tiers.

- A bound method, a ``functools.partial``, an object with ``__call__``, a function behind a ``functools.wraps``
  decorator: each through both tiers, the same random calls, the same outcomes.
- ``validate(validate(f))``, and ``validate`` around a wrapper made with looser or stricter options: each pair
  answers as one ``validate`` with the outer's options.
- ``typing.no_type_check`` put on the wrapper after it was made: before the first call (held by the suite), after
  some calls, and after it compiled. Observed and reported.

    python tests/stress/odd_callables.py [--rounds 5]
"""
from __future__ import annotations

from typing import Any
import functools
import random
import typing

from _common import NEVER, Report, arguments, compile_after, is_compiled, outcome

from enforced import validate


class Box:
    def put(self, x: int, y: float = 1.0, *, tag: str = "t") -> tuple:
        return (x, y, tag)


class Scaler:
    def __call__(self, x: float, factor: int = 2) -> float:
        return x * factor


def area(width: float, height: float, unit: str = "m") -> str:
    return f"{width * height}{unit}"


def logged(fn: Any) -> Any:
    @functools.wraps(fn)
    def inner(*args: Any, **kwargs: Any) -> Any:
        return fn(*args, **kwargs)
    return inner


def plain(a: int, b: str = "b", *rest: float) -> tuple:
    return (a, b, rest)


ODD: dict[str, Any] = {
    "bound method": lambda: Box().put,
    "partial": lambda: functools.partial(area, 2.0),
    "callable object": lambda: Scaler(),
    "functools.wraps": lambda: logged(plain),
}

VALUES: list[Any] = [1, 2.5, "x", "3", None, True, [1], "m"]


def made(kind: str, after: int, **options: Any) -> Any:
    with compile_after(after):
        return validate(ODD[kind](), **options)


def random_calls(rng: random.Random, count: int) -> list[tuple[tuple[Any, ...], dict[str, Any]]]:
    calls = []
    for _ in range(count):
        args = tuple(rng.choice(VALUES) for _ in range(rng.randint(0, 3)))
        kwargs = {key: rng.choice(VALUES) for key in rng.sample(["y", "tag", "factor", "unit", "b", "x", "zz"], rng.randint(0, 2))}
        calls.append((args, kwargs))
    return calls


def both_tiers(report: Report, rng: random.Random) -> None:
    for kind in ODD:
        for options in ({}, {"coerce": True}, {"convert": False}):
            compiled, never = made(kind, 1, **options), made(kind, NEVER, **options)
            calls = random_calls(rng, 60)
            for args, kwargs in calls[:5]:
                outcome(lambda: compiled(*args, **kwargs))
            report.check(is_compiled(compiled) or not compiled.__globals__["_pv_checker"].ready, f"{kind} {options}: compiled")
            for args, kwargs in calls:
                a, b = outcome(lambda: never(*args, **kwargs)), outcome(lambda: compiled(*args, **kwargs))
                report.check(a == b, f"{kind} {options}: {args!r} {kwargs!r}", f"general: {a}\n        compiled: {b}")


def twice(report: Report, rng: random.Random) -> None:
    for after in (1, NEVER):
        with compile_after(after):
            once = validate(plain)
            double = validate(validate(plain))
            looser_inside = validate(validate(plain, coerce = True))
            stricter_inside = validate(validate(plain, convert = False))
        for args, kwargs in random_calls(rng, 80):
            a, b = outcome(lambda: once(*args, **kwargs)), outcome(lambda: double(*args, **kwargs))
            report.check(a == b, f"validate twice = once (after {after}): {args!r} {kwargs!r}", f"once:  {a}\n        twice: {b}")
            #* The outer wrapper (default options) checks and converts first: what reaches the inner one passes
            #* it, looser or stricter, so the pair answers as one wrapper with the outer's options.
            for name, pair in (("looser", looser_inside), ("stricter", stricter_inside)):
                c = outcome(lambda: pair(*args, **kwargs))
                report.check(a == c, f"validate around a {name} validate = once (after {after}): {args!r} {kwargs!r}",
                             f"once: {a}\n        pair: {c}")


def late_no_type_check(report: Report) -> None:
    rows = []
    for calls_before in (0, 1, 3, 70):
        with compile_after(64):
            f = validate(plain)
        for _ in range(calls_before):
            f(1)
        typing.no_type_check(f)
        checked = outcome(lambda: f("x"))[0][0] == "error"
        rows.append(f"{calls_before} calls before the mark: {'still checked' if checked else 'unchecked'}")
        if calls_before == 0:
            report.check(not checked, "no_type_check before the first call: unchecked (as documented)")
    report.note("no_type_check put on a wrapper later: " + "; ".join(rows))


def main(rounds: int = 5, seed: int = 1) -> Report:
    report = Report("A6 odd callables")
    rng = random.Random(seed)
    for _ in range(rounds):
        report.run("both tiers", lambda: both_tiers(report, rng))
        report.run("twice", lambda: twice(report, rng))
    report.run("late no_type_check", lambda: late_no_type_check(report))
    return report


if __name__ == "__main__":
    parsed = arguments(__doc__.strip().splitlines()[0], rounds = 5)
    main(parsed.rounds, parsed.seed).finish()
