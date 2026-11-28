"""
A3: a function changed after it was decorated. **Observed, not judged**: what is intended is the owner's call, so
the script prints what each change does at each moment (before the first call, after it, after compiling) and
fails only on a crash: an exception that is neither the function's result nor an ``InvalidDataError``.

- ``__defaults__`` and ``__kwdefaults__`` of the decorated function replaced (with a valid and with a wrong value);
- ``__annotations__`` of the decorated function replaced;
- a default the first call converted (the wrapper calls a copy that has it), replaced afterwards;
- a ``__signature__`` that differs from the code, set before decorating: both tiers compared, call for call.

    python tests/stress/mutation.py
"""
from __future__ import annotations

from typing import Any
import inspect

from _common import NEVER, Report, arguments, compile_after, is_compiled, outcome

from enforced import validate

AFTER = 5
MOMENTS = {"before the first call": 0, "after the first call": 1, "after compiling": AFTER + 1}


def fresh() -> Any:
    def target(x: int = 1, *, y: float = 2.0) -> tuple:
        return (x, y)
    return target


def defaults_wrong(fn: Any) -> None:
    fn.__defaults__ = ("wrong",)


def defaults_right(fn: Any) -> None:
    fn.__defaults__ = (7,)


def kwdefaults_wrong(fn: Any) -> None:
    fn.__kwdefaults__ = {"y": "wrong"}


def kwdefaults_converted(fn: Any) -> None:
    fn.__kwdefaults__ = {"y": 3}                                    # an int for a float: converted, if checked


def annotations_str(fn: Any) -> None:
    fn.__annotations__ = {"x": str, "y": float, "return": tuple}


CHANGES = {"__defaults__ = ('wrong',)": defaults_wrong, "__defaults__ = (7,)": defaults_right,
           "__kwdefaults__ = {'y': 'wrong'}": kwdefaults_wrong, "__kwdefaults__ = {'y': 3}": kwdefaults_converted,
           "__annotations__: x becomes str": annotations_str}


def short(result: tuple[Any, ...]) -> str:
    done = result[0]
    if done[0] == "ok":
        return f"returns {done[2]}"
    return f"{done[0]} {done[1]}: " + done[2].splitlines()[-1].strip()[:90]


def changes(report: Report) -> list[str]:
    lines = []
    for change, apply in CHANGES.items():
        for moment, calls in MOMENTS.items():
            original = fresh()
            with compile_after(AFTER):
                f = validate(original)
            for _ in range(calls):
                f(1)
            apply(original)
            #* The wrapper copies __dict__ but not the defaults: a change to the wrapper's own does nothing.
            seen = [outcome(lambda: f()), outcome(lambda: f("text")), outcome(lambda: f(2))]
            for result in seen:
                report.check(result[0][0] in ("ok", "error"), f"{change} {moment}: no crash", str(result))
            lines.append(f"{change:<34} {moment:<22} f(): {short(seen[0]):<60} f('text'): {short(seen[1])}"
                         f"{'  [compiled]' if is_compiled(f) else ''}")
    return lines


def converted_then_changed(report: Report) -> list[str]:
    """A default that the first call converted (the wrapper then calls a copy that has it), changed afterwards."""
    lines = []
    for moment, calls in MOMENTS.items():
        def target(x: float = 1) -> float:
            return x
        with compile_after(AFTER):
            f = validate(target)
        for _ in range(calls):
            f(2.0)
        target.__defaults__ = ("wrong",)
        seen = outcome(lambda: f())
        report.check(seen[0][0] in ("ok", "error"), f"a converted default changed {moment}: no crash")
        lines.append(f"{'x: float = 1, then __defaults__ = (wrong,)':<34} {moment:<22} f(): {short(seen)}")
    return lines


def signature_override(report: Report) -> list[str]:
    def code(a, b = 0):
        return (a, b)
    code.__annotations__ = {"a": int, "b": int}

    lines = []
    for after in (1, NEVER):
        target = lambda a, b = 0: (a, b)                            # noqa: E731
        target.__signature__ = inspect.Signature([                  # type: ignore[attr-defined]
            inspect.Parameter("a", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation = int),
            inspect.Parameter("c", inspect.Parameter.KEYWORD_ONLY, default = 1, annotation = float)])
        with compile_after(after):
            f = validate(target)
        results = [outcome(lambda: f(1)), outcome(lambda: f(1)), outcome(lambda: f(1, c = 2)), outcome(lambda: f(1, 2)),
                   outcome(lambda: f("x"))]
        lines.append(f"__signature__ (a, *, c) on code (a, b=0), {'compiled' if after == 1 else 'general'}: "
                     + "; ".join(short(r) for r in results))
        for result in results:
            report.check(result[0][0] in ("ok", "error", "raised"), "a __signature__: no crash")
        yield_results = [r[0][:3] for r in results]
        lines.append(repr(yield_results))
    report.check(lines[1] == lines[3], "a __signature__: both tiers answer alike", f"{lines[1]}\n        {lines[3]}")
    return lines


def main(rounds: int = 1, seed: int = 1) -> Report:
    report = Report("A3 mutation (observed)")
    lines: list[str] = []
    report.run("changes", lambda: lines.extend(changes(report)))
    report.run("converted", lambda: lines.extend(converted_then_changed(report)))
    report.run("signature", lambda: lines.extend(signature_override(report)))
    print("\n".join(lines))
    return report


if __name__ == "__main__":
    parsed = arguments(__doc__.strip().splitlines()[0], rounds = 1)
    main(parsed.rounds, parsed.seed).finish()
