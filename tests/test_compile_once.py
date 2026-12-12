"""
A wrapper, and the generated ``__setattr__`` of a class, is compiled once, by one thread, and nobody waits for it
(0.3.2, PLAN_0.3.2.md). The paths a racing thread takes are reached here without threads: a call made on the same
thread while the compile is under way (the lock is held), and a call that was already on its way when it was done.
tests/stress/threads.py holds the same with real threads.
"""
from enforced import _environment, enforce, InvalidDataError, validate
from enforced._dataclass import _assignment
from enforced._validator import _wrapping
import sys
import pytest


@pytest.fixture(autouse = True)
def compile_at_once(monkeypatch):
    #* Whatever ENFORCED_COMPILE_AFTER says: these tests are about the compile itself.
    monkeypatch.setattr(_environment, "COMPILE_AFTER", 1)


def counting_generates(monkeypatch, during = None) -> list[int]:
    """Count what ``generate_wrapper`` makes; ``during()`` runs inside it, while the lock is held."""
    real = _wrapping.generate_wrapper
    made: list[int] = []

    def generate(*args, **kwargs):
        if during is not None and not made:
            made.append(0)
            during()
        else:
            made.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(_wrapping, "generate_wrapper", generate)
    return made


# ── a function's wrapper ─────────────────────────────────────────────────────

def test_a_call_made_while_its_wrapper_is_compiled_never_waits(monkeypatch):
    @validate
    def f(x: int) -> int:
        return x

    seen = []

    def during():
        seen.append(f(5))                        # the same thread, the lock held: the general path, checked
        with pytest.raises(InvalidDataError):
            f("no")

    made = counting_generates(monkeypatch, during)
    assert f(1) == 1
    assert seen == [5]
    assert len(made) == 1                        # the call inside did not compile a second one
    assert "__enforced_source__" in vars(f)
    with pytest.raises(InvalidDataError):
        f("no")


def test_a_call_already_in_the_general_path_finds_the_wrapper_compiled(monkeypatch):
    @validate
    def down(n: int) -> int:
        return 0 if n == 0 else down(n - 1) + 1

    made = counting_generates(monkeypatch)
    assert down(3) == 3                          # the innermost call compiles; the three around it find it done
    assert made == [1]
    with pytest.raises(InvalidDataError):
        down("no")


# ── a class's generated __setattr__ ──────────────────────────────────────────

def test_an_assignment_made_while_the_check_is_built_never_waits(monkeypatch):
    @enforce
    class Box:
        x: int

    other = Box()
    seen = []
    real = _assignment.compile_spec

    def during(*args, **kwargs):
        if not seen:
            seen.append(True)
            other.x = 2                          # the same thread, the lock held: field by field, checked
            with pytest.raises(InvalidDataError):
                other.x = "no"
        return real(*args, **kwargs)

    boot = Box.__dict__["__setattr__"]
    monkeypatch.setattr(_assignment, "compile_spec", during)
    box = Box()
    box.x = 1
    assert seen and other.x == 2 and box.x == 1
    assert Box.__dict__["__setattr__"] is not boot   # the outer assignment built and installed it
    with pytest.raises(InvalidDataError):
        box.x = "no"


def test_an_assignment_already_on_its_way_uses_the_check_once_it_is_built():
    @enforce
    class Box:
        x: int

    boot = Box.__dict__["__setattr__"]           # what a call on its way holds
    box = Box()
    box.x = 1                                    # builds and installs it
    assert Box.__dict__["__setattr__"] is not boot
    boot(box, "x", 2)
    assert box.x == 2
    with pytest.raises(InvalidDataError):
        boot(box, "x", "no")
    assert box.x == 2


def test_a_setattr_put_in_the_class_before_the_check_is_built_stays():
    @enforce
    class Box:
        x: int

    boot = Box.__dict__["__setattr__"]

    def theirs(self, name, value):
        boot(self, name, value)

    type.__setattr__(Box, "__setattr__", theirs)
    box = Box()
    box.x = 1
    assert Box.__dict__["__setattr__"] is theirs
    with pytest.raises(InvalidDataError):
        box.x = "no"
    assert box.x == 1


def test_a_check_that_can_not_be_built_yet_is_built_once_the_name_exists(monkeypatch):
    @enforce
    class Box:
        x: "NotYetDefined"                       # noqa: F821

    boot = Box.__dict__["__setattr__"]
    box = Box()
    with pytest.raises(InvalidDataError):
        box.x = 1                                # nothing to check it against yet
    assert Box.__dict__["__setattr__"] is boot
    monkeypatch.setattr(sys.modules[__name__], "NotYetDefined", int, raising = False)
    box.x = 1
    assert box.x == 1
    assert Box.__dict__["__setattr__"] is not boot
    with pytest.raises(InvalidDataError):
        box.x = "no"


# ── a plan published, `ready` not yet set (found by tests/stress/soak.py on 3.14t, 0.4.0) ───

def test_a_call_that_finds_the_plan_before_ready_is_set_is_checked_as_after(monkeypatch):
    #* ``_plan`` publishes the plan last and ``_make_ready`` sets ``ready`` a moment later. A call from another
    #* thread in between went to the full path: the same message, but ``errors()`` said "error" for "binding".
    monkeypatch.setattr(_environment, "COMPILE_AFTER", 10 ** 9)          # the general path: check_inputs itself

    @validate
    def f(a: int, b: str = "x", *, c: float = 1.0) -> tuple:
        return a, b, c

    assert f(1) == (1, "x", 1.0)                                         # prepared: a plan, and ready
    checker = f.__globals__["_pv_checker"]
    assert checker.plan is not None and checker.ready
    checker.ready = False                                                # the moment between the two
    for call, kind, text in [(lambda: f(1, "y", 3), "binding", "too many positional arguments"),
                             (lambda: f(1, a = 2), "binding", "multiple values for argument 'a'"),
                             (lambda: f(1, d = 4), "binding", "got an unexpected keyword argument 'd'"),
                             (lambda: f("s"), "type", "expected type: 'int', got type 'str'")]:
        with pytest.raises(InvalidDataError) as info:
            call()
        assert info.value.errors()[0]["type"] == kind and text in str(info.value)
    assert f(2, c = 3) == (2, "x", 3.0)
