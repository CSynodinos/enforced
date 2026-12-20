"""Tests for value conversion (convert=True by default) and coercion (coerce=False by default)."""
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Any, Literal, NewType
from enforced import validate, enforce, dataclass, validate_record, InvalidDataError
import asyncio
import dataclasses
import datetime
import enum
import functools
import pathlib
import re
import uuid
import pytest


def _plain(e: BaseException) -> str:
    """Strip ANSI colour codes so messages can be matched as text."""
    return re.sub(r"\x1b\[[0-9;]*m", "", str(e))


def _same(result, expected) -> bool:
    return type(result) is type(expected) and result == expected


class Color(enum.Enum):
    RED = "red"
    GREEN = "green"


class Level(enum.IntEnum):
    LOW = 1
    HIGH = 2


# ═════════════════════════════════════════════════════════════════════════════
#  CONVERSION (on by default): the PEP 484 numeric tower, exact values only
# ═════════════════════════════════════════════════════════════════════════════

def test_int_to_float_converted():
    @validate
    def f(x: float) -> float:
        return x

    assert _same(f(1), 1.0)


def test_int_and_float_to_complex_converted():
    @validate
    def f(x: complex) -> complex:
        return x

    assert _same(f(2), 2 + 0j)
    assert _same(f(1.5), 1.5 + 0j)


def test_conversion_is_exact_only():
    @validate
    def f(x: float) -> float:
        return x

    assert _same(f(2**53), float(2**53))
    with pytest.raises(InvalidDataError):
        f(2**53 + 1)            # float can't represent it exactly


def test_huge_int_rejected_not_crashing():
    @validate
    def f(x: float) -> float:
        return x

    with pytest.raises(InvalidDataError):
        f(10**400)              # OverflowError inside the conversion must not leak


def test_bool_never_converted_to_number():
    @validate
    def f(x: float, y: complex) -> None:
        pass

    with pytest.raises(InvalidDataError):
        f(True, 1j)
    with pytest.raises(InvalidDataError):
        f(1.0, False)


def test_float_not_converted_to_int():
    @validate
    def f(x: int) -> int:
        return x

    with pytest.raises(InvalidDataError):
        f(1.0)                  # narrowing is coercion, not conversion
    with pytest.raises(InvalidDataError):
        f(1.5)


def test_convert_false_rejects():
    @validate(convert = False)
    def f(x: float) -> float:
        return x

    with pytest.raises(InvalidDataError):
        f(1)


def test_valid_values_passed_through_untouched():
    @validate
    def f(x: float, items: list[int]) -> tuple:
        return x, items

    value, items = 1.5, [1, 2]
    got_value, got_items = f(value, items)
    assert got_value is value and got_items is items


def test_keyword_arguments_converted():
    @validate
    def f(x: float, y: float) -> tuple:
        return x, y

    assert f(x = 1, y = 2) == (1.0, 2.0)
    assert all(type(v) is float for v in f(x = 1, y = 2))


def test_mixed_positional_and_keyword_converted():
    @validate
    def f(a: float, b: str, c: float = 0.5) -> tuple:
        return a, b, c

    a, b, c = f(1, "x", c = 3)
    assert _same(a, 1.0) and b == "x" and _same(c, 3.0)


def test_keyword_only_converted():
    @validate
    def f(*, k: float) -> float:
        return k

    assert _same(f(k = 4), 4.0)


def test_positional_only_converted():
    @validate
    def f(a: float, /) -> float:
        return a

    assert _same(f(4), 4.0)


def test_var_positional_converted():
    @validate
    def f(*args: float) -> tuple:
        return args

    result = f(1, 2.5, 3)
    assert result == (1.0, 2.5, 3.0) and all(type(v) is float for v in result)


def test_var_keyword_converted():
    @validate
    def f(**kwargs: float) -> dict:
        return kwargs

    assert f(a = 1, b = 2.5) == {"a": 1.0, "b": 2.5}
    assert type(f(a = 1)["a"]) is float


def test_union_keeps_value_valid_for_another_member():
    @validate
    def f(x: int | float) -> int | float:
        return x

    assert _same(f(1), 1)       # already an int: nothing to convert


def test_optional_float_converted():
    @validate
    def f(x: float | None) -> float | None:
        return x

    assert _same(f(3), 3.0)
    assert f(None) is None


def test_wrapped_annotations_converted():
    Meters = NewType("Meters", float)
    type Ratio = float

    @validate
    def f(a: Annotated[float, "unit"], b: Meters, c: Ratio) -> tuple:
        return a, b, c

    assert all(type(v) is float for v in f(1, 2, 3))


def test_literal_never_converted():
    @validate
    def f(x: Literal[1.0, 2.0]) -> None:
        pass

    f(1.0)
    with pytest.raises(InvalidDataError):
        f(1)


def test_strict_mode_still_converts():
    @validate(allow_subclass = False)
    def f(x: float) -> float:
        return x

    assert _same(f(1), 1.0)


def test_strict_mode_bool_for_int_rejected_even_with_coerce():
    @validate(allow_subclass = False, coerce = True)
    def f(x: int) -> int:
        return x

    with pytest.raises(InvalidDataError):
        f(True)


def test_return_value_converted_when_checked():
    @validate(check_return = True)
    def f() -> float:
        return 1

    assert _same(f(), 1.0)


def test_return_value_untouched_when_not_checked():
    @validate
    def f() -> float:
        return 1                # type: ignore[return-value]

    assert _same(f(), 1)


def test_async_arguments_and_return_converted():
    @validate(check_return = True)
    async def f(x: float) -> float:
        return 2

    assert _same(asyncio.run(f(1)), 2.0)


def test_class_decorator_methods_converted():
    @enforce
    class Shape:
        def __init__(self, side: float) -> None:
            self.side = side

        def scale(self, k: float) -> float:
            return self.side * k

        @staticmethod
        def unit(x: float) -> float:
            return x

        @classmethod
        def make(cls, side: float) -> "Shape":
            return cls(side)

    s = Shape(2)
    assert _same(s.side, 2.0)
    assert _same(s.scale(3), 6.0)
    assert _same(Shape.unit(1), 1.0)
    assert _same(Shape.make(5).side, 5.0)


def test_error_only_mentions_unconvertible_arguments():
    @validate
    def f(a: float, b: int) -> None:
        pass

    with pytest.raises(InvalidDataError) as exc:
        f(1, "x")
    msg = _plain(exc.value)
    assert "1 problem found in call" in msg
    assert "parameter b" in msg and "parameter a" not in msg


def test_failed_conversion_reports_original_value():
    @validate
    def f(x: float) -> None:
        pass

    with pytest.raises(InvalidDataError) as exc:
        f(True)
    assert "bool" in _plain(exc.value)


# ═════════════════════════════════════════════════════════════════════════════
#  DEFAULTS
# ═════════════════════════════════════════════════════════════════════════════

def test_int_default_for_float_accepted_and_converted():
    @validate
    def f(x: float = 0) -> float:
        return x

    assert _same(f(), 0.0)


def test_keyword_only_default_converted():
    @validate
    def f(*, x: float = 1) -> float:
        return x

    assert _same(f(), 1.0)


def test_converted_default_is_what_the_function_receives():
    @validate
    def f(a: int, x: float = 0, *, k: complex = 1) -> tuple:
        return x, k

    for _ in range(3):                                              # the first call, and the compiled wrapper
        x, k = f(1)
        assert type(x) is float and x == 0.0 and type(k) is complex and k == 1
    assert f(1, 2) == (2.0, 1) and type(f(1, k = 2)[1]) is complex


def test_the_function_given_to_validate_keeps_its_defaults():
    #* Review finding 25: the converted default used to be written into the function that was passed
    #* in, so calling validate(scale) changed what a plain scale() returned.
    def scale(x: float = 2, *, k: complex = 1) -> tuple:
        return x, k

    checked = validate(scale)
    assert type(scale()[0]) is int
    assert type(checked()[0]) is float and type(checked()[1]) is complex
    assert type(scale()[0]) is int and type(scale()[1]) is int      # the original is as it was written
    assert scale.__defaults__ == (2,) and scale.__kwdefaults__ == {"k": 1}
    assert checked.__wrapped__ is scale


def test_two_wrappers_of_one_function_do_not_depend_on_each_other():
    def scale(x: float = 2) -> float:
        return x

    strict, loose = validate(scale, convert = False), validate(scale)
    assert type(loose()) is float
    for _ in range(2):                                              # still a definition error, whatever ran first
        with pytest.raises(InvalidDataError) as exc:
            strict()
        assert exc.value.context == "definition"
    assert type(loose()) is float


def test_a_copy_with_converted_defaults_is_still_the_same_function():
    calls = []

    def outer(tag: str):
        def inner(x: float = 1, *items: int, k: float = 2) -> tuple:
            """doc"""
            calls.append(tag)                                       # a closure variable
            return x, items, k
        return inner

    inner = outer("a")
    inner.marker = "kept"                                           # type: ignore[attr-defined]
    checked = validate(inner)
    assert checked() == (1.0, (), 2.0) and type(checked()[0]) is float and type(checked()[2]) is float
    assert checked(3, 4, 5, k = 6) == (3.0, (4, 5), 6.0)
    assert calls == ["a"] * 4 and checked.__doc__ == "doc" and checked.marker == "kept"
    assert checked.__name__ == "inner" and "outer.<locals>.inner" in checked.__qualname__


def test_default_conversion_disabled_is_definition_error():
    @validate(convert = False)
    def f(x: float = 0) -> None:
        pass

    with pytest.raises(InvalidDataError) as exc:
        f()
    assert "definition" in _plain(exc.value)


def test_default_coerced_when_coerce_on():
    @validate(coerce = True)
    def f(x: int = "5") -> int:     # type: ignore[assignment]
        return x

    assert _same(f(), 5)


def test_unconvertible_default_still_definition_error():
    @validate
    def f(x: float = "a") -> None:  # type: ignore[assignment]
        pass

    with pytest.raises(InvalidDataError) as exc:
        f(1.0)
    assert "definition" in _plain(exc.value)


def test_defaults_of_wrapped_functions_not_rewritten():
    def inner(x: float = 0) -> float:
        return x

    @functools.wraps(inner)
    def outer(*args, **kwargs):
        return inner(*args, **kwargs)

    checked = validate(outer)
    checked()                       # accepted (convertible default)...
    assert outer.__defaults__ is None and inner.__defaults__ == (0,)   # ...but nothing was rewritten


# ═════════════════════════════════════════════════════════════════════════════
#  COERCION (off by default)
# ═════════════════════════════════════════════════════════════════════════════

UID = "12345678-1234-5678-1234-567812345678"

COERCIONS = [
    (int, "42", 42), (int, " -7 ", -7), (int, "1_000", 1000), (int, 3.0, 3),
    (float, "3.5", 3.5), (float, "1e3", 1000.0), (float, 2, 2.0),
    (complex, "1+2j", 1 + 2j),
    (bool, "true", True), (bool, "No", False), (bool, " on ", True), (bool, "0", False), (bool, 1, True), (bool, 0.0, False),
    (str, b"hi", "hi"), (str, bytearray(b"hi"), "hi"),
    (bytes, "hi", b"hi"), (bytes, bytearray(b"x"), b"x"),
    (Color, "red", Color.RED), (Level, 2, Level.HIGH),
    (list, (1, 2), [1, 2]), (tuple, [1, 2], (1, 2)), (set, [1, 1, 2], {1, 2}), (frozenset, (1,), frozenset({1})),
    (list[int], (1, 2), [1, 2]),
    (datetime.date, "2024-02-29", datetime.date(2024, 2, 29)),
    (datetime.datetime, "2024-01-01T10:00:00", datetime.datetime(2024, 1, 1, 10)),
    (datetime.time, "10:30", datetime.time(10, 30)),
    (datetime.datetime, datetime.date(2026, 10, 17), datetime.datetime(2026, 10, 17)),     # a date: its midnight
    (datetime.datetime, "2026-10-17", datetime.datetime(2026, 10, 17)),                    # ... as its text gives
    (Decimal, "1.10", Decimal("1.10")), (Decimal, 5, Decimal(5)),
    (Fraction, "1/3", Fraction(1, 3)),
    (uuid.UUID, UID, uuid.UUID(UID)),
    (pathlib.Path, "/tmp/x", pathlib.Path("/tmp/x")),
    ]


@pytest.mark.parametrize("annotation, value, expected", COERCIONS, ids = lambda v: repr(v)[:30])
def test_coercion_table(annotation, value, expected):
    @validate(coerce = True)
    def f(x: annotation):
        return x

    assert _same(f(value), expected)


REJECTED = [
    (int, "1.5"), (int, "abc"), (int, 3.5), (int, float("inf")), (int, float("nan")), (int, b"1"),
    (float, "abc"), (bool, "maybe"), (bool, 2), (bool, 0.5), (str, 1), (str, b"\xff"), (bytes, 1),
    (Color, "blue"), (list, "ab"), (list, {"a": 1}), (set, [[1]]),
    (datetime.date, "2024-13-01"), (uuid.UUID, "nope"), (Decimal, "abc"), (Decimal, True),
    (datetime.datetime, datetime.time(10, 30)), (datetime.datetime, 1760000000), (datetime.date, datetime.time(1)),
    ]


@pytest.mark.parametrize("annotation, value", REJECTED, ids = lambda v: repr(v)[:30])
def test_coercion_rejects(annotation, value):
    @validate(coerce = True)
    def f(x: annotation):
        return x

    with pytest.raises(InvalidDataError):
        f(value)


def test_a_date_for_a_datetime_only_under_coerce_and_everywhere_values_go():
    #* YAML reads an unquoted 2026-10-17 as a date: a datetime field takes it as midnight, as it takes
    #* the text "2026-10-17" (2026-10-18). Not a conversion: without coerce it is still a wrong type.
    from enforced import dataclass
    from enforced.data_types import AwareDatetime

    day = datetime.date(2026, 10, 17)
    midnight = datetime.datetime(2026, 10, 17)

    @validate
    def plain(x: datetime.datetime): return x

    @validate(coerce = True)
    def optional(x: datetime.datetime | None = None): return x

    @validate(coerce = True)
    def first_wins(x: datetime.date | datetime.datetime): return x

    @validate(coerce = True)
    def aware(x: AwareDatetime): return x

    @validate(coerce = True, deep = True)
    def items(x: list[datetime.datetime]): return x

    @dataclass(coerce = True)
    class Job:
        at: datetime.datetime

    with pytest.raises(InvalidDataError):
        plain(day)
    for _ in range(2):                                              # the general path, then the compiled wrapper
        assert _same(optional(day), midnight) and type(optional(day)) is datetime.datetime
        assert first_wins(day) is day                               # a date is a date: nothing to coerce
        assert items([day, "2026-10-18T01:00"]) == [midnight, datetime.datetime(2026, 10, 18, 1)]
        assert Job(at = day).at == midnight
        with pytest.raises(InvalidDataError, match = "time zone"):  # a naive midnight: refused with its reason
            aware(day)



# ── durations: text for a timedelta under coerce (2026-11-26, for cfgcast) ──────────────────

_TD = datetime.timedelta

DURATIONS = [
    ("500ms", _TD(milliseconds = 500)), ("30s", _TD(seconds = 30)), ("5m", _TD(minutes = 5)), ("2h", _TD(hours = 2)),
    ("1d", _TD(days = 1)), ("1w", _TD(weeks = 1)), ("1h30m", _TD(hours = 1, minutes = 30)),
    ("1h 30m", _TD(hours = 1, minutes = 30)), ("1.5h", _TD(hours = 1, minutes = 30)), ("-5m", -_TD(minutes = 5)),
    ("+5m", _TD(minutes = 5)), ("250us", _TD(microseconds = 250)), ("3µs", _TD(microseconds = 3)),
    ("1d2h3m4s", _TD(days = 1, hours = 2, minutes = 3, seconds = 4)), ("0.1s", _TD(microseconds = 100_000)),
    (" 30s ", _TD(seconds = 30)),
    ("PT30S", _TD(seconds = 30)), ("P1DT2H", _TD(days = 1, hours = 2)), ("P2W", _TD(weeks = 2)),
    ("PT0.5S", _TD(milliseconds = 500)), ("PT1.5H", _TD(hours = 1, minutes = 30)), ("-PT1M", -_TD(minutes = 1)),
    ("P1D", _TD(days = 1)),
    ("0:00:30", _TD(seconds = 30)), ("1 day, 2:03:04.5", _TD(days = 1, hours = 2, minutes = 3, seconds = 4.5)),
    ("-1 day, 23:59:59", _TD(seconds = -1)), ("3 days, 0:00:00", _TD(days = 3)),
    ]

#* What each refusal says (the reason, after "invalid 'timedelta': ").
_FORMS = 'not a duration: write it as "30s", "1h30m", "PT30S" or "0:00:30"'
_UNIT = 'write it with a unit: "30s", "5m"'
DURATION_REFUSALS = [
    (30, _UNIT), (30.0, _UNIT), ("30", _UNIT), ("-1.5", _UNIT),
    ("", 'empty: write it as "30s", "1h30m", "PT30S" or "0:00:30"'),
    ("5x", "unknown unit 'x': the units are w, d, h, m, s, ms, us"),
    ("5M", "unknown unit 'M': the units are w, d, h, m, s, ms, us"),
    ("1m1h", "the units go largest first, each once (1h30m, not 30m1h)"),
    ("1h1h", "the units go largest first, each once (1h30m, not 30m1h)"),
    ("P1Y", "years and months have no fixed length: write days or weeks (P30D, P4W)"),
    ("P1M", "years and months have no fixed length: write days or weeks (P30D, P4W)"),
    ("P", _FORMS), ("PT", _FORMS), ("P1DT", _FORMS), ("-", _FORMS), ("1h -5m", _FORMS), ("1h  30m", _FORMS),
    ("PT1.5H30M", "only the last part of an ISO duration may have a fraction"),
    ("1.0000001s", "finer than a microsecond"),
    ("999999999999d", "too large for a timedelta"),
    ]


@pytest.fixture(params = [1, 64], ids = ["compiled", "general"])
def both_paths(request, monkeypatch):
    """The compiled wrapper (made at the first call) and the general path (64 calls before it)."""
    import enforced._environment as environment
    monkeypatch.setattr(environment, "COMPILE_AFTER", request.param)


@pytest.mark.parametrize("text, expected", DURATIONS, ids = [t for t, _ in DURATIONS])
def test_a_duration_is_read_from_its_text(text, expected, both_paths):
    @validate(coerce = True)
    def wait(t: datetime.timedelta) -> datetime.timedelta:
        return t

    for _ in range(2):
        assert _same(wait(text), expected)


def test_what_str_of_a_timedelta_writes_reads_back():
    @validate(coerce = True)
    def wait(t: datetime.timedelta) -> datetime.timedelta:
        return t

    for value in (_TD(seconds = 1), -_TD(days = 3, microseconds = 7), _TD(days = 400, hours = 5, microseconds = 123_456),
                  _TD(0), -_TD(microseconds = 1), _TD.max, _TD.min, _TD(days = 1, seconds = 4, microseconds = 500_000)):
        assert _same(wait(str(value)), value), str(value)


@pytest.mark.parametrize("value, reason", DURATION_REFUSALS, ids = [repr(v) for v, _ in DURATION_REFUSALS])
def test_a_duration_that_is_refused_says_why(value, reason, both_paths):
    @validate(coerce = True)
    def wait(t: datetime.timedelta) -> datetime.timedelta:
        return t

    for _ in range(2):
        with pytest.raises(InvalidDataError) as e:
            wait(value)
        assert _plain(e.value).splitlines()[-1].strip() == (
            f"-> For parameter t of <Function wait>: invalid 'timedelta': {reason} (Value: {value!r})")
        assert e.value.errors()[0]["type"] == "invalid"


def test_a_bool_for_a_duration_is_a_wrong_type():
    @validate(coerce = True)
    def wait(t: datetime.timedelta) -> datetime.timedelta:
        return t

    with pytest.raises(InvalidDataError) as e:
        wait(True)
    assert "expected type: 'datetime.timedelta', got type 'bool' (Value: True)" in _plain(e.value)


def test_without_coerce_text_for_a_duration_is_refused_as_before(both_paths):
    @validate
    def wait(t: datetime.timedelta) -> datetime.timedelta:
        return t

    for _ in range(2):
        with pytest.raises(InvalidDataError) as e:
            wait("30s")
        assert _plain(e.value).splitlines()[-1].strip() == (
            "-> For parameter t of <Function wait>: expected type: 'datetime.timedelta', got type 'str' (Value: '30s')")
        assert wait(_TD(seconds = 3)) == _TD(seconds = 3)


def test_a_duration_everywhere_a_value_goes(both_paths):
    from enforced import Enforced

    @validate(coerce = True, deep = True)
    def many(ts: list[datetime.timedelta], m: dict[str, datetime.timedelta], o: datetime.timedelta | None = None) -> Any:
        return ts, m, o

    @dataclass(coerce = True)
    class Job:
        every: datetime.timedelta = "5m"                            # type: ignore[assignment]  # the default is coerced too

    class Timer(Enforced, coerce = True):
        after: datetime.timedelta

        def __init__(self, after: datetime.timedelta) -> None:
            self.after = after

    class Span(datetime.timedelta):
        pass

    @validate(coerce = True)
    def span(t: Span) -> Span:
        return t

    for _ in range(2):
        assert many(["1s", "2m"], {"a": "PT1H"}, "0:00:01") == (
            [_TD(seconds = 1), _TD(minutes = 2)], {"a": _TD(hours = 1)}, _TD(seconds = 1))
        assert many([], {}) == ([], {}, None)
        with pytest.raises(InvalidDataError) as e:
            many(["1s", 30], {"a": "5x"})
        assert [entry["loc"] for entry in e.value.errors()] == [["ts", 1], ["m", "a"]]
        assert "invalid 'timedelta': unknown unit 'x'" in _plain(e.value)

        assert Job().every == _TD(minutes = 5) and Job("1h").every == _TD(hours = 1)
        job = Job()
        job.every = "2h"                                            # type: ignore[assignment]
        assert job.every == _TD(hours = 2)
        with pytest.raises(InvalidDataError, match = "write it with a unit"):
            job.every = 30                                          # type: ignore[assignment]

        timer = Timer("3s")                                         # type: ignore[arg-type]
        assert timer.after == _TD(seconds = 3)
        with pytest.raises(InvalidDataError, match = "Attribute Timer.after"):
            timer.after = 4                                         # type: ignore[assignment]

        assert type(span("1s")) is Span and span("1s") == _TD(seconds = 1)



# ── a date takes no datetime (2026-11-26, for cfgcast: a day field kept a time) ─────────────

_DAY = datetime.date(2026, 10, 17)
_MIDNIGHT = datetime.datetime(2026, 10, 17)
_NOON = datetime.datetime(2026, 10, 17, 15, 30)
_AWARE = datetime.datetime(2026, 10, 17, tzinfo = datetime.timezone.utc)


def test_a_datetime_is_no_date_without_coerce(both_paths):
    from enforced import Enforced
    from typing import NamedTuple, TypedDict

    class Row(TypedDict):
        d: datetime.date

    class Pair(NamedTuple):
        d: datetime.date

    @validate
    def plain(d: datetime.date) -> Any: return d

    @validate
    def optional(d: datetime.date | None = None) -> Any: return d

    @validate(deep = True)
    def items(ds: list[datetime.date], row: Row | None = None, pair: Pair | None = None) -> Any: return ds

    @dataclass
    class Job:
        day: datetime.date

    class Plan(Enforced):
        day: datetime.date

    for _ in range(2):
        for value in (_MIDNIGHT, _NOON, _AWARE):
            with pytest.raises(InvalidDataError) as e:
                plain(value)
            assert "expected type: 'datetime.date', got type 'datetime.datetime'" in _plain(e.value)
            with pytest.raises(InvalidDataError):
                optional(value)
            with pytest.raises(InvalidDataError):
                Job(value)
        with pytest.raises(InvalidDataError) as e:
            items([_DAY, _NOON])
        assert e.value.errors()[0]["loc"] == ["ds", 1]
        with pytest.raises(InvalidDataError):
            items([], row = {"d": _NOON})
        with pytest.raises(InvalidDataError):
            items([], pair = Pair(_NOON))
        job = Job(_DAY)
        with pytest.raises(InvalidDataError):
            job.day = _NOON                                     # type: ignore[assignment]
        plan = Plan()
        with pytest.raises(InvalidDataError):
            plan.day = _MIDNIGHT                                # type: ignore[assignment]
        assert plain(_DAY) is _DAY and optional() is None and items([_DAY]) == [_DAY]


def test_what_still_takes_a_datetime(both_paths):
    class Day(datetime.date):                                   # a date subclass that is no datetime: a date
        pass

    @validate
    def either(d: datetime.date | datetime.datetime) -> Any: return d

    @validate
    def anything(d: object) -> Any: return d

    @validate
    def moment(d: datetime.datetime) -> Any: return d

    @validate
    def own(d: Day) -> Any: return d

    @validate
    def a_day(d: datetime.date) -> Any: return d

    for _ in range(2):
        assert either(_NOON) is _NOON and either(_DAY) is _DAY
        assert anything(_NOON) is _NOON and moment(_NOON) is _NOON
        assert a_day(Day(2026, 1, 2)) == Day(2026, 1, 2) and own(Day(2026, 1, 2)) == Day(2026, 1, 2)


def test_under_coerce_a_naive_midnight_is_its_day(both_paths):
    @validate(coerce = True)
    def day(d: datetime.date) -> Any: return d

    @validate(coerce = True)
    def moment(d: datetime.datetime) -> Any: return d

    @validate(coerce = True, deep = True)
    def days(ds: list[datetime.date]) -> Any: return ds

    @dataclass(coerce = True)
    class Job:
        day: datetime.date

    for _ in range(2):
        assert _same(day(_MIDNIGHT), _DAY)
        assert _same(day("2026-10-17"), _DAY) and _same(day(_DAY), _DAY)
        assert _same(day(moment(_DAY)), _DAY)                   # date -> datetime -> date: the value back
        assert days([_MIDNIGHT, "2026-10-18"]) == [_DAY, datetime.date(2026, 10, 18)]
        assert _same(Job(_MIDNIGHT).day, _DAY)


@pytest.mark.parametrize("value, reason", [
    (_NOON, "has a time (15:30:00): a date field takes a day"),
    (datetime.datetime(2026, 10, 17, 0, 0, 0, 1), "has a time (00:00:00.000001): a date field takes a day"),
    (_AWARE, "has a time zone: which day it is depends on where it is read"),
    ], ids = ["noon", "a microsecond", "aware midnight"])
def test_under_coerce_a_datetime_with_a_time_or_a_zone_is_refused_with_its_reason(value, reason, both_paths):
    @validate(coerce = True)
    def day(d: datetime.date) -> Any: return d

    for _ in range(2):
        with pytest.raises(InvalidDataError) as e:
            day(value)
        assert f"-> For parameter d of <Function day>: invalid 'date': {reason} (Value: " in _plain(e.value)
        assert e.value.errors()[0]["type"] == "invalid"


def test_coerce_off_by_default():
    @validate
    def f(x: int) -> int:
        return x

    with pytest.raises(InvalidDataError):
        f("42")


def test_coerce_includes_conversion():
    @validate(convert = False, coerce = True)
    def f(x: float) -> float:
        return x

    assert _same(f(1), 1.0)


def test_union_members_tried_in_declared_order():
    @validate(coerce = True)
    def f(x: int | float) -> int | float:
        return x

    @validate(coerce = True)
    def g(x: bool | int) -> bool | int:
        return x

    @validate(coerce = True)
    def h(x: int | bool) -> int | bool:
        return x

    assert _same(f("1.5"), 1.5)     # int fails to parse, float succeeds
    assert _same(g("1"), True)
    assert _same(h("1"), 1)


def test_conversion_tried_before_coercion():
    @validate(coerce = True)
    def f(x: bool | float) -> bool | float:
        return x

    assert _same(f(1), 1.0)         # lossless int -> float beats int -> bool


def test_literal_is_read_from_its_members_text_only():
    """0.5.3: under coerce, text is the member whose own text it is (tests/test_literal_union.py has the rest)."""
    @validate(coerce = True)
    def f(x: Literal[1, 2]) -> int:
        return x

    assert f("1") == 1
    with pytest.raises(InvalidDataError):
        f("01")
    with pytest.raises(InvalidDataError):
        f(1.0)


def test_return_value_is_never_coerced():
    """Coercion is for what comes in: a function that returns '7' for an int has a bug, which is reported."""
    @validate(check_return = True, coerce = True)
    def f(x: int) -> int:
        return str(x)               # type: ignore[return-value]

    for _ in range(2):              # the first call, then the generated wrapper
        with pytest.raises(InvalidDataError) as exc:
            f("7")                  # the argument is coerced to 7; the returned '7' isn't
        assert "For return value of <Function f>: expected type: 'int', got type 'str' (Value: '7')" in _plain(exc.value)


def test_return_value_still_converted_with_coerce():
    @validate(check_return = True, coerce = True, convert = False)
    def f() -> float:
        return 1                    # type: ignore[return-value]

    assert _same(f(), 1.0)          # coerce includes the lossless conversions, for return values too


def test_failed_coercion_message_shows_original_value():
    @validate(coerce = True)
    def f(quantity: int) -> None:
        pass

    with pytest.raises(InvalidDataError) as exc:
        f("abc")
    msg = _plain(exc.value)
    assert "quantity" in msg and "'abc'" in msg and "str" in msg


def test_coerce_keyword_and_varargs():
    @validate(coerce = True)
    def f(a: int, *rest: int, b: bool = False, **extra: float) -> tuple:
        return a, rest, b, extra

    assert f("1", "2", 3.0, b = "yes", z = "0.5") == (1, (2, 3), True, {"z": 0.5})


# ═════════════════════════════════════════════════════════════════════════════
#  DATACLASS
# ═════════════════════════════════════════════════════════════════════════════

def test_dataclass_converts_init_default_and_assignment():
    @dataclass
    class Point:
        x: float
        y: float = 0

    p = Point(1)
    assert _same(p.x, 1.0) and _same(p.y, 0.0)
    p.x = 5
    assert _same(p.x, 5.0)
    assert _same(Point(x = 2, y = 3).y, 3.0)


def test_dataclass_coerce_option():
    @dataclass(coerce = True)
    class Row:
        id: int
        active: bool
        color: Color

    r = Row("7", "yes", "green")
    assert _same(r.id, 7) and r.active is True and r.color is Color.GREEN
    r.id = "8"
    assert _same(r.id, 8)


def test_dataclass_convert_false():
    @dataclass(convert = False)
    class Point:
        x: float

    with pytest.raises(InvalidDataError):
        Point(1)
    p = Point(1.0)
    with pytest.raises(InvalidDataError):
        p.x = 2


def test_dataclass_failed_assignment_keeps_old_value():
    @dataclass
    class Point:
        x: float

    p = Point(1)
    with pytest.raises(InvalidDataError):
        p.x = "a"
    assert _same(p.x, 1.0)


def test_dataclass_frozen_and_slots_convert_on_init():
    @dataclass(frozen = True, slots = True)
    class Point:
        x: float

    assert _same(Point(1).x, 1.0)


def test_dataclass_replace_converts():
    @dataclass
    class Point:
        x: float

    assert _same(dataclasses.replace(Point(1.0), x = 2).x, 2.0)


def test_dataclass_kw_only_default_converted():
    @dataclass(kw_only = True)
    class Opts:
        timeout: float = 30

    assert _same(Opts().timeout, 30.0)


# ═════════════════════════════════════════════════════════════════════════════
#  validate_record
# ═════════════════════════════════════════════════════════════════════════════

def test_record_returns_converted_arguments():
    args, kwargs = validate_record({
        "object_name": "f", "record": {"a": float, "b": int}, "args": (1,), "kwargs": {"b": 2},
        })
    assert args == (1.0,) and type(args[0]) is float and kwargs == {"b": 2}


def test_record_valid_arguments_returned_as_given():
    items = [1, 2]
    args, kwargs = validate_record({"object_name": "f", "record": {"a": list}, "args": (items,)})
    assert args[0] is items and kwargs == {}


def test_record_does_not_mutate_input():
    supplied = {"a": 1}
    validate_record({"object_name": "f", "record": {"a": float}, "kwargs": supplied})
    assert type(supplied["a"]) is int


def test_record_flags():
    spec = {"object_name": "f", "record": {"a": int}, "kwargs": {"a": "9"}}
    with pytest.raises(InvalidDataError):
        validate_record(spec)
    assert validate_record({**spec, "coerce": True}) == ((), {"a": 9})
    with pytest.raises(InvalidDataError):          # cached checker for coerce=True must not leak
        validate_record(spec)
    with pytest.raises(InvalidDataError):
        validate_record({"object_name": "g", "record": {"a": float}, "kwargs": {"a": 1}, "convert": False})


def test_record_callable_defaults_left_alone():
    def f(x: float = 0) -> None: ...

    validate_record({"object_name": f, "record": {"x": float}})
    assert f.__defaults__ == (0,) and type(f.__defaults__[0]) is int


# ═════════════════════════════════════════════════════════════════════════════
#  REVIEW FINDINGS 12 AND 13
# ═════════════════════════════════════════════════════════════════════════════

class _Level(enum.IntEnum):
    OFF = 0
    ON = 1


class _Answer(enum.Enum):
    NO = False
    YES = True


def test_bool_is_not_coerced_to_an_enum_member_by_its_number():
    #* Finding 12: Level(True) is Level.ON, because True == 1. A bool is no number anywhere else.
    @validate(coerce = True)
    def f(level: _Level) -> _Level:
        return level

    assert f(1) is _Level.ON and f(0) is _Level.OFF and f(1.0) is _Level.ON and f(_Level.ON) is _Level.ON
    for value in (True, False):
        for _ in range(2):
            with pytest.raises(InvalidDataError) as e:
                f(value)
            assert "got type 'bool'" in _plain(e.value)

    @validate(coerce = True)
    def g(answer: _Answer, level: _Level | None = None) -> _Answer:
        return answer

    assert g(True) is _Answer.YES and g(False) is _Answer.NO        # a bool is what these members are
    with pytest.raises(InvalidDataError):
        g(True, True)

    @dataclass(coerce = True)
    class Switch:
        level: _Level

    assert Switch(1).level is _Level.ON
    with pytest.raises(InvalidDataError):
        Switch(True)


def test_union_conversion_follows_the_declared_order_with_a_model_among_the_members():
    from enforced.data_types import Email, Port

    #* Finding 13: every TypeModel member was tried before the numeric tower, whatever the order.
    @validate
    def number_first(x: float | Port) -> Any:
        return x

    @validate
    def model_first(x: Port | float) -> Any:
        return x

    for _ in range(3):
        assert _same(number_first(80), 80.0)
        assert _same(model_first(80), Port(80))
        assert _same(model_first(70000), 70000.0)                   # not a port: the next member takes it
        assert _same(number_first(Port(80)), Port(80)) and _same(model_first(1.5), 1.5)     # valid values are untouched

    @validate(coerce = True)
    def coerced_number_first(x: float | Port) -> Any:
        return x

    @validate(coerce = True)
    def coerced_model_first(x: Port | float) -> Any:
        return x

    @validate(coerce = True)
    def text_or_model(x: Email | int) -> Any:
        return x

    assert _same(coerced_number_first("80"), 80.0) and _same(coerced_model_first("80"), Port(80))
    assert _same(coerced_model_first(80), Port(80)) and _same(coerced_number_first(80), 80.0)
    assert _same(coerced_model_first("1.5"), 1.5)
    assert _same(text_or_model("a@b.co"), Email("a@b.co")) and _same(text_or_model("42"), 42)

    @validate(deep = True)
    def many(xs: list[float | Port]) -> Any:
        return xs

    assert many([80, Port(1), 2.5]) == [80.0, Port(1), 2.5] and type(many([80])[0]) is float


def test_single_model_still_converts_and_coerces_in_one_step():
    from enforced.data_types import Port

    @validate
    def f(port: Port) -> Port:
        return port

    @validate(coerce = True)
    def g(port: Port, other: Port | None = None) -> Port:
        return port

    assert _same(f(80), Port(80)) and _same(g("8080"), Port(8080)) and _same(g(80, "81"), Port(80))
    with pytest.raises(InvalidDataError):
        f("80")
    with pytest.raises(InvalidDataError) as e:
        g("70000")
    assert "invalid 'Port': must be between 1 and 65535" in _plain(e.value)


# ── one TypeModel: the converter written out (_one_model) ────────────────────────────────────────

def test_the_converter_of_one_model_answers_as_the_long_way():
    #* The converter of an annotation that is one TypeModel calls clean itself, where it went
    #* through four calls. It must answer exactly what they answered, for every kind of value.
    import enforced._validator._type_conversion as conversion
    from enforced import TypeModel
    FAILED = conversion.FAILED

    class Slug(TypeModel[str]):
        @classmethod
        def clean(cls, raw: str) -> str:
            if raw == "boom":
                raise RuntimeError("a bug in clean")                # not a refusal: it propagates
            if raw == "type":
                raise TypeError("refused with a TypeError")
            if raw == "math":
                raise ZeroDivisionError("refused with an ArithmeticError")
            if raw == "wrong":
                return 5                                           # type: ignore[return-value]  # not a str
            if not raw.replace("-", "").isalnum():
                raise ValueError("letters, digits and dashes")
            return raw.lower()

    class Text(str):
        pass

    class Level(TypeModel[int]):
        @classmethod
        def clean(cls, raw: int) -> int:
            if not 0 <= raw <= 9:
                raise ValueError("0 to 9")
            return raw

    def long_way(target: Any, coerce: bool, accept: Any) -> Any:
        step = conversion._model_step(target, coerce)

        def single(value: Any) -> Any:
            try:
                result = step(value)
            except (TypeError, ValueError, ArithmeticError):
                return FAILED
            return result if result is not FAILED and accept(result) else FAILED
        return single

    def outcome(converter: Any, value: Any) -> Any:
        conversion.REJECTED[:] = [None, None, None]
        try:
            result = converter(value)
        except Exception as e:
            return ("raised", type(e).__name__)
        reason = conversion.REJECTED[2] if conversion.REJECTED[0] is value else None
        return ("failed", reason) if result is FAILED else (type(result).__name__, result)

    for target, values in ((Slug, ["Ok-1", "not ok", "boom", "type", "math", "wrong", Text("Sub-Class"), Slug("kept"), 5, b"x", None]),
                           (Level, [3, 12, True, 3.0, "4", Level(2), -1])):
        for coerce in (False, True):
            for accept in (lambda v: True, lambda v: str(v) != "ok-1" and v != 3):
                fast, slow = conversion.build_converter((target,), True, coerce, accept), long_way(target, coerce, accept)
                for value in values:
                    assert outcome(fast, value) == outcome(slow, value), (target.__name__, coerce, value)


# ═════════════════════════════════════════════════════════════════════════════
#  AN ENUM MEMBER FROM THE TEXT OF ITS VALUE (0.2.2, PLAN_enum_text.md)
# ═════════════════════════════════════════════════════════════════════════════

class _Region(enum.Enum):
    EU = "eu"


class _Rank(enum.Enum):
    ONE = 1
    TWO = 2


class _Low(enum.IntEnum):
    LOW = 1


class _Auto(enum.Enum):
    X = enum.auto()
    Y = enum.auto()


class _Perm(enum.IntFlag):
    R = 1
    W = 2


class _Toggle(enum.Enum):
    ON = True
    OFF = False


class _Mixed(enum.Enum):
    A = "a"
    B = 2


class _Halves(enum.Enum):
    A = 2
    B = 2.5


class _Values(enum.Enum):
    DAY = datetime.date(2026, 1, 2)
    COST = Decimal("1.10")
    WAIT = datetime.timedelta(seconds = 30)
    HOME = pathlib.Path("/home")


class _Pair(enum.Enum):
    P = (1, 2)


class _Lenient(enum.Enum):
    ONE = 1
    OTHER = 0

    @classmethod
    def _missing_(cls, value: Any) -> Any:
        return cls.OTHER if isinstance(value, int) else None


ENUM_TEXTS = [
    (_Region, "eu", _Region.EU), (_Rank, "1", _Rank.ONE), (_Rank, "2", _Rank.TWO), (_Rank, " 2 ", _Rank.TWO),
    (_Low, "1", _Low.LOW), (_Auto, "1", _Auto.X), (_Auto, "2", _Auto.Y), (_Perm, "1", _Perm.R),
    (_Perm, "3", _Perm.R | _Perm.W), (_Mixed, "a", _Mixed.A), (_Mixed, "2", _Mixed.B), (_Halves, "2", _Halves.A),
    (_Halves, "2.5", _Halves.B), (_Values, "2026-01-02", _Values.DAY), (_Values, "1.10", _Values.COST),
    (_Values, "30s", _Values.WAIT), (_Values, "/home", _Values.HOME), (_Lenient, "7", _Lenient.OTHER),
    ] + [(_Toggle, text, _Toggle.ON) for text in ("true", "t", "yes", "y", "on", "1", "TRUE")] \
      + [(_Toggle, text, _Toggle.OFF) for text in ("false", "f", "no", "n", "off", "0")]


@pytest.mark.parametrize("enum_class, text, member", ENUM_TEXTS, ids = [f"{e.__name__}-{t}" for e, t, _ in ENUM_TEXTS])
def test_an_enum_member_is_read_from_the_text_of_its_value(enum_class, text, member, both_paths):
    @validate(coerce = True)
    def pick(x: enum_class) -> enum_class:                          # type: ignore[valid-type]
        return x

    for _ in range(2):
        assert pick(text) is member or pick(text) == member


ENUM_REFUSED = [(_Rank, "ONE"), (_Rank, "1.0"), (_Rank, "x"), (_Low, "LOW"), (_Auto, "X"), (_Region, "EU"),
                (_Mixed, "2.0"), (_Mixed, "B"), (_Toggle, "ON!"), (_Pair, "(1, 2)"), (_Pair, "1")]


@pytest.mark.parametrize("enum_class, text", ENUM_REFUSED, ids = [f"{e.__name__}-{t}" for e, t in ENUM_REFUSED])
def test_a_name_or_a_text_of_no_value_is_refused_as_before(enum_class, text, both_paths):
    #* By value only, never by name (the owner, 2026-12-06). The message is 0.2.1's.
    @validate(coerce = True)
    def pick(x: enum_class) -> None: ...                            # type: ignore[valid-type]

    for _ in range(2):
        with pytest.raises(InvalidDataError) as e:
            pick(text)
        assert _plain(e.value) == ("1 problem found in call:\n    -> For parameter x of <Function pick>: expected type: "
                                   f"'{__name__}.{enum_class.__qualname__}', got type 'str' (Value: {text!r})")


def test_enum_text_is_read_only_under_coerce(both_paths):
    for options in ({}, {"convert": False}, {"allow_subclass": False}):
        @validate(**options)
        def pick(x: _Rank) -> None: ...

        with pytest.raises(InvalidDataError):
            pick("1")

    @validate(coerce = True, allow_subclass = False)
    def strict(x: _Rank) -> _Rank:
        return x

    assert strict("1") is _Rank.ONE                                 # strict is about the type, and a member is one


def test_enum_text_in_a_union_follows_the_declared_order_and_items_name_their_place(both_paths):
    @validate(coerce = True)
    def first(x: _Rank | int) -> Any:
        return x

    @validate(coerce = True)
    def second(x: int | _Rank) -> Any:
        return x

    assert first("1") is _Rank.ONE and second("1") == 1 and type(second("1")) is int

    @validate(coerce = True, deep = True)
    def many(xs: list[_Rank]) -> list[_Rank]:
        return xs

    assert many(["1", "2", "1"]) == [_Rank.ONE, _Rank.TWO, _Rank.ONE]
    with pytest.raises(InvalidDataError) as e:
        many(["1", "ONE", "3"])
    assert [p["loc"] for p in e.value.errors()] == [["xs", 1], ["xs", 2]]


def test_a_bool_is_still_no_member_whose_value_is_a_number():
    #* The bool rule stays: "yes" is read as True only through a member whose value is a bool.
    @validate(coerce = True)
    def pick(x: _Rank) -> None: ...

    for value in (True, "yes", "true"):
        with pytest.raises(InvalidDataError):
            pick(value)
