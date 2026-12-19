# Limitations

What enforced doesn't check, or checks differently from what you might expect.

- On Python 3.13 a forward reference must be quoted: `def f(x: "Later")`, or `from __future__ import annotations`. 3.13 evaluates an annotation at its `def`, so an unquoted one raises Python's own `NameError` before enforced is called. From 3.14 either form works.
- A name local to a function can't be found through an alias that quotes it (`Alias = Optional["Local"]`, `type Alias = list["Local"]`): quote it in the annotation itself, or define it at module level.
- Items of iterators and generators are never checked, and a value changed in place (`order.tags.append(5)`) isn't either.
- `Callable[[int], str]` accepts any callable: signatures aren't compared.
- A `TypeVar` is checked on its own at each place, never for consistency: `def f(a: T, b: T)` accepts `(1, "x")`, and so does a PEP 695 `def f[T](a: T, b: T)`.
- `check_return` on a generator checks what the call returns (the generator), not what it yields.
- A Protocol must be `@runtime_checkable` to be checked, and `x: int = None` is refused (write `x: int | None = None`).
- Type checkers don't know about conversion: `"a@b.co"` for an `Email` parameter, or `"5m"` for a `Transform`, works at run time but mypy flags it.
- `@enforce` and `Enforced` check an attribute only where the class body annotates it, never a class-level value.
- `@dataclasses.dataclass(frozen=True)` over an `Enforced` class, or above `@enforce`, is refused by `dataclasses` (`Cannot overwrite attribute __setattr__`): pass `check_assignment=False`, or use enforced's `@dataclass`.
- mypy and pyright report a valid call through an instance of a `dispatchmethod` above `@staticmethod`: both take the first parameter for `self`. `plain = dispatchmethod(staticmethod(fn))` is typed correctly.
- pydantic ignores enforced's `Annotated` checks, and refuses its `TypeModel`s in a model.
- mypy (2.4) reads `dataclass_transform` only on a function it can name, and takes no expression as a base class: `@encore.dataclass` builds no `__init__` for it, and `class Model(encore.Enforced)` is an error. pyright reads both. For mypy, a library can write `dataclass` as a function of its own (`@dataclass_transform()` over a function that returns `encore.dataclass(cls, **options)`), and `class Base(Enforced, coerce=True, ...)` for the base.
- A function's first 63 calls are 0.2 to 0.5 µs slower, before its wrapper is compiled.
- When several threads make the first call of a function at the same time, each of them checks its defaults, so a `TypeModel`'s `clean` or a default's conversion can run more than once. The outcome is the same; only a check with side effects would show it. One thread waiting for another could hang, so none does.
