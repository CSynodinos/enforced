# Utilities

Safe asynchronous calls, values as JSON, and validation without a decorator.

## Safe asynchronous calls

`protect` awaits a coroutine and gives back `Ok(value)` or `Err(error)`, ready for `match`. Only `Exception` is caught, so cancellation goes through:

```python
import asyncio
from enforced import Err, Ok, protect

async def fetch(user_id: int) -> str:
    if user_id < 0:
        raise LookupError("no such user")
    return "Ana"

async def main() -> list[str]:
    out = []
    results = await asyncio.gather(protect(fetch(1)), protect(fetch(-1)))
    for r in results:
        match r:
            case Ok(user):    # user: str
                out.append(f"got {user}")
            case Err(error):  # error: LookupError
                out.append(f"failed: {error}")
    return out

asyncio.run(main())     # -> ['got Ana', 'failed: no such user']
```

For boilerplate result unwrapping from protected coroutines, use `unwrap_protected`. It takes out what a result holds: the value of an `Ok`, or the exception of an `Err`, returned rather than raised. To a type checker, `Err` is generic in its exception, and `protect` returns `Ok[T] | Err[Exception]`, so the result here is `str | Exception`:

```python
import asyncio
from enforced import protect, unwrap_protected  # Ok and Err are removed from boilerplate needed

async def fetch(user_id: int) -> str:
    if user_id < 0:
        raise LookupError("no such user")
    return "Ana"

async def main() -> list[str | Exception]:
    return [unwrap_protected(r) for r in await asyncio.gather(protect(fetch(1)), protect(fetch(-1)))]

asyncio.run(main())     # -> ['Ana', LookupError('no such user')]
unwrap_protected(5)     # InvalidDataError: neither an Ok nor an Err
```

## To JSON

`to_json` writes dataclasses, models, a `Transform`'s value, enums, dates, `Decimal`, `UUID` and paths, and masks a `SecretStr`, which `json.dumps` would write in full:

```python
from datetime import datetime
from enforced import dataclass, to_json
from enforced.data_types import Email, SecretStr

@dataclass
class Login:
    user: Email
    password: SecretStr
    at: datetime

to_json(Login("ana@example.com", "s3cret", datetime(2026, 10, 22, 9, 30)))   # -> '{"user": "ana@example.com", "password": "**********", "at": "2026-10-22T09:30:00"}'
```

## Validate without a decorator

`validate_function(fn, args, kwargs)` checks one call and makes it, `enforce_class(cls)` enforces a class that is already defined, and `validate_record(spec)` checks a call described as data, with annotations as strings that are parsed and never run:

```python
from enforced import validate_function, validate_record

def area(width: float, height: float) -> float:
    return width * height

validate_function(area, (3, 4))         # -> 12.0
validate_function(area, ("3", 4))       # InvalidDataError, and area never runs
validate_record(
    {
        "object_name": "create_user",
        "record": {"name": "str", "score": "float | None"},
        "kwargs": {"name": "Ana", "score": 7}
        }
    )                     # -> ((), {'name': 'Ana', 'score': 7.0})
```
