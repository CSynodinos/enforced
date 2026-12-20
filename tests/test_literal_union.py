from typing import Literal, Optional
from enforced import validate, dataclass, InvalidDataError
import pytest


def test_literal_in_union_accepts_the_other_members():
    """
    A Literal inside a union must not swallow the union's other members.
    Today the whole union is checked as "one of the literal values", so None, plain strs,
    ints and the like are rejected even though the annotation allows them.
    """
    #* The common case: an optional mode with a None default.
    @validate
    def open_file(mode: Optional[Literal["r", "w"]] = None) -> None: ...

    open_file()                                 # bug: InvalidDataError "in definition" (the None default)
    open_file(None)                             # bug: rejected
    open_file("r")

    #* Literal next to a plain type: any str must pass, not only the literal values.
    @validate
    def label(x: Literal[1] | str) -> None: ...

    label(1)
    label("hello")                              # bug: rejected

    #* Literal next to another class.
    @validate
    def level(x: Literal["auto"] | int) -> None: ...

    level("auto")
    level(5)                                    # bug: rejected

    #* The same inside collections (deep) and dataclass fields.
    @validate(deep = True)
    def modes(xs: list[Literal["r", "w"] | None]) -> None: ...

    modes(["r", None])                          # bug: None item rejected

    @dataclass
    class File:
        mode: Literal["r", "w"] | None = None   # bug: definition error on the default

    File()
    File("w")

    #* What must still be rejected: values outside every member.
    with pytest.raises(InvalidDataError):
        open_file("x")                          # not a literal value, not None
    with pytest.raises(InvalidDataError):
        label(2)                                # not 1, not a str
    with pytest.raises(InvalidDataError):
        level("manual")                         # not "auto", not an int
    with pytest.raises(InvalidDataError):
        modes(["x"])


def test_literal_union_details():
    #* Several Literals in one union are merged (the last one used to replace the others).
    @validate
    def pick(x: Literal["a"] | Literal["b"]) -> None: ...

    pick("a")
    pick("b")
    with pytest.raises(InvalidDataError):
        pick("c")

    #* The other members still convert; Literal values themselves are never produced by conversion.
    @validate
    def size(x: Literal["auto"] | float) -> float | str:
        return x

    assert size(2) == 2.0 and type(size(2)) is float
    assert size("auto") == "auto"

    #* Value and type must both match, as before: True is not Literal[1], but it isn't an int either.
    @validate
    def one(x: Literal[1] | str) -> None: ...

    with pytest.raises(InvalidDataError):
        one(True)

    #* Strict mode applies to the other members.
    class Name(str):
        pass

    @validate(allow_subclass = False)
    def strict(x: Literal["auto"] | str) -> None: ...

    strict("auto")
    strict("x")
    with pytest.raises(InvalidDataError):
        strict(Name("x"))

    #* Dataclass assignment, return values and nested Literal unions (deep).
    @dataclass
    class Job:
        mode: Literal["fast", "slow"] | None = None

    job = Job()
    job.mode = "slow"
    job.mode = None
    with pytest.raises(InvalidDataError):
        job.mode = "medium"

    @validate(check_return = True)
    def ret(x: object) -> Literal["ok"] | None:
        return x                                    # type: ignore[return-value]

    assert ret(None) is None and ret("ok") == "ok"
    with pytest.raises(InvalidDataError):
        ret("no")

    @validate(deep = True)
    def table(rows: dict[str, Literal["r", "w"] | int]) -> None: ...

    table({"a": "r", "b": 3})
    with pytest.raises(InvalidDataError) as exc:
        table({"a": "x"})
    assert [p.parameter for p in exc.value.problems] == ["rows['a']"]


# ── Literal members from text under coerce (0.5.3) ───────────────────────────
#* Each call is made 70 times, so the general path and the compiled wrapper both answer, whatever COMPILE_AFTER is.

def _each_tier(fn, *args):
    results = {repr(fn(*args)) for _ in range(70)}
    assert len(results) == 1
    return fn(*args)


def _refused_each_tier(fn, *args):
    messages = set()
    for _ in range(70):
        with pytest.raises(InvalidDataError) as exc:
            fn(*args)
        messages.add(str(exc.value))
    assert len(messages) == 1
    return messages.pop()


@pytest.mark.parametrize("annotation, text, member", [
    (Literal[3, 4], "3", 3),
    (Literal[3, 4], "4", 4),
    (Literal[-2], "-2", -2),
    (Literal[1.5], "1.5", 1.5),
    (Literal[1.0], "1.0", 1.0),
    (Literal[True], "true", True),
    (Literal[False], "no", False),
    (Literal[1, True], "1", 1),                 # the first member in declared order
    (Literal[True, 1], "1", True),
    (Literal[1, "1"], "1", "1"),                # already a member (D2)
    (Literal[3] | None, "3", 3),
    (Optional[Literal[3, 4]], "4", 4),
    ])
def test_text_is_the_literal_member_whose_text_it_is_under_coerce(annotation, text, member):
    @validate(coerce = True)
    def f(x: annotation):                       # type: ignore[valid-type]
        return x
    got = _each_tier(f, text)
    assert got == member and type(got) is type(member)


@pytest.mark.parametrize("annotation, text", [
    (Literal[3, 4], "5"),
    (Literal[3, 4], " 3"),
    (Literal[3, 4], "03"),
    (Literal[3], "3.0"),
    (Literal[1], "1e0"),
    (Literal[1.0], "1"),                        # str(1.0) is "1.0" (D3)
    (Literal[True], "false"),
    (Literal[None], "None"),
    (Literal[3] | None, "None"),
    ])
def test_text_that_is_no_members_text_is_refused_as_before(annotation, text):
    @validate(coerce = True)
    def f(x: annotation):                       # type: ignore[valid-type]
        return x
    message = _refused_each_tier(f, text)
    assert "expected type" in message and "got type 'str'" in message


def test_without_coerce_text_is_still_refused():
    @validate
    def f(x: Literal[3, 4]) -> int:
        return x
    assert _refused_each_tier(f, "3").endswith(
        "For parameter x of <Function f>: expected type: 'Literal[3, 4]', got type 'str' (Value: '3')")


def test_a_literal_beside_other_members():
    @validate(coerce = True)
    def f(x: Literal[1, 2] | str) -> object:
        return x
    assert _each_tier(f, "1") == "1"            # the str member takes it as it is

    @validate(coerce = True)
    def g(x: Literal[3] | float) -> object:
        return x
    #* The text step comes after every other member's conversion, wherever the Literal is written: it only takes
    #* what was refused before 0.5.3, so "3" is still the float it was.
    assert _each_tier(g, "3") == 3.0 and type(g("3")) is float
    assert _each_tier(g, "2.5") == 2.5

    @validate(coerce = True)
    def h(x: Literal[3] | list) -> object:
        return x
    assert _each_tier(h, "3") == 3 and type(h("3")) is int        # list takes no text: the member does


def test_literal_text_inside_deep_items():
    @validate(coerce = True, deep = True)
    def f(xs: list[Literal[3, 4]], m: dict[str, Literal[5]]) -> object:
        return xs, m
    assert _each_tier(f, ["3", 4], {"a": "5"}) == ([3, 4], {"a": 5})
    with pytest.raises(InvalidDataError) as exc:
        f(["3", "6"], {})
    assert [p.parameter for p in exc.value.problems] == ["xs[1]"]


def test_literal_text_for_a_dataclass_field_and_its_assignment():
    @dataclass(coerce = True)
    class Job:
        level: Literal[1, 2]

    for _ in range(70):
        job = Job("2")
        assert job.level == 2 and type(job.level) is int
        job.level = "1"
        assert job.level == 1 and type(job.level) is int
        with pytest.raises(InvalidDataError):
            job.level = "3"


def test_literal_text_in_a_record():
    from enforced import validate_record
    spec = {"object_name": "f", "record": {"x": "Literal[3, 4]"}, "kwargs": {"x": "4"}, "coerce": True}
    assert validate_record(spec) == ((), {"x": 4})
    with pytest.raises(InvalidDataError):
        validate_record({**spec, "coerce": False})


# ── found by the review of 0.5.3 ─────────────────────────────────────────────

@pytest.mark.parametrize("deep", [False, True])
def test_text_for_a_literal_is_the_same_with_and_without_deep(deep):
    #* A union with a deep member goes through _deep.UnionNode, which tries a Literal last as _literal_last does.
    @validate(coerce = True, deep = deep)
    def f(x: Literal[3] | float | list[int]) -> object:
        return x

    @validate(coerce = True, deep = deep)
    def g(x: Literal[1] | bool | list[int]) -> object:
        return x

    @validate(coerce = True, deep = deep)
    def h(x: Literal[3] | list[int]) -> object:
        return x
    assert repr(_each_tier(f, "3")) == "3.0"
    assert _each_tier(g, "1") is True
    assert repr(_each_tier(h, "3")) == "3"


def test_a_literal_inside_an_init_var_is_read_from_text():
    from dataclasses import InitVar

    @dataclass(coerce = True)
    class D:
        z: InitVar[Literal[3, 4]]

        def __post_init__(self, z: int) -> None:
            self.got = z
    assert D("3").got == 3 and type(D("4").got) is int


def test_a_member_too_long_to_write_is_skipped_not_raised():
    @validate(coerce = True)
    def f(x: Literal[10 ** 5000, 2]) -> object:
        return x
    assert _each_tier(f, "2") == 2


def test_a_bool_member_takes_no_text_with_whitespace_around_it():
    @validate(coerce = True)
    def f(x: Literal[1, True]) -> object:
        return x
    assert _each_tier(f, "yes") is True and _each_tier(f, "1") == 1
    for text in (" 1", "yes ", " true"):
        with pytest.raises(InvalidDataError):
            f(text)
