"""From an annotation to a check: specs, predicates, converters, and the nodes of ``deep``."""
from . import _deep
from .._compat import UNION_TYPES
from ._checks import CHECK_ERRORS, REFUSED
from ._container import (
    constraints_pass, datetime_class, excludes_bool, excludes_datetime, is_abstract, matches_class, SelfType, TypeContainer, TypeUnion,
    )
from ._errors import InvalidDataError
from ._file_types import FileType
from ._record_strings import read_annotation
from ._lifetime import CACHE_LOCK, can_go, held, holds, make_room, names_a_class, not_cached
from ._type_conversion import build_converter, FAILED, hook_bug, is_model_class, literal_from_text
from typing import Annotated, Any, Callable, ForwardRef, get_args, get_origin, List, Literal, TypeAliasType, Union, Unpack
from types import GenericAlias, NoneType


class _Slow:
    """Sentinel: this annotation can't be precompiled; use the full (slow) path."""
    __slots__ = ()


SLOW = _Slow()


def compile_spec(
    expected: Any,
    allow_subclass: bool,
    key: str = "?",
    deep: bool = False,
    convert: bool = True,
    coerce: bool = False,
    resolve: "Callable[[str], Any] | None" = None,
    ) -> tuple | _Slow:
    """
    Reduce one annotation to the cheapest test that's equivalent to ``TypeContainer.check``:

        ("any",)              anything passes
        ("isinstance", T)     isinstance(v, T)          (T may be a TypeUnion)
        ("nobool", T)         isinstance(v, T), but not a bool (T includes int: True is not an int)
        ("nodatetime", T)     isinstance(v, T), but not a datetime (T includes date: a moment is no day)
        ("is", T)             type(v) is T              (strict mode)
        ("in", frozenset)     type(v) in members        (strict-mode union)
        ("pred", callable)    callable(v)               (Literal, type[X], Never, deep checks)

    With ``deep``, an annotation with items to check (``list[int]``, ``dict[str, T]`` ...)
    becomes ``("pred", node.check)``; ``convert``/``coerce`` only pick which cached node, and
    ``resolve`` reads a name left as a string inside the annotation (see ``resolver``).
    Returns ``_SLOW`` when the annotation can't be resolved.
    """
    if deep:
        node = deep_node(expected, allow_subclass, convert, coerce, resolve)
        if node is SLOW:
            return SLOW
        if node is not None:
            return ("pred", node.check)
    try:
        c = TypeContainer(None, key, None, expected)
    except InvalidDataError:
        return SLOW
    spec = _container_spec(c, allow_subclass)
    if c._constraints is None or spec[0] == "pred" and spec[1] is always_false:
        return spec
    #* Annotated[int, check]: the type test, then the checks of the member the value belongs to.
    base = predicate(spec)
    constraints, plain, literals = c._constraints, c._plain_types, c._literal_values or frozenset()
    if len(constraints) == 1 and plain is None and not literals and spec[0] in ("isinstance", "nobool", "nodatetime", "is"):
        return ("pred", _single_constraint(spec, base, constraints[0][1]))    # type: ignore[arg-type]  # the common case: one member
    def check_constrained(v: Any) -> bool:
        if base is not None and not base(v):
            return False
        try:
            if (type(v), v) in literals:                # a Literal value: no checks apply to it
                return True
        except TypeError:
            pass
        return constraints_pass(v, constraints, plain, allow_subclass)
    if c._type_arg is not None:
        return ("pred", _or_class(check_constrained, c._type_arg, allow_subclass))
    return ("pred", check_constrained)


def _or_class(check: Callable[[Any], bool], classes: Any, allow_subclass: bool) -> Callable[[Any], bool]:
    """``check``, for an annotation that also has a ``type[X]`` member: no ``Annotated`` check applies to a class."""
    def check_constrained_or_class(v: Any) -> bool:     # PositiveInt | type[int]
        return matches_class(v, classes, allow_subclass) or check(v)
    return check_constrained_or_class


def _single_constraint(spec: tuple, base: Callable[[Any], bool], checks: tuple) -> Callable[[Any], bool]:
    """``Annotated[T, *checks]`` (no union around it) as one flat predicate."""
    kind, target = spec
    first = checks[0]
    #* Where a refusal leaves its reason: see ``_checks.REFUSED``. A value refused for its type runs no
    #* check, and empties it: the fuzz found a -0.5 refused by ``positive`` for ``Annotated[float, positive]``
    #* (deep, never read back) reported as the reason for ``Annotated[int, positive]``, the same object.
    #* Only on the way to False: a valid value pays nothing.
    refused = REFUSED
    if kind == "isinstance" and len(checks) == 1:
        def check(v: Any) -> bool:
            if not isinstance(v, target):
                refused[0] = refused[1] = None      # no check ran: what an earlier call left can't be this value's reason
                return False
            try:
                answer = first(v)
            except CHECK_ERRORS as e:
                refused[0], refused[1], refused[2], refused[3] = v, first, True, str(e)
                return False
            if answer:
                return True
            refused[0], refused[1], refused[2], refused[3] = v, first, False, answer
            return False
    elif kind == "nobool" and len(checks) == 1:
        def check(v: Any) -> bool:
            if not isinstance(v, target) or type(v) is bool:
                refused[0] = refused[1] = None
                return False
            try:
                answer = first(v)
            except CHECK_ERRORS as e:
                refused[0], refused[1], refused[2], refused[3] = v, first, True, str(e)
                return False
            if answer:
                return True
            refused[0], refused[1], refused[2], refused[3] = v, first, False, answer
            return False
    else:
        def check(v: Any) -> bool:
            if not base(v):
                refused[0] = refused[1] = None
                return False
            c = first
            try:
                for c in checks:
                    answer = c(v)
                    if not answer:
                        refused[0], refused[1], refused[2], refused[3] = v, c, False, answer
                        return False
            except CHECK_ERRORS as e:
                refused[0], refused[1], refused[2], refused[3] = v, c, True, str(e)
                return False
            return True
    #* Read by the deep checks: test all the item types at once, then run only the checks.
    check.type_spec, check.type_pred, check.checks = spec, base, checks     # type: ignore[attr-defined]
    return check


def _container_spec(c: TypeContainer, allow_subclass: bool) -> tuple:
    """The spec for an unpacked annotation, without its ``Annotated`` checks."""
    if c._is_never:
        return ("pred", always_false)
    if c._literal_values is None and c._type_arg is None:
        return _type_spec(c._expected_type, allow_subclass)
    return _special_spec(c, allow_subclass)


def _special_spec(c: TypeContainer, allow_subclass: bool) -> tuple:
    """
    The spec for an annotation with Literal values or ``type[X]`` among its members, as in
    ``Literal['r', 'w'] | type[int] | str | None``: one of the values, such a class, or anything
    the other members accept.
    """
    allowed, classes = c._literal_values, c._type_arg
    other = None
    if c._other_types is not None:
        other = predicate(_type_spec(c._other_types, allow_subclass))
        if other is None:
            return ("any",)                             # ... | Any: the Any member accepts everything

    if allowed is None:
        if other is None:
            return _class_spec(classes, allow_subclass)                 # type[X] on its own
        is_class = predicate(_class_spec(classes, allow_subclass))
        return ("pred", lambda v: other(v) or is_class(v))              # type: ignore[misc]  # type[X] | None

    if classes is None:
        def check_literal(v: Any) -> bool:
            try:
                if (type(v), v) in allowed:
                    return True
            except TypeError:                           # unhashable: can't be a Literal value
                pass
            return other is not None and other(v)
        return ("pred", check_literal)

    is_class = predicate(_class_spec(classes, allow_subclass))
    def check_literal_or_class(v: Any) -> bool:
        try:
            if (type(v), v) in allowed:
                return True
        except TypeError:
            pass
        return (other is not None and other(v)) or is_class(v)         # type: ignore[misc]
    return ("pred", check_literal_or_class)


def _class_spec(target: Any, allow_subclass: bool) -> tuple:
    """The spec for ``type[X]``: a class that is ``target`` (one of its members), or a subclass unless strict."""
    if not allow_subclass:
        if target is object or (isinstance(target, TypeUnion) and object in target):
            return ("isinstance", type)                 # type[Any]: any class
        if type(target) is SelfType:                    # type[Self]: the class or a subclass, as for Self itself
            owner = target.owner
            return ("pred", lambda v: isinstance(v, type) and issubclass(v, owner))
        if type(target) is FileType:                    # type[TextIO]: no class is the stand-in itself
            return ("pred", lambda v: isinstance(v, type) and issubclass(v, target))
        if not isinstance(target, TypeUnion):
            return ("pred", lambda v: v is target)      # only the class itself is identical to it
        def check_exact_class(v: Any) -> bool:          # type[X | Y]: one of the members, exactly
            return matches_class(v, target, False)
        return ("pred", check_exact_class)
    def check_type_arg(v: Any) -> bool:
        if not isinstance(v, type):
            return False
        try:
            return issubclass(v, target)
        except TypeError:
            return False
    return ("pred", check_type_arg)


def _type_spec(expected_type: Any, allow_subclass: bool) -> tuple:
    """The spec for a flattened type or TypeUnion (the plain-class part of ``compile_spec``)."""
    if expected_type is object:
        return ("any",)
    if allow_subclass:
        kind = "nobool" if excludes_bool(expected_type) else "isinstance"
        if excludes_datetime(expected_type):
            if kind == "nobool":                        # int | date: both, a rare shape, one predicate
                stamp = datetime_class() or ()          # () takes nothing: no datetime without its module
                return ("pred", lambda v: isinstance(v, expected_type) and type(v) is not bool and not isinstance(v, stamp))
            kind = "nodatetime"
        #* A TypeModel class has a metaclass, and isinstance() against such a class is slower for a
        #* value that isn't exactly of it. In a union the ordinary classes are tested first, so the
        #* None of ``Email | None`` is answered before the model is asked.
        if isinstance(expected_type, TypeUnion) and any(is_model_class(t) for t in expected_type):
            return (kind, tuple(sorted(expected_type, key = is_model_class)))
        return (kind, expected_type)
    #* Strict mode: the exact type. An abstract class has no instances of exactly its own type, so
    #* its implementations are accepted (strict ``Sequence`` would otherwise reject every value).
    if isinstance(expected_type, TypeUnion):
        if object in expected_type:                     # Any | int: the Any member accepts everything
            return ("any",)
        abstract = tuple(t for t in expected_type if is_abstract(t))
        if not abstract:
            return ("in", frozenset(expected_type))
        if len(abstract) == len(expected_type):
            return ("isinstance", expected_type)
        exact = frozenset(t for t in expected_type if t not in abstract)
        return ("pred", lambda v: type(v) in exact or isinstance(v, abstract))
    if is_abstract(expected_type):
        return ("isinstance", expected_type)
    return ("is", expected_type)


def compile_converter(
    expected: Any,
    allow_subclass: bool,
    key: str,
    convert: bool,
    coerce: bool,
    deep: bool = False,
    resolve: "Callable[[str], Any] | None" = None,
    ) -> Callable[[Any], Any] | None:
    """
    ``value -> converted | FAILED`` for one annotation, or ``None`` when nothing applies.

    Args:
        expected (Any): The expected type annotation for the value.
        allow_subclass (bool): Whether to allow subclasses of the expected type.
        key (str): The parameter name or key associated with the value.
        convert (bool): Whether conversion is allowed.
        coerce (bool): Whether coercion is allowed.
        deep (bool): Whether items inside collections are checked (and so converted) too.

    Returns:
        Callable[[Any], Any] | None: A converter function that takes a value and returns the converted value, or ``None`` if no conversion is applicable.
    """
    if not (convert or coerce):
        return None
    if deep:
        node = deep_node(expected, allow_subclass, convert, coerce, resolve)
        if node is SLOW:
            return None
        if node is not None:
            return deep_converter(node)
    return compiled(expected, allow_subclass, convert, coerce)[2]


#* (id(annotation), allow_subclass, convert, coerce) -> (the annotation, held as ``held`` does, spec,
#* predicate, converter): what ``compiled`` worked out for a shallow annotation. The same annotation
#* objects (``int``, ``str | None``, ``list[int]``) come back in function after function, and reading
#* one costs a ``TypeContainer`` per spec and converter (most of a first call: 2026-12-19). Nothing
#* here holds the annotation; an annotation that names a class that can go is never put in, as for
#* ``_DEEP_NODES`` (a spec holds its classes, so the entry could never go by itself).
_COMPILED: dict[tuple, tuple[Any, Any, Any, Any]] = {}
_COMPILED_MAX = 4096


def compiled(expected: Any, allow_subclass: bool, convert: bool, coerce: bool,
             ) -> "tuple[tuple | _Slow, Callable[[Any], bool] | None, Callable[[Any], Any] | None]":
    """
    ``(spec, predicate, converter)`` of a shallow (``deep = False``) annotation: what ``compile_spec``,
    ``predicate`` and ``compile_converter`` give, worked out once per annotation and options. The
    spec is ``SLOW`` (and the rest None) where the annotation can't be read yet; that is not kept.
    """
    shape = shape_of(expected)
    if shape is not None:
        key: tuple = (shape, allow_subclass, convert, coerce)
        entry = _COMPILED.get(key)
        if entry is not None:
            return entry[1], entry[2], entry[3]
    else:
        key = (id(expected), allow_subclass, convert, coerce)
        entry = _COMPILED.get(key)
        if entry is not None and holds(entry[0], expected):
            return entry[1], entry[2], entry[3]
    spec = compile_spec(expected, allow_subclass)
    if spec is SLOW:
        return SLOW, None, None
    check = predicate(spec)     # type: ignore[arg-type]
    converter = _converter_of(expected, allow_subclass, convert, coerce, check)
    if shape is None and (id(expected) in not_cached or names_a_class(expected, can_go)):
        return spec, check, converter
    with CACHE_LOCK:
        make_room(_COMPILED, _COMPILED_MAX)
        _COMPILED[key] = (_BY_SHAPE if shape is not None else held(expected, _COMPILED, key), spec, check, converter)
    return spec, check, converter


def shape_of(annotation: Any) -> Any:
    """A key for ``annotation`` that is the same for every annotation written the same way (``_shape``), or None."""
    key = id(annotation)
    if key in not_cached:
        return None
    entry = _SHAPES.get(key)
    if entry is not None and holds(entry[0], annotation):
        return entry[1]
    shape = _shape(annotation, 0)
    kept = held(annotation, _SHAPES, key)
    #* Held as it is (it takes no weak reference) only where the shape says it names no class that can go.
    if shape is not None or kept is not annotation:
        with CACHE_LOCK:
            make_room(_SHAPES, _COMPILED_MAX)
            _SHAPES[key] = (kept, shape)
    return shape


#* id(annotation) -> (the annotation, held as ``held`` does, its shape): one annotation is asked for its
#* shape several times while a function is prepared (its spec, its default, its plan entry).
_SHAPES: dict[int, tuple[Any, Any]] = {}


_BY_SHAPE = object()        # the first item of an entry kept by its shape: nothing to compare
_SHAPE_ORIGINS = frozenset((GenericAlias, type(List[int]), type(Literal[1]), *UNION_TYPES))


def _shape(annotation: Any, depth: int) -> Any:
    """
    A key for ``annotation`` that is equal for every annotation written the same way: the
    ``int | None`` of one function and of the next are two objects, and compile to the same checks.
    Classes (those that stay: ``can_go`` says no), unions, generic aliases and ``Literal`` values of
    the built-in types, with the kind of each node and the order of its members (conversion follows
    it). ``None`` for anything else (``Annotated``, an alias, a string, a ``TypeVar`` ...): those are
    kept by identity.
    """
    if annotation is None:
        return None if depth == 0 else NoneType
    if isinstance(annotation, type):
        return None if can_go(annotation) else annotation
    kind = type(annotation)
    if kind not in _SHAPE_ORIGINS or depth > 6 or getattr(annotation, "__unpacked__", False):
        return None
    origin = getattr(annotation, "__origin__", None)
    args = getattr(annotation, "__args__", None)
    if type(args) is not tuple:
        return None
    if origin is Literal:
        values = []
        for value in args:
            if type(value) not in _LITERAL_KINDS:
                return None
            values.append((type(value), value))
        return (kind, Literal, tuple(values))
    if origin is not None and not isinstance(origin, type) and origin is not Union:
        return None
    parts = []
    for arg in args:
        if arg is Ellipsis:
            parts.append(Ellipsis)
            continue
        part = _shape(arg, depth + 1)
        if part is None:
            return None
        parts.append(part)
    return (kind, origin, tuple(parts))


_LITERAL_KINDS = frozenset({int, str, bytes, bool, NoneType})


def _converter_of(expected: Any, allow_subclass: bool, convert: bool, coerce: bool,
                  accept: "Callable[[Any], bool] | None") -> Callable[[Any], Any] | None:
    """``compile_converter`` without ``deep``, given the annotation's own predicate (``accept``)."""
    if not (convert or coerce):
        return None
    try:
        c = TypeContainer(None, "?", None, expected)
    except InvalidDataError:
        return None
    #* Literal / type[X] / Never / Any are never converted. In Literal['auto'] | type[int] | float
    #* only the other members convert (1 -> 1.0); conversion never produces a class. Under coerce
    #* alone, text is a Literal member whose own text it is ("3" -> 3, literal_from_text): tried
    #* before the other members (a str reaches no other member's conversion, only its coercion).
    if c._is_never or c._expected_type is object:
        return None
    accepts = accept or (lambda v: True)
    from_text = literal_from_text(_literal_members(expected)) if coerce and c._literal_values is not None else None
    convertible = c._other_types
    others = None
    if convertible is not None and convertible is not object:
        targets = tuple(convertible) if isinstance(convertible, TypeUnion) else (convertible,)
        others = build_converter(targets, convert, coerce, accepts)
    if from_text is None:
        return others
    return _literal_first(from_text, others, accepts)


def _literal_first(from_text: Callable[[Any], Any], others: Callable[[Any], Any] | None,
                   accept: Callable[[Any], bool]) -> Callable[[Any], Any]:
    """The converter of an annotation with Literal members: a member made of text first, then the other members'."""
    def converter(value: Any) -> Any:
        member = from_text(value)
        if member is not FAILED and accept(member):
            return member
        return others(value) if others is not None else FAILED
    return converter


def _literal_members(annotation: Any, depth: int = 0) -> tuple:
    """The values of every ``Literal`` in ``annotation``, in the order written (through unions, ``Annotated``, aliases)."""
    if depth > 20:
        return ()
    if isinstance(annotation, (str, ForwardRef)):           # a record's text: read as data, as TypeContainer does
        try:
            annotation = read_annotation(annotation if isinstance(annotation, str) else annotation.__forward_arg__)
        except Exception:
            return ()
        return _literal_members(annotation, depth + 1)
    if isinstance(annotation, TypeAliasType):
        return _literal_members(annotation.__value__, depth + 1)
    origin = get_origin(annotation)
    if origin is Literal:
        return get_args(annotation)
    if origin is Annotated:
        return _literal_members(get_args(annotation)[0], depth + 1)
    if origin is Union or isinstance(annotation, UNION_TYPES):
        return tuple(v for arg in get_args(annotation) for v in _literal_members(arg, depth + 1))
    return ()


def predicate(spec: tuple) -> Callable[[Any], bool] | None:
    """Turn a spec from ``compile_spec`` into a ``value -> bool`` callable (``None`` = anything passes)."""
    kind = spec[0]
    if kind == "any":
        return None
    target = spec[1]
    match kind:
        case "isinstance":
            return lambda v: isinstance(v, target)
        case "nobool":
            return lambda v: isinstance(v, target) and type(v) is not bool
        case "nodatetime":
            stamp = datetime_class() or ()                  # () takes nothing: no datetime without its module
            return lambda v: isinstance(v, target) and not isinstance(v, stamp)
        case "is":
            return lambda v: type(v) is target
        case "in":
            return lambda v: type(v) in target
        case _:
            return target


#* (shape, allow_subclass, convert, coerce) -> (_BY_SHAPE, node), or for an annotation without a shape
#* (id(annotation), ...) -> (the annotation, held, node). A node keeps its
#* annotation (for messages), so the id can't be another object's while the entry is here. That
#* is also why some annotations are never put here (see the end of ``deep_node``). When the cache
#* is full its oldest entry makes room (``CACHE_LOCK``, as for ``_CODE_CACHE``).
_DEEP_NODES: dict[tuple, tuple[Any, Any]] = {}
_DEEP_NODES_MAX = 4096


def deep_node(expected: Any, allow_subclass: bool, convert: bool, coerce: bool,
               resolve: "Callable[[str], Any] | None" = None) -> Any:
    """
    The compiled deep check for ``expected``: a node, ``None`` when there are no items to
    check (``int``, ``list``, ``list[Any]``: the shallow check is already complete), or
    ``_SLOW`` when part of the annotation can't be resolved yet. ``resolve`` evaluates a name that
    is still a string inside the annotation (``List["Json"]``); without it only built-in names are read.
    """
    #* A plain class has no items to check (a NamedTuple class has: its fields). Answered here, and
    #* not from the cache, where a class made at run time would be kept alive.
    if type(expected) is type and not issubclass(expected, tuple):
        return None
    #* Kept by shape where there is one (as ``compiled`` does): a node keeps its annotation, for
    #* messages, so an entry by id could never go by itself, and every ``dict[str, list[int]]`` written
    #* in a class made at run time stayed until 4,096 newer ones pushed it out (about 30 KB a class).
    #* By shape, the first such annotation is kept and serves every other written the same way (an
    #* equal annotation: it reads the same in a message), and those go with their class.
    shape = shape_of(expected)
    if shape is not None:
        key: tuple = (shape, allow_subclass, convert, coerce)
        entry = _DEEP_NODES.get(key)
        if entry is not None:
            return entry[1]
    else:
        key = (id(expected), allow_subclass, convert, coerce)
        entry = _DEEP_NODES.get(key)
        if entry is not None and holds(entry[0], expected):
            return entry[1]

    def make_leaf(annotation: Any) -> Any:
        spec = compile_spec(annotation, allow_subclass)
        if spec is SLOW:
            return _deep.SLOW
        converter = compile_converter(annotation, allow_subclass, "?", convert, coerce)
        return _deep.Leaf(annotation, spec, predicate(spec), converter)     # type: ignore[arg-type]

    node = _deep.compile_node(expected, make_leaf, resolve)
    if node is _deep.SLOW:
        return SLOW                                    # not cached: retried once the name exists
    result = None if node.leaf else node                # type: ignore[union-attr]
    #* Not cached: an annotation made for one class (see ``made_for``), and one that names a class that
    #* can go. A node keeps its annotation, for messages, so its entry could never go by itself, and
    #* the class would stay with it.
    if shape is None and (id(expected) in not_cached or names_a_class(expected, can_go)):
        return result
    with CACHE_LOCK:
        make_room(_DEEP_NODES, _DEEP_NODES_MAX)
        _DEEP_NODES[key] = (_BY_SHAPE if shape is not None else held(expected, _DEEP_NODES, key), result)
    return result


def deep_converter(node: "_deep.Node") -> Callable[[Any], Any] | None:
    """``value -> converted | FAILED`` for a deep node; the result always passes ``node.check``."""
    if not node.can_convert:
        return None
    #* ``fix``: a converter is only ever handed a value that has just failed the node's test.
    convert, check = node.fix, node.check
    if node.sound:
        #* What it returns passes ``check`` by construction (see ``Node.sound``): not tested again.
        #* (10 µs of the 90 that converting the 50 rows of an import took.)
        def sound_converter(value: Any) -> Any:
            try:
                return convert(value)
            except Exception as e:
                if hook_bug(e):                         # a Transform subclass's bug: raised once, here
                    raise
                return FAILED
        return sound_converter

    def converter(value: Any) -> Any:
        try:
            out = convert(value)
        except Exception as e:                          # a custom container that can't be rebuilt, ...
            if hook_bug(e):
                raise
            return FAILED
        return out if out is not FAILED and check(out) else FAILED

    return converter


def always_false(_: Any) -> bool:
    return False


def unpacked_tuple(annotation: Any) -> Any:
    """The ``tuple[...]`` that ``*args: *tuple[...]`` (or ``Unpack[tuple[...]]``) unpacks; None for anything else."""
    if getattr(annotation, "__unpacked__", False) and get_origin(annotation) is tuple:
        return GenericAlias(tuple, get_args(annotation))        # tuple[int, str], made from its items
    if get_origin(annotation) is Unpack:
        inner = get_args(annotation)[0]
        if get_origin(inner) is tuple:
            return inner
    return None


def args_node(annotation: Any, allow_subclass: bool, convert: bool, coerce: bool, deep: bool,
               resolve: "Callable[[str], Any] | None") -> Any:
    """
    The check for ``*args: *tuple[int, str]``: the extra positional arguments, as a tuple, against
    ``tuple[int, str]`` (how many, and each one's type). With a run of unknown length among them,
    ``*tuple[int, *tuple[str, ...]]``, the fixed ones at both ends and every argument between.
    The types are those of arguments, so they are checked whatever ``deep`` says; ``deep`` decides
    whether a collection among them has its items checked too. ``SLOW`` when one of them can't be
    resolved yet, ``None`` for a shape that isn't understood (left unchecked).
    """
    laid = _deep.spread(get_args(annotation))
    if laid is None:
        return None

    def leaf(item: Any) -> Any:
        spec: Any = compile_spec(item, allow_subclass)
        if spec is SLOW:
            return SLOW
        return _deep.Leaf(item, spec, predicate(spec), compile_converter(item, allow_subclass, "?", convert, coerce))

    def node_for(item: Any) -> Any:
        node = deep_node(item, allow_subclass, convert, coerce, resolve) if deep else None
        return leaf(item) if node is None else node

    before, middle, after = laid
    nodes = [node_for(item) for item in before + after]
    run = None if middle is _deep.FIXED else node_for(middle)
    if run is SLOW or any(node is SLOW for node in nodes):
        return SLOW
    if run is None:
        return _deep.FixedTuple(annotation, leaf(tuple), nodes)

    return _deep.VariadicTuple(annotation, leaf(tuple), nodes[:len(before)], run, nodes[len(before):])
