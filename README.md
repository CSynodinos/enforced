<div align="center">

# enforced

**Runtime validation for Python, from the annotations you already write.**

[![PyPI](https://img.shields.io/pypi/v/enforced)](https://pypi.org/project/enforced/)
[![codecov](https://codecov.io/gh/CSynodinos/enforced/graph/badge.svg)](https://codecov.io/gh/CSynodinos/enforced)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)
![No dependencies](https://img.shields.io/badge/dependencies-none-2ea44f)
![Typed](https://img.shields.io/badge/typed-mypy%20%7C%20pyright-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

</div>

<!-- render: hero -->
```python
from enforced import validate

@validate
def greet(name: str, times: int = 1) -> str:
    return f"Hello, {name}! " * times

greet("Ana", 2)      # -> 'Hello, Ana! Hello, Ana! '
greet("Ana", "2")    # InvalidDataError, shown below
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/hero-dark.svg">
  <img alt="InvalidDataError: 1 problem found in call: for parameter times of greet, expected type int, got type str" src="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/hero-light.svg">
</picture>

Decorate a function, a class or a dataclass, and its type hints are checked on every call. No models, no schemas.

- ⚡ **Fast.** About 60 ns for a one-parameter call: under a third of pydantic's `validate_call`.
- 🎯 **Strict by default.** `"2"` never quietly becomes `2`, and `True` is not an `int`. Parsing is opt-in.
- 📋 **Every problem at once**, as readable text or as data for an API response.
- 🔍 **Deep when you ask.** `deep=True` checks every item of `list[int]`, `dict[str, list[float]]`, a `TypedDict` ...
- 🧩 **Drop-in dataclass.** Swap `from dataclasses import dataclass` for `from enforced import dataclass`.
- 📦 **No dependencies**: coloured messages come from the optional `enforced[colour]` extra (clitint, which has none either), and it is fully typed for mypy, pyright and your editor.

**Contents:** [Install](#install) · [Functions](#functions) · [Classes](#classes) · [Dataclasses](#dataclasses) · [Errors](#errors) · [What else](#what-else)

## Install

enforced needs Python 3.12 or later (tested on 3.12 to 3.15), and nothing else. It supports free-threaded Python (3.14t, with the GIL off): the suite and a thread stress test run on it in CI.

From PyPI:

```bash
pip install enforced              # with a d: "enforce" is an unrelated, older package
pip install "enforced[colour]"    # the same, with coloured messages (adds clitint)
```

Without the extra every message is plain text; everything else is the same.

From the source, with git:

```bash
git clone https://github.com/CSynodinos/enforced.git
cd enforced
pip install .            # or pip install -e ".[dev]" to work on it: an editable install, with pytest, mypy and clitint
```

## Functions

```python
from enforced import validate

@validate
def area(width: float, height: float) -> float:
    return width * height

area(3, 4)          # -> 12.0
area("3", None)     # InvalidDataError: both arguments are reported
```

Ints are accepted for a `float` and converted. Every kind of parameter is checked, `*args` and `**kwargs` included:

```python
from enforced import validate

@validate
def log(level: int, *parts: str, sep: str = " ") -> str:
    return sep.join(parts)

log(1, "a", "b")    # -> 'a b'
log(1, "a", 3)      # InvalidDataError: for parameter parts[1]
```

Async functions, generators, callable objects and `functools.partial` are checked too: [functions and classes](https://csynodinos.github.io/enforced/classes/).

## Classes

`@enforce` checks `__init__`, every method the class defines, property setters, and what is assigned to the attributes it annotates:

```python
from typing import Self
from enforced import enforce

@enforce
class Account:
    owner: str
    balance: float

    def __init__(self, owner: str, balance: float = 0) -> None:
        self.owner, self.balance = owner, balance

    def deposit(self, amount: float) -> Self:
        self.balance += amount
        return self

    @enforce.exempt                     # this one is left alone
    def dump(self, sink) -> None:
        print(self.owner, self.balance, file = sink)

account = Account("Ana").deposit(10)
account.balance                         # -> 10.0
Account(42)                             # InvalidDataError: for <Class Account>
account.deposit("lots")                 # InvalidDataError: for <Method Account.deposit>
account.balance = "lots"                # InvalidDataError: Attribute Account.balance of <Class Account>
account.note = "anything"               # not annotated: not checked
```

> [!WARNING]
> **Only annotations in the class body are checked.** `self.balance: float = balance` inside `__init__` is kept nowhere by Python at run time (PEP 526), so that attribute takes anything. Write `balance: float` in the class body.

Inherit from **`Enforced`** instead, and every class derived from it is checked, with the options as class keywords. `Self`, special methods, properties and what else `@enforce` does: [functions and classes](https://csynodinos.github.io/enforced/classes/).

## Dataclasses

`enforced.dataclass` takes every argument of the standard one, and checks construction, defaults, assignment and the methods:

<!-- render: dataclass -->
```python
from enforced import dataclass, field

@dataclass
class Order:
    item: str
    qty: int
    price: float = 0
    tags: list[str] = field(default_factory = list)

order = Order("pen", 3, 2)
order.price                           # -> 2.0
Order("pen", "3")                     # InvalidDataError: at construction
order.qty = "many"                    # InvalidDataError, shown below
order.qty                             # -> 3
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/dataclass-dark.svg">
  <img alt="InvalidDataError: 1 problem found in field assignment: field Order.qty, expected type int, got type str" src="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/dataclass-light.svg">
</picture>

`frozen`, `slots`, `kw_only`, `InitVar`, `__post_init__` and `dataclasses.replace()` work as usual, and `make_dataclass` builds one at run time.

## Errors

An `InvalidDataError` is a `TypeError` that lists every problem, and names the arguments that are missing:

<!-- render: errors -->
```python
from enforced import validate

@validate
def book(name: str, guests: int, night: str) -> None: ...

book("Ana", "two", 3)       # InvalidDataError: two problems
book("Ana")                 # InvalidDataError, shown below
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/errors-dark.svg">
  <img alt="InvalidDataError: missing required arguments guests and night" src="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/errors-light.svg">
</picture>

The problems are also data, in pydantic's shape, for an API response:

```python
from enforced import InvalidDataError, validate

@validate
def create_user(name: str, age: int) -> None: ...

try:
    create_user(name = 1, age = 30)
except InvalidDataError as error:
    entries = error.errors()

entries[0]["loc"], entries[0]["msg"]     # -> (['name'], "expected type: 'str', got type 'int'")
```

`error.json()` is the same as JSON text, `include_input=False` leaves the values out, and a `SecretStr` is always masked. `error.problems` holds each problem as an object (`kind`, `parameter`, `expected`, `value` ...). The text is only built when the error is printed.
Warnings instead of errors (`on_error="warn"`), and error and warning classes of your own: [errors and warnings](https://csynodinos.github.io/enforced/errors/).

## What else

- [**Validated values**](https://csynodinos.github.io/enforced/values/): checks of your own with `Annotated`, `TypeModel`s that validate and normalise (`Email`, `Url`, `Port`, `SecretStr`, `IpAddress` ...), and `Transform`, a value made of another.
- [**Conversion and collections**](https://csynodinos.github.io/enforced/conversion/): what `convert` and `coerce=True` turn into what (numbers, booleans, enums, dates, durations), and `deep=True` for every item of a collection.
- [**Errors and warnings**](https://csynodinos.github.io/enforced/errors/): every problem at once, as text or as data, `on_error="warn"`, your own error and warning types.
- [**Dispatch**](https://csynodinos.github.io/enforced/dispatch/): `singledispatch` on any annotation, tried in order, with unreachable versions refused.
- [**Utilities**](https://csynodinos.github.io/enforced/utilities/): `protect` for async calls, `to_json`, `validate_function` and `validate_record`.
- [**Options**](https://csynodinos.github.io/enforced/options/): every option and switch, and `with_options`, one set of options for a library.
- [**Performance and comparison**](https://csynodinos.github.io/enforced/performance/): against beartype and pydantic, and what a check costs.
- [**Limitations**](https://csynodinos.github.io/enforced/limitations/): what isn't checked, and why.

## More

- [The documentation site](https://csynodinos.github.io/enforced/): this page, each topic in full, and the changelog.
- [CHANGELOG](https://github.com/CSynodinos/enforced/blob/main/CHANGELOG.md): what changed in each release.
- Working on it: `pip install -e ".[dev]"`, then `bash run_tests.sh` (`--simulation` adds the scenario run) and `python tools/readme_examples.py` for the images.
- MIT licence.
