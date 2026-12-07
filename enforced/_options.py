"""
`with_options` and `EnforcedOptions`: one set of options for every API a library uses (0.3.0, `PLAN_0.3.0.md`).

A set is a value, not a setting: only what goes through it gets its options. Each method is the plain
API called with the set's options under the call's own, so what it makes is what the plain API makes.
"""
from ._validator import api as _api
from ._validator._errors import InvalidDataError, InvalidDataWarning, check_error_type, check_warning_type, warns
from ._validator._lifetime import frame_above
from ._dataclass import api as _dataclass_api
from ._dispatch import api as _dispatch_api
from ._dispatch.api import DispatchFunction, _NoSelf, dispatchmethod as _DispatchMethod
from ._colours import formatter
from ._validator._text import break_trace_colouring, short_repr
from collections.abc import Iterable, Mapping
from typing import Any, Callable, Concatenate, Literal, NoReturn, dataclass_transform, overload
import dataclasses
import inspect
import threading


#* Every option a set can carry, with enforced's default: the order of `EnforcedOptions`'s parameters,
#* and of what equality compares.
_DEFAULTS: dict[str, Any] = {
    "allow_subclass": True,
    "check_return": False,
    "convert": True,
    "coerce": False,
    "deep": False,
    "on_error": "raise",
    "error": InvalidDataError,
    "warning": InvalidDataWarning,
    "check_assignment": True,
    "check_methods": True,
    }
_FLAGS = frozenset({"allow_subclass", "check_return", "convert", "coerce", "deep", "check_assignment", "check_methods"})


def _takes(function: Callable[..., Any]) -> frozenset[str]:
    """The options of a set that an API takes, read from its signature (so they can't drift from it)."""
    return frozenset(name for name in inspect.signature(function).parameters if name in _DEFAULTS)


#* Which options each API takes: read once, at import. `tests/test_options.py` lists them by hand too.
_TAKES: dict[str, frozenset[str]] = {
    "validate": _takes(_api.validate),
    "enforce": _takes(_api._Enforce.__call__),
    "enforce_class": _takes(_api.enforce_class),
    "validate_function": _takes(_api.validate_function),
    "validate_record": frozenset(_api._SPEC_ALLOWED) & frozenset(_DEFAULTS),
    "dataclass": _takes(_dataclass_api.dataclass),
    "make_dataclass": _takes(_dataclass_api.make_dataclass),
    "dispatch": _takes(_dispatch_api.dispatch),
    "dispatchmethod": _takes(_DispatchMethod.__init__),
    "Enforced": _takes(_api.Enforced.__init_subclass__),
    }

_BASE_LOCK = threading.Lock()                           # one `Enforced` base per set, made at its first use


class EnforcedOptions:
    """
    One set of options for enforced's APIs, made by `enforced.with_options(...)`. Its methods are
    the APIs with these options filled in: an option given at the call wins over the set's, and the
    set's win over enforced's defaults. An option an API doesn't take is left out for that API
    (`dispatch` has no `coerce` or `deep`).

    It is a value, not a setting: only code that goes through it gets its options, and two libraries
    in one program each have their own. It can't be changed once made: `with_options` on it makes
    another. The process-wide switches (`turn_validation_off`, `set_compile_after`, the colours) are
    not part of it, nor are the options that shape one dataclass (`frozen`, `slots` ...): those are
    given at the call, `@encore.dataclass(frozen = True)`.

        >>> encore = enforced.with_options(error = ConfigError, coerce = True)
        ...
        ... @encore.validate
        ... def load(path: Path, retries: int = 3) -> Settings: ...
        ...
        ... @encore.dataclass(frozen = True)
        ... class Settings:
        ...     port: Port
        ...
        ... strict = encore.with_options(coerce = False)     # a second set, made from the first
    """
    __slots__ = ("_given", "_key", "_enforce", "_base")
    _given: dict[str, Any]                              # the options that were given (the repr), in the parameters' order
    _key: tuple[Any, ...]                               # every option, resolved (equality)
    _enforce: "_EnforceWith"
    _base: "type[_api.Enforced] | None"                 # `Enforced`, once made

    def __init__(
        self,
        *,
        allow_subclass: bool | None = None,
        check_return: bool | None = None,
        convert: bool | None = None,
        coerce: bool | None = None,
        deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        check_assignment: bool | None = None,
        check_methods: bool | None = None,
        ) -> None:
        """The same as `enforced.with_options(...)`: an option left `None` is enforced's default."""
        given = {name: value for name, value in locals().items() if name in _DEFAULTS and value is not None}
        _set_up(self, given)
        return

    # ── the APIs ─────────────────────────────────────────────────────────────

    @overload
    def validate[F: Callable[..., Any]](
        self, obj: F, /, *,
        allow_subclass: bool | None = None, check_return: bool | None = None, convert: bool | None = None,
        coerce: bool | None = None, deep: bool | None = None, on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None, warning: type[InvalidDataWarning] | None = None,
        ) -> F: ...
    @overload
    def validate[F: Callable[..., Any]](
        self, obj: None = None, /, *,
        allow_subclass: bool | None = None, check_return: bool | None = None, convert: bool | None = None,
        coerce: bool | None = None, deep: bool | None = None, on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None, warning: type[InvalidDataWarning] | None = None,
        ) -> Callable[[F], F]: ...
    def validate(
        self,
        obj: Callable[..., Any] | None = None,
        /,
        *,
        allow_subclass: bool | None = None,
        check_return: bool | None = None,
        convert: bool | None = None,
        coerce: bool | None = None,
        deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Any:
        """`enforced.validate` with this set's options; an option given here wins over the set's."""
        return _api.validate(obj, **self._for("validate", locals()))

    @property
    def enforce(self) -> "_EnforceWith":
        """`enforced.enforce` with this set's options; `encore.enforce.exempt` is `enforced.enforce.exempt`."""
        return self._enforce

    def enforce_class[T: type](
        self,
        cls: T,
        /,
        *,
        allow_subclass: bool | None = None,
        check_return: bool | None = None,
        convert: bool | None = None,
        coerce: bool | None = None,
        deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None,
        check_assignment: bool | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> T:
        """`enforced.enforce_class` with this set's options; an option given here wins over the set's."""
        return _api.enforce_class(cls, **self._for("enforce_class", locals()))

    @overload
    def dataclass[T](
        self, cls: type[T], /, *,
        init: bool = True, repr: bool = True, eq: bool = True, order: bool = False, unsafe_hash: bool = False,
        frozen: bool = False, match_args: bool = True, kw_only: bool = False, slots: bool = False,
        weakref_slot: bool = False, allow_subclass: bool | None = None, check_assignment: bool | None = None,
        convert: bool | None = None, coerce: bool | None = None, deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None, check_methods: bool | None = None,
        check_return: bool | None = None, error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> type[T]: ...
    @overload
    def dataclass[T](
        self, cls: None = None, /, *,
        init: bool = True, repr: bool = True, eq: bool = True, order: bool = False, unsafe_hash: bool = False,
        frozen: bool = False, match_args: bool = True, kw_only: bool = False, slots: bool = False,
        weakref_slot: bool = False, allow_subclass: bool | None = None, check_assignment: bool | None = None,
        convert: bool | None = None, coerce: bool | None = None, deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None, check_methods: bool | None = None,
        check_return: bool | None = None, error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Callable[[type[T]], type[T]]: ...
    #* pyright reads `dataclass_transform` on a method; mypy (2.4) only on a function it can name, so
    #* there a library writes its own (README, Limitations).
    @dataclass_transform(field_specifiers = (dataclasses.field, dataclasses.Field))
    def dataclass(
        self,
        cls: type | None = None,
        /,
        *,
        init: bool = True,
        repr: bool = True,
        eq: bool = True,
        order: bool = False,
        unsafe_hash: bool = False,
        frozen: bool = False,
        match_args: bool = True,
        kw_only: bool = False,
        slots: bool = False,
        weakref_slot: bool = False,
        allow_subclass: bool | None = None,
        check_assignment: bool | None = None,
        convert: bool | None = None,
        coerce: bool | None = None,
        deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        check_methods: bool | None = None,
        check_return: bool | None = None,
        error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Any:
        """
        `enforced.dataclass` with this set's options; an option given here wins over the set's. The
        options of the standard decorator (`frozen`, `slots` ...) are given here, as to the plain one.
        """
        return _dataclass_api.dataclass(
            cls,
            init = init,
            repr = repr,
            eq = eq,
            order = order,
            unsafe_hash = unsafe_hash,
            frozen = frozen,
            match_args = match_args,
            kw_only = kw_only,
            slots = slots,
            weakref_slot = weakref_slot,
            **self._for("dataclass", locals()),
            )

    def make_dataclass(
        self,
        cls_name: str,
        fields: Iterable[str | tuple[str, Any] | tuple[str, Any, Any]],
        *,
        bases: tuple[type, ...] = (),
        namespace: dict[str, Any] | None = None,
        module: str | None = None,
        init: bool = True,
        repr: bool = True,
        eq: bool = True,
        order: bool = False,
        unsafe_hash: bool = False,
        frozen: bool = False,
        match_args: bool = True,
        kw_only: bool = False,
        slots: bool = False,
        weakref_slot: bool = False,
        allow_subclass: bool | None = None,
        check_assignment: bool | None = None,
        convert: bool | None = None,
        coerce: bool | None = None,
        deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        check_methods: bool | None = None,
        check_return: bool | None = None,
        error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> type:
        """`enforced.make_dataclass` with this set's options; an option given here wins over the set's."""
        #* The class belongs to the module that calls this, as with the plain function (which would
        #* otherwise take this module for the caller).
        if module is None:
            caller = frame_above()
            module = caller.f_globals.get("__name__", "__main__") if caller is not None else "__main__"
        return _dataclass_api.make_dataclass(
            cls_name,
            fields,
            bases = bases,
            namespace = namespace,
            module = module,
            init = init,
            repr = repr,
            eq = eq,
            order = order,
            unsafe_hash = unsafe_hash,
            frozen = frozen,
            match_args = match_args,
            kw_only = kw_only,
            slots = slots,
            weakref_slot = weakref_slot,
            **self._for("make_dataclass", locals()),
            )

    def validate_function(
        self,
        fn: Callable[..., Any],
        args: "tuple[Any, ...] | list[Any]" = (),
        kwargs: "Mapping[str, Any] | None" = None,
        *,
        allow_subclass: bool | None = None,
        check_return: bool | None = None,
        convert: bool | None = None,
        coerce: bool | None = None,
        deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Any:
        """`enforced.validate_function` with this set's options; an option given here wins over the set's."""
        return _api.validate_function(fn, args, kwargs, **self._for("validate_function", locals()))

    def validate_record(self, spec: "_api.RecordSpec | Mapping[str, Any]") -> tuple[tuple[Any, ...], dict[str, Any]]:
        """
        `enforced.validate_record` with this set's options: a key the record gives wins, and the set
        fills in those it leaves out (`allow_subclass`, `convert`, `coerce`, `deep`, `on_error`, `error`,
        `warning`).
        """
        given = self._given
        filled = {name: given[name] for name in _TAKES["validate_record"] if name in given and name not in spec}
        return _api.validate_record({**filled, **spec} if filled else spec)

    @overload
    def dispatch[**P, R](
        self, fn: Callable[P, R], /, *,
        allow_subclass: bool | None = None, convert: bool | None = None, check_return: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None, error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> DispatchFunction[P, R]: ...
    @overload
    def dispatch[**P, R](
        self, fn: None = None, /, *,
        allow_subclass: bool | None = None, convert: bool | None = None, check_return: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None, error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Callable[[Callable[P, R]], DispatchFunction[P, R]]: ...
    def dispatch(
        self,
        fn: Callable[..., Any] | None = None,
        /,
        *,
        allow_subclass: bool | None = None,
        convert: bool | None = None,
        check_return: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Any:
        """`enforced.dispatch` with this set's options (it has no `coerce` or `deep`: those are left out)."""
        return _dispatch_api.dispatch(fn, **self._for("dispatch", locals()))

    @overload
    def dispatchmethod[**P, R](  # type: ignore[overload-overlap]  # as dispatchmethod's own: a staticmethod is callable too
        self, fn: "staticmethod[P, R]", /, *,
        allow_subclass: bool | None = None, convert: bool | None = None, check_return: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None, error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> _DispatchMethod[_NoSelf, P, R]: ...
    @overload
    def dispatchmethod[**P, R](
        self, fn: "classmethod[Any, P, R]", /, *,
        allow_subclass: bool | None = None, convert: bool | None = None, check_return: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None, error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> _DispatchMethod[_NoSelf, P, R]: ...
    @overload
    def dispatchmethod[S, **P, R](
        self, fn: Callable[Concatenate[S, P], R], /, *,
        allow_subclass: bool | None = None, convert: bool | None = None, check_return: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None, error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> _DispatchMethod[S, P, R]: ...
    @overload
    def dispatchmethod(
        self, fn: None = None, /, *,
        allow_subclass: bool | None = None, convert: bool | None = None, check_return: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None, error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> _DispatchMethod[Any, ..., Any]: ...
    def dispatchmethod(
        self,
        fn: Any = None,
        /,
        *,
        allow_subclass: bool | None = None,
        convert: bool | None = None,
        check_return: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Any:
        """`enforced.dispatchmethod` with this set's options (no `coerce` or `deep`: those are left out)."""
        return _DispatchMethod(fn, **self._for("dispatchmethod", locals()))

    @property
    def Enforced(self) -> type[_api.Enforced]:
        """
        `enforced.Enforced` with this set's options as the ones its subclasses inherit:
        `class Model(encore.Enforced)`, and class keywords change them for one class as usual.
        One class per set, made at the first use.
        """
        base = self._base
        if base is None:
            with _BASE_LOCK:
                base = self._base
                if base is None:
                    options = {name: value for name, value in self._given.items() if name in _TAKES["Enforced"]}
                    base = type("Enforced", (_api.Enforced,), {"__slots__": (), "__module__": __name__,
                                "__qualname__": "EnforcedOptions.Enforced", "__doc__": _api.Enforced.__doc__}, **options)
                    object.__setattr__(self, "_base", base)
        return base

    def with_options(
        self,
        *,
        allow_subclass: bool | None = None,
        check_return: bool | None = None,
        convert: bool | None = None,
        coerce: bool | None = None,
        deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None,
        warning: type[InvalidDataWarning] | None = None,
        check_assignment: bool | None = None,
        check_methods: bool | None = None,
        ) -> "EnforcedOptions":
        """A new set: the options given here over this one's. This one is unchanged."""
        given = {name: value for name, value in locals().items() if name in _DEFAULTS and value is not None}
        made = object.__new__(EnforcedOptions)
        _set_up(made, {**self._given, **given})
        return made

    # ── a value ──────────────────────────────────────────────────────────────

    def _for(self, api: str, call: dict[str, Any]) -> dict[str, Any]:
        """The options to hand `api`: the set's it takes, under what the call gave (`None`: not given)."""
        takes = _TAKES[api]
        options = {name: value for name, value in self._given.items() if name in takes}
        for name in takes:
            value = call[name]
            if value is not None:
                options[name] = value
        return options

    def __repr__(self) -> str:
        shown = ", ".join(f"{name}={_shown(value)}" for name, value in self._given.items())
        return f"EnforcedOptions({shown})"

    def __eq__(self, other: object) -> bool:
        if type(other) is not EnforcedOptions:
            return NotImplemented
        return bool(self._key == other._key)

    def __hash__(self) -> int:
        return hash(self._key)

    def __setattr__(self, name: str, value: Any) -> NoReturn:
        raise AttributeError(f"EnforcedOptions can't be changed: {formatter('with_options', 'bold')} makes another set")

    def __delattr__(self, name: str) -> NoReturn:
        raise AttributeError(f"EnforcedOptions can't be changed: {formatter('with_options', 'bold')} makes another set")

    def __copy__(self) -> "EnforcedOptions":
        return self                                     # it can't change: a copy is the set

    def __deepcopy__(self, memo: Any) -> "EnforcedOptions":
        return self

    def __reduce__(self) -> tuple[Any, ...]:
        return (_restore, (tuple(self._given.items()),))


class _EnforceWith:
    """`encore.enforce`: `enforced.enforce` with a set's options, and its `exempt`."""
    __slots__ = ("_set",)
    _set: EnforcedOptions

    exempt = staticmethod(_api.enforce.exempt)          # the one mark: `enforce` and `dataclass` know it

    def __init__(self, options: EnforcedOptions) -> None:
        object.__setattr__(self, "_set", options)
        return

    @overload
    def __call__[T: type](
        self, obj: T, /, *,
        allow_subclass: bool | None = None, check_return: bool | None = None, convert: bool | None = None,
        coerce: bool | None = None, deep: bool | None = None, on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None, check_assignment: bool | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> T: ...
    @overload
    def __call__[T: type](
        self, obj: None = None, /, *,
        allow_subclass: bool | None = None, check_return: bool | None = None, convert: bool | None = None,
        coerce: bool | None = None, deep: bool | None = None, on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None, check_assignment: bool | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Callable[[T], T]: ...
    def __call__(
        self,
        obj: type | None = None,
        /,
        *,
        allow_subclass: bool | None = None,
        check_return: bool | None = None,
        convert: bool | None = None,
        coerce: bool | None = None,
        deep: bool | None = None,
        on_error: Literal["raise", "warn"] | None = None,
        error: type[InvalidDataError] | None = None,
        check_assignment: bool | None = None,
        warning: type[InvalidDataWarning] | None = None,
        ) -> Any:
        """`enforced.enforce` with the set's options; an option given here wins over the set's."""
        return _api.enforce(obj, **self._set._for("enforce", locals()))

    def __setattr__(self, name: str, value: Any) -> NoReturn:
        raise AttributeError("EnforcedOptions can't be changed: with_options makes another set")

    def __repr__(self) -> str:
        return f"<decorator enforced.enforce of {self._set!r}>"


def with_options(
    *,
    allow_subclass: bool | None = None,
    check_return: bool | None = None,
    convert: bool | None = None,
    coerce: bool | None = None,
    deep: bool | None = None,
    on_error: Literal["raise", "warn"] | None = None,
    error: type[InvalidDataError] | None = None,
    warning: type[InvalidDataWarning] | None = None,
    check_assignment: bool | None = None,
    check_methods: bool | None = None,
    ) -> EnforcedOptions:
    """
    One set of options for every API a library uses: its methods are enforced's APIs with these
    options filled in (`encore.validate`, `encore.dataclass`, `encore.enforce`, `encore.Enforced` ...).

    An option given at a call wins over the set's, and the set's over enforced's defaults; an option
    left `None` is enforced's default. An option an API doesn't take is left out for that API. The
    options are checked here: a wrong one is refused on this line, not at the first decorator.

    It is not a global setting: only what goes through the set gets its options.

    Args:
        allow_subclass, check_return, convert, coerce, deep, on_error, error, warning: As for `validate`.
        check_assignment: As for `enforce` and `dataclass`.
        check_methods: As for `dataclass`.

    Returns:
        An `EnforcedOptions`, which can't be changed (`with_options` on it makes another).

    Example:

        >>> encore = enforced.with_options(error = ConfigError, warning = ConfigWarning, coerce = True)
        ...
        ... @encore.validate
        ... def load(path: Path, retries: int = 3) -> Settings: ...
    """
    given = {name: value for name, value in locals().items() if name in _DEFAULTS and value is not None}
    made = object.__new__(EnforcedOptions)
    _set_up(made, given)
    return made


def _set_up(made: EnforcedOptions, given: dict[str, Any]) -> None:
    """Checks the options (here, where they are written) and fills in a new set."""
    for name, value in given.items():
        if name in _FLAGS and type(value) is not bool:
            raise InvalidDataError(
                break_trace_colouring + f"with_options: {formatter(name, 'bold_green')} must be "
                f"{formatter('True', 'bold_yellow')} or {formatter('False', 'bold_yellow')}, "
                f"got {formatter(short_repr(value, 60), 'bold_red')}"
                )
    if "error" in given:
        check_error_type(given["error"])
    if "warning" in given:
        check_warning_type(given["warning"])
    if "on_error" in given:
        warns(given["on_error"])
    #* In the order of the parameters, also for a set made from another: the same options read the same.
    object.__setattr__(made, "_given", {name: given[name] for name in _DEFAULTS if name in given})
    object.__setattr__(made, "_key", tuple(given.get(name, default) for name, default in _DEFAULTS.items()))
    object.__setattr__(made, "_enforce", _EnforceWith(made))
    object.__setattr__(made, "_base", None)
    return


def _shown(value: Any) -> str:
    """An option's value in a set's `repr`: a class by its qualified name."""
    return value.__qualname__ if isinstance(value, type) else repr(value)


def _restore(given: tuple[tuple[str, Any], ...]) -> EnforcedOptions:
    return with_options(**dict(given))
