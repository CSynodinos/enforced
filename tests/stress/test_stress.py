"""
The stress scripts as pytest tests, with few rounds (each script on its own runs more: see its docstring).
Each script sets ``COMPILE_AFTER`` itself, so these hold under either tier of the suite.
"""
from __future__ import annotations


import boundary
import code_cache
import mutation
import odd_callables
import self_churn
import soak
import threads
import tiers

from enforced._validator import _codegen


def _passes(report) -> None:
    assert report.finish(exit = False), "\n".join(report.failures[:10])


def test_a1_both_tiers_alike_for_every_shape():
    _passes(tiers.main(rounds = 1))


def test_a2_the_compile_boundary():
    _passes(boundary.main(rounds = 1))


def test_a3_a_function_changed_after_decorating_never_crashes():
    _passes(mutation.main())


def test_a4_self_routing_with_classes_that_come_and_go():
    _passes(self_churn.main(rounds = 1, count = 1000))


def test_a5_the_code_cache_past_its_limit(monkeypatch):
    #* Past the real limit, in a cache of its own: the suite's entries stay where they are.
    monkeypatch.setattr(_codegen, "_CODE_CACHE", {})
    _passes(code_cache.main(rounds = 1, count = _codegen._CODE_CACHE_MAX + 100))


def test_a6_odd_callables_and_decorating_twice():
    _passes(odd_callables.main(rounds = 1))


def test_b_threads_on_what_is_shared():
    #* Fewer threads than the script's 16, and no GIL check: the suite may run on a build with the GIL.
    _passes(threads.main(rounds = 1, threads = 8, timeout = 60, check_gil = False))


def test_soak_runs_and_finds_nothing_growing():
    #* A few rounds of the groups that make and drop the most (the full soak is .github/workflows/soak.yml).
    _passes(soak.main(minutes = 0, threads_per_group = 4, groups = "B5|B6 dispatch|B1 function", min_rounds = 6,
                      check_gil = False, quiet = True))
