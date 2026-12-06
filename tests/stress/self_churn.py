"""
A4: ``Self`` routing when classes come and go (``_self_routing``: ``checker.family``, ``_OF_CLASS``,
``_HELD_FOR_CLASSES``).

- Thousands of subclasses made, used and dropped: the family holds no entry for a class that is gone, and the
  classes go.
- **Id reuse**: classes made and dropped until a new class has the id of one that was routed before; the new class
  gets a wrapper of its own (``Self`` is the new class, in what passes and in the message).
- A metaclass that refuses attributes, past the real limit of 128 held wrappers: every class is still routed
  correctly, the earliest after their wrappers were let go too.
- ``__slots__`` subclasses, and ``__new__`` returning ``Self`` on a subclass.
(``Base.method(5)`` and class methods on subclasses are held by ``tests/test_enforced.py``.)

    python tests/stress/self_churn.py [--rounds 3]
"""
from __future__ import annotations

from typing import Any, Self
import gc
import weakref

from _common import Report, arguments, compile_after, outcome

from enforced import InvalidDataError, enforce
from enforced._validator import _self_routing


def base_class() -> type:
    """A class whose methods use Self in both ways: alone (one wrapper for all) and inside a union (one per class)."""
    with compile_after(1):
        @enforce(check_return = True)
        class Base:
            __slots__ = ("n",)

            def __init__(self, n: int = 0) -> None:
                self.n = n

            def alone(self, other: Self) -> Self:                     # by_instance
                return other

            def maybe(self, other: Self | None = None) -> Self:      # by_class: a wrapper per class
                return other if other is not None else self

            @classmethod
            def make(cls, n: int) -> Self:
                return cls(n)

            def __new__(cls, n: int = 0) -> Self:
                return super().__new__(cls)
    return Base


def family_of(Base: type) -> dict[int, Any]:
    return vars(Base)["maybe"].__globals__["_pv_checker"].family or {}


def routed_right(report: Report, cls: type, other: type, what: str) -> None:
    """``Self`` is ``cls``: its instances pass, an instance of ``other`` (a sibling) is refused, by ``cls``'s name."""
    one, stranger = cls(1), other(2)
    report.check(one.maybe() is one and one.maybe(one) is one and one.alone(one) is one, f"{what}: its own instances pass")
    report.check(type(cls.make(3)) is cls, f"{what}: make returns the class")
    for bad in (lambda: one.maybe(stranger), lambda: one.alone(stranger)):
        result = outcome(bad)[0]
        #* A class in a union is named without its module (``'Sub0' | 'NoneType'``), alone with it: either is the class.
        named = f"'{cls.__qualname__}'" in result[2] or f"'{cls.__module__}.{cls.__qualname__}'" in result[2]
        report.check(result[0] == "error" and named,
                     f"{what}: a sibling's instance is refused, naming the class", str(result)[:300])


def churn(report: Report, count: int) -> None:
    Base = base_class()
    Other = type("Other", (Base,), {"__slots__": ()})
    refs = []
    for i in range(count):
        Sub = type(f"Sub{i}", (Base,), {"__slots__": ()})
        routed_right(report, Sub, Other, f"subclass {i}") if i % 100 == 0 else Sub(1).maybe(Sub(2))
        refs.append(weakref.ref(Sub))
        del Sub
    for _ in range(3):
        gc.collect()
    alive = sum(ref() is not None for ref in refs)
    report.check(alive == 0, f"{count} subclasses made and dropped: none alive", f"{alive} alive")
    report.check(set(family_of(Base)) <= {id(Other)}, "the family holds only the class still alive",
                 f"{len(family_of(Base))} entries")


def id_reuse(report: Report, tries: int) -> None:
    Base = base_class()
    Other = type("Other", (Base,), {"__slots__": ()})
    routed: set[int] = set()
    reused = 0
    for i in range(tries):
        Sub = type(f"Gen{i}", (Base,), {"__slots__": ()})
        if id(Sub) in routed:
            reused += 1
            routed_right(report, Sub, Other, f"class {i}, with the id of a class routed before")
        else:
            Sub(1).maybe(Sub(2))
        routed.add(id(Sub))
        del Sub
        gc.collect()
        if reused >= 20:
            break
    report.check(reused > 0, "an id was reused at least once (else this proves nothing)", f"after {tries} classes")
    report.note(f"id reuse: {reused} classes had the id of one routed before")


class Closed(type):
    def __setattr__(cls, name: str, value: Any) -> None:
        raise AttributeError("this class takes no attribute")


def held_past_the_limit(report: Report) -> None:
    Base = base_class()
    limit = _self_routing._SELF_CLASSES_MAX
    classes = [Closed(f"Closed{i}", (Base,), {"__slots__": ()}) for i in range(limit * 2 + 10)]
    Other = Closed("Other", (Base,), {"__slots__": ()})
    for cls in classes:
        report.check(_self_routing._OF_CLASS not in vars(cls), "a closed class holds nothing")
        cls(1).maybe(cls(2))
    report.check(len(_self_routing._HELD_FOR_CLASSES) <= limit, f"at most {limit} wrappers held")
    #* The earliest ones' wrappers were let go: routed again, and right.
    for i in (0, 1, limit // 2, limit, len(classes) - 1):
        routed_right(report, classes[i], Other, f"closed class {i} of {len(classes)}")


def main(rounds: int = 3, seed: int = 1, count: int = 3000) -> Report:
    report = Report("A4 Self churn")
    for _ in range(rounds):
        report.run("churn", lambda: churn(report, count))
        report.run("id reuse", lambda: id_reuse(report, count))
        report.run("held past the limit", lambda: held_past_the_limit(report))
    return report


if __name__ == "__main__":
    parsed = arguments(__doc__.strip().splitlines()[0], rounds = 3)
    main(parsed.rounds, parsed.seed).finish()
