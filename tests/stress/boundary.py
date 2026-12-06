"""
A2: the compile boundary (the call that compiles a wrapper, with the default ``COMPILE_AFTER`` of 64).

- The same wrong call at calls 63, 64 and 65 (and on a wrapper that never compiles) raises the same error,
  for every shape of ``tiers.py``.
- ``on_error = "warn"``: one warning per wrong call on either side of the boundary, for a function, a
  dataclass's construction and its assignment.
- The body raising at call 64: the wrapper is compiled all the same, once, and checks the calls after it.
- An async call cancelled at call 64 while it awaits; many tasks crossing the boundary at once.
- Recursion that crosses the boundary while the outer call still runs on the bootstrap code.

    python tests/stress/boundary.py [--rounds 3]
"""
from __future__ import annotations

from typing import Any
import asyncio
import warnings

from _common import NEVER, Report, arguments, compile_after, is_compiled, outcome, strip_colours
import tiers

from enforced import InvalidDataError, InvalidDataWarning, dataclass, validate

AFTER = 64


def same_error_across(report: Report) -> None:
    for shape, source in tiers.SHAPES:
        for options in ({}, {"coerce": True}, {"deep": True}, {"on_error": "warn"}):
            good_args, good_kwargs = tiers.GOOD[shape]
            bad_args, bad_kwargs = good_args + ("one too many",) * 9, dict(good_kwargs, unknown = 1)
            wrong = [((), {}), (bad_args, good_kwargs), (good_args, bad_kwargs)]
            wrong += [(good_args[:i] + ("x",) + good_args[i + 1:], good_kwargs) for i in range(len(good_args))]
            wrong += [(good_args, dict(good_kwargs, **{key: "x"})) for key in good_kwargs]
            for args, kwargs in wrong:
                def one() -> None:
                    made, never = tiers.build(source, options, AFTER), tiers.build(source, options, NEVER)
                    for _ in range(AFTER - 2):                      # 62 good calls
                        outcome(lambda: tiers.callable_of(made)(*good_args, **good_kwargs))   # counts, whatever it gives
                    seen = []
                    for call in (63, 64, 65):
                        seen.append(outcome(lambda: tiers.callable_of(made)(*args, **kwargs)))
                        wrapper = tiers.wrapper_of(made)
                        ready = wrapper.__globals__["_pv_checker"].ready      # a refused default: nothing to compile
                        report.check(is_compiled(wrapper) == (call >= AFTER and ready),
                                     f"{shape} {options}: compiled at call {AFTER} once ready (call {call})")
                    expected = outcome(lambda: tiers.callable_of(never)(*args, **kwargs))
                    report.check(seen == [expected] * 3, f"{shape} {options}: one wrong call at 63, 64, 65: {args!r} {kwargs!r}",
                                 "\n        ".join(map(str, [expected, *seen])))
                report.run(f"{shape} {options} {args!r} {kwargs!r}", one)


def warnings_per_call(report: Report) -> None:
    with compile_after(AFTER):
        @validate(on_error = "warn")
        def f(x: int, y: float = 0) -> Any:
            return x

        @dataclass(on_error = "warn")
        class D:
            x: int
            y: float = 0

        @dataclass(on_error = "warn", slots = True)
        class S:
            x: int

    def count(call: Any) -> int:
        with warnings.catch_warnings(record = True) as caught:
            warnings.simplefilter("always")
            call()
        return sum(issubclass(w.category, InvalidDataWarning) for w in caught)

    for n in range(1, 2 * AFTER + 3):
        report.check(count(lambda: f("a")) == 1, f"function: one warning at call {n}")
        report.check(count(lambda: D("a")) == 1, f"dataclass construction: one warning at {n}")
        report.check(count(lambda: S("a")) == 1, f"slots dataclass construction: one warning at {n}")
        d = D(1)
        report.check(count(lambda: setattr(d, "x", "a")) == 1, f"dataclass assignment: one warning at {n}")
    report.check(is_compiled(f), "the warning function is compiled")


def body_raises_at_the_boundary(report: Report) -> None:
    with compile_after(AFTER):
        @validate
        def f(x: int, fail: bool = False) -> int:
            if fail:
                raise ValueError("the body failed")
            return x

    for _ in range(AFTER - 1):
        f(1)
    try:
        f(1, True)
        report.check(False, "the body's error at call 64 propagates")
    except ValueError:
        report.check(True, "the body's error at call 64 propagates")
    report.check(is_compiled(f), "compiled although call 64 raised")
    code = f.__code__
    for _ in range(200):
        f(2)
    report.check(f.__code__ is code, "installed once: the code is the same 200 calls later")
    report.check(outcome(lambda: f("x"))[0][0] == "error", "checked after the boundary")
    report.check(f(3) == 3, "valid after the boundary")


def async_cancelled_at_the_boundary(report: Report) -> None:
    with compile_after(AFTER):
        @validate
        async def slow(x: int, wait: float = 0) -> int:
            await asyncio.sleep(wait)
            return x

    async def scenario() -> None:
        for _ in range(AFTER - 1):
            await slow(1)
        task = asyncio.ensure_future(slow(1, 10))
        await asyncio.sleep(0.01)                                   # it is waiting inside the body
        task.cancel()
        try:
            await task
            report.check(False, "the cancelled call at 64 is cancelled")
        except asyncio.CancelledError:
            report.check(True, "the cancelled call at 64 is cancelled")
        report.check(is_compiled(slow), "compiled although call 64 was cancelled")
        report.check(await slow(5) == 5, "valid after the cancel")
        try:
            await slow("x")
            report.check(False, "checked after the cancel")
        except InvalidDataError:
            report.check(True, "checked after the cancel")

    asyncio.run(scenario())

    with compile_after(AFTER):
        @validate
        async def many(x: int) -> int:
            await asyncio.sleep(0.001)
            return x

    async def crowd() -> None:
        #* 200 calls at once: all of them start on the bootstrap code; the 64th to finish compiles.
        results = await asyncio.gather(*(many(i) for i in range(200)), *(many("x") for _ in range(20)), return_exceptions = True)
        good, bad = results[:200], results[200:]
        report.check(good == list(range(200)), "200 tasks across the boundary: every result right")
        report.check(all(isinstance(e, InvalidDataError) for e in bad), "20 wrong tasks across the boundary: each refused")
        report.check(is_compiled(many), "compiled after the crowd")

    asyncio.run(crowd())


def recursion_across(report: Report) -> None:
    with compile_after(AFTER):
        @validate
        def down(n: int, wrong_at: int = -1) -> int:
            if n == 0:
                return 0
            return 1 + down("x" if n == wrong_at else n - 1, wrong_at)

        @validate
        def walk(n: int) -> Any:
            yield n
            if n:
                yield from walk(n - 1)

    report.check(down(150) == 150, "recursion 150 deep: compiled at depth 64 while the outer calls run the bootstrap")
    report.check(is_compiled(down), "compiled by the inner call")
    try:
        down(150, wrong_at = 20)
        report.check(False, "a wrong value deep inside is refused")
    except InvalidDataError as error:
        report.check("For parameter n of <Function down>" in strip_colours(str(error)), "a wrong value deep inside is refused", str(error))
    report.check(list(walk(100)) == list(range(100, -1, -1)), "a recursive generator across the boundary")
    report.check(is_compiled(walk), "the generator is compiled")


def main(rounds: int = 3, seed: int = 1) -> Report:
    report = Report("A2 boundary")
    for _ in range(rounds):
        report.run("same error across", lambda: same_error_across(report))
        report.run("warnings per call", lambda: warnings_per_call(report))
        report.run("body raises", lambda: body_raises_at_the_boundary(report))
        report.run("async cancelled", lambda: async_cancelled_at_the_boundary(report))
        report.run("recursion", lambda: recursion_across(report))
    return report


if __name__ == "__main__":
    parsed = arguments(__doc__.strip().splitlines()[0], rounds = 3)
    main(parsed.rounds, parsed.seed).finish()
