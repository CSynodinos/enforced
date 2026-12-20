# Stress and edge-case tests: the plan

Status: **Part A and C built 2026-11-28; Part B (free-threaded) built 2026-12-10**; the results are in `FINDINGS.md`.

Scope: Part A (single-threaded edge cases) and Part C (a CI proposal) of the brief. **Part B, free-threaded 3.14, is
left for later** (the owner, 2026-11-28); the CI proposal has no 3.14t job for the same reason. Nothing under
`enforced/` changes: a failure is reported in `FINDINGS.md` with a reproduction, not fixed.

## What the regular testing already covers (left out, or only extended)

| item | already covered by | what is new here |
|---|---|---|
| A1 both tiers alike | the whole suite runs on either tier (`ENFORCED_COMPILE_AFTER=64`); `test_both_tiers_do_the_same` (20 calls), `test_both_tiers_of_a_dataclass_do_the_same`, `test_both_tiers_warn_alike`, `test_reasons_through_the_compiled_wrapper_are_those_of_the_long_way` | the fuzz's whole corpus through both tiers (a `--compile-after` option for `--dump`, then `--compare-dumps`); a corpus of **signature shapes** with random calls, binding errors included, compared on result, error text, `errors()`, `json()` and warnings |
| A2 the boundary | `test_a_wrapper_is_compiled_at_the_call_the_setting_names` (1, 2, 5, 64: compiled at the right call) | the same bad input at calls 63, 64, 65; warnings counted per call across it (functions and dataclasses); the body raising at call 64; an async call cancelled at 64; recursion across 64 |
| A3 mutation | nothing | observed and reported, not judged: defaults, kwdefaults, annotations changed after compiling (and before); a `__signature__` |
| A4 `Self` churn | `test_a_class_made_at_run_time_goes_when_it_is_dropped` (40 classes), `test_a_class_that_takes_no_attribute_is_still_routed` (limit 4) | thousands of classes, the family's size; **id reuse**; the real limit of 128 and past it; slots; `Base.method(5)`; class methods and `__new__` returning `Self` |
| A5 code cache | `test_wrapper_cache_evicts_the_oldest_entry_when_full` (limit 4) | past the real limit (2048) with real shapes, then the earliest called again; one shape, different types, interleaved |
| A6 odd callables | partials, callable objects, `no_type_check` above and below | bound methods; `validate` of a wrapper (twice); `no_type_check` added after the first call |
| B1-B6 | nothing: the suite's thread checks are light (a few threads, once) | `threads.py`, see "Part B" below |

## Files (`tests/stress/`)

- `_common.py`: `--rounds`, a per-round timeout, `outcome(call)` (result, or error text + `errors()` + `json()`, and the
  warnings), `tier(after)` (decorate under a given `COMPILE_AFTER`), a `Report` that counts and exits non-zero.
- `tiers.py` (A1), `boundary.py` (A2), `mutation.py` (A3), `self_churn.py` (A4), `code_cache.py` (A5),
  `odd_callables.py` (A6): each runs on its own (`python tests/stress/<name>.py [--rounds N]`), exits 1 on a failure.
- `test_stress.py`: each script's checks as a pytest test, with few rounds (seconds, so it can sit in the suite).
- `tests/fuzz.py`: `--compile-after N` (only with `--dump`; the other modes unchanged, still 1).
- `FINDINGS.md`: one entry per item, status, Python, rounds, and for a bug a reproduction and where it comes from.
- `.github/workflows/tests.yml`: the CI proposal (not a live workflow: a `.proposal` file GitHub doesn't run).

## Order of work

1. `_common.py`, then A1 (the highest priority), then A2, A5, A4, A6, A3.
2. Each script on 3.14 and 3.13; each failure reduced to a minimal reproduction.
3. `FINDINGS.md`, the CI proposal.
4. The whole suite still passes with `tests/stress/` in it, on both Pythons and on both tiers.

## Part B: threads (2026-12-10)

One script, `threads.py`, for B1-B6 of the brief (`python tests/stress/threads.py [--rounds 1] [--threads 16] [--timeout 120]`).
It runs on every build: on a GIL build the switch interval is made tiny to force interleavings, on a free-threaded
one (`PYTHON_GIL=0`) the threads really run together, and then it fails if the GIL came back on.

**Shared rules.** The compile threshold is global (`environment.COMPILE_AFTER`), so the main thread sets it around
the making of what the threads use, never inside a thread. `warnings.catch_warnings` is not thread-safe, so a thread
uses its own `result_of` (the result, or the error with its text and `errors()`), without the warnings. The reference
of every check is the same call on a function that never compiles, made and called by one thread first. Every group
returns each thread's mismatches as data; the main thread checks. A round has a timeout: a hang is a failure.

| item | what runs | what must hold |
|---|---|---|
| B1 | N threads make the first call of a fresh function with defaults to convert (`coerce`, a `TypeModel` default, a dataclass), each starting with another call; a function whose annotation names a class that doesn't exist yet, then does | every outcome is the reference's; the decorated function keeps its own defaults; the unresolved name is the same error in every thread, then resolves |
| B2 | 24 functions at 63 calls, N threads released together at each (barrier); the same with `COMPILE_AFTER = 1` (the first call compiles); then all threads on all functions at random while others compile | outcomes are the reference's; every function compiled; the wrapper made more than once is made alike (`generate_wrapper` counted) |
| B3 | a dataclass whose `__setattr__` is generated while N threads assign, valid and wrong values, each its own instance and one shared | a wrong value is refused with the reference's error and leaves the attribute as it was; a right one is kept, converted |
| B4 | a new subclass whose `Self` method is first called by N threads at once, 25 times | every thread right (own instances pass, a sibling is refused naming the class); the family has the class, and nothing for a class that is gone |
| B5 | one thread makes, uses and drops subclasses with `gc.collect()`, while the others call `Self` methods on lasting ones | no wrong class's wrapper (id reuse); the dropped classes go |
| B6 | (a) threads decorating and calling functions of one shape with other types; (b) threads making shapes past the 2,048 limit while others call the ones made; (c) `validate_record` of 650 record shapes, past 512; (d) `dispatch` used first by N threads, also with a version whose name is defined late | the same outcomes as the reference; both caches at or below their limit; dispatch picks the right version |

Not done: nothing is changed under `enforced/`; a failure is reported in `FINDINGS.md` with a reproduction.
