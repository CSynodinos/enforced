# Conversion and collections

What is converted, what is parsed under `coerce=True`, and checking the items of collections with `deep=True`.

## Conversion and coercion

Only a value that fails its check is ever touched.

- **Conversion** (`convert=True`, the default) is lossless: `int` to `float` (when exact) and to `complex`. A `bool` is never a number.
- **Coercion** (`coerce=True`, off by default) parses as well, like pydantic's lax mode:

```python
from enum import Enum
from enforced import validate

class Mode(Enum):
    FAST = "fast"

@validate(coerce = True)
def configure(port: int, debug: bool, mode: Mode) -> tuple:
    return port, debug, mode

configure("8080", "yes", "fast")    # -> (8080, True, <Mode.FAST: 'fast'>)
configure("80.5", "yes", "fast")    # InvalidDataError: 80.5 is no whole number
```

A `timedelta` is read from text: `"30s"`, `"1h30m"`, `"PT30S"`, or what `str(timedelta)` writes (`"0:00:30"`). A bare number is refused, since seconds or milliseconds would be a guess:

```python
from datetime import timedelta
from enforced import validate

@validate(coerce = True)
def schedule(every: timedelta) -> timedelta:
    return every

schedule("1h30m")    # -> datetime.timedelta(seconds=5400)
schedule(30)         # InvalidDataError: invalid 'timedelta': write it with a unit: "30s", "5m"
```

Units are lower case (`us`, `ms`, `s`, `m`, `h`, `d`, `w`), largest first, each once, with one optional sign in front (`-5m`). In ISO 8601, years and months are refused, because they have no fixed length. A value finer than a microsecond, or too large for a `timedelta`, is refused, never rounded.

**A `date` takes no `datetime`**, though `datetime` is a subclass of `date`, just as `int` takes no `bool`. Under `coerce`, a naive midnight is its day; a time or a time zone is refused with the reason. Write `date | datetime` to take both.

```python
from datetime import date, datetime
from enforced import validate

@validate(coerce = True)
def due(day: date) -> date:
    return day

due(datetime(2026, 10, 17))           # -> datetime.date(2026, 10, 17)
due(datetime(2026, 10, 17, 15, 30))   # InvalidDataError: has a time (15:30:00): a date field takes a day
```

<details>
<summary>What coercion converts</summary>

| From | To | Example |
|---|---|---|
| `str` | `int`, `float`, `complex` | `" -7 "` → `-7`, `"1e3"` → `1000.0` |
| `str` | `bool` | `true/false`, `yes/no`, `on/off`, `t/f`, `y/n`, `1/0` |
| `int`, `float` | `bool` | `0` and `1` only |
| `float` | `int` | whole numbers only: `3.0` → `3` |
| `str` ↔ `bytes` | | UTF-8 |
| a value | an `Enum` member | `"red"` → `Color.RED`; text read as a member value's type: `"1"` → `Level.ONE` (by value, never by name) |
| `str` | a `Literal` member | the member whose own text it is, first in the order written: `"3"` → `3` for `Literal[3, 4]`; a bool member as `bool` reads text (`"yes"` → `True`). Never stripped or parsed: `" 3"`, `"03"` and `"1"` for `Literal[1.0]` are refused, and `None` is never made of text. In a union it comes after every other member: `"3"` for `float \| Literal[3]` is `3.0` |
| `list`, `tuple`, `set`, `frozenset` | each other | `(1, 2)` → `[1, 2]` |
| `str` | `datetime`, `date`, `time` | ISO 8601 |
| `date` | `datetime` | midnight, no time zone |
| `datetime` | `date` | a naive midnight only |
| `str` | `timedelta` | `"500ms"`, `"1h30m"`, `"PT30S"`, `"0:00:30"`; never a number |
| `str` | `Decimal`, `Fraction`, `UUID`, `Path` | `"1.10"` → `Decimal("1.10")` |

In a union, conversions are tried before coercions, members in the order written. Defaults are converted too. Return values are converted but never coerced.

</details>

## Checking collection items

By default only the container is checked, so a call stays cheap whatever the data. `deep=True` checks every item at every depth and points at each bad one:

<!-- render: deep -->
```python
from enforced import validate

@validate(deep = True)
def report(prices: dict[str, list[float]], window: tuple[int, int]) -> None: ...

report({"apple": [1.5, "n/a"]}, (1, 2))           # InvalidDataError: prices['apple'][1]
report({"apple": [1.5, "n/a"], 3: []}, (1, 2, 3))  # InvalidDataError, shown below
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/deep-dark.svg">
  <img alt="InvalidDataError: 3 problems found in call, at prices['apple'][1], at a key 3 and at window" src="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/deep-light.svg">
</picture>

Lists, sets, tuples, dicts, the `collections.abc` types, `TypedDict`, `NamedTuple`, unions and recursive aliases are covered. Converted items go into a **new** container; the caller's is never changed. Iterators and generators are never consumed.

With `coerce`, a list given for a `set[X]`, `frozenset[X]` or `tuple[X, ...]` (or any of these for another) is converted, items and all. A bad item is named by its place in what was given:

```python
from enforced import validate

@validate(coerce = True, deep = True)
def label(tags: set[int]) -> set[int]:
    return tags

label(["1", "2", "2"])    # -> {1, 2}
label(["1", "x", "y"])    # InvalidDataError: tags[1] and tags[2]
```
