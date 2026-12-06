"""
A5: the code cache (``_codegen._CODE_CACHE``, at most 2048 entries, the oldest evicted first) under pressure.

- More than 2048 distinct signature shapes, each compiled; the cache stays at its limit; the earliest
  functions, whose code has long left the cache, still check every call as they did; a new function of an
  evicted shape compiles again.
- One shape, many types, interleaved: functions that share one code object keep their own checks
  (``_pv_type_<n>`` and ``_pv_predicate_<n>`` live in each wrapper's namespace), call for call against a
  wrapper that never compiles.

    python tests/stress/code_cache.py [--rounds 1]
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
import random

from _common import NEVER, Report, arguments, compile_after, is_compiled, outcome

from enforced import validate
from enforced._validator import _codegen


def shape_source(index: int) -> tuple[str, int]:
    """A function of its own shape for each index (below 3720), and how many positional arguments it takes."""
    first = ("int", "str")[index % 2]
    rest = index // 2
    positional, rest = 1 + rest % 30, rest // 30
    keyword, defaulted = rest % 31, rest // 31 % 2
    params = [f"p0: {first}"] + [f"p{i}: int" for i in range(1, positional)]
    if defaulted:
        params[-1] += " = 0" if positional > 1 else ""
    if keyword:
        params += ["*"] + [f"k{i}: float = 0.0" for i in range(keyword)]
    return f"def f({', '.join(params)}): return p0", positional


def make(source: str, after: int, namespace: dict[str, Any] | None = None) -> Any:
    scope: dict[str, Any] = dict(namespace or {})
    exec(source, scope)
    with compile_after(after):
        return validate(scope["f"])


def past_the_limit(report: Report, count: int) -> None:
    limit = _codegen._CODE_CACHE_MAX
    made = []
    for index in range(count):
        source, positional = shape_source(index)
        f = make(source, 1)
        good = ("a" if index % 2 else 1,) + (1,) * (positional - 1)
        f(*good)                                                # compiles at the first call
        made.append((index, source, f, good))
    sources = {f.__enforced_source__ for _, _, f, _ in made}
    report.check(len(sources) > limit, f"more distinct sources than the cache holds ({len(sources)})", f"got {len(sources)}")
    report.check(len(_codegen._CODE_CACHE) <= limit, f"the cache holds at most {limit}", f"holds {len(_codegen._CODE_CACHE)}")
    report.check(made[0][2].__enforced_source__ not in _codegen._CODE_CACHE, "the earliest shape was evicted")
    #* The earliest ones, evicted long ago, against a function of the same shape that never compiles.
    for index, source, f, good in made[:200] + made[-50:]:
        never = make(source, NEVER)
        bad = (None,) + good[1:]
        for call in (good, bad, good[:-1] + ("x",), (), good + (5,) * 40):
            report.check(outcome(lambda: f(*call)) == outcome(lambda: never(*call)), f"shape {index}, call {call!r:.60}")
    #* A new function of an evicted shape: compiled again, and cached again.
    index, source, _, good = made[0]
    again = make(source, 1)
    again(*good)
    report.check(is_compiled(again) and again.__enforced_source__ in _codegen._CODE_CACHE, "an evicted shape compiles again")
    report.check(len(_codegen._CODE_CACHE) <= limit, "and the cache is still at its limit")


class Money(Decimal):
    pass


#* One shape (a positional parameter tested with isinstance), many classes: one code object for all.
TYPES: list[Any] = [str, bytes, float, complex, list, dict, tuple, set, frozenset, date, Decimal, Money, type, range,
                    bytearray, memoryview, slice, Exception, ValueError, random.Random]
VALUES: list[Any] = ["s", b"b", 1.5, 2j, [1], {"a": 1}, (1,), {1}, frozenset(), date(2026, 1, 1), Decimal(1),
                     Money(2), int, range(3), bytearray(b"x"), memoryview(b"x"), slice(1), Exception(), ValueError(),
                     random.Random(), 1, None, True]


def one_shape_many_types(report: Report, rng: random.Random) -> None:
    namespace = {f"T{i}": t for i, t in enumerate(TYPES)}
    made = [(make(f"def f(x: T{i}, y: int = 0): return x", 1, namespace), make(f"def f(x: T{i}, y: int = 0): return x",
             NEVER, namespace)) for i in range(len(TYPES))]
    for i, (f, _) in enumerate(made):
        outcome(lambda: f(VALUES[i]))                       # the first call compiles, whatever it gives
    codes = {f.__code__ for f, _ in made if is_compiled(f)}
    report.check(len(codes) < len(made), "functions of one shape share code objects", f"{len(codes)} codes for {len(made)}")
    for _ in range(3000):
        f, never = rng.choice(made)
        value = rng.choice(VALUES)
        report.check(outcome(lambda: f(value)) == outcome(lambda: never(value)),
                     f"{f.__annotations__['x']!r} given {value!r}")


def main(rounds: int = 1, seed: int = 1, count: int = 2300) -> Report:
    report = Report("A5 code cache")
    rng = random.Random(seed)
    for _ in range(rounds):
        report.run("past the limit", lambda: past_the_limit(report, count))
        report.run("one shape, many types", lambda: one_shape_many_types(report, rng))
    return report


if __name__ == "__main__":
    parsed = arguments(__doc__.strip().splitlines()[0], rounds = 1)
    main(parsed.rounds, parsed.seed).finish()
