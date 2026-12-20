"""
Soak: the thread groups of ``threads.py`` (B1-B6), round after round, for minutes instead of a round or two
(0.4.0, PLAN_0.4.0.md section 3). What a run of seconds can't show: a leak, a cache that outgrows its limit, a
rare race. More threads than cores by default; every round has seeds of its own, so classes and shapes are new.

After each round the collector runs three times and a sample is taken: live objects, live classes, the blocks
Python's allocator holds (what the collector doesn't track: text, numbers, code), the size of every bounded cache (each must stay at its limit or below) and (on Linux) the process's resident memory. The three
caches of annotations (``_DEEP_NODES``, ``_UNPACKED``, ``_SHOWN``) are emptied first: they keep an entry until it is
evicted, also for a function that is gone (an annotation is keyed by its id, and a deep node keeps its annotation),
so they climb for thousands of rounds before they level off, and would hide a leak, or be taken for one, until then.
What they hold is bounded by their limits; ``code_cache.py`` and B6 fill them. Once the warm-up is over (the first
quarter of the samples, two at least), the last third may not be above the first third by more than ``GROWTH``
and a floor (a count that settles is fine; one that keeps climbing is a leak). Resident memory only may not double:
it follows the allocator's arenas, not what is alive (see ``FLOORS``). Any failing check of a group
fails the run, as in ``threads.py``.

    PYTHON_GIL=0 python tests/stress/soak.py --minutes 30          # 3.14t; any build works
    python tests/stress/soak.py --minutes 1 --groups "B5|B6"       # a short run of a few groups

Not in the CI of each push: ``.github/workflows/soak.yml`` runs it weekly (and by hand).
"""
from __future__ import annotations

from _common import Report
from typing import Any
import abc
import argparse
import dataclasses
import enum
import enforced
import gc
import os
import re
import statistics
import sys
import time
import typing
import weakref

import threads

from enforced._validator import _codegen, _container, _lifetime, _messages, _remembered, _self_routing, _specs

#* How much the end of a run may be above its start: a share, and a floor for each measure (a small count
#* moves by more than a share of it from one sample to the next).
#* ``blocks`` (sys.getallocatedblocks: every block Python's allocator has handed out and not got back) is the
#* leak signal for what the collector doesn't track: strings, numbers, bytes, code objects. Resident memory is not:
#* the allocator keeps arenas a fragment of which is in use, and glibc keeps an arena per thread, so with 8 threads
#* a round it climbed 135 -> 180 MB over 16 rounds here (and 182 -> 236 in a weekly run) with objects, classes and
#* blocks flat (104,500 +- 40). It is checked against a doubling only: a leak that big shows in blocks long before.
GROWTH = 0.10
FLOORS = {"objects": 2_000, "classes": 50, "blocks": 10_000}
MEMORY_GROWTH, MEMORY_FLOOR = 1.0, 64.0


def resident_mb() -> float | None:
    """The process's resident memory, from ``/proc`` (Linux); None elsewhere."""
    try:
        with open("/proc/self/statm") as statm:
            pages = int(statm.read().split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return pages * os.sysconf("SC_PAGE_SIZE") / 2 ** 20


#* Every bounded cache of the package: (module, the cache, its limit). The first three are emptied before a sample.
CACHES = [
    (_specs, "_DEEP_NODES", "_DEEP_NODES_MAX"),
    (_container, "_UNPACKED", "_UNPACKED_MAX"),
    (_messages, "_SHOWN", "_SHOWN_MAX"),
    (_codegen, "_CODE_CACHE", "_CODE_CACHE_MAX"),
    (_remembered, "RECORD_CACHE", "_RECORD_CACHE_MAX"),
    (_remembered, "CALL_WRAPPERS", "_CALL_WRAPPERS_MAX"),
    (_self_routing, "_HELD_FOR_CLASSES", "_SELF_CLASSES_MAX"),
    ]
EMPTIED = ("_DEEP_NODES", "_UNPACKED", "_SHOWN")


def sample(rounds: int, started: float) -> dict[str, Any]:
    """What is alive after a round, once the collector has run (three times: a class goes with a later pass)."""
    sizes = {name: len(getattr(module, name)) for module, name, _ in CACHES}
    #* No thread runs between rounds; the locks are those the caches are changed under.
    with _lifetime.CACHE_LOCK:
        _specs._DEEP_NODES.clear()
        _messages._SHOWN.clear()
    with _container._UNPACKED_LOCK:
        _container._UNPACKED.clear()
    for _ in range(3):
        gc.collect()
    objects = gc.get_objects()
    return {
        "minute": (time.monotonic() - started) / 60,
        "rounds": rounds,
        "objects": len(objects) - 2 * (rounds - 1),     # not the soak's own: two dicts per sample kept before this one
        "classes": sum(isinstance(item, type) for item in objects),
        "blocks": sys.getallocatedblocks(),
        "memory_mb": resident_mb(),
        "caches": sizes,
        }


def growth(report: Report, samples: list[dict[str, Any]]) -> None:
    """The last third of the samples against the first third after the warm-up, for each measure."""
    settled = samples[max(2, len(samples) // 4):]
    if len(settled) < 3:
        report.note(f"{len(samples)} samples: too few to tell a leak (run longer, or with --min-rounds)")
        return
    third = max(1, len(settled) // 3)
    measures = [(measure, GROWTH, floor) for measure, floor in FLOORS.items()] + [("memory_mb", MEMORY_GROWTH, MEMORY_FLOOR)]
    for measure, share, floor in measures:
        values = [entry[measure] for entry in settled]
        if None in values:
            report.note(f"{measure}: not measured on this platform")
            continue
        first, last = statistics.median(values[:third]), statistics.median(values[-third:])
        allowed = first * (1 + share) + floor
        report.check(last <= allowed, f"soak: {measure} settles", f"from {first:,.1f} to {last:,.1f} (at most {allowed:,.1f})")



def caches_bounded(report: Report, samples: list[dict[str, Any]]) -> None:
    for module, name, limit_name in CACHES:
        most, limit = max(entry["caches"][name] for entry in samples), getattr(module, limit_name)
        report.check(most <= limit, f"soak: {name} stays at its limit ({limit}) or below", f"held {most}")


@typing.runtime_checkable
class _Speaks(typing.Protocol):
    def speak(self) -> str: ...


#* The deep cache keeps the first annotation of each shape for every later one written the same way (by design:
#* PLAN_0.5.3 section 3). Made before every round (``sample`` empties the cache), so the one it keeps is this
#* one, never a round's.
_FIRST_OF_ITS_SHAPE = dict[str, list[int]]


def warm_shapes() -> None:
    for deep in (False, True):
        @enforced.dataclass(coerce = True, deep = deep)
        class Warm:
            tags: _FIRST_OF_ITS_SHAPE = dataclasses.field(default_factory = dict)     # type: ignore[valid-type]
        Warm(tags = {"a": ["1"]})


def run_time_classes(rounds: int) -> list[weakref.ref]:
    """A class of each metaclass (type, ABCMeta, Enum, a Protocol) made and used, and a ``dict[str, list[int]]``
    written in one: weak references to each, every one of which must be gone at the sample (PLAN_0.5.3 2 and 3)."""
    refs: list[weakref.ref] = []
    makers = (
        lambda: type(f"Made{rounds}", (), {}),
        lambda: abc.ABCMeta(f"Made{rounds}", (), {}),
        lambda: enum.Enum(f"Made{rounds}", "A B"),
        lambda: type(f"Made{rounds}", (_Speaks,), {"speak": lambda self: "hi"}),
        )
    for make in makers:
        for deep in (False, True):
            made = make()
            value = next(iter(made)) if isinstance(made, enum.EnumMeta) else made()
            annotation = dict[str, list[int]]

            @enforced.dataclass(coerce = True, deep = deep)
            class Outer:
                part: made                                      # type: ignore[valid-type]
                many: list[made] | None = None                  # type: ignore[valid-type]
                #* Not ``annotation | None``: on 3.13 such a union takes no weak reference, is cached as it is
                #* (it names no class that can go) and holds ``annotation`` until it is evicted.
                tags: annotation = dataclasses.field(default_factory = dict)     # type: ignore[valid-type]
            Outer(part = value, many = [value], tags = {"a": ["1"]})
            refs += [weakref.ref(made), weakref.ref(annotation)]
    return refs


def main(
    minutes: float = 10.0,
    threads_per_group: int | None = None,
    seed: int = 1,
    timeout: float = 300.0,
    groups: str = "",
    min_rounds: int = 4,
    check_gil: bool = True,
    quiet: bool = False,
    ) -> Report:
    report = Report("Soak")
    count = threads_per_group or 2 * (os.cpu_count() or 4)
    chosen = [(name, body) for name, body in threads.GROUPS if re.search(groups, name)]
    build = "free-threaded" if threads.free_threaded_build() else "with the GIL"
    report.note(f"build: {build}, GIL {'on' if threads.gil_is_on() else 'off'}; {count} threads "
                f"({os.cpu_count()} cores), {len(chosen)} groups, {minutes:g} minutes")
    if check_gil and threads.free_threaded_build():
        report.check(not threads.gil_is_on(), "a free-threaded build runs with the GIL off (run it with PYTHON_GIL=0)")
    started = time.monotonic()
    deadline = started + minutes * 60
    samples: list[dict[str, Any]] = []
    rounds = 0
    while (rounds < min_rounds or time.monotonic() < deadline) and not report.failures:
        settings = threads.Settings(count, timeout, seed + rounds)
        for name, body in chosen:
            report.run(name, lambda: body(report, settings))
        warm_shapes()
        refs = run_time_classes(rounds)
        rounds += 1
        #* Counted before ``sample`` empties the annotation caches: a class or annotation one of them still holds
        #* is exactly what this is to find.
        for _ in range(3):
            gc.collect()
        kept = sum(ref() is not None for ref in refs)
        samples.append(sample(rounds, started))
        report.check(kept == 0, "soak: classes made at run time, and their annotations, go", f"{kept} of {len(refs)} kept")
        if not quiet:
            entry = samples[-1]
            memory = "-" if entry["memory_mb"] is None else f"{entry['memory_mb']:.0f} MB"
            caches = entry["caches"]
            print(f"  {entry['minute']:6.1f} min  round {rounds:4}  objects {entry['objects']:>9,}  classes "
                  f"{entry['classes']:>6,}  blocks {entry['blocks']:>9,}  deep nodes {caches['_DEEP_NODES']:>4}  code {caches['_CODE_CACHE']:>4}  "
                  f"records {caches['RECORD_CACHE']:>3}  {memory}", flush = True)
    if samples:
        caches_bounded(report, samples)
    if not report.failures:
        growth(report, samples)
    report.note(f"{rounds} rounds in {(time.monotonic() - started) / 60:.1f} minutes")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description = __doc__.strip().splitlines()[0])
    parser.add_argument("--minutes", type = float, default = 10.0, help = "how long (default: 10)")
    parser.add_argument("--threads", type = int, default = None, help = "threads per group (default: twice the cores)")
    parser.add_argument("--seed", type = int, default = 1, help = "the first round's cases (default: 1)")
    parser.add_argument("--timeout", type = float, default = 300.0, help = "seconds a group may take (default: 300)")
    parser.add_argument("--groups", default = "", help = "a regular expression: the groups whose names match (default: all)")
    parser.add_argument("--min-rounds", type = int, default = 4, help = "rounds at least, however short (default: 4)")
    parsed = parser.parse_args()
    main(
        minutes = parsed.minutes,
        threads_per_group = parsed.threads,
        seed = parsed.seed,
        timeout = parsed.timeout,
        groups = parsed.groups,
        min_rounds = parsed.min_rounds,
        ).finish()
    sys.exit(0)
