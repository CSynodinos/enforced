# Changelog

All notable changes to enforced. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
the project uses [semantic versioning](https://semver.org/) (before 1.0, a minor or patch release may still change
the API; such changes are listed under **Changed** and marked **breaking**).

## [0.5.3] - 2026-12-20

What cfgcast 0.2.0's fuzz and soak tests found (`PLAN_0.5.3.md`).

### Added

- **An int, float or bool `Literal` is read from text under `coerce`**, as `int` is: `"3"` is `3` for
  `Literal[3, 4]`, and a bool member takes what the bool coercion reads (`"yes"` is `True`). Text matches a member's
  own text exactly, never stripped or parsed (`" 3"`, `"03"`, and `"1"` for `Literal[1.0]` are refused); `None` is
  never made of text. In a union it comes after every other member, so nothing accepted before changes: `"3"` for
  `float | Literal[3]` is still `3.0`. Both tiers, `deep` items, dataclass fields, `InitVar`, `validate_record`.
  Without `coerce` nothing changed.

### Fixed

- **A class with a metaclass of its own (an ABC, an Enum, a Protocol), made at run time, was never freed** until 4096
  newer annotations had evicted it: the cache of unpacked annotations held it strongly. It now goes with its last user,
  as a plain class did.
- **Annotations written in classes made at run time stayed cached** until evicted (about 30 KB a class, 60 MB at the
  limit). Deep nodes are now shared by an annotation's shape, so each class's own `dict[str, list[int]]` goes with it
  (2000 classes: 60 MB -> 43 KB). The first call of a `deep=True` function got faster with it (5 parameters,
  decorated and called once: about 315 -> 84 µs). On 3.13 a union such as `dict[...] | None` written in such a
  class is still kept until evicted: 3.13's unions take no weak reference.

## [0.5.2] - 2026-12-20

### Changed

- **`import enforced` is a third faster** on every Python (23.1 -> 15.2 ms on 3.14, measured from a native disk):
  what only one path needs is imported on that path. `json` and `pickle` with an error's `json()` and pickling;
  `enforced.data_types` only when it is imported (`to_json` no longer loads it), and `ipaddress` / `urllib.parse` when a
  `Url`, `IpAddress` or `HostPort` checks or reads a value; `decimal` and `fractions` at the first `TypeModel[...]`;
  `dispatch`, `dispatchmethod`, `with_options`, `EnforcedOptions`, `protect`, `unwrap_protected`, `Ok` and `Err` at
  their first use (PEP 562; `from enforced import *`, `dir()` and type checkers see them as before); the duration
  patterns of `coerce` at the first duration. Nothing on a checking path changed (the differential fuzz is clean).

## [0.5.1] - 2026-12-19

### Changed

- **Faster.** No outcome or message changed (the differential fuzz against 0.5.0 is clean); the figures are CPython 3.14.
  - Calls that leave out a default or pass keywords: the generated wrapper hands the arguments on one by one where it
    can, and a call that leaves out trailing defaults stays in the fast lane (`f(1)` for `f(x, y=3)`: 125 -> 84 ns).
    Dataclass construction gains the same way (`Point(1, 2.0)`: 318 -> 229 ns).
  - The first call of a function: the checks compiled for an annotation are shared by every function that uses one of
    the same shape (decorated and called once, 5 parameters: 64 -> 37 µs; 12 parameters in a fresh process: 218 -> 62 µs).
  - Errors as data: `e.errors()` and `e.json()` 10-20% faster, `str(e)` about 5%.
  - `deep=True` on nested data: a wrong item deep in a list of `TypedDict` rows is found from the row the check stopped
    at, not by going over every good row again (20 nested payloads with one bad item: 124 -> 43 µs; valid: 33 -> 26 µs).
- **The README is short**, as kremy's is: each topic in full is a page of the
  [documentation site](https://csynodinos.github.io/enforced/), and the examples of every page are run by the tests.
- **The benchmark has a "Complex workloads" section**: nested payloads, nested containers, an 8-parameter API signature,
  a 10-field record, and two wrong calls of those.

## [0.5.0] - 2026-12-19

### Added

- **`PositiveNumber`, `NegativeNumber`, `NonNegativeNumber`** in `enforced.data_types` (for daemonlib's timeouts and
  grace periods): a finite number of that sign. They are `Number` with a sign check after it, so `inf`, `-inf` and `nan`
  are refused by the finite check first (`failed check isfinite`), and the wrong sign by its own (`failed check x >= 0`).
  An int becomes a float, as for `Number`. The `*Float` types still take an infinity, as before.

### Changed

- **The soak test measures a leak by allocated blocks, not resident memory.** The first weekly run failed on resident
  memory (182 -> 236 MB in 45 minutes on 3.14 with the GIL) while objects, classes and `sys.getallocatedblocks()` were
  flat: the allocator keeping arenas, not a leak (tracemalloc agrees). `blocks` is now the check for what the collector
  doesn't track; resident memory fails only if it doubles.

## [0.4.0] - 2026-12-12

### Added

- **`IpAddress` and `HostPort`** in `enforced.data_types` (for kremy). `IpAddress` is an IPv4 or IPv6 address held as
  its canonical text (`"2001:DB8::0001"` is `"2001:db8::1"`), with `.version`, `.is_private` and `.is_loopback`; a
  network, a scope and a port are refused, each with its own reason. `HostPort` is `host:port` (`db.local:5432`,
  `[::1]:5432`): a host as `Url` takes one, a port as `Port` does; a name is lower-cased, an IPv6 host written as
  `IpAddress` writes it and the port as a plain number, so one endpoint is one value. `.host`, and `.port` as a `Port`.
- **Python 3.15** is supported and tested (Linux and Windows in CI, and the classifier). The suite, the simulation, the
  fuzz and the stress scripts pass on 3.15.2, and the fuzz's outcomes compare equal with 3.14's.
- **Lazy imports on 3.15** (PEP 810, `__lazy_modules__`): `json`, `pickle`, `ipaddress`, `urllib.parse` and the data
  types are loaded where they are first needed (an error's `json()`, pickling, `to_json`, a `Url` checking a value).
  `import enforced` on 3.15 goes from 32.6 to 28.2 ms (native disk, the median of 41 runs); 3.12 to 3.14 are unchanged.
- **A soak test** (`tests/stress/soak.py --minutes N`): the thread groups round after round, with live objects, live
  classes, every bounded cache and memory sampled after each round; it fails on a count that keeps growing. Weekly in
  CI (`soak.yml`, 3.14t and 3.14), and a short run in the suite.
- **A thread-sanitizer workflow** (`tsan.yml`, by hand): CPython built free-threaded with `--with-thread-sanitizer`, the
  suite and `threads.py` under it, the reports uploaded for triage.

### Fixed

- **`str()` of an `int`, `float` or `complex` model was its repr**: `str(Port(80))` and `f"on {port}"` gave
  `Port(80)`. They give `80` now; the repr is unchanged. A model with a `__repr__` of its own is still shown by it.
  (`str`, `bytes`, `Decimal` and `Fraction` models already printed their value.)
- **A race on the free-threaded build, found by the soak test**: a first call made from another thread in the moment
  between a checker publishing its plan and calling itself ready went the full way, and a call that couldn't be bound
  was an `"error"` in `errors()` instead of a `"binding"` (the same message). `check_inputs` takes a published plan as
  ready. Seen once in 9 rounds of 48 threads on 3.14t; a test opens the moment by hand.
- **A message showed a `type` alias with its module or qualname on 3.15** (`tuple[__main__.Vec, int]`,
  `__main__.Box[int]`, `f.<locals>.Loc`, where 3.14 writes `Vec`, `Box[int]`, `Loc`). Messages read the same on every
  version again.

## [0.3.2] - 2026-12-10

### Added

- **Free-threaded Python is supported** (3.14t, with the GIL off; the classifier
  `Programming Language :: Python :: Free Threading :: 3 - Stable`). CI runs it on Linux and Windows: the suite there,
  and on Linux also the general path, the simulation and the stress scripts. A step fails if the GIL is on. `tests/stress/threads.py` puts many threads on
  every piece of shared state: the first call, the compile, a dataclass's `__setattr__`, `Self` routing, the caches and
  `dispatch`.

### Fixed

- **The call count that decides the compile lost calls under threads.** `calls += 1` is not atomic with the GIL off:
  128 calls from 32 threads left 20 of 24 functions uncompiled (on the general path, correct but slower). The count is
  an `itertools.count` now, for a wrapper and for a dataclass's `__setattr__`.
- **A wrapper was generated once per racing thread** (up to 25 identical copies for one function). One thread
  generates it now. The lock is never waited on: a thread that doesn't get it takes the general path for that call,
  so the compile can't hang. Decorating costs about 0.1 µs more for it; calls cost the same.


0.3.0 was tagged but never published to PyPI, so its changes (below) ship in this release.

### Added

- **Python 3.12 is supported** (`requires-python = ">=3.12"`). The package imported `ReadOnly`, `TypeIs` and
  `is_protocol` from `typing` (3.13's), and copied functions with a sixth argument that 3.12 doesn't take. The 3.13
  names are stand-ins on 3.12 (`enforced/_compat.py`), and the two behaviours 3.12 does differently are handled: its
  `Annotated[...]` cache keeps the classes `Self` routes made at run time (now built without the cache), and
  `dataclass(slots = True)` leaves the methods' `super()` cells on the old class. The whole suite passes on 3.12,
  3.13 and 3.14.
- **The colour extra needs clitint 0.2.0**, which installs on Python 3.12 (0.1.x declared 3.13 only): `colour`
  and `dev` pin `clitint>=0.2.0`.
- **Windows in CI.** The suite runs on `windows-latest` with 3.13 and 3.14, next to Linux.
- **Coverage on Codecov**: the test workflow sends the coverage of the suite (Linux, 3.14) to Codecov, and the
  README has its badge. `pytest-cov` is in the dev extra.

## [0.3.0] - 08/12/2026

### Added

- **`with_options(...)`: one set of options for every API a library uses.** A library built on enforced passed
  the same options (its error class, its warning class, `coerce`, `deep`) at every decorator. A set takes them once,
  and its methods are enforced's APIs with them filled in:

  ```python
  encore = enforced.with_options(error = ConfigError, coerce = True)

  @encore.validate
  def load(path: Path, retries: int = 3) -> Settings: ...

  @encore.dataclass(frozen = True)
  class Settings: ...

  strict = encore.with_options(coerce = False)      # a second set, made from the first
  ```

  Every API has its method (`validate`, `enforce` with `encore.enforce.exempt`, `enforce_class`, `dataclass`,
  `make_dataclass`, `validate_function`, `validate_record`, `dispatch`, `dispatchmethod`), and `encore.Enforced` is a
  base class whose subclasses inherit the set's options. An option given at the call wins over the set's, and the
  set's over the defaults; an option an API doesn't take is left out for it (`dispatch` and `coerce`). It is not a
  global setting: only code that goes through the set gets its options. The set (`EnforcedOptions`) is checked where
  it is made, can't be changed, compares equal to a set with the same options, pickles, and is no context manager.
  A method makes what the plain API makes: nothing is added to a call. mypy (unlike pyright) doesn't read
  `@encore.dataclass` as a dataclass maker, nor `encore.Enforced` as a base (README, Limitations).

- **`Transform.wrong_output(raw, out, expected)`: a subclass's own error for a hook that returns no `Out`.** It was
  always enforced's `TypeError`, which names `transform` (`Count.transform must return int, not str`). A library
  whose users write another method (kremy's `TextTransform.parse`) had to override the undocumented
  `__enforced_build__` to say so. Now the class method is called with the raw value, what the hook returned and `Out`
  as messages show it, and what it returns (or raises) is raised as it is: at a direct construction, a parameter,
  `validate_record`, a dataclass field, an attribute, an item of a `deep` collection. No converter takes it for a
  refused value, whatever its class. By default it is the same `TypeError` as before, and it is called on that
  failure only: a hook that returns an `Out` costs nothing more. (One wrong call with `deep` on a list ran the hook
  twice before the error was raised; it runs once now, the default error included.)

### Changed

- **What a `Transform`'s hook returns is converted to `Out`**, as a return value is: the numeric tower, items
  included, never parsed. A hook that returned `10` for an `Out` of `Number` (or `float`) was refused as a broken
  hook (`must return Annotated[float, isfinite], not int`), where a parameter annotated `Number` takes `10`; now the
  instance holds `10.0`. A result that still isn't an `Out` (text for an `int`, a `bool` for an `int`) is the same
  `TypeError` as before.

## [0.2.3] - 2026-12-06

### Fixed

- **A first call from several threads at once could fail with `TypeError: argument of type 'NoneType' is not
  iterable`.** When two threads made the first call to one checked function, both prepared its checker, and the
  second cleared the layout of the checks (`kw_plan`, `required_at`) while the first was reading it. Now nothing is
  cleared before it is laid out again; both lay out the same. Seen on Python 3.13 in the simulation's thread check
  (`validate_record` from 8 threads), in about 1 run of 75; a test now holds it deterministically.

## [0.2.2] - 2026-12-06

### Added

- **With `coerce`, an Enum member is read from the text of its value, whatever the value's type.** It was found
  from text only when the member's value was text itself, so no text ever made a member of `class Level(Enum): ONE
  = 1`, an `IntEnum`, an `IntFlag`, `auto()` members or bool-valued members. Now a text that is no member's value is
  read as each member value's type in turn, with that type's own coercion, and the class is called with the result:

  ```python
  class Level(Enum):
      ONE = 1
      TWO = 2

  @validate(coerce = True)
  def run(level: Level) -> Level: ...

  run("2")      # -> <Level.TWO: 2>
  run("TWO")    # InvalidDataError, as before: by value only, never by name
  ```

  The class decides, as Python's own lookup does: aliases, a flag's combinations (`"3"` for `R | W`), `_missing_`.
  A bool is still made a member only where a member's own value is a bool (`"yes"` for `ON = True`). Only under
  `coerce`, and only after the class refused the text: valid calls are unaffected, and a text that is still refused
  gets the same message as in 0.2.1.

### Changed

- **Errors render faster.** A wrong-type message is kept as a template per parameter and type of the wrong value,
  and a number's `repr` is taken at once: one wrong argument of two, raised and rendered, 2.15 → 1.78 µs on the dev
  machine (3.14). The benchmark's "errors, rendered" column is 8% faster on average, up to 20% for several wrong
  arguments. A deep check finds a bad item faster: a bad first item in `list[int]` of 1,000, 24 → 21 µs. Every
  message is byte-identical; valid calls are unchanged. The class of a wrong value made at run time is never kept
  in a template, so nothing keeps it alive.

## [0.2.1] - 2026-11-28

### Fixed

- **A list coerced to a `set[X]`, `frozenset[X]` or `tuple[X, ...]` names its failing items** (`deep = True`,
  `coerce = True`). When every item was good the list was converted, but when one failed the problem blamed the
  container (`expected type: 'set', got type 'list'`, `loc` `['tags']`). Now each failing item is reported as for
  `list[X]`, by its place in what was given:

  ```python
  @validate(coerce = True, deep = True)
  def label(tags: set[int]) -> set[int]: ...

  label(["1", "x", "y"])   # InvalidDataError: tags[1] and tags[2], each "expected type: 'int', got type 'str'"
  ```

  The same inside `Optional` / `| None`, other unions, `Annotated` and nested containers, for the `typing` forms
  (`Set`, `FrozenSet`, `Tuple[X, ...]`), and the other way round (a tuple or a set coerced to a `list[X]`). An
  `Annotated` check that refuses what the list became is reported as that check (`invalid 'frozenset': failed check
  ...`). Without `coerce` nothing changes: a list isn't converted to a set or a tuple there, so it is the wrong
  container. Valid calls are unaffected: the change is on the error path only.

## [0.2.0] - 2026-11-27

### Changed

- **Breaking: a `date` takes no `datetime`.** `datetime` is a subclass of `date`, so a `date` field used to keep a
  datetime's time, and two values meaning the same day compared unequal. Now a `datetime` is a wrong type for
  `date`, `date | None`, `list[date]` and every other place a `date` is checked, as `int` takes no `bool`:

  ```python
  @validate
  def due(day: date) -> date: ...

  due(datetime(2026, 10, 17, 15, 30))   # InvalidDataError: expected type: 'datetime.date', got type 'datetime.datetime'
  ```

  Write `date | datetime` (or `object`) where both are meant. A `date` subclass that is no `datetime` is still a
  `date`.
  - Under `coerce`, a naive midnight is its day: `datetime(2026, 10, 17)` becomes `date(2026, 10, 17)`, the mirror
    of a `date` for a `datetime`, so a value goes `date` → `datetime` → `date` unchanged. A time is refused with
    `has a time (15:30:00): a date field takes a day`; a time zone, midnight included, with
    `has a time zone: which day it is depends on where it is read`.
  - `dispatch`: a version registered for `date` no longer takes a `datetime`. A version for `datetime` (or a
    subclass of it) registered after one for `date` is reachable now, where it was refused as unreachable.

### Added

- **Durations under `coerce`**: text becomes a `timedelta`.
  - The short form: `"500ms"`, `"30s"`, `"5m"`, `"2h"`, `"1d"`, `"1w"`, `"1h30m"`, `"1h 30m"`, `"1.5h"`, `"-5m"`.
    Units are lower case, largest first, each once.
  - ISO 8601: `"PT30S"`, `"P1DT2H"`, `"P2W"`. Years and months are refused: they have no fixed length.
  - What `str(timedelta)` writes: `"0:00:30"`, `"1 day, 2:03:04.5"`, `"-1 day, 23:59:59"`.

  A number is refused (`write it with a unit: "30s", "5m"`): seconds or milliseconds would be a guess. So is
  anything finer than a microsecond, and anything too large for a `timedelta`; nothing is rounded. Every
  refusal says why. Without `coerce`, text is refused as before.

### Internal

No change to what a call does or returns.

- **A compiled wrapper takes about 30% less memory.** Wrappers of the same signature shape now share one source
  string as `__enforced_source__`, where each held its own copy: 18.6 KB → 12.1 KB for a function with five
  parameters. The speed of a call is the same (38 ns fixed + 13 ns per parameter, as before).
- **The names in generated code say what they are.** The code that wraps a function (`wrapper.__enforced_source__`,
  and the globals of a wrapper or of a dataclass's `__setattr__`) now uses descriptive names with the `_pv_` prefix:
  `_pv_args` / `_pv_kwargs` / `_pv_n_args` for the call, `_pv_arg_0` for a parameter's value, `_pv_converted_args`
  for what was converted, `_pv_function` for what is called, `_pv_fallback` for the general path. A name that is a
  numbered one in the old code is spelt out the same way (`_pv_type_0`, `_pv_converter_0`, `_pv_param_name_0`). A
  check made with a function (`Annotated`, `Literal`) uses `_pv_predicate_0`, not `_pv_type_0`. Only code that reads
  these names is affected.
- `_codegen.py` is easier to read and change: the writer of the source is the class `_WrapperWriter`, with a method
  for each part (`emit_self_class_setup`, `emit_fast_args_only_lane`, `emit_general_binding_lane`), and the decisions
  that `generate_wrapper` used to make inline are small functions. `generate_wrapper` takes the fallback as an argument
  and no longer makes a second one.

## [0.1.4] - 2026-11-20

### Changed

- **Breaking: a `TypeModel`'s hook is now `clean`, not `validate`.** The old name was also the name of the
  `@validate` decorator, which made a model's code confusing to read, and inside a model's class body it
  hid the decorator. Rename the method in your models:

  ```python
  class Username(TypeModel[str]):
      @classmethod
      def clean(cls, raw: str) -> str:      # was: def validate(cls, raw: str) -> str
          ...
  ```

  Nothing else changes: `clean` returns the normalised value or raises `ValueError(reason)`, as `validate` did.
  A model that still defines `validate` is not refused, but its method is no longer called, so update every model
  when you upgrade.
- **No dependencies.** clitint, which colours the messages, is now an optional extra:
  `pip install "enforced[colour]"`. Without it, every message is plain text and everything else works the same.
  With it, the colours and messages are what they were. `turn_colours_off()` and `turn_colours_on()` are still
  exported; without clitint they do nothing. If you want coloured messages after upgrading, install the extra.
- `Err` is generic in its exception (`Err[E: BaseException]`), and `protect` is declared to return
  `Ok[T] | Err[Exception]`, which is exactly what it catches. A type checker now knows the type of `error` in a
  `match` on the result.
- The overloads of `validate`, `enforce`, `dataclass`, `dispatch` and `dispatchmethod` show the real default
  of every option (`allow_subclass: bool = True`), where an editor showed `= ...` on hover.

### Added

- `unwrap_protected(result)`: what a result of `protect` holds, the value of an `Ok` or the exception of an `Err`.
  The exception is returned, not raised.
- The `colour` extra (`pip install "enforced[colour]"`).
- README, Limitations: a `TypeVar` is not checked for consistency (`def f(a: T, b: T)` accepts `(1, "x")`, and so
  does a PEP 695 generic), and `check_return` on a generator checks the generator, not what it yields.

## [0.1.3] - 2026-11-15

The releases up to 0.1.3 have no changelog entries: see the
[tags](https://github.com/CSynodinos/enforced/tags) for their code.

[0.5.3]: https://github.com/CSynodinos/enforced/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/CSynodinos/enforced/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/CSynodinos/enforced/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/CSynodinos/enforced/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/CSynodinos/enforced/compare/v0.3.2...v0.4.0
[0.3.2]: https://github.com/CSynodinos/enforced/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/CSynodinos/enforced/compare/v0.2.3...v0.3.1
[0.3.0]: https://github.com/CSynodinos/enforced/compare/v0.2.3...v0.3.0
[0.2.3]: https://github.com/CSynodinos/enforced/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/CSynodinos/enforced/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/CSynodinos/enforced/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/CSynodinos/enforced/compare/v0.1.4...v0.2.0
[0.1.4]: https://github.com/CSynodinos/enforced/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/CSynodinos/enforced/releases/tag/v0.1.3
