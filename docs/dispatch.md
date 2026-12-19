# Dispatch

`functools.singledispatch` with every annotation enforced checks, versions in the order you register them.

## Dispatch

`dispatch` is `functools.singledispatch` with every annotation enforced checks. Versions are tried **in the order you register them**, and the first whose first parameter takes the value is called, as in a `match` statement. The base comes last.

A `match` statement over values of different shapes:

```python
def describe(value):
    match value:
        case "json" | "yaml":
            return f"a format: {value}"
        case str():
            return f"text: {value}"
        case list() as lst if all(isinstance(i, int) for i in lst):
            return "numbers"
        case list() as lst if all(isinstance(i, str) for i in lst):
            return "words"
        case int() as n if n < 0:
            return "a negative number"
        case int():
            return "a number"
        case {"id": int() as order_id, "total": float()}:
            return f"order {order_id}"
        case _:
            raise ValueError("bad input")


describe("json")                 # -> 'a format: json'
describe("csv")                  # -> 'text: csv'
describe([1, 2])                 # -> 'numbers'
describe(["a"])                  # -> 'words'
describe([])                     # -> 'numbers'
describe(-3)                     # -> 'a negative number'
describe(7)                      # -> 'a number'
describe(True)                   # -> 'a number'
describe({"id": 1, "total": 9.5})   # -> 'order 1'
describe({"id": "one"})          # ValueError
```

The same with `dispatch`:

```python
from typing import Annotated, Literal, TypedDict
from enforced import dispatch

class Order(TypedDict):
    id: int
    total: float

@dispatch
def describe(value) -> str:     # base case
    raise ValueError("bad input")

@describe.register
def _(value: Literal["json", "yaml"]) -> str:     # a few values of str: before str itself
    return f"a format: {value}"

@describe.register
def _(value: str) -> str:
    return f"text: {value}"

@describe.register
def _(value: list[int]) -> str:                   # the items decide
    return "numbers"

@describe.register
def _(value: list[str]) -> str:
    return "words"

@describe.register
def _(value: Annotated[int, lambda n: n < 0]) -> str:
    return "a negative number"

@describe.register
def _(value: int) -> str:
    return "a number"

@describe.register
def _(value: Order) -> str:                       # a dict of that shape
    return f"order {value['id']}"

describe("json")                 # -> 'a format: json'
describe("csv")                  # -> 'text: csv'
describe([1, 2])                 # -> 'numbers'
describe(["a"])                  # -> 'words'
describe([])                     # -> 'numbers'
describe(-3)                     # -> 'a negative number'
describe(7)                      # -> 'a number'
describe(True)                   # ValueError
describe({"id": 1, "total": 9.5})   # -> 'order 1'
describe({"id": "one"})          # ValueError
```

The two differ on `True`: `case int()` matches it, because a `bool` is an `int` to Python, while the `int` version doesn't take it, so it reaches the base.

**The order matters, and a version that can never be chosen is refused** at registration, with everything that blocks it. `str` takes every text, so `Literal["json", "yaml"]` must come before it, and `int` takes every integer, so `Annotated[int, lambda n: n < 0]` must come before that:

<!-- render: unreachable -->
```python
from typing import Annotated, Literal
from enforced import dispatch

@dispatch
def kind(value) -> str:
    return "other"

@kind.register
def _(value: str) -> str:   # <- blocks Literal["json", "yaml"]: they are also str
    return "text"

@kind.register
def _(value: int) -> str:   # <- blocks Annotated[int, lambda n: n < 0]: it is also int
    return "a number"

@kind.register                                    # InvalidDataError, shown below (one union: a refusal names one version)
def _(value: Literal["json", "yaml"] | Annotated[int, lambda n: n < 0]) -> str:
    return "a format or a negative number"
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/unreachable-dark.svg">
  <img alt="InvalidDataError: version 3 can never be chosen: json and yaml are taken by version 1 (str), and an int with its checks by version 2 (int)" src="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/unreachable-light.svg">
</picture>

A `match` statement runs an unreachable `case` silently.

A `TypeModel` at the top of an anchor takes the text its `clean` accepts, and the version gets the model. A value that no version takes raises one error with each candidate's reason:

<!-- render: dispatch -->
```python
from enforced import dispatch
from enforced.data_types import Email

@dispatch
def send(to: Email) -> str:
    return f"mail to {to}"

@send.register
def _(to: list[Email]) -> str:
    return f"mail to {len(to)} people"

send("Ana@Example.com")           # -> 'mail to Ana@example.com'
send(42)                          # InvalidDataError, shown below
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/dispatch-dark.svg">
  <img alt="InvalidDataError: 2 problems found in dispatch: each version refuses 42" src="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/dispatch-light.svg">
</picture>

<details>
<summary>More on dispatch</summary>

| Anchor | Takes |
|---|---|
| a class, `int \| str`, `None` | an instance (exactly that class with `allow_subclass=False`) |
| `list[int]`, `dict[str, T]`, `tuple[int, str]`, a TypedDict, a NamedTuple | the value and every item in it |
| `Literal["json", "yaml"]` | those values |
| `Annotated[int, check]` | an `int` every check accepts |
| a `TypeModel` | an instance, or a raw value its `clean` accepts |
| a `Transform` | an instance only: the hook is never run to choose a version |
| `type[Animal]` | the class `Animal` or a subclass |
| a `@runtime_checkable` Protocol | what has its methods |

- The other parameters of a version are checked as `@validate` checks them, and an error from them names the version (`<Version 2 (str) of <Function describe>, line 16>`).
- `list[Email]` takes `Email`s, not texts: only an anchor that *is* a model validates.
- An iterator is never read, so `Iterator[int]` and `Iterator[str]` can't be told apart.
- `register(list[int])(fn)` and `register(list[int], fn)` give the anchor explicitly; `describe.dispatch(value)` is the version that would run; `describe.registry()` lists them.
- In a class, use `dispatchmethod`: the anchor is the parameter after `self` or `cls`.
- Options: `allow_subclass`; `convert` and `check_return` for the other parameters; `on_error`, `error`.
- A version chosen by its class alone costs what `singledispatch` does; one chosen by items walks them.

</details>
