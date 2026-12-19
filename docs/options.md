# Options

Every option, the switches for the whole process, and one set of options for a library.

## Options

| Option | Default | Meaning |
|---|---|---|
| `allow_subclass` | `True` | `False`: the exact type only (`Dog()` is no `Animal`) |
| `check_return` | `False` | Also check the return value |
| `convert` | `True` | Lossless conversion (`1` → `1.0`) |
| `coerce` | `False` | Also parse (`"42"` → `42`) |
| `deep` | `False` | Check items inside collections |
| `on_error` | `"raise"` | `"warn"`: warn and go ahead |
| `error` | `InvalidDataError` | The class of every error raised |
| `warning` | `InvalidDataWarning` | The class `on_error="warn"` issues |
| `check_assignment` | `True` | Dataclasses and `@enforce` classes: check assignments to annotated attributes |
| `check_methods` | `True` | Dataclasses: check the class's methods |

`@validate`, `@validate()` and `@validate(coerce=True, ...)` all work, for `@enforce` too.

| Environment | From code | Effect |
|---|---|---|
| `ENFORCED_VALIDATION_OFF=1` | `turn_validation_off()` | Every API hands back what it was given: no checks, no cost |
| `ENFORCED_COMPILE_AFTER=n` | `set_compile_after(n)` | Compile a function's check after `n` calls (default 64) |
| `CLITINT_COLOURS_OFF=1` | `turn_colours_off()` | Plain messages (`NO_COLOR` and `FORCE_COLOR` are honoured too). Only with clitint (`enforced[colour]`): without it every message is plain already |

From code, the off switch applies to what is decorated **after** it.

## One set of options for a library

A library built on enforced passes the same options everywhere: its own error class, `coerce`, `deep`. `with_options` takes them once and gives back a set whose methods are enforced's APIs with those options filled in:

```python
from datetime import timedelta
import enforced
from enforced import InvalidDataError
from enforced.data_types import Port


class ConfigError(InvalidDataError):
    pass


encore = enforced.with_options(error = ConfigError, coerce = True)


@encore.dataclass(frozen = True)          # dataclass options are given at the call, as always
class Settings:
    port: Port
    timeout: timedelta


@encore.validate(check_return = True)     # one option added for this function; the rest are the set's
def load(port: str, timeout: str) -> Settings:
    return Settings(port, timeout)


load("8080", "30s")     # -> Settings(port=Port(8080), timeout=datetime.timedelta(seconds=30))
load("0", "30s")        # ConfigError: invalid 'Port'

strict = encore.with_options(coerce = False)    # a second set, made from the first
strict                  # -> EnforcedOptions(coerce=False, error=ConfigError)
```

- **Every API is there:** `validate`, `enforce` (and `encore.enforce.exempt`), `enforce_class`, `dataclass`, `make_dataclass`, `validate_function`, `validate_record`, `dispatch`, `dispatchmethod`, and `encore.Enforced`, a base class whose subclasses inherit the set's options.
- **Precedence:** an option given at the call wins over the set's, and the set's over enforced's defaults. A record of `validate_record` keeps its own keys. An option an API doesn't take is left out for it: `dispatch` has no `coerce` or `deep`.
- **It carries** the options in the table above. **It doesn't carry** what is process-wide (`turn_validation_off()`, `set_compile_after()`, the colours, and their variables), nor the options that shape one dataclass (`frozen`, `slots`, `kw_only` ...).
- **It is not a global setting.** Only code that goes through the set gets its options: two libraries in one program each have their own, and neither changes what the other raises. So it is no context manager either.
- **It is a value:** checked where it is made (a wrong option fails on that line), never changed after (`with_options` on it makes another), equal to any set with the same options, and its `repr` shows the options it was given.
- **It costs nothing per call:** a method makes exactly what the plain API makes.
