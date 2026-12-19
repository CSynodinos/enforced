# Errors and warnings

What an `InvalidDataError` holds, errors as data, warnings instead of errors, and error and warning classes of your own.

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

## Warnings instead of errors

For code that already runs, `on_error="warn"` reports what fails as an `InvalidDataWarning` and lets the call go ahead:

<!-- render: warning -->
```python
from enforced import validate

@validate(on_error = "warn")
def label(n: int) -> str:
    return f"#{n}"

label("7")          # InvalidDataWarning, shown below
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/warning-dark.svg">
  <img alt="InvalidDataWarning: 1 problem found in call: for parameter n of label, expected type int, got type str" src="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/warning-light.svg">
</picture>

On a terminal the file, line and warning type are coloured too, and a `warnings.formatwarning` of your own takes over as usual.

## Your own error type

A library's callers can catch the library's error: every API takes `error=`, a subclass of `InvalidDataError`. Misusing a decorator still raises enforced's own.

```python
from enforced import InvalidDataError, validate

class ShopError(InvalidDataError):
    pass

@validate(error = ShopError)
def checkout(order_id: int) -> None: ...

checkout("42x")         # ShopError: still an InvalidDataError, and a TypeError
```

## Your own warning type

The same for `on_error="warn"`: every API takes `warning=`, a subclass of `InvalidDataWarning`. Your callers can filter it alone, and a filter on `InvalidDataWarning` covers it too. It has no effect under `on_error="raise"`.

```python
from enforced import InvalidDataWarning, validate

class ShopWarning(InvalidDataWarning):
    pass

@validate(on_error = "warn", warning = ShopWarning)
def checkout(order_id: int) -> None: ...

checkout("42x")         # ShopWarning: still an InvalidDataWarning, and the call goes ahead
```
