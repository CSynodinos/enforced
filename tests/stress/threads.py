"""
B1-B6: threads. What is shared between calls (the first call's preparation, the compile at the threshold, the
generated ``__setattr__`` of a dataclass, the ``Self`` family, the code cache, the record cache, a dispatcher's
first use) used from many threads at once.

- **B1** first calls racing ``_prepare``: defaults to convert (a function, a dataclass), and a name that doesn't
  exist yet, then does.
- **B2** the compile at the threshold: threads released together at call 64, at call 1, and hammering functions
  that are being compiled.
- **B3** a dataclass's ``__setattr__`` generated while threads assign.
- **B4** ``Self`` routing: a new subclass first used by all threads at once.
- **B5** subclasses made and dropped by one thread (and ``gc.collect()``) while others use lasting ones.
- **B6** the shared caches: one shape from many threads, new shapes past the code cache's limit, record shapes
  past ``validate_record``'s, a dispatcher first used by all.

The reference of every check is the same call on a function that never compiles, made and called by one thread
first. On a free-threaded build (``PYTHON_GIL=0``) the script fails if the GIL is on: it would prove nothing.
On a build with the GIL the switch interval is made tiny, to force the interleavings. A round has a timeout.

    PYTHON_GIL=0 python tests/stress/threads.py [--rounds 1] [--threads 16] [--timeout 120]
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
import argparse
import gc
import random
import sys
import sysconfig
import threading
import time
import traceback
import weakref

from _common import NEVER, Report, compile_after, is_compiled
from code_cache import TYPES, VALUES, shape_source
from self_churn import base_class, family_of

from enforced import InvalidDataError, TypeModel, dataclass, dispatch, validate, validate_record
from enforced._colours import strip_colours
from enforced._validator import _codegen, _remembered, _wrapping


# ── what the threads share ───────────────────────────────────────────────────

class Settings:
    """What a group needs to run: how many threads, how long to wait, and a generator of its own."""
    __slots__ = ("threads", "timeout", "rng")

    def __init__(self, threads: int, timeout: float, seed: int) -> None:
        self.threads, self.timeout, self.rng = threads, timeout, random.Random(seed)


class Hung(Exception):
    """Threads that did not finish in time."""


def free_threaded_build() -> bool:
    return bool(sysconfig.get_config_var("Py_GIL_DISABLED"))


def gil_is_on() -> bool:
    return getattr(sys, "_is_gil_enabled", lambda: True)()


def run_threads(count: int, target: Callable[[int], Any], timeout: float) -> list[Any]:
    """
    ``target(index)`` in ``count`` threads, released together; what each returned, in order. What a thread raised is
    returned as the exception. Threads that are not done in ``timeout`` seconds raise ``Hung`` (they are daemons).
    """
    barrier = threading.Barrier(count)
    results: list[Any] = [None] * count

    def worker(index: int) -> None:
        try:
            barrier.wait(timeout)
            results[index] = target(index)
        except BaseException as error:                              # noqa: BLE001
            results[index] = error

    threads = [threading.Thread(target = worker, args = (i,), daemon = True) for i in range(count)]
    interval = sys.getswitchinterval()
    #* A tiny interval makes a GIL build switch threads often, to provoke races. Not on Windows: there a GIL hand-off
    #* waits on a coarse timer (about 1-15 ms), so each forced switch costs that, and a group ran 100x slower and past
    #* its timeout (CI, 2026-12-10: every thread busy, none blocked). The GIL-off build doesn't use it either way.
    if sys.platform != "win32":
        sys.setswitchinterval(1e-5)
    try:
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + timeout
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
    finally:
        sys.setswitchinterval(interval)
    if any(thread.is_alive() for thread in threads):
        raise Hung(f"{sum(t.is_alive() for t in threads)} of {count} threads still running after {timeout:g} s\n"
                   + where_they_are(threads))
    return results


def where_they_are(threads: list[threading.Thread]) -> str:
    """The last frames of each thread still running: a timeout in a CI log says slow or stuck, and where."""
    frames = sys._current_frames()
    shown = []
    for thread in threads:
        frame = frames.get(thread.ident or 0)
        if thread.is_alive() and frame is not None:
            shown.append(f"  thread {thread.name}:\n" + "".join("    " + line for line in traceback.format_stack(frame, limit = 4)))
    return "\n".join(shown[:8])


def breathe() -> None:
    """A reader's pause between checks: a loop that never yields starves the one thread the group waits for."""
    time.sleep(0.0005)


def result_of(call: Callable[[], Any]) -> tuple[Any, ...]:
    """What a call did, as data: no warnings (``catch_warnings`` is not for threads)."""
    try:
        return ("ok", repr(call()))
    except InvalidDataError as error:
        return ("error", type(error).__name__, strip_colours(str(error)), error.errors())
    except Exception as error:                                      # noqa: BLE001
        return ("raised", type(error).__name__, strip_colours(str(error)))


def build(source: str, namespace: dict[str, Any] | None = None, **options: Any) -> Any:
    """``f`` of ``source``, decorated under the threshold that is set now (a thread never sets it)."""
    scope: dict[str, Any] = dict(namespace or {})
    exec(source, scope)
    return validate(scope["f"], **options) if options else validate(scope["f"])


def verdict(report: Report, what: str, results: list[Any]) -> list[Any]:
    """Each thread returned a list of its mismatches: none crashed, none disagreed. Returns the mismatches."""
    crashed = [r for r in results if isinstance(r, BaseException)]
    report.check(not crashed, f"{what}: no thread raised",
                 "; ".join(f"{type(e).__name__}: {e}" for e in crashed[:3])[:500])
    bad = [m for r in results if isinstance(r, list) for m in r]
    report.check(not bad, f"{what}: every outcome is the reference's", f"{len(bad)} differ, e.g. {bad[:2]!r}"[:700])
    return bad


@contextmanager
def counting_installs() -> Iterator[dict[int, list[str]]]:
    """The sources ``generate_wrapper`` made, by the namespace of the wrapper that took them."""
    real = _wrapping.generate_wrapper
    installs: dict[int, list[str]] = {}

    def counting(*args: Any) -> Any:
        code, source = real(*args)
        installs.setdefault(id(args[3]), []).append(source)
        return code, source

    _wrapping.generate_wrapper = counting
    try:
        yield installs
    finally:
        _wrapping.generate_wrapper = real


# ── B1: first calls racing _prepare ──────────────────────────────────────────

B1_SOURCE = "def f(a: int, scale: float = 2, lvl: Level = '7'): return (a, scale, lvl)"
B1_CALLS: list[tuple[tuple[Any, ...], dict[str, Any]]] = [
    ((1,), {}), ((1, 4), {}), ((2, 4.5, "9"), {}), ((1,), {"lvl": "3"}), ((1, "x"), {}), ((1,), {"lvl": "-1"}), ((), {})]


def b1_function_defaults(report: Report, s: Settings) -> None:
    cleaned: list[int] = []

    class Level(TypeModel[int]):
        @classmethod
        def clean(cls, raw: int) -> int:
            cleaned.append(raw)
            if raw < 0:
                raise ValueError("negative")
            return raw

    namespace = {"Level": Level}
    with compile_after(NEVER):
        twin = build(B1_SOURCE, namespace, coerce = True)
    cleaned.clear()
    expected = [result_of(lambda: twin(*a, **k)) for a, k in B1_CALLS]
    alone = len(cleaned)
    for after in (1, 64):
        scope = dict(namespace)
        exec(B1_SOURCE, scope)
        original = scope["f"]
        with compile_after(after):
            racing = validate(original, coerce = True)
        cleaned.clear()

        def work(index: int) -> list[Any]:
            order = list(range(len(B1_CALLS)))
            random.Random(index).shuffle(order)                     # each thread starts with another call
            mine = []
            for _ in range(3):
                for c in order:
                    a, k = B1_CALLS[c]
                    got = result_of(lambda: racing(*a, **k))
                    if got != expected[c]:
                        mine.append((c, got))
            return mine

        verdict(report, f"B1 function, compile at {after}", run_threads(s.threads, work, s.timeout))
        report.check(original.__defaults__ == (2, "7"), f"B1 function, compile at {after}: the function keeps its defaults",
                     f"{original.__defaults__!r}")
        report.check(result_of(lambda: racing(1)) == expected[0], f"B1 function, compile at {after}: right afterwards")
        if after == 1:
            report.note(f"B1: Level.clean ran {len(cleaned)} times for {s.threads} threads, compile at {after} "
                        f"(one thread: {alone} for the {len(B1_CALLS)} calls)")


def b1_dataclass_defaults(report: Report, s: Settings) -> None:
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = [((), {}), ((1,), {}), (("2", "4"), {}), (("a",), {}), ((), {"n": "x"})]

    def make(after: int) -> Any:
        with compile_after(after):
            @dataclass(coerce = True)
            class D:
                x: float = 0
                n: int = "3"
        return D

    twin = make(NEVER)
    expected = [result_of(lambda: twin(*a, **k)) for a, k in calls]
    for after in (1, 64):
        racing = make(after)

        def work(index: int) -> list[Any]:
            order = list(range(len(calls)))
            random.Random(index).shuffle(order)
            mine = []
            for _ in range(3):
                for c in order:
                    a, k = calls[c]
                    got = result_of(lambda: racing(*a, **k))
                    if got != expected[c]:
                        mine.append((c, got))
            return mine

        verdict(report, f"B1 dataclass, compile at {after}", run_threads(s.threads, work, s.timeout))
        report.check(result_of(lambda: racing()) == expected[0], f"B1 dataclass, compile at {after}: right afterwards")


class Later:
    """What the annotation names, once it exists."""


def b1_a_name_that_comes_late(report: Report, s: Settings) -> None:
    scope: dict[str, Any] = {}
    exec("def f(x: 'Later'): return type(x).__name__", scope)
    with compile_after(1):
        racing = validate(scope["f"])
    twin_scope: dict[str, Any] = {}
    exec("def f(x: 'Later'): return type(x).__name__", twin_scope)
    with compile_after(NEVER):
        twin = validate(twin_scope["f"])
    before = result_of(lambda: twin(1))
    report.check(before[0] == "error", "B1 late name: before the class exists a call is refused", str(before)[:200])

    def before_work(index: int) -> list[Any]:
        return [m for m in (result_of(lambda: racing(1)),) if m != before]

    verdict(report, "B1 late name, before", run_threads(s.threads, before_work, s.timeout))

    scope["Later"] = twin_scope["Later"] = Later
    good, bad = result_of(lambda: twin(Later())), result_of(lambda: twin(5))
    report.check(good == ("ok", repr("Later")) and bad[0] == "error", "B1 late name: the twin resolves it", f"{good} {bad}"[:300])

    def after_work(index: int) -> list[Any]:
        mine = []
        for _ in range(4):
            for got, want in ((result_of(lambda: racing(Later())), good), (result_of(lambda: racing(5)), bad)):
                if got != want:
                    mine.append(got)
        return mine

    verdict(report, "B1 late name, after", run_threads(s.threads, after_work, s.timeout))


# ── B2: the compile at the threshold ─────────────────────────────────────────

B2_SOURCE = "def f(a: int, b: str = 'x', *, c: float = 1.0): return (a, b, c)"
B2_CALLS: list[tuple[tuple[Any, ...], dict[str, Any]]] = [
    ((1,), {}), ((1, "y"), {}), ((1,), {"c": 2}), (("s",), {}), ((1, 2), {}), ((), {}), ((1, "y", 3), {}), ((1,), {"d": 1})]


def b2_expected() -> list[tuple[Any, ...]]:
    with compile_after(NEVER):
        twin = build(B2_SOURCE)
    return [result_of(lambda: twin(*a, **k)) for a, k in B2_CALLS]


def compiled_once_or_alike(report: Report, what: str, functions: list[Any], installs: dict[int, list[str]]) -> None:
    report.check(all(is_compiled(f) for f in functions), f"{what}: every function was compiled",
                 f"{sum(not is_compiled(f) for f in functions)} were not")
    #* 0.3.2: one thread generates, the others take the general path meanwhile (a lock nobody waits on).
    most = max((len(installs.get(id(f.__globals__), [])) for f in functions), default=0)
    once = all(len(installs.get(id(f.__globals__), [])) == 1 for f in functions)
    report.check(once, f"{what}: every wrapper was generated exactly once", f"up to {most} times for one function")


def b2_at_the_threshold(report: Report, s: Settings, count: int = 24) -> None:
    expected = b2_expected()
    for after, warmed in ((64, 63), (1, 0)):
        with compile_after(after):
            functions = [build(B2_SOURCE) for _ in range(count)]
        for f in functions:
            for _ in range(warmed):
                f(1)
        sync = threading.Barrier(s.threads)

        def work(index: int) -> list[Any]:
            rng = random.Random(index)
            mine = []
            for k in range(count):
                sync.wait(s.timeout)                                # every thread at function k's compile call together
                for _ in range(4):
                    c = rng.randrange(len(B2_CALLS))
                    a, kw = B2_CALLS[c]
                    got = result_of(lambda: functions[k](*a, **kw))
                    if got != expected[c]:
                        mine.append((k, c, got))
            return mine

        with counting_installs() as installs:
            verdict(report, f"B2 released together, compile at {after}", run_threads(s.threads, work, s.timeout))
        compiled_once_or_alike(report, f"released together, compile at {after}", functions, installs)


def b2_under_load(report: Report, s: Settings, count: int = 40) -> None:
    expected = b2_expected()
    with compile_after(64):
        functions = [build(B2_SOURCE) for _ in range(count)]
    for f in functions:
        for _ in range(63):
            f(1)

    def work(index: int) -> list[Any]:
        rng = random.Random(index)
        mine = []
        for k in rng.sample(range(count), count):                   # every function at least once, from every thread
            c = rng.randrange(len(B2_CALLS))
            a, kw = B2_CALLS[c]
            got = result_of(lambda: functions[k](*a, **kw))
            if got != expected[c]:
                mine.append((k, c, got))
        for _ in range(300):
            k, c = rng.randrange(count), rng.randrange(len(B2_CALLS))
            a, kw = B2_CALLS[c]
            got = result_of(lambda: functions[k](*a, **kw))
            if got != expected[c]:
                mine.append((k, c, got))
        return mine

    with counting_installs() as installs:
        verdict(report, "B2 compiled under load", run_threads(s.threads, work, s.timeout))
    compiled_once_or_alike(report, "compiled under load", functions, installs)


def b2_the_count_is_exact(report: Report, s: Settings, count: int = 24) -> None:
    """``COMPILE_AFTER`` calls made from many threads compile the function: no call goes uncounted (0.3.2)."""
    per_thread = 4
    after = s.threads * per_thread
    with compile_after(after):
        functions = [build(B2_SOURCE) for _ in range(count)]
    sync = threading.Barrier(s.threads)

    def work(index: int) -> list[Any]:
        for f in functions:
            sync.wait(s.timeout)
            for _ in range(per_thread):
                f(1)
        return []

    verdict(report, f"B2 {after} calls from {s.threads} threads", run_threads(s.threads, work, s.timeout))
    late = sum(not is_compiled(f) for f in functions)
    report.check(late == 0, f"B2 exactly {after} calls from {s.threads} threads compile every function",
                 f"{late} of {count} were not compiled: a call went uncounted")


# ── B3: a dataclass's __setattr__ made while threads assign ──────────────────

B3_VALID: list[tuple[str, Any, Any]] = [("x", 3, 3.0), ("x", 2.5, 2.5), ("x", 7, 7.0), ("y", "abc", "abc"), ("y", "", "")]
B3_INVALID: list[tuple[str, Any]] = [("x", "bad"), ("y", 3), ("x", None), ("y", None), ("x", [1])]


def b3_make(after: int) -> Any:
    with compile_after(after):
        @dataclass
        class Point:
            x: float = 0.0
            y: str = ""
    return Point


def b3_assignments(report: Report, s: Settings) -> None:
    twin = b3_make(NEVER)()
    wrong = {(a, repr(v)): result_of(lambda: setattr(twin, a, v)) for a, v in B3_INVALID}
    shared_values = {3.0, 2.5, 7.0}
    for after in (1, 64):
        Point = b3_make(after)
        shared = Point()

        def work(index: int) -> list[Any]:
            rng = random.Random(index)
            mine = []
            own = Point()
            for _ in range(300):
                if rng.random() < 0.6:
                    attr, value, want = rng.choice(B3_VALID)
                    got = result_of(lambda: setattr(own, attr, value))
                    now = getattr(own, attr)
                    if got != ("ok", "None") or now != want or type(now) is not type(want):
                        mine.append(("valid", attr, value, got, now))
                else:
                    attr, value = rng.choice(B3_INVALID)
                    before = getattr(own, attr)
                    got = result_of(lambda: setattr(own, attr, value))
                    if got != wrong[(attr, repr(value))] or getattr(own, attr) != before:
                        mine.append(("invalid", attr, value, got))
                #* One instance for every thread: nothing to compare with, but it must never be left wrong.
                if rng.random() < 0.3:
                    result_of(lambda: setattr(shared, "x", rng.choice(sorted(shared_values))))
                    result_of(lambda: setattr(shared, "x", rng.choice(["bad", None])))
            return mine

        verdict(report, f"B3 assignments, generated at assignment {after}", run_threads(s.threads, work, s.timeout))
        report.check(shared.x in shared_values or shared.x == 0.0 and type(shared.x) is float,
                     f"B3 generated at {after}: the shared instance holds a right value", f"{shared.x!r}")
        report.check(type(shared.x) is float, f"B3 generated at {after}: and it is a float", f"{type(shared.x)}")


# ── B4: Self routing, a new class used by all threads at once ────────────────

def b4_self_contention(report: Report, s: Settings, count: int = 25) -> None:
    Base = base_class()
    keep: list[type] = []
    for number in range(count):
        sub = type(f"Fresh{number}", (Base,), {})
        sibling = type(f"Sibling{number}", (Base,), {})
        keep += [sub, sibling]

        def work(index: int) -> list[Any]:
            one, stranger = sub(index), sibling(99)
            mine = []
            if one.maybe() is not one or one.maybe(one) is not one:
                mine.append("maybe")
            if one.alone(one) is not one:
                mine.append("alone")
            if type(sub.make(3)) is not sub:
                mine.append("make")
            refused = result_of(lambda: one.maybe(stranger))
            if refused[0] != "error" or sub.__qualname__ not in refused[2]:
                mine.append(("a sibling's instance was not refused by this class", refused[:3]))
            return mine

        bad = verdict(report, f"B4 class {number}", run_threads(s.threads, work, s.timeout))
        entry = family_of(Base).get(id(sub))             # read again: it is made at the first routed call
        report.check(entry is not None and entry() is not None, f"B4 class {number}: the family holds its wrapper")
        if bad:
            break
    report.check(len(family_of(Base)) <= len(keep), "B4: the family holds no more than the classes made", f"{len(family_of(Base))} for {len(keep)}")
    keep.clear()
    sub = sibling = None                                         # the last pair is still a local, and in work's cells
    for _ in range(3):
        gc.collect()
    report.check(len(family_of(Base)) == 0, "B4: nothing left in the family once the classes are gone", f"{len(family_of(Base))} left")


# ── B5: classes made and dropped while others use lasting ones ───────────────

def b5_churn(report: Report, s: Settings, count: int = 400) -> None:
    Base = base_class()
    lasting = [type(f"Lasting{i}", (Base,), {}) for i in range(6)]
    for cls in lasting:
        cls(1).maybe(cls(2))
    stop = threading.Event()
    refs: list[weakref.ref[Any]] = []

    def check(cls: type, stranger: type, mine: list[Any], what: str) -> None:
        one = cls(1)
        if one.maybe() is not one or one.maybe(one) is not one or one.alone(one) is not one:
            mine.append((what, cls.__qualname__, "own instance refused"))
        refused = result_of(lambda: one.maybe(stranger(2)))
        if refused[0] != "error" or cls.__qualname__ not in refused[2]:
            mine.append((what, cls.__qualname__, "sibling not refused by this class", refused[:3]))

    def work(index: int) -> list[Any]:
        mine: list[Any] = []
        rng = random.Random(index)
        if index == 0:                                              # the churner
            try:
                for number in range(count):
                    sub = type(f"Churn{number}", (Base,), {})
                    refs.append(weakref.ref(sub))
                    check(sub, rng.choice(lasting), mine, "churned")
                    del sub
                    if number % 10 == 0:
                        gc.collect()
            finally:
                stop.set()
        else:
            while not stop.is_set():
                cls = rng.choice(lasting)
                check(cls, rng.choice([c for c in lasting if c is not cls]), mine, "lasting")
                breathe()
        return mine

    verdict(report, "B5 churn with readers", run_threads(max(2, s.threads), work, s.timeout))
    for _ in range(3):
        gc.collect()
    alive = sum(ref() is not None for ref in refs)
    report.check(alive == 0, f"B5: {len(refs)} classes made and dropped: none alive", f"{alive} alive")
    report.check(set(family_of(Base)) <= {id(c) for c in lasting}, "B5: the family holds only lasting classes",
                 f"{len(family_of(Base))} entries")


# ── B6: shared caches ────────────────────────────────────────────────────────

def b6_one_shape_many_types(report: Report, s: Settings) -> None:
    namespace = {f"T{i}": t for i, t in enumerate(TYPES)}
    sources = [f"def f(x: T{i}, y: int = 0): return x" for i in range(len(TYPES))]
    with compile_after(NEVER):
        twins = [build(source, namespace) for source in sources]
    expected = {(t, v): result_of(lambda: twins[t](VALUES[v])) for t in range(len(TYPES)) for v in range(len(VALUES))}

    def work(index: int) -> list[Any]:
        rng = random.Random(index)
        mine = []
        for _ in range(4):
            for t in rng.sample(range(len(TYPES)), len(TYPES)):
                f = build(sources[t], namespace)                    # a fresh function of a shape other threads use
                for v in rng.sample(range(len(VALUES)), len(VALUES)):
                    got = result_of(lambda: f(VALUES[v]))
                    if got != expected[(t, v)]:
                        mine.append((TYPES[t].__name__, VALUES[v], got))
        return mine

    with compile_after(1):
        verdict(report, "B6 one shape, many types", run_threads(s.threads, work, s.timeout))


def b6_new_shapes_past_the_limit(report: Report, s: Settings) -> None:
    limit = _codegen._CODE_CACHE_MAX
    count = limit + 150
    made: list[tuple[int, Any, tuple[Any, ...]]] = []
    creators = max(1, s.threads // 2)
    remaining = [creators]
    finished = threading.Event()
    lock = threading.Lock()

    def check(f: Any, good: tuple[Any, ...]) -> Any:
        right = result_of(lambda: f(*good)) == ("ok", repr(good[0]))
        refused = result_of(lambda: f(*((None,) + good[1:])))[0] == "error"
        return right, refused

    def work(index: int) -> list[Any]:
        mine: list[Any] = []
        try:
            if index < creators:
                for number in range(index, count, creators):
                    source, positional = shape_source(number)
                    f = build(source)
                    good = ("a" if number % 2 else 1,) + (1,) * (positional - 1)
                    right, refused = check(f, good)
                    if not (right and refused):
                        mine.append(("new shape", number, right, refused))
                    made.append((number, f, good))
            else:
                rng = random.Random(index)
                while not finished.is_set():
                    if not made:
                        breathe()                               # a spin here starves the creators (Windows)
                        continue
                    number, f, good = made[rng.randrange(len(made))]
                    right, refused = check(f, good)
                    if not (right and refused):
                        mine.append(("existing shape", number, right, refused))
                    breathe()
        finally:
            if index < creators:
                with lock:
                    remaining[0] -= 1
                    if remaining[0] == 0:
                        finished.set()
        return mine

    before = _codegen._CODE_CACHE
    _codegen._CODE_CACHE = {}
    try:
        with compile_after(1):
            verdict(report, "B6 new shapes while others call", run_threads(max(2, s.threads), work, s.timeout))
        held = len(_codegen._CODE_CACHE)
        distinct = len({f.__enforced_source__ for _, f, _ in made if is_compiled(f)})
        report.check(held <= limit, f"B6 code cache: at most {limit} entries", f"holds {held}")
        report.check(distinct > limit, "B6 code cache: more distinct shapes than it holds (else this proves nothing)", f"{distinct}")
        for number, f, good in made[:150] + made[-50:]:
            right, refused = check(f, good)
            report.check(right and refused, f"B6 code cache: shape {number} still checks every call", f"{right} {refused}")
    finally:
        _codegen._CODE_CACHE = before


def b6_record_shapes_past_the_limit(report: Report, s: Settings, count: int = 650) -> None:
    classes: list[Any] = [int, str, float, bool, bytes]
    values: dict[Any, Any] = {int: 1, str: "a", float: 1.5, bool: True, bytes: b"x"}
    specs = []
    for index in range(count):
        fields = [classes[(index + j) % len(classes)] for j in range(1 + index % 8)]
        specs.append(({"object_name": f"rec{index}", "record": {f"a{j}": t for j, t in enumerate(fields)}},
                      tuple(values[t] for t in fields)))
    limit = _remembered._RECORD_CACHE_MAX

    def work(index: int) -> list[Any]:
        rng = random.Random(index)
        mine = []
        for _ in range(900):
            number = rng.randrange(count)
            spec, args = specs[number]
            if rng.random() < 0.5:
                got = result_of(lambda: validate_record({**spec, "args": args}))
                want = ("ok", repr((args, {})))
            else:
                got = result_of(lambda: validate_record({**spec, "args": (None,) + args[1:]}))
                want = ("error",)
            if got[:len(want)] != want:
                mine.append((number, got[:2]))
        return mine

    before = _remembered.RECORD_CACHE
    _remembered.RECORD_CACHE = {}
    try:
        verdict(report, "B6 record shapes", run_threads(s.threads, work, s.timeout))
        held = len(_remembered.RECORD_CACHE)
        report.check(held <= limit, f"B6 record cache: at most {limit} entries", f"holds {held}")
        report.check(held > limit // 2, "B6 record cache: well used (else this proves nothing)", f"holds {held}")
    finally:
        _remembered.RECORD_CACHE = before


def b6_dispatch_first_use(report: Report, s: Settings, rounds: int = 6) -> None:
    values: list[Any] = [1, "a", [1], [1, 2], 2.5, None, True, ["a"], b"x"]

    def make() -> Any:
        with compile_after(1):
            @dispatch
            def describe(x: object) -> str:
                return "other"

            @describe.register
            def _(x: int) -> str:
                return "int"

            @describe.register
            def _(x: str) -> str:
                return "str"

            @describe.register
            def _(x: list[int]) -> str:
                return "list[int]"
        return describe

    twin = make()
    expected = [result_of(lambda: twin(v)) for v in values]
    for number in range(rounds):
        racing = make()

        def work(index: int) -> list[Any]:
            order = list(range(len(values)))
            random.Random(index).shuffle(order)
            return [(i, got) for i in order if (got := result_of(lambda: racing(values[i]))) != expected[i]]

        verdict(report, f"B6 dispatch first use {number}", run_threads(s.threads, work, s.timeout))

    for number in range(rounds):
        scope: dict[str, Any] = {"dispatch": dispatch}
        with compile_after(1):
            exec("@dispatch\ndef d(x: object) -> str: return 'other'\n"
                 "@d.register\ndef _(x: 'Late') -> str: return 'late'\n", scope)
        scope["Late"] = Later                                       # the name exists by the first call: settled there
        racing = scope["d"]

        def late_work(index: int) -> list[Any]:
            mine = []
            for _ in range(10):
                for value, want in ((Later(), ("ok", repr("late"))), (1, ("ok", repr("other")))):
                    got = result_of(lambda: racing(value))
                    if got != want:
                        mine.append(got)
            return mine

        verdict(report, f"B6 dispatch, a late name, first use {number}", run_threads(s.threads, late_work, s.timeout))


GROUPS: list[tuple[str, Callable[[Report, Settings], None]]] = [
    ("B1 function defaults", b1_function_defaults),
    ("B1 dataclass defaults", b1_dataclass_defaults),
    ("B1 a name that comes late", b1_a_name_that_comes_late),
    ("B2 at the threshold", b2_at_the_threshold),
    ("B2 under load", b2_under_load),
    ("B2 the count is exact", b2_the_count_is_exact),
    ("B3 assignments", b3_assignments),
    ("B4 Self contention", b4_self_contention),
    ("B5 churn", b5_churn),
    ("B6 one shape, many types", b6_one_shape_many_types),
    ("B6 new shapes past the limit", b6_new_shapes_past_the_limit),
    ("B6 record shapes past the limit", b6_record_shapes_past_the_limit),
    ("B6 dispatch first use", b6_dispatch_first_use),
    ]


def main(rounds: int = 1, seed: int = 1, threads: int = 16, timeout: float = 120.0, check_gil: bool = True) -> Report:
    report = Report("B threads")
    build_kind = "free-threaded" if free_threaded_build() else "with the GIL"
    report.note(f"build: {build_kind}, GIL {'on' if gil_is_on() else 'off'}; {threads} threads, {rounds} round(s)")
    if check_gil and free_threaded_build():
        report.check(not gil_is_on(), "a free-threaded build runs with the GIL off (run it with PYTHON_GIL=0)")
    for number in range(rounds):
        settings = Settings(threads, timeout, seed + number)
        for name, body in GROUPS:
            report.run(name, lambda: body(report, settings))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description = __doc__.strip().splitlines()[0])
    parser.add_argument("--rounds", type = int, default = 1, help = "how many rounds (default: 1)")
    parser.add_argument("--seed", type = int, default = 1, help = "which random cases (default: 1)")
    parser.add_argument("--threads", type = int, default = 16, help = "threads per group (default: 16)")
    parser.add_argument("--timeout", type = float, default = 120.0, help = "seconds a group may take (default: 120)")
    parsed = parser.parse_args()
    main(parsed.rounds, parsed.seed, parsed.threads, parsed.timeout).finish()
