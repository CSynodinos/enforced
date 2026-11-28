# Stress and edge-case tests: the plan

Status: **built 2026-11-28**; the results are in `FINDINGS.md`.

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
| B1-B6 | | **not now** |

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
