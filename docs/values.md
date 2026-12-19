# Validated values

Checks of your own with `Annotated`, values that validate and normalise themselves (`TypeModel`), the built-in ones, and `Transform`.

## Validated values

When the type isn't enough, add a check with `Annotated`. It accepts by returning a truthy value, and refuses by returning a falsy one or raising `ValueError`:

```python
from typing import Annotated
from enforced import validate

@validate
def scale(factor: Annotated[int, lambda x: x > 0]) -> int:
    return factor * 2

scale(3)            # -> 6
scale(-2)           # InvalidDataError: invalid 'int': failed check x > 0
```

To validate **and** normalise, write a `TypeModel`. Its instances *are* the base type, at run time and for type checkers:

<!-- render: model -->
```python
from enforced import TypeModel, validate

class Username(TypeModel[str]):
    @classmethod
    def clean(cls, raw: str) -> str:
        name = raw.strip().lower()
        if not name.isalnum():
            raise ValueError("letters and digits only")
        return name

@validate
def register(user: Username) -> str:
    return user

register(" Ana99 ")      # -> Username('ana99')
register("a b")          # InvalidDataError, shown below
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/model-dark.svg">
  <img alt="InvalidDataError: invalid Username: letters and digits only" src="https://raw.githubusercontent.com/CSynodinos/enforced/main/assets/readme/model-light.svg">
</picture>

`clean` returns the normalised value, or refuses with `ValueError(reason)`.

Built-in TypeModels, from `enforced.data_types`:

| Type | Accepts | Stored as |
|---|---|---|
| `Email` | `name@example.com` | domain lower-cased |
| `Url` | `http`/`https`, any host | scheme and host lower-cased; `.host`, `.port`, `.path` ... |
| `Slug` | `my-post-2` | stripped and lower-cased |
| `PhoneNumber` | E.164: `+44 20 7946 0958` | `+442079460958` |
| `SecretStr` | any text | shown as `'**********'`; `.get_secret_value()` returns it |
| `Port` | 1 to 65535 | `int`; `str()` and f-strings show the number |
| `IpAddress` | IPv4 or IPv6: `2001:DB8::0001` | canonical text, `2001:db8::1`; `.version`, `.is_private`, `.is_loopback` |
| `HostPort` | `host:port`: `db.local:5432`, `[::1]:5432` | host lower-cased; `.host`, `.port` (a `Port`) |
| `NonEmptyStr`, `AwareDatetime` | text that isn't blank, a `datetime` with a time zone | as given |
| `Probability`, `Percentage`, `Number` | 0–1, 0–100, a finite number | `float` |
| `PositiveNumber`, `NegativeNumber`, `NonNegativeNumber` | a finite number of that sign (no `inf`, no `nan`; `PositiveFloat` and the like take `inf`) | `float` |
| `PositiveInt`, `NegativeInt`, `NonNegativeInt` | what the name says | `int` |

```python
from enforced import dataclass
from enforced.data_types import SecretStr, Url

url = Url(" HTTPS://Shop.Example:8443/items ")
url                       # -> Url('https://shop.example:8443/items')
url.port                  # -> 8443

@dataclass
class Login:
    user: str
    password: SecretStr

Login("ana", "hunter2")   # -> Login(user='ana', password=SecretStr('**********'))
```

A `SecretStr` stays out of reprs, logs and error messages, but it is still a `str`: code that reads its characters gets the real text.

```python
from enforced.data_types import HostPort, IpAddress, Port

target = HostPort(" DB.Local:5432 ")
target                         # -> HostPort('db.local:5432')
target.port                    # -> Port(5432)
f"listening on {target.port}"  # -> 'listening on 5432'
IpAddress("2001:DB8::0001")    # -> IpAddress('2001:db8::1')
IpAddress("10.0.0.0/8")        # ValueError: must be one address, not a network (10.0.0.0/8)
```

An `IpAddress` is one address: a network, a scope (`%eth0`) and a port are refused, each with its reason. `HostPort` needs a port, and an IPv6 host in brackets.

### A value made of another: `Transform`

A `TypeModel` *is* its value. A `Transform[In, Out]` *holds* one of another type: it is made of an `In` by its `transform` hook and keeps only the Out result, as `.value`. What was given is gone.

```python
from datetime import timedelta
from enforced import Transform, validate


# Transform[InType, OutType]
class Timeout(Transform[str, timedelta]):
    @classmethod
    def transform(cls, raw: str) -> timedelta:
        number, unit = raw[:-1], raw[-1:]
        if not number.isdigit() or unit not in ("s", "m", "h"):
            raise ValueError("write it as 30s, 5m or 2h")
        return timedelta(seconds = int(number) * {"s": 1, "m": 60, "h": 3600}[unit])


@validate
def wait(timeout: Timeout) -> float:
    return timeout.value.total_seconds()


wait("5m")              # -> 300.0
wait(Timeout("2h"))     # -> 7200.0
Timeout("30s")          # -> Timeout(datetime.timedelta(seconds=30))
wait("soon")            # InvalidDataError: invalid 'Timeout': write it as 30s, 5m or 2h
wait(300)               # InvalidDataError: expected type: 'Timeout' | 'str', got type 'int'
```

Type converters are a common pattern (click's `ParamType`, `argparse(type=...)`, attrs converters, pydantic's validators). What `Transform` does differently: **both types are in the annotation, and both are checked.** The raw value is tested against `In` before the hook runs and the result against `Out` after it. Items are included (`Transform[list[str], Config]` refuses `["a", 1]`), whatever the function's options. What the hook returns is converted as a return value is (`10` for an `Out` of `float` is `10.0`, items included; text is never parsed). A hook that still returns the wrong thing is a bug in the hook, and a plain `TypeError` says so.

The other libraries trust the converter, `Transform` does not. And the wait function receives the `Timeout`, not a bare `timedelta`, so static checkers see the truth: the parameter is what the annotation says at the callsite.

- **An instance passes through**, and is the only thing taken with `convert=False` or by a `dispatch` anchor. With `coerce=True` the raw value is coerced to an `In` first (`"3"` for a `Transform[int, ...]`).
- **The hook refuses with `ValueError(reason)`**, as a model's `clean` does. A `TypeError` or `ArithmeticError` it raises is a refusal too, named in the message (`invalid 'Timeout': TypeError: ...`); anything else propagates. Where `In` is a model or another `Transform` (`Transform[Email, str]`), a refused raw value reads `invalid 'Domain': Email refused it: ...`. Keep the hook pure: it can run for a value that is then refused.
- **Instances are frozen**: `value` can't be reassigned, though what it holds may change (a `BytesIO` does). They compare and hash by class and value, pickle with their value (the hook isn't run again), and `to_json` writes the value.
- `Timeout.__input_type__` and `Timeout.__output_type__` are the two types. A base may leave one open (`class Parsed(Transform[str, T])`) for its subclasses to fill in.

**A hook that returns no `Out`** raises what the class's `wrong_output` gives: by default that `TypeError`. A library whose users write another method (here `parse`) can name it, with an error of its own:

```python
from enforced import Transform, validate


class UsageError(Exception):
    pass


class TextTransform[T](Transform[str, T]):
    @classmethod
    def parse(cls, text: str) -> T:
        raise NotImplementedError

    @classmethod
    def transform(cls, raw: str) -> T:
        return cls.parse(raw)

    @classmethod
    def wrong_output(cls, raw: str, out: object, expected: str) -> BaseException:
        return UsageError(f"{cls.__name__}.parse must return {expected}, not {type(out).__name__}")


class Count(TextTransform[int]):
    @classmethod
    def parse(cls, text: str) -> int:
        return text                     # the bug: text, not a number


@validate
def repeat(times: Count) -> int:
    return times.value


repeat("3")             # UsageError: Count.parse must return int, not str
```

It is told the raw value, what the hook returned and `Out` as messages show it, and is called on that failure only. What it returns (or raises) reaches the caller as it is, wherever the class is met, whatever its class: never taken for a refused value, not even a `ValueError`.

A raw value that isn't an `In` yet is made one first, under the function's options, and then handed to the hook. Made directly (`Seconds(2)`) the class converts as the default options do, but never parses:

```python
from datetime import timedelta
from enforced import Transform, validate

class Seconds(Transform[float, timedelta]):
    @classmethod
    def transform(cls, raw: float) -> timedelta:
        return timedelta(seconds = raw)

@validate
def pause(length: Seconds) -> float:
    return length.value.total_seconds()

@validate(coerce = True)
def pause_parsed(length: Seconds) -> float:
    return length.value.total_seconds()

@validate(convert = False)
def pause_exactly(length: Seconds) -> float:
    return length.value.total_seconds()

pause(1.5)                      # -> 1.5
# an int is converted to a float, then transformed
pause(2)                        # -> 2.0
pause("2")                      # InvalidDataError: text is parsed only with coerce=True
# parsed to 2.5, then transformed
pause_parsed("2.5")             # -> 2.5
pause_exactly(Seconds(1.5))     # -> 1.5
pause_exactly(1.5)              # InvalidDataError: with convert=False only an instance is taken
Seconds(2)                      # -> Seconds(datetime.timedelta(seconds=2))
Seconds("2")                    # TypeError: never parsed here, there is no coerce=True to give
```

Unions and TypeModels work too!

```python
from enforced import Transform
from enforced.data_types import Number


class ComplexNumber(Transform[Number, complex]):
    @classmethod
    def transform(cls, raw: Number) -> complex:
        return complex(raw)


class RawComplexUnion(Transform[int | float, complex]):
    @classmethod
    def transform(cls, raw: int | float) -> complex:
        return complex(raw)


complex_instance = ComplexNumber(3)         # 3 is converted to 3.0, a Number
complex_instance_2 = ComplexNumber(4.5)
raw_union_instance = RawComplexUnion(5)
raw_union_instance_2 = RawComplexUnion(3.14)
try:
    ComplexNumber("7")
except TypeError as error:
    print(error)

print(complex_instance)
print(complex_instance_2)

```
