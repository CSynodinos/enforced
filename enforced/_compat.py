"""
What differs between Python 3.13 and the versions after it, in one place: the rest of the package
never asks ``sys.version_info``. Every branch reads the same way: 3.13 is the bridge, and whatever
comes after 3.13 follows 3.14's rules (the owner's decision, 2026-11-03).

Imports nothing from the package: any module may use it.
"""
from types import UnionType
from typing import Annotated, Any, Callable, Optional, Union
import typing
import dataclasses
import re
import sys

__all__ = [
    "Format", "PUBLIC_MODULES", "ReadOnly", "TypeIs", "UNION_TYPES", "is_protocol",
    "annotated_of", "annotation_text",
    "class_repr", "get_annotations",
    "standard_make_dataclass", "union_of"
    ]

class _Absent:
    """A name Python 3.12 doesn't have: nothing a user can write matches it (``x == _Absent()`` is never true)."""
    __slots__ = ("name",)

    def __init__(self, name: str) -> None:
        self.name = name

    def __repr__(self) -> str:
        return f"<{self.name}: Python 3.13 and later>"


#* Names the package reads from ``typing``, which 3.12 lacks. On 3.12 a user can't write ``ReadOnly[...]`` or
#* ``TypeIs[...]`` (they need ``typing_extensions``), so the branches that test for them are never taken there.
if sys.version_info >= (3, 13):
    from typing import is_protocol, ReadOnly, TypeIs
else:
    from typing import Protocol

    ReadOnly = _Absent("ReadOnly")
    TypeIs = _Absent("TypeIs")

    def is_protocol(cls: Any) -> bool:
        """``typing.is_protocol`` (3.13): a class that is a Protocol, the bases Protocol and Generic aside."""
        from typing import Generic
        return isinstance(cls, type) and getattr(cls, "_is_protocol", False) is True and cls not in (Protocol, Generic)


#* ``isinstance(x, UNION_TYPES)``: a union, however it was written. ``Union[int, str]`` is one object with
#* ``int | str`` from 3.14; on 3.13 another class, equal to it all the same.
UNION_TYPES: Any = (UnionType,) if sys.version_info >= (3, 14) else (UnionType, type(Optional[int]))


if sys.version_info >= (3, 14):
    from annotationlib import Format, get_annotations

    standard_make_dataclass = dataclasses.make_dataclass

    #* A class's module as messages show it.
    PUBLIC_MODULES: dict[str, str] = {}

    #* 3.15 writes a ``type`` alias with its qualname, and inside another annotation (or subscripted) with its module
    #* too: ``tuple[__main__.Vec, int]``, ``__main__.Box[int]``, ``f.<locals>.Loc``, where 3.14 writes ``Vec``, ``Box``
    #* and ``Loc``. Asked of Python, once: a message reads the same on every version (the fuzz's --compare-dumps
    #* found it). 3.14's text is the reference, so only the aliases' names are put back into what ``str`` gives.
    _ALIAS_PROBE = typing.TypeAliasType("_ALIAS_PROBE", int)
    _QUALIFIED_ALIASES = repr(list[_ALIAS_PROBE]) != "list[_ALIAS_PROBE]"

    def annotation_text(annotation: Any) -> str:
        """``str(annotation)``, as messages show it (as 3.14 writes it)."""
        text = str(annotation)
        if _QUALIFIED_ALIASES and not isinstance(annotation, str):
            for alias in _aliases_in(annotation, set()):
                qualname = getattr(alias, "__qualname__", alias.__name__)
                written = rf"(?<![\w.])(?:{re.escape(alias.__module__)}\.)?{re.escape(qualname)}(?![\w.<>])"
                text = re.sub(written, alias.__name__, text)
        return text

    def _aliases_in(annotation: Any, seen: set[int]) -> list[Any]:
        """The ``type`` aliases an annotation names: itself, what it subscripts, and what is inside it."""
        if id(annotation) in seen:
            return []
        seen.add(id(annotation))
        if isinstance(annotation, typing.TypeAliasType):
            return [annotation]
        found = _aliases_in(getattr(annotation, "__origin__", None), seen)
        parts = annotation if isinstance(annotation, list) else getattr(annotation, "__args__", ())
        for part in parts if isinstance(parts, (tuple, list)) else ():
            found += _aliases_in(part, seen)
        return found

    def class_repr(cls: type) -> str:
        """``repr(cls)``, as messages show it."""
        return repr(cls)

else:
    from enum import IntEnum
    from types import new_class, NoneType
    from typing import get_args, get_origin, Literal
    import inspect
    import keyword

    PUBLIC_MODULES = {"pathlib._local": "pathlib"}

    class Format(IntEnum):
        """``annotationlib.Format``, for the names the package uses."""
        VALUE = 1
        FORWARDREF = 3
        STRING = 4

    def get_annotations(obj: Any, *, format: Format = Format.VALUE) -> dict[str, Any]:
        """
        3.13 evaluated the annotations when it ran their ``def`` or class, so ``format`` changes nothing. Only
        what has an ``__annotate__`` is asked for ``STRING`` (``_annotation_texts``), and nothing has one here.
        """
        return inspect.get_annotations(obj)

    def standard_make_dataclass(
        cls_name: str,
        fields: Any,
        *,
        bases: tuple[type, ...] = (),
        namespace: dict[str, Any] | None = None,
        module: str | None = None,
        decorator: Callable[..., Any] = dataclasses.dataclass,
        **options: Any,
        ) -> type:
        """``dataclasses.make_dataclass`` of 3.14: 3.13's calls its own ``dataclass``, and has no ``decorator``."""
        seen: set[str] = set()
        annotations: dict[str, Any] = {}
        defaults: dict[str, Any] = {}
        for item in fields:
            if isinstance(item, str):
                name, annotation = item, Any
            elif len(item) == 2:
                name, annotation = item
            elif len(item) == 3:
                name, annotation, defaults[item[0]] = item
            else:
                raise TypeError(f"Invalid field: {item!r}")
            if not isinstance(name, str) or not name.isidentifier():
                raise TypeError(f"Field names must be valid identifiers: {name!r}")
            if keyword.iskeyword(name):
                raise TypeError(f"Field names must not be keywords: {name!r}")
            if name in seen:
                raise TypeError(f"Field name duplicated: {name!r}")
            seen.add(name)
            annotations[name] = annotation

        def body(class_namespace: dict[str, Any]) -> None:
            class_namespace.update(namespace or {})
            class_namespace.update(defaults)
            class_namespace["__annotations__"] = annotations

        cls = new_class(cls_name, bases, {}, body)
        if module is not None:
            cls.__module__ = module
        return decorator(cls, **options)                    # type: ignore[no-any-return]

    def annotation_text(annotation: Any) -> str:
        """
        ``str(annotation)`` as 3.14 prints it, where 3.13 says ``Optional[X]``, ``Union[X, Y]``, ``NoneType``
        and ``pathlib._local.Path``. Made from the objects, which still know the order of a union (``None | X``).
        """
        return annotation if isinstance(annotation, str) else _written(annotation)

    def _written(annotation: Any) -> str:
        if isinstance(annotation, UNION_TYPES):
            return " | ".join(_written(member) for member in annotation.__args__)
        if annotation is NoneType:
            return "None"
        if annotation is ...:
            return "..."
        if isinstance(annotation, list):                # the parameters of a ``Callable``
            return f"[{', '.join(_written(part) for part in annotation)}]"
        args = get_args(annotation)
        if isinstance(annotation, type) and not args:
            module, name = annotation.__module__, annotation.__qualname__
            return name if module == "builtins" else f"{PUBLIC_MODULES.get(module, module)}.{name}"
        if not args or get_origin(annotation) is Literal:
            return repr(annotation)                     # inside another annotation a string shows its quotes
        head = repr(annotation).partition("[")[0]
        if get_origin(annotation) is Annotated:         # what follows the type is no annotation
            return f"{head}[{_written(args[0])}, {', '.join(repr(part) for part in args[1:])}]"
        return f"{head}[{', '.join(_written(part) for part in args)}]"

    def class_repr(cls: type) -> str:
        """``repr(cls)``, without the module 3.13 keeps the classes of ``pathlib`` in."""
        return repr(cls).replace(f"{cls.__module__}.", f"{PUBLIC_MODULES[cls.__module__]}.", 1)


#* ``typing`` keeps what ``Union[...]`` (on 3.13) and ``Annotated[...]`` (on every version) made in a cache,
#* the 128 most recent, and with it the classes they name. An annotation enforced writes for a class made
#* at run time must not keep that class alive, so these two step past the cache. Private names, read
#* with ``getattr``: where they are gone the annotation comes from the cache, and is just as good.
_UNION_UNCACHED: Any = getattr(Union, "_getitem", None) if sys.version_info < (3, 14) else None
_ANNOTATED_UNCACHED: Any = getattr(getattr(Annotated, "_getitem", None), "__wrapped__", None)
#* 3.12 has no ``Annotated._getitem``, and its ``Annotated[...]`` is cached all the same. What ``Annotated[...]`` builds
#* is ``typing._AnnotatedAlias(origin, metadata)``, and that class is not cached: it is the one to make it with there.
_ANNOTATED_ALIAS: Any = getattr(typing, "_AnnotatedAlias", None) if _ANNOTATED_UNCACHED is None else None


def union_of(members: tuple[Any, ...]) -> Any:
    """``Union[members]``, with nothing kept by ``typing``."""
    return Union[members] if _UNION_UNCACHED is None else _UNION_UNCACHED(Union, members)


def annotated_of(parts: tuple[Any, ...]) -> Any:
    """``Annotated[parts]``, with nothing kept by ``typing``."""
    if _ANNOTATED_UNCACHED is not None:
        return _ANNOTATED_UNCACHED(Annotated, *parts)
    if _ANNOTATED_ALIAS is not None:                 # 3.12: the same object, made without the cache
        return _ANNOTATED_ALIAS(parts[0], tuple(parts[1:]))
    return Annotated[parts]
