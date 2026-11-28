# Stress and edge-case tests: findings

2026-11-28. Part A of the brief, and Part C as a proposal. **Part B (free-threaded 3.14t) was not run**: the owner
left it for later. Nothing under `enforced/` was changed.

**Builds:** CPython 3.14.4 and 3.13.18 (GIL builds), Linux (WSL2), the dev machine. Every script was run at its
default rounds on both, and gave the same results on both. The full suite also passes on both, on both tiers, with
`tests/stress/` in it.

**Does the harness catch anything?** In one run, the compiled wrapper's `int` check was replaced in-process by
`True` (`_codegen.check_expr` patched in the script). `tiers.py --rounds 1` then reported 276 failures. A failing
script exits 1.

## Summary

**No bug found.** Every item holds. Five behaviours are for the owner to confirm (the "to confirm" entries below):
two are A3's, one A6's, one A2's (documented already), and one side observation, about naming a class in a union.

| item | status | script | rounds (default) | checks |
|---|---|---|---|---|
| A1 compiled path against the general path | checked, holds | `tiers.py`; `fuzz.py --dump --compile-after` | 20; 50,000 values | 94,080; 0 outcomes differ |
| A2 the compile boundary | checked, holds (one documented double report) | `boundary.py` | 3 | 7,230 |
| A3 a function changed after decorating | intended behaviour to confirm | `mutation.py` | 1 | 59 (no crash) |
| A4 `Self` routing and class churn | checked, holds | `self_churn.py` | 3 × 3,000 classes | 1,470 |
| A5 the code cache under pressure | checked, holds | `code_cache.py` | 1 × 2,300 shapes | 4,256 |
| A6 odd callables | checked, holds; one behaviour to confirm | `odd_callables.py` | 5 | 6,061 |
| B1-B6 free-threaded | not run (left for later) | | | |
| C CI | proposed: `.github/workflows/tests.yml` | | | |

What the existing tests already covered was left out, or only extended (`PLAN.md` has the table). In the list:
`Base.method(5)`, class methods on subclasses, the family letting go of 40 classes, `no_type_check` before the
first call, and partials and callable objects (their defaults).

## A1. Compiled path against the general path: checked, holds

**Built.** `tiers.py` covers 21 signature shapes:
- **parameter kinds:** positional-only, keyword-only, all kinds together, `*args`, `**kwargs`, `*tuple[int, str]`,
  `**Unpack[TypedDict]`, seven parameters;
- **values:** defaults converted under `coerce`, `list` / `dict` / `tuple` items, `Annotated` checks, unions with
  `Any`, bool against int, `date` against `datetime`, `Literal`, `type[int]`, `Port`;
- **kinds of callable:** `check_return`, async, a generator, a method with `Self`, a class method returning `Self`.

Each shape is made twice: compiled at its first call, and under `COMPILE_AFTER = 10**9`, never compiled. It runs
under 7 option sets: default, coerce, deep, `convert=False`, strict, `check_return` with coerce, warn with deep.

**Calls.** The same 30 random calls go to both copies, per shape, option set and round:
- a third are random: most don't bind, giving wrong counts, duplicates and unknown keywords;
- a third are a call the shape takes;
- a third are that call with one argument changed or added.

Compared on the result, the error class, its text, `errors()` and `json()`, and the warnings issued. Over 2 rounds,
7,208 calls succeeded, 11,308 raised `InvalidDataError` and 56 raised something else (all from a function body
under `on_error = "warn"`, which lets a wrong value through: expected).

**Rule checked as well:** a wrapper compiles exactly when its checker is ready. A default the options refuse (a
`'5'` for an `int` without `coerce`, a `1` for a `float` under `convert = False`) keeps it on the general path,
correctly.

**The fuzz's corpus.** `tests/fuzz.py` has a new `--compile-after N`, for `--dump` only; every other mode is
unchanged and still compiles at the first call. Two dumps of 50,000 values each, `PYTHONHASHSEED=0`, compared with
`--compare-dumps`, on each Python:
- 3.14: 49,986 identical, 13 differ by the order of a set, 1 in its text, **0 in their outcome**;
- 3.13: 49,984 identical, 15 by the order of a set, 1 in its text, **0 in their outcome**.

The one text difference, on both Pythons, is the order of a frozenset holding a class and a builtin inside a
message. That order follows object addresses, not the tier.

## A2. The compile boundary: checked, holds

- **The same wrong call at 63, 64 and 65.** Each wrong call was made for every shape of A1 under 4 option sets
  (default, coerce, deep, warn), after 62 calls. The wrong calls: no arguments, too many, an unknown keyword, and
  each argument in turn replaced by `"x"`. Each gives the same outcome at all three calls, and the same as a
  wrapper that never compiles. The wrapper is compiled at call 64, not before, once its checker is ready.
- **Warnings across the boundary** (`on_error = "warn"`, 130 calls each): exactly one warning per wrong call for a
  function, a dataclass's construction, a `slots = True` dataclass's construction, and an assignment. The double
  report before compiling, which the comment in `_wrapping.py` mentions, is gone (`improve` at the first
  construction).
  - **To confirm (documented):** a dataclass with a hand-written `__setattr__` keeps the standard `__init__`, and
    a wrong argument gives **two** warnings per construction, before and after the boundary alike. The README,
    Limitations, says so. One per assignment.
- **The body raising at call 64:** the error propagates, and the wrapper is compiled all the same. Its code is the
  same object 200 calls later, so it was installed once. The calls after it are checked.
- **Async, cancelled at call 64 while it awaits:** cancelled, then compiled (the bootstrap's `finally`). Valid and
  wrong calls behave correctly afterwards. 220 tasks started at once, all on the bootstrap code: every result is
  right, the 20 wrong ones are refused, and the wrapper ends up compiled.
- **Recursion across the boundary:** 150 deep, with the outer calls still on the bootstrap code when an inner call
  compiles. The result is right, the wrapper is compiled, and a wrong value at depth 130 is refused with the right
  message. A recursive generator 100 deep reads out right, and is compiled.

## A3. A function changed after decorating: intended behaviour to confirm

`mutation.py` records what each change does, and fails only on a crash (none). The output is the same on 3.13 and
3.14, and on both tiers. The function in each case is `def target(x: int = 1, *, y: float = 2.0)`, decorated, then
changed: before its first call, after it, or after compiling. The checker is made at the first call (`_prepare`),
and that is the line.

| change to the decorated function | before the first call | after the first call (either tier) |
|---|---|---|
| `__defaults__ = ('wrong',)` | `f()` refused: the default is checked | `f()` **returns `('wrong', 2.0)`**: used, not checked |
| `__defaults__ = (7,)` | used | used |
| `__kwdefaults__ = {'y': 'wrong'}` | `f()` refused | `f()` **returns `(1, 'wrong')`** |
| `__kwdefaults__ = {'y': 3}` (an int for a float) | converted: `(1, 3.0)` | **not converted: `(1, 3)`** |
| `__annotations__`: `x` becomes `str` | the new annotation is the one checked | ignored: `x` still checked as `int` |
| default converted at the first call (`x: float = 1`), then `__defaults__ = ('wrong',)` | refused | **ignored**: `f()` returns `1.0` (the wrapper calls a copy with the converted default) |

Two things to decide:
1. **A default replaced after the first call is used unchecked**, unless the first call converted one. In that case
   the wrapper calls a copy, and the replacement is ignored altogether. Whether the function's defaults may change
   at all is the question; today the answer depends on whether a conversion happened.
2. **Annotations are read at the first call, not at decoration.** A change in between takes effect.

**`__signature__` that differs from the code** (`(a: int, *, c: float = 1)` set on a lambda `(a, b = 0)`): the
call is bound by the `__signature__`. `f(1, 2)` is refused as "too many positional arguments" (the code takes
`b`), and `f(1, c = 2)` passes the check, then fails in the code itself (Python's `TypeError`). **The annotations
written in the `__signature__` are not checked**: `f("x")` passes for `a: int`, because the record comes from
`__annotations__`, which the lambda doesn't have. Both tiers alike. To confirm: is a `__signature__`'s
annotation meant to count?

## A4. `Self` routing and class churn: checked, holds

- **3,000 subclasses** (a `__slots__` base: `Self` alone, `Self | None`, a class method and `__new__` returning
  `Self`), each used and dropped. None is alive after `gc.collect()`, and the family holds only the one class still
  alive. Every 100th class is checked in full.
- **Id reuse:** classes made, used and dropped, with a collection after each, until 20 had the id of a class routed
  before. All 20 came within the 3,000 tries, in every round. Each such class got its own wrapper: its instances
  pass, a sibling's are refused, and the message names the new class. Since the weak reference is cleared in the
  same collection that frees the class, the family can't hand out a wrapper for a dead class under a reused id.
- **A metaclass that refuses attributes, past the real limit** (`_SELF_CLASSES_MAX` = 128): 266 classes, all kept
  alive. At most 128 wrappers are held. The earliest classes, whose wrappers were let go, are routed again
  correctly: classes 0, 1, 64, 128 and 265 were checked in full.
- **`__slots__`** throughout, and **`__new__` returning `Self`** on subclasses: right.

**Side observation, to confirm** (wording, not routing): a class is named without its module in a union, and with
it when it stands alone:

```
expected type: 'Sub' | 'NoneType', got type '__main__.Other'        (other: Self | None, called on Sub)
expected type: '__main__.Sub', got type '__main__.Other'            (other: Self)
expected type: 'Plain' | 'NoneType', got type 'int'                 (x: Plain | None: not about Self)
```

## A5. The code cache under pressure: checked, holds

- **2,300 signature shapes**, made with `exec`, 2,284 of them with distinct generated sources. Parameter names don't
  change the source; the parameter kinds, the defaults, and the kind of check do (`int` gets the `nobool` test, so
  it differs from `str`). Each was compiled.
  - The cache stays at 2,048, and the earliest shape was evicted.
  - The first 200 and the last 50 functions answer five calls each exactly as a wrapper of the same shape that
    never compiles. The calls: valid, a wrong first argument, a wrong last one, none, and 40 too many. Their code
    objects live on in the wrappers.
  - A new function of an evicted shape compiles again and is cached again.
- **One shape, 20 types, interleaved:** classes from `str` to `random.Random`, with a `Decimal` subclass among them.
  The functions share code objects and keep their own checks: 3,000 random calls compared with wrappers that never
  compile.

## A6. Odd callables: checked, holds; one behaviour to confirm

- **On both tiers:** a bound method, a `functools.partial`, an object with `__call__` and a function behind a
  `functools.wraps` decorator. Each was tried under 3 option sets with 60 random calls per round, and both tiers
  answered alike.
- **Decorating twice:** `validate(validate(f))` answers exactly as `validate(f)`, with no problem reported twice.
  So does `validate` around a wrapper with looser (`coerce`) or stricter (`convert = False`) options: the outer
  wrapper checks and converts first. This holds on both tiers, with 80 random calls per round.
- **To confirm: `typing.no_type_check` put on the wrapper after its first call is ignored**, and the wrapper stays
  checked. The mark is looked for at the first call only (`calls == 0` in `bootstrap`). Before the first call it
  works, as documented and tested. After 1, 3 or 70 calls (compiled or not) the wrapper keeps checking, with no
  warning. The README says the mark is "seen on its first call", which is true, but a late mark is silently
  ignored.

## B1-B6. Free-threaded 3.14t: not run

Left for later by the owner. The suspects are as the brief describes. When this is taken up, the scripts here are
the single-threaded reference that B compares against.

## C. CI: proposed

`.github/workflows/tests.yml` runs, on 3.13 and 3.14:
- `bash run_tests.sh --simulation`;
- the suite with `ENFORCED_COMPILE_AFTER=64`;
- the stress scripts at fewer rounds;
- the fuzz's corpus through both tiers (two dumps of 20,000 values, compared).

Live since 2026-11-28. No 3.14t job (Part B).

## Running them

```bash
python tests/stress/tiers.py --rounds 20          # A1 (each script: --rounds, --seed; exit 1 on a failure)
python tests/stress/boundary.py                   # A2
python tests/stress/mutation.py                   # A3: prints its table
python tests/stress/self_churn.py                 # A4
python tests/stress/code_cache.py                 # A5
python tests/stress/odd_callables.py              # A6
python -m pytest -q tests/stress                  # all six with few rounds (about 6 s; part of the suite)
PYTHONHASHSEED=0 python tests/fuzz.py --dump out/c1.jsonl
PYTHONHASHSEED=0 python tests/fuzz.py --dump out/cN.jsonl --compile-after 1000000000
python tests/fuzz.py --compare-dumps out/c1.jsonl out/cN.jsonl                 # A1 over the fuzz's corpus
```
