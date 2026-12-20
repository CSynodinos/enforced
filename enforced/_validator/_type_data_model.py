"""TypeModel[T]: a single validated value that *is* a T (an ``Email`` is a ``str``)."""
from typing import TYPE_CHECKING, Annotated, Any, Callable, ClassVar, Generic, Self, TypeVar, cast
from abc import ABCMeta
from ._type_conversion import FAILED        # the same sentinel the converters use

#* Base types a model can extend: immutable and subclassable (so the value can *be* a T).
def _allowed_bases() -> tuple[type, ...]:
    """The base types a model may have. ``decimal`` and ``fractions`` are imported here, at the first
    ``TypeModel[...]``, not with enforced (1.3 ms with ``numbers``; 0.5.2)."""
    from decimal import Decimal
    from fractions import Fraction
    return (str, int, float, complex, bytes, Decimal, Fraction)


def _base_slots(base: type) -> frozenset[str]:
    return frozenset(n for k in base.__mro__ for n in getattr(k, "__slots__", ()) if isinstance(n, str))


T = TypeVar("T")


class ModelMeta(type):
    """
    Metaclass of every TypeModel class. It does one thing: a model class that says nothing about
    ``__slots__`` gets ``__slots__ = ()``, so its instances carry no ``__dict__`` and are as small
    as a subclass of the base type can be (a ``Port`` is 44 bytes, 60 with a dictionary that
    nothing could use: instances are immutable). A class that wants one back, for a
    ``functools.cached_property`` say, writes ``__slots__ = ("__dict__",)``.

    Slots are fixed when the class statement runs, and only a metaclass can step in there. The
    price is that ``isinstance(x, Model)`` takes a slower route in Python when ``x`` is no instance
    of exactly ``Model``. The checker keeps that off the valid-call path: in a union it tests the
    ordinary classes first (see ``_type_spec``), so ``None`` for ``Email | None`` never gets there.
    """

    def __new__(mcls, name: str, bases: tuple[type, ...], namespace: dict[str, Any], **kwargs: Any) -> Any:
        namespace.setdefault("__slots__", ())
        return super().__new__(mcls, name, bases, namespace, **kwargs)


def _value_text(base: type) -> Callable[[Any], str]:
    """
    ``__str__`` for a model of ``base``: the value's own text, where the model's ``repr`` is ``TypeModel``'s. A model
    that writes a ``__repr__`` of its own (to mask or reword the value) is shown by it, as ``object.__str__`` did.
    """
    text = cast(Callable[[Any], str], base.__repr__)  # the base's own, unbound: ``int.__repr__(value)``

    def __str__(self: Any) -> str:
        return text(self) if type(self).__repr__ is _TypeModel.__repr__ else repr(self)
    return __str__


class _AbstractModelMeta(ModelMeta, ABCMeta):
    """For a base type that has a metaclass of its own (``Fraction`` is registered as a number through ABCMeta)."""


class _TypeModel(Generic[T], metaclass = ModelMeta):
    """
    Subclass ``TypeModel[T]`` and define ``clean``:

        class Email(TypeModel[str]):
            @classmethod
            def clean(cls, raw: str) -> str: ...   # return the normalised value, or raise ValueError(reason)

    ``Email("a@b.com")`` cleans, then builds an ``Email``, which is a real ``str``.

    A static type checker is told the same (see ``TypeModel`` below the class): an ``Email`` is a
    ``str`` to mypy and pyright, with the methods and properties the class adds.
    A checker can't know that: it sees a generic class, which is what ``Generic[T]`` is here for
    (without it mypy refuses ``TypeModel[str]`` altogether), and learns from the second base that an
    ``Email`` is a ``str``.

    Instances carry no ``__dict__``: a model class gets ``__slots__ = ()`` unless it declares
    slots itself (see ``ModelMeta``).
    """
    __slots__ = ()

    __base_type__: ClassVar[type]                      # T, set by TypeModel[T]
    auto_construct: ClassVar[bool] = True              # enforced builds it from a raw T under convert=True
    _BASES: ClassVar[dict[type, type]] = {}

    # ── TypeModel[T] -> a real base class that subclasses T ────────────────────
    def __class_getitem__(cls, base: type) -> type:
        if cls is not _TypeModel:
            raise TypeError(f"{cls.__name__} is already parameterised")
        allowed = _allowed_bases()
        if not isinstance(base, type) or not issubclass(base, allowed) or base is bool:
            raise TypeError(f"TypeModel[{getattr(base, '__name__', base)}]: the base type must be one of "
                            + ", ".join(t.__name__ for t in allowed))
        made = cls._BASES.get(base)
        if made is None:
            meta = ModelMeta if type(base) is type else _AbstractModelMeta
            namespace: dict[str, Any] = {"__slots__": (), "__base_type__": base, "__module__": __name__}
            #* `int`, `float` and `complex` have no `__str__` of their own: `object.__str__` calls `__repr__`, which
            #* is the model's (`Port(80)`), so `str(port)` and an f-string printed that (0.4.0). Their `__repr__`
            #* is the value's text. A base with its own `__str__` (`str`, `bytes`, `Decimal`, `Fraction`) keeps it.
            if base.__str__ is object.__str__:
                namespace["__str__"] = _value_text(base)
            made = cls._BASES[base] = meta(f"TypeModel[{base.__name__}]", (_TypeModel, base), namespace)
        return made

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if not hasattr(cls, "__base_type__"):
            raise TypeError(f"{cls.__name__} must subclass TypeModel[T], e.g. TypeModel[str]")
        if "__new__" in vars(cls) or "__init__" in vars(cls):
            raise TypeError(f"{cls.__name__}: put the checks in the clean classmethod, not __new__/__init__")

    # ── construction = validation ─────────────────────────────────────────────
    def __new__(cls, raw: Any) -> Self:
        base = cls.__base_type__
        if type(raw) is not base:                       # a plain T (the common case) skips these tests
            if isinstance(raw, cls):
                return raw                              # already validated; values are immutable
            article = "an" if base.__name__[:1] in "aeiou" else "a"
            if base is int and isinstance(raw, bool):
                #* True is an int to Python (``True == 1``). Said in so many words: "expects an int,
                #* got bool" reads like a mistake of the checker's to someone who knows that.
                raise TypeError(f"{cls.__name__} expects an int, got the bool {raw!r}: True and False are not taken "
                                f"for 1 and 0 (write {cls.__name__}({int(raw)}) if the number is meant)")
            if not isinstance(raw, base):
                raise TypeError(f"{cls.__name__} expects {article} {base.__name__}, got {type(raw).__name__}")
            raw = base(raw)                             # a plain T, so clean never sees a subclass
        value = cls.clean(raw)
        if type(value) is not base and not isinstance(value, base):
            raise TypeError(f"{cls.__name__}.clean must return a {base.__name__}")
        return base.__new__(cls, value)                 # type: ignore[arg-type, return-value]

    @classmethod
    def clean(cls, raw: Any) -> Any:
        """Override: return the (normalised) value, or raise ValueError with a reason."""
        return raw

    # ── the hook enforced calls: value -> model instance | FAILED (+ the reason) ───
    @classmethod
    def __enforced_convert__(cls, value: Any) -> "tuple[Any, str | None]":
        if isinstance(value, cls):
            return value, None
        if not isinstance(value, cls.__base_type__) or isinstance(value, bool):
            return FAILED, None                         # wrong type entirely: the usual type error
        try:
            return cls(value), None
        except ValueError as e:
            return FAILED, str(e)                       # the reason shown in the error message

    # ── plain-value behaviour ─────────────────────────────────────────────────
    def __setattr__(self, name: str, value: Any) -> None:
        #* Only the base type's own slots may be filled, once, while it builds itself (Fraction does this).
        if name in _base_slots(type(self).__base_type__) and not hasattr(self, name):
            return object.__setattr__(self, name, value)
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.__base_type__.__repr__(self)})"   # type: ignore[call-arg]

    #* A copy of an immutable value is the value. (Fraction has a __copy__ of its own that calls
    #* the class with two arguments, which a model's constructor doesn't take.)
    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, memo: Any) -> Self:
        return self

    def __reduce__(self) -> tuple[Any, ...]:
        return (type(self), (self.__base_type__(self),))  # pickle/copy re-validate through the constructor


#* What ``TypeModel`` is. When the program runs: the class above, under its public name. For a
#* static type checker: an alias that stands for its argument, so ``class Email(TypeModel[str])`` is
#* read as ``class Email(str)``, which is what the class is. The type system has no way to say "a
#* class that inherits from its own parameter", and without the alias a checker reads a model written
#* this way as a class without any of ``str``'s methods. The price: a checker sees the base
#* type twice in ``class Email(TypeModel[str], str)``, the spelling that was needed before, and
#* reports a duplicate base class. It still runs.
_TypeModel.__name__ = _TypeModel.__qualname__ = "TypeModel" # rename for public API
if TYPE_CHECKING:
    TypeModel = Annotated[T, "enforced.TypeModel"]
else:
    TypeModel = _TypeModel
