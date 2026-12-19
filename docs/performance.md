# Performance and comparison

How enforced compares with beartype and pydantic, and what a check costs.

## Compared with beartype and pydantic

**beartype** checks type hints at run time, and nothing more. **pydantic** parses data into models, with schemas and serialization. **enforced** works on your code as beartype does, with the parts of pydantic that fit: conversion, validated values, every problem reported, errors as data.

| | beartype | enforced | pydantic |
|---|---|---|---|
| What you write | decorate your code | decorate your code | models, or `validate_call` |
| `1` for a `float` | refused, unless you opt in | `1.0` | `1.0` |
| `True` for an `int` | accepted | refused | accepted (lax mode) |
| `"42"` for an `int` | refused | refused; `coerce=True` parses it | parsed (lax mode) |
| Items of a `list[int]` | one random item | every item with `deep=True` | every item |
| Errors | the first problem | every problem, as data or JSON | every problem, as data or JSON |
| Parsing, schemas, serialization | – | – | ✓ |
| Valid calls (this repo's benchmark, like for like) | 1.1× enforced's time | – | 1.9× enforced's time |
| Raising an error | 16× enforced's time | – | 1.7× faster |

Choose **beartype** for the widest coverage of the typing spec at the lowest cost, **pydantic** for data that arrives as JSON, and **enforced** to check your own code strictly, with conversion and errors you can return to a client.

## Performance

A function called 64 times gets a wrapper generated for its exact signature: one inlined `isinstance` per parameter on a valid call. Until then it runs on the general path, so code called a few times never pays to compile.

| CPython 3.14, Ryzen 9 9900X | Cost |
|---|---|
| Checked call, 1 parameter | about 60 ns |
| Dataclass construction, 6 fields | 0.41 µs |
| Dataclass field assignment | 0.06 µs |
| Raising and catching an error | about 0.6 µs |
| `deep=True`, `list[int]` × 1,000 | about 9 µs |

`python tests/benchmark.py --quick` compares it with pydantic, beartype, typeguard and attrs on your machine.
