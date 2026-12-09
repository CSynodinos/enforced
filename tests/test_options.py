"""
``with_options`` / ``EnforcedOptions`` (0.3.0, ``PLAN_0.3.0.md``): one set of options for every API a
library uses. A set's method is the plain API with the set's options under the call's own, so the
first tests compare the two, call by call; the rest are the set as a value.
"""
from typing import Annotated, Any
import copy
import dataclasses
import inspect
import pickle
import re
import threading
import warnings

import pytest

import enforced
import enforced._environment as environment
import enforced._options as options_module
from enforced import (
    Enforced, EnforcedOptions, InvalidDataError, InvalidDataWarning, dataclass, dispatch, dispatchmethod, enforce,
    enforce_class, make_dataclass, validate, validate_function, validate_record, with_options,
    )
from enforced._validator._class_rules import BASE_OPTIONS
from enforced._validator import api as api_module
from enforced._dataclass import api as dataclass_api
from enforced._dispatch import api as dispatch_api


class ShopError(InvalidDataError):
    pass


class ShopWarning(InvalidDataWarning):
    pass


class Base:
    pass


class Sub(Base):
    pass


@pytest.fixture(params = [1, 10 ** 6], ids = ["compiled", "general path"])
def tier(request, monkeypatch):
    monkeypatch.setattr(environment, "COMPILE_AFTER", request.param)
    return request.param


# ── the same outcomes as the plain API ───────────────────────────────────────

#* Which options each API takes, by hand: a change to an API's options shows here first.
TAKES = {
    "validate": {"allow_subclass", "check_return", "convert", "coerce", "deep", "on_error", "error", "warning"},
    "enforce": {"allow_subclass", "check_return", "convert", "coerce", "deep", "on_error", "error", "warning", "check_assignment"},
    "enforce_class": {"allow_subclass", "check_return", "convert", "coerce", "deep", "on_error", "error", "warning", "check_assignment"},
    "validate_function": {"allow_subclass", "check_return", "convert", "coerce", "deep", "on_error", "error", "warning"},
    "validate_record": {"allow_subclass", "convert", "coerce", "deep", "on_error", "error", "warning"},
    "dataclass": set(options_module._DEFAULTS),
    "make_dataclass": set(options_module._DEFAULTS),
    "dispatch": {"allow_subclass", "convert", "check_return", "on_error", "error", "warning"},
    "dispatchmethod": {"allow_subclass", "convert", "check_return", "on_error", "error", "warning"},
    "Enforced": {"allow_subclass", "check_return", "convert", "coerce", "deep", "on_error", "error", "warning", "check_assignment"},
    }


def test_what_each_api_takes_is_read_from_its_signature_and_listed_here_too():
    assert {api: set(names) for api, names in options_module._TAKES.items()} == TAKES


class Plain:
    """The plain APIs, each given the options of a set it takes: what a set's method must equal."""

    def __init__(self, **options: Any) -> None:
        self.options = options

    def _of(self, api: str) -> dict[str, Any]:
        return {name: value for name, value in self.options.items() if name in TAKES[api]}

    def validate(self, fn: Any) -> Any:
        return validate(fn, **self._of("validate"))

    def enforce(self, cls: Any) -> Any:
        return enforce(cls, **self._of("enforce"))

    def enforce_class(self, cls: Any) -> Any:
        return enforce_class(cls, **self._of("enforce_class"))

    def dataclass(self, cls: Any = None, **standard: Any) -> Any:
        return dataclass(cls, **standard, **self._of("dataclass"))

    def make_dataclass(self, name: str, fields: Any) -> Any:
        return make_dataclass(name, fields, **self._of("make_dataclass"))

    def validate_function(self, fn: Any, args: Any = (), kwargs: Any = None) -> Any:
        return validate_function(fn, args, kwargs, **self._of("validate_function"))

    def validate_record(self, spec: Any) -> Any:
        return validate_record({**self._of("validate_record"), **spec})

    def dispatch(self, fn: Any) -> Any:
        return dispatch(fn, **self._of("dispatch"))

    def dispatchmethod(self, fn: Any) -> Any:
        return dispatchmethod(fn, **self._of("dispatchmethod"))

    @property
    def Enforced(self) -> Any:
        return type("Enforced", (Enforced,), {"__slots__": ()}, **self._of("Enforced"))


SETS = [
    {},
    {"coerce": True},
    {"convert": False},
    {"coerce": True, "deep": True},
    {"allow_subclass": False},
    {"check_return": True},
    {"on_error": "warn"},
    {"on_error": "warn", "warning": ShopWarning, "coerce": True},
    {"error": ShopError, "deep": True},
    {"check_assignment": False},
    {"check_methods": False, "check_return": True},
    ]


def _calls(api: Any) -> list[Any]:
    """Calls of everything `api` (a set, or `Plain` with the same options) makes, right and wrong."""

    @api.validate
    def f(x: float, n: int = 0, tags: list[int] = [], base: Base = Base()) -> int:   # noqa: B006
        return "r" if x == 9 else n                                 # type: ignore[return-value]

    @api.enforce
    class Shelf:
        size: int = 0

        def __init__(self, label: str) -> None:
            self.label = label

        def put(self, n: int) -> int:
            return "r" if n == 9 else n                             # type: ignore[return-value]

    class Later:
        def go(self, n: int, tags: list[int] = []) -> int:          # noqa: B006
            return "r" if n == 9 else n                             # type: ignore[return-value]

    api.enforce_class(Later)

    class Model(api.Enforced):
        size: int = 0

        def put(self, n: int, tags: list[int] = []) -> int:         # noqa: B006
            return "r" if n == 9 else n                             # type: ignore[return-value]

    @api.dataclass
    class Order:
        qty: int
        tags: list[int] = dataclasses.field(default_factory = list)

        def scaled(self, by: float) -> float:
            return "r" if by == 9 else by                           # type: ignore[return-value]

    Frozen = api.dataclass(frozen = True)(type("Frozen", (), {"__annotations__": {"qty": int}}))
    Made = api.make_dataclass("Made", [("qty", int), ("tags", list[int], dataclasses.field(default = ()))])

    def loose(x: float, tags: list[int] = []) -> int:              # noqa: B006
        return "r" if x == 9 else x                                 # type: ignore[return-value]

    def chosen(anchor: object, n: int = 0) -> int:
        return n

    picked = api.dispatch(chosen)

    @picked.register
    def _(anchor: int, n: int = 0) -> int:
        return "r" if n == 9 else n                                 # type: ignore[return-value]

    class Host:
        def which(self, anchor: object, n: int = 0) -> int:
            return n

        which = api.dispatchmethod(which)

        @which.register
        def _(self, anchor: str, n: int = 0) -> int:
            return n

    record = lambda **given: api.validate_record({"object_name": "rec", "record": {"x": float, "tags": list[int]}, **given})
    shelf, model, order = (lambda: Shelf("a")), (lambda: Model()), (lambda: Order(1))
    return [
        lambda: f(1), lambda: f("1"), lambda: f(1.5, "2"), lambda: f(1, tags = ["1", 2]), lambda: f(True),
        lambda: f(1, 2, [], Sub()), lambda: f(9), lambda: f(1, 2, 3, 4, 5), lambda: f(),
        lambda: Shelf(1), lambda: shelf().put("2"), lambda: shelf().put(9), lambda: setattr(shelf(), "size", "3"),
        lambda: Later().go("1"), lambda: Later().go(1, ["2"]), lambda: Later().go(9),
        lambda: model().put("1"), lambda: model().put(1, ["x"]), lambda: model().put(9), lambda: setattr(model(), "size", "2"),
        lambda: Order("1"), lambda: Order(1, ["2"]), lambda: setattr(order(), "qty", "4"), lambda: order().scaled(1),
        lambda: order().scaled(9), lambda: Frozen("1"), lambda: Made("1"), lambda: Made(1, ["2"]),
        lambda: api.validate_function(loose, ("1",)), lambda: api.validate_function(loose, (1, ["2"])),
        lambda: api.validate_function(loose, (9,)),
        lambda: record(args = ("1",)), lambda: record(args = (1, ["x"])), lambda: record(args = ("1",), coerce = False),
        lambda: picked(1, "2"), lambda: picked(1, 9), lambda: picked("a", "2"), lambda: picked(True),
        lambda: Host().which("a", "1"), lambda: Host().which(1, "1"),
        ]


def _outcome(call: Any) -> tuple[Any, ...]:
    with warnings.catch_warnings(record = True) as seen:
        warnings.simplefilter("always")
        try:
            result: Any = ("returned", _plain_text(repr(call())))
        except Exception as e:
            entries = [(entry["type"], entry["loc"], entry["msg"]) for entry in e.errors()] if isinstance(e, InvalidDataError) else []
            result = (type(e).__name__, _plain_text(str(e)), entries)
    return result + (tuple((w.category.__name__, _plain_text(str(w.message))) for w in seen),)


def _plain_text(text: str) -> str:
    return re.sub(r"0x[0-9a-fA-F]+", "0x", text)


@pytest.mark.parametrize("given", SETS, ids = [repr(given) for given in SETS])
def test_through_a_set_every_call_ends_as_through_the_plain_api(given, tier):
    through_set = [_outcome(call) for call in _calls(with_options(**given))]
    through_plain = [_outcome(call) for call in _calls(Plain(**given))]
    assert len(through_set) == len(through_plain) == 40
    for number, (mine, plain) in enumerate(zip(through_set, through_plain)):
        assert mine == plain, f"call {number}"
    #* The calls are not all alike: options matter for most of them.
    assert len({repr(outcome) for outcome in through_set}) > 20


def test_the_sets_tried_give_different_outcomes():
    #* Otherwise the test above would compare a set with itself.
    seen = {repr([_outcome(call) for call in _calls(with_options(**given))]) for given in SETS}
    assert len(seen) == len(SETS)


# ── precedence: the call, then the set, then enforced's defaults ─────────────

class _Recorder:
    """Stands for a plain API: keeps the options it is given."""

    def __init__(self) -> None:
        self.given: dict[str, Any] = {}

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.given = {name: value for name, value in kwargs.items() if name in options_module._DEFAULTS}
        return None


#* method -> (where the plain API is looked up, its name there, how the method is called)
_METHODS: dict[str, Any] = {
    "validate": (api_module, "validate", lambda m, **o: m(lambda: None, **o)),
    "enforce": (api_module, "enforce", lambda m, **o: m(type("C", (), {}), **o)),
    "enforce_class": (api_module, "enforce_class", lambda m, **o: m(type("C", (), {}), **o)),
    "validate_function": (api_module, "validate_function", lambda m, **o: m(lambda: None, (), **o)),
    "dataclass": (dataclass_api, "dataclass", lambda m, **o: m(type("C", (), {}), **o)),
    "make_dataclass": (dataclass_api, "make_dataclass", lambda m, **o: m("C", [], **o)),
    "dispatch": (dispatch_api, "dispatch", lambda m, **o: m(lambda x: None, **o)),
    "dispatchmethod": (options_module, "_DispatchMethod", lambda m, **o: m(lambda self, x: None, **o)),
    }


def _other(name: str, value: Any) -> Any:
    """A value of option ``name`` other than ``value`` (its default): what a set changes it to."""
    if name == "on_error":
        return "warn" if value == "raise" else "raise"
    if name == "error":
        return ShopError if value is InvalidDataError else InvalidDataError
    if name == "warning":
        return ShopWarning if value is InvalidDataWarning else InvalidDataWarning
    return not value


@pytest.mark.parametrize("method", _METHODS)
def test_an_option_given_at_the_call_wins_over_the_set_and_the_set_over_the_default(method, monkeypatch):
    where, name, call = _METHODS[method]
    recorder = _Recorder()
    monkeypatch.setattr(where, name, recorder)
    takes = TAKES[method]
    for option, default in options_module._DEFAULTS.items():
        changed = _other(option, default)
        encore = with_options(**{option: changed})
        target = getattr(encore, method)
        call(target)
        #* The set's own, where the API takes it; left out where it doesn't.
        assert recorder.given == ({option: changed} if option in takes else {}), (method, option)
        if option in takes:
            call(target, **{option: default})
            assert recorder.given == {option: default}, (method, option)     # the call's
            call(target, **{option: None})
            assert recorder.given == {option: changed}, (method, option)     # None: the set's
    call(getattr(with_options(), method))
    assert recorder.given == {}                                 # nothing given: enforced's defaults


def test_enforce_through_a_set_wins_the_same_way(monkeypatch):
    recorder = _Recorder()
    monkeypatch.setattr(api_module, "enforce", recorder)
    encore = with_options(coerce = True, check_methods = False)
    encore.enforce(type("C", (), {}))
    assert recorder.given == {"coerce": True}                   # check_methods is not enforce's
    encore.enforce(type("C", (), {}), coerce = False, deep = True)
    assert recorder.given == {"coerce": False, "deep": True}


def test_validate_record_takes_the_records_keys_first():
    encore = with_options(coerce = True, error = ShopError, check_return = True)
    record = {"object_name": "r", "record": {"x": int}, "args": ("1",)}
    assert encore.validate_record(record) == ((1,), {})         # the set's coerce; check_return isn't a key
    with pytest.raises(ShopError):
        encore.validate_record({**record, "coerce": False})     # the record's own
    assert record == {"object_name": "r", "record": {"x": int}, "args": ("1",)}     # never changed


def test_precedence_in_what_a_call_does(tier):
    encore = with_options(coerce = True)

    @encore.validate
    def loose(n: int) -> int:
        return n

    @encore.validate(coerce = False)
    def strict(n: int) -> int:
        return n

    @with_options().validate(coerce = True)
    def given_here(n: int) -> int:
        return n

    assert loose("1") == 1 and given_here("1") == 1
    with pytest.raises(InvalidDataError):
        strict("1")


def test_dispatch_leaves_out_what_it_does_not_take():
    encore = with_options(coerce = True, deep = True, check_assignment = False, check_methods = False)

    @encore.dispatch
    def kind(value: object) -> str:
        return "other"

    @kind.register
    def _(value: int) -> str:
        return "int"

    assert kind(1) == "int" and kind("1") == "other"            # the anchor is never coerced


def test_enforced_through_a_set_hands_its_options_down_and_a_class_keyword_wins():
    encore = with_options(coerce = True, error = ShopError, check_methods = False)
    assert getattr(encore.Enforced, BASE_OPTIONS) == (True, False, True, True, False, "raise", ShopError, True, InvalidDataWarning)
    assert encore.Enforced is encore.Enforced and issubclass(encore.Enforced, Enforced)
    assert encore.Enforced.__qualname__ == "EnforcedOptions.Enforced" and encore.Enforced.__slots__ == ()

    class Account(encore.Enforced):
        def put(self, n: int) -> int:
            return n

    class Strict(Account, coerce = False):
        def take(self, n: int) -> int:
            return n

    assert Account().put("1") == 1
    with pytest.raises(ShopError):
        Strict().take("1")
    with pytest.raises(ShopError):
        Account().put("x")
    assert with_options(coerce = True, error = ShopError).Enforced is not encore.Enforced


def test_one_enforced_base_per_set_also_from_many_threads():
    encore = with_options(deep = True)
    seen: list[Any] = []
    barrier = threading.Barrier(8)

    def read() -> None:
        barrier.wait()
        seen.append(encore.Enforced)

    threads = [threading.Thread(target = read) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({id(base) for base in seen}) == 1


def test_exempt_through_a_set_is_the_one_mark():
    encore = with_options(coerce = True)
    assert encore.enforce.exempt is enforce.exempt

    @encore.enforce
    class Report:
        def add(self, n: int) -> int:
            return n

        @encore.enforce.exempt
        def loose(self, n: int) -> int:
            return n

    assert Report().add("1") == 1 and Report().loose("1") == "1"


def test_make_dataclass_through_a_set_belongs_to_the_module_that_calls_it():
    Made = with_options(coerce = True).make_dataclass("Made", [("n", int)])
    assert Made.__module__ == __name__ and Made("2").n == 2
    assert with_options().make_dataclass("Elsewhere", [("n", int)], module = "somewhere").__module__ == "somewhere"


def test_a_local_name_in_a_string_annotation_is_found_through_a_set():
    encore = with_options(coerce = True)

    class Local:
        pass

    @encore.validate
    def f(x: "Local") -> "Local":
        return x

    @encore.dataclass
    class Holder:
        item: "Local"

    class Model(encore.Enforced):
        def put(self, x: "Local") -> "Local":
            return x

    for call in (lambda: f(1), lambda: Holder(1), lambda: Model().put(1)):
        with pytest.raises(InvalidDataError, match = "Local"):
            call()
    assert isinstance(f(Local()), Local) and isinstance(Holder(Local()).item, Local) and isinstance(Model().put(Local()), Local)


# ── the set as a value ───────────────────────────────────────────────────────

def test_the_options_are_checked_where_the_set_is_made():
    with pytest.raises(TypeError, match = "coerse"):
        with_options(coerse = True)                             # type: ignore[call-arg]
    for wrong in ({"coerce": "yes"}, {"deep": 1}, {"check_methods": 0}):
        with pytest.raises(InvalidDataError, match = "must be True or False"):
            with_options(**wrong)
    with pytest.raises(InvalidDataError, match = "on_error"):
        with_options(on_error = "loud")                         # type: ignore[arg-type]
    with pytest.raises(InvalidDataError, match = "error must be"):
        with_options(error = ValueError)                        # type: ignore[arg-type]
    with pytest.raises(InvalidDataError, match = "warning must be"):
        with_options(warning = UserWarning)                     # type: ignore[arg-type]
    with pytest.raises(InvalidDataError, match = "must be True or False"):
        with_options().with_options(coerce = "yes")             # type: ignore[arg-type]


def test_it_cannot_be_changed():
    encore = with_options(coerce = True)
    for change in (lambda: setattr(encore, "coerce", False), lambda: setattr(encore, "_given", {}),
                   lambda: delattr(encore, "_given"), lambda: setattr(encore.enforce, "_set", None)):
        with pytest.raises(AttributeError):
            change()
    assert repr(encore) == "EnforcedOptions(coerce=True)"
    assert not hasattr(encore, "__dict__")


def test_with_options_on_a_set_makes_another_and_leaves_it_as_it_was():
    encore = with_options(coerce = True, error = ShopError)
    strict = encore.with_options(coerce = False, deep = True)
    assert repr(encore) == "EnforcedOptions(coerce=True, error=ShopError)"
    assert repr(strict) == "EnforcedOptions(coerce=False, deep=True, error=ShopError)"
    assert strict == with_options(coerce = False, error = ShopError, deep = True)
    assert encore.with_options() == encore and encore.with_options() is not encore


def test_its_repr_shows_the_options_as_they_were_given():
    assert repr(with_options()) == "EnforcedOptions()"
    assert repr(with_options(error = ShopError, on_error = "warn", coerce = False)) == (
        "EnforcedOptions(coerce=False, on_error='warn', error=ShopError)")       # in the parameters' order
    assert repr(EnforcedOptions(deep = True)) == "EnforcedOptions(deep=True)"


def test_two_sets_that_check_alike_are_equal_and_hash_alike():
    assert with_options(coerce = True, error = ShopError) == with_options(error = ShopError, coerce = True)
    assert hash(with_options(coerce = True, error = ShopError)) == hash(with_options(error = ShopError, coerce = True))
    #* A default written out checks as one left out.
    assert with_options(coerce = False) == with_options() and EnforcedOptions(deep = True) == with_options(deep = True)
    assert with_options(coerce = True) != with_options(deep = True)
    assert with_options() != "EnforcedOptions()" and len({with_options(), with_options(coerce = False)}) == 1


def test_it_is_no_context_manager():
    #* `with with_options(...):` would read as "everything in this block", which a set is not.
    encore = with_options(coerce = True)
    assert not hasattr(encore, "__enter__") and not hasattr(encore, "__exit__")
    with pytest.raises(TypeError):
        with encore:                                            # type: ignore[attr-defined]
            pass


def test_it_copies_and_pickles_as_itself():
    encore = with_options(coerce = True, error = ShopError, on_error = "warn")
    assert copy.copy(encore) is encore and copy.deepcopy(encore) is encore
    back = pickle.loads(pickle.dumps(encore))
    assert back == encore and repr(back) == repr(encore)


def test_an_error_raised_through_a_set_pickles_with_its_class():
    @with_options(error = ShopError).validate
    def f(n: int) -> int:
        return n

    try:
        f("a")
    except ShopError as e:
        back = pickle.loads(pickle.dumps(e))
        assert type(back) is ShopError and str(back) == str(e)       # (a local function: its origin comes back a stand-in)
    else:
        raise AssertionError("nothing was raised")


def test_the_methods_say_what_they_stand_for():
    #* An editor shows the overloads: every option of a method defaults to None, "the set's".
    for name in ("validate", "enforce_class", "dataclass", "make_dataclass", "validate_function", "dispatch",
                 "dispatchmethod", "with_options"):
        parameters = inspect.signature(getattr(EnforcedOptions, name)).parameters
        for option in options_module._DEFAULTS:
            if option in parameters:
                assert parameters[option].default is None, (name, option)
    assert inspect.signature(with_options).parameters.keys() == inspect.signature(EnforcedOptions).parameters.keys()
    assert list(inspect.signature(with_options).parameters) == list(options_module._DEFAULTS)
    assert enforced.with_options is with_options and enforced.EnforcedOptions is EnforcedOptions
    assert EnforcedOptions.dataclass.__dataclass_transform__["field_specifiers"] == (dataclasses.field, dataclasses.Field)


def test_a_set_adds_nothing_to_a_call():
    #* The wrapper a set's method makes is the plain API's: the same generated code.
    @with_options(coerce = True).validate
    def through_set(n: int) -> int:
        return n

    @validate(coerce = True)
    def plain(n: int) -> int:
        return n

    for _ in range(3):
        through_set(1), plain(1)
    assert through_set.__code__.co_code == plain.__code__.co_code
    assert through_set.__code__.co_names == plain.__code__.co_names


def test_annotated_checks_and_models_through_a_set(tier):
    from enforced.data_types import Port

    encore = with_options(coerce = True, error = ShopError)

    @encore.validate
    def serve(port: Port, workers: Annotated[int, lambda n: n > 0] = 1) -> int:
        return port

    assert serve("8080") == 8080
    with pytest.raises(ShopError, match = "invalid 'Port'"):
        serve(0)
    with pytest.raises(ShopError, match = "failed check"):
        serve(80, "-1")
