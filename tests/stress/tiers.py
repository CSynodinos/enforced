"""
A1: the compiled wrapper and the general path do the same, call for call.

A corpus of signature shapes (positional-only, keyword-only, ``*args``, ``**kwargs``, ``*tuple[...]``,
``Unpack[TypedDict]``, defaults that convert, deep collections, ``Annotated`` checks, unions, ``Any``,
bool against int, datetime against date, async functions, generators, methods, class methods,
``-> Self``, ``check_return``), each made twice: once compiled at its first call, once never compiled.
Both are called with the same random calls, wrong counts, duplicates and unknown keywords included,
under seven option sets; the result, the error (text, ``errors()``, ``json()``) and the warnings must be
equal. The fuzz covers the annotations (``tests/fuzz.py --dump --compile-after``); this covers the shapes.

    python tests/stress/tiers.py [--rounds 20] [--seed 1]
"""
from __future__ import annotations

from typing import Any
import inspect
import random

from _common import NEVER, Report, arguments, compile_after, is_compiled, outcome

import enforced
from enforced import validate

#* The names a shape's source may use.
PRELUDE = '''
from typing import Annotated, Any, Literal, NotRequired, Required, Self, TypedDict, Unpack
from datetime import date, datetime
from enforced.data_types import Port

def positive(v): return v > 0

def short(v):
    if len(v) > 3:
        raise ValueError("longer than 3")
    return True

class Opts(TypedDict, total = False):
    level: Required[int]
    name: str
'''

#* (name, source): each defines `target`, the callable to check (a function, or a class whose method `go` is called).
SHAPES: list[tuple[str, str]] = [
    ("positional only", "def target(a: int, b: float = 1, /): return (a, b)"),
    ("keyword only", "def target(*, a: int, b: str = 'x', c: bool = False): return (a, b, c)"),
    ("all kinds", "def target(a: int, /, b: float, *, c: str = 'c', d: int = 0): return (a, b, c, d)"),
    ("var positional", "def target(a: int, *args: str): return (a, args)"),
    ("var keyword", "def target(a: int = 0, **kw: float): return (a, kw)"),
    ("everything", "def target(a: int, /, b: str = 'b', *args: float, c: bool = False, **kw: int): return (a, b, args, c, kw)"),
    ("unpacked tuple", "def target(*args: *tuple[int, str]): return args"),
    ("unpacked typed dict", "def target(a: int = 0, **kw: Unpack[Opts]): return (a, kw)"),
    ("converted defaults", "def target(x: float = 0, n: int = '5', when: date = '2026-01-02'): return (x, n, when)"),
    ("collections", "def target(xs: list[int], m: dict[str, float] | None = None, t: tuple[int, ...] = ()): return (xs, m, t)"),
    ("annotated checks", "def target(a: Annotated[int, positive], s: Annotated[str, short] = 'ab'): return (a, s)"),
    ("unions and any", "def target(a: int | str | None, b: Any = None, c: float | list[int] = 0.0): return (a, b, c)"),
    ("bool and int", "def target(a: int, b: bool = False, c: int | bool = 0): return (a, b, c)"),
    ("dates", "def target(d: date, t: datetime | None = None): return (d, t)"),
    ("literal and type", "def target(m: Literal['r', 'w'], k: type[int] = int, p: Port = 80): return (m, k, p)"),
    ("many", "def target(a: int, b: int, c: int, d: float, e: str, f: bool = False, g: int = 0): return (a, b, c, d, e, f, g)"),
    ("return checked", "def target(a: int | str, b: float = 1) -> int: return a"),
    ("async", "async def target(a: int, b: float = 1, *, c: str = 'c') -> float: return a * b"),
    ("generator", "def target(n: int, step: float = 1):\n    for i in range(min(n, 3)): yield i * step"),
    ("method", '''
class target:
    def __init__(self, n: int = 0) -> None: self.n = n
    def go(self, other: Self | None = None, k: int = 1) -> Self: return other if other is not None else self
    def __repr__(self): return f"target({self.n})"
'''),
    ("class method", '''
class target:
    def __init__(self, n: int = 0) -> None: self.n = n
    @classmethod
    def go(cls, n: int, *, scale: float = 1) -> Self: return cls(int(n * scale))
    def __repr__(self): return f"target({self.n})"
'''),
]

#* A call each shape takes (under the default options), to vary one argument at a time.
GOOD: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {
    "positional only": ((1, 2.5), {}), "keyword only": ((), {"a": 1, "b": "y"}), "all kinds": ((1, 2.0), {"c": "z"}),
    "var positional": ((1, "a", "b"), {}), "var keyword": ((1,), {"x": 1.5, "y": 2}), "everything": ((1, "b", 1.0), {"c": True, "z": 3}),
    "unpacked tuple": ((1, "a"), {}), "unpacked typed dict": ((1,), {"level": 2, "name": "n"}),
    "converted defaults": ((1.5,), {}), "collections": (([1, 2],), {"m": {"a": 1.0}, "t": (1,)}), "annotated checks": ((3, "abc"), {}),
    "unions and any": (("s",), {"b": [1], "c": [2]}), "bool and int": ((1, True, False), {}), "dates": (("2026-01-01",), {}),
    "literal and type": (("r",), {"k": bool, "p": 443}), "many": ((1, 2, 3, 4.5, "e"), {"g": 7}), "return checked": ((1,), {}),
    "async": ((2, 1.5), {"c": "d"}), "generator": ((3,), {"step": 0.5}), "method": ((), {"k": 2}), "class method": ((2,), {"scale": 2.0}),
}


OPTIONS: list[dict[str, Any]] = [{}, {"coerce": True}, {"deep": True}, {"convert": False}, {"allow_subclass": False},
                                 {"check_return": True, "coerce": True}, {"on_error": "warn", "deep": True}]

#* What the calls are made of: right types, near misses, and values that convert under one option or another.
VALUES: list[Any] = [0, 1, -2, 3, True, False, 2.5, 4.0, "7", "x", "", "abcd", "r", "2026-05-01", None, [1, "2"], [3],
                     (1, "a"), (), {"a": 1}, {"a": "b"}, b"x", int, str]


def build(source: str, options: dict[str, Any], after: int) -> Any:
    """The shape's ``target`` made anew and checked under ``options``, compiled after ``after`` calls."""
    namespace: dict[str, Any] = {}
    exec(PRELUDE + source, namespace)
    target = namespace["target"]
    with compile_after(after):
        if isinstance(target, type):
            return enforced.enforce(**options)(target)
        return validate(**options)(target)


def callable_of(made: Any) -> Any:
    """What a call goes to: the function, or ``go`` of a fresh instance (a class method through the class)."""
    if not isinstance(made, type):
        return made
    if isinstance(vars(made)["go"], classmethod):
        return made.go
    return made(1).go


def wrapper_of(made: Any) -> Any:
    """The wrapper itself (whose code is swapped when it is compiled)."""
    if not isinstance(made, type):
        return made
    go = vars(made)["go"]
    return go.__func__ if isinstance(go, classmethod) else go


def random_call(rng: random.Random, names: list[str], shape: str) -> tuple[tuple[Any, ...], dict[str, Any]]:
    """A third random (most don't bind), a third the shape's good call, a third that call with one argument changed."""
    kind = rng.randrange(3)
    if kind == 0:
        args = tuple(rng.choice(VALUES) for _ in range(rng.randint(0, len(names) + 1)))
        pool = names + ["unknown", "level", "name", "kw"]
        return args, {name: rng.choice(VALUES) for name in rng.sample(pool, rng.randint(0, min(3, len(pool))))}
    args, kwargs = GOOD[shape]
    args, kwargs = list(args), dict(kwargs)
    if kind == 2:
        where = rng.randrange(len(args) + len(kwargs) + 1)
        if where < len(args):
            args[where] = rng.choice(VALUES)
        elif where < len(args) + len(kwargs):
            kwargs[list(kwargs)[where - len(args)]] = rng.choice(VALUES)
        else:
            kwargs[rng.choice(names + ["unknown"])] = rng.choice(VALUES)        # one more: a duplicate or an extra
    return tuple(args), kwargs


def parameter_names(source: str) -> list[str]:
    namespace: dict[str, Any] = {}
    exec(PRELUDE + source, namespace)
    target = namespace["target"]
    fn = target.go if isinstance(target, type) else target
    return [name for name in inspect.signature(fn).parameters if name not in ("self", "cls")]


def main(rounds: int = 20, seed: int = 1, calls: int = 30) -> Report:
    report = Report("A1 tiers")
    rng = random.Random(seed)
    names = {name: parameter_names(source) for name, source in SHAPES}
    for round_ in range(rounds):
        for shape, source in SHAPES:
            for options in OPTIONS:
                def one() -> None:
                    general, compiled = build(source, options, NEVER), build(source, options, 1)
                    plan = [random_call(rng, names[shape], shape) for _ in range(calls)]
                    #* The first call of the compiled one runs on the general path and compiles it (when
                    #* the checker is ready: a call that can't even be prepared leaves it to the next).
                    for args, kwargs in plan:
                        outcome(lambda: callable_of(compiled)(*args, **kwargs))
                        if is_compiled(wrapper_of(compiled)):
                            break
                    #* A default the options refuse keeps the checker from being ready: nothing to compile.
                    ready = wrapper_of(compiled).__globals__["_pv_checker"].ready
                    report.check(is_compiled(wrapper_of(compiled)) == ready, f"{shape} {options}: compiled once ready")
                    report.check(not is_compiled(wrapper_of(general)), f"{shape} {options}: general stays general")
                    for args, kwargs in plan:
                        a = outcome(lambda: callable_of(general)(*args, **kwargs))
                        b = outcome(lambda: callable_of(compiled)(*args, **kwargs))
                        report.check(a == b, f"{shape} {options} round {round_}: {args!r} {kwargs!r}",
                                     f"general:  {a}\n        compiled: {b}")
                report.run(f"{shape} {options}", one)
    return report


if __name__ == "__main__":
    parsed = arguments(__doc__.strip().splitlines()[0], rounds = 20)
    main(parsed.rounds, parsed.seed).finish()
